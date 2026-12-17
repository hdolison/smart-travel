import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, START, StateGraph

from ..config import Settings
from ..contracts import ExpertRequest, ExpertResult, UsageTracker
from ..domain.city_transport import (
    CITY_TRANSPORT_OFFER,
    CITY_TRANSPORT_OFFER_MARKER,
    is_city_transport_request,
)
from ..experts.definitions import EXPERT_DEFS, available_experts
from ..experts.runner import resolve_expert_timeout, run_expert
from ..model import (
    ModelProvider,
    chunk_reasoning_text,
    estimate_tokens,
    extract_usage,
    message_text,
    message_texts,
)
from ..registry import ToolRegistry
from ..sse import EventSink
from ..tools.guards import sanitize_for_log
from .butler import is_complete_trip, plan_tasks
from .state import TeamState
from .synthesize import build_synthesis_messages

log = logging.getLogger(__name__)

MAX_PRIOR_CHARS = 3000


@dataclass
class TeamDependencies:
    settings: Settings
    sink: EventSink
    registry: ToolRegistry
    model_provider: Any
    sub_model: Any | None = None
    synth_model: Any | None = None


def _needs_retry_without_thinking(error: BaseException) -> bool:
    text = str(error).lower()
    return ("enable_thinking" in text or "bad request" in text or " 400" in text or "400 " in text)


async def _stream_answer(model: Any, messages: list[Any], sink: EventSink) -> tuple[str, tuple[int, int, int, int] | None, bool]:
    answer_parts: list[str] = []
    last_usage: tuple[int, int, int, int] | None = None
    emitted = False
    async for chunk in model.astream(messages):
        usage = extract_usage(chunk)
        if usage is not None:
            last_usage = usage
        reasoning = chunk_reasoning_text(chunk)
        if reasoning:
            emitted = True
            sink.emit("delta", {"channel": "thinking", "text": reasoning})
        text = message_text(chunk)
        if text:
            emitted = True
            answer_parts.append(text)
            sink.emit("delta", {"channel": "answer", "text": text})
    return "".join(answer_parts), last_usage, emitted


class TeamGraph:
    def __init__(self, deps: TeamDependencies) -> None:
        self._deps = deps
        self._settings = deps.settings
        self._sink = deps.sink
        self._registry = deps.registry

    def _sub_model(self) -> Any:
        if self._deps.sub_model is not None:
            return self._deps.sub_model
        provider = self._deps.model_provider
        if isinstance(provider, ModelProvider) or hasattr(provider, "create"):
            return provider.create(thinking=False, streaming=True)
        return provider

    def _synth_model(self, request: ExpertRequest) -> Any:
        if self._deps.synth_model is not None:
            return self._deps.synth_model
        provider = self._deps.model_provider
        if hasattr(provider, "create"):
            return provider.create(thinking=request.thinking, streaming=True)
        return provider

    async def plan_dispatch(self, state: TeamState) -> dict[str, Any]:
        request = state["request"]
        tracker = state["tracker"]
        self._sink.emit("butler_status", {
            "phase": "planning",
            "text": "管家正在分析需求，安排合适的助手…",
        })
        available = state.get("available") or available_experts(
            self._registry.tool_names, request.search_enabled
        )
        decision = await plan_tasks(
            request,
            available,
            self._sub_model(),
            tracker,
            self._settings.plan_timeout_seconds,
        )
        if decision.trip is not None:
            request = request.model_copy(update={"trip": decision.trip})
        if decision.clarifying:
            question = decision.reason or (
                "好的，已按单程出行处理（只查询去程车票，不查询返程车票）。"
                "请问您计划单程游玩几天？确认天数后我再为您安排行程和去程车票。"
            )
            return {
                "request": request,
                "tasks": [],
                "results": [],
                "pending_tasks": [],
                "rejected_reason": "",
                "clarify_question": question,
                "planner_fallback": decision.fallback,
            }
        if decision.rejected:
            reason = decision.reason or "当前出行时间安排不合理，请调整日期后再试。"
            return {
                "request": request,
                "tasks": [],
                "results": [],
                "pending_tasks": [],
                "rejected_reason": reason,
                "clarify_question": "",
                "planner_fallback": decision.fallback,
            }
        tasks = decision.tasks
        labels = [
            EXPERT_DEFS[task.expert].label if task.expert in EXPERT_DEFS else task.expert
            for task in tasks
        ]
        if tasks:
            dispatched_text = f"管家已安排 {len(tasks)} 位助手：{'、'.join(labels)}"
        else:
            dispatched_text = "无需调度助手，管家直接回答"
        self._sink.emit("butler_status", {
            "phase": "dispatched",
            "text": dispatched_text,
            "tasks": [
                {
                    "agent": task.expert,
                    "label": label,
                    "tool": EXPERT_DEFS[task.expert].pseudo_tool if task.expert in EXPERT_DEFS else task.expert,
                    "task": sanitize_for_log(task.task),
                    "dependsOn": list(task.depends_on),
                }
                for task, label in zip(tasks, labels)
            ],
        })
        return {
            "request": request,
            "tasks": [task.model_dump() for task in tasks],
            "results": [],
            "pending_tasks": [],
            "rejected_reason": "",
            "clarify_question": "",
            "planner_fallback": decision.fallback,
        }

    def route_plan(self, state: TeamState) -> str:
        if state.get("rejected_reason"):
            return "reject"
        if state.get("clarify_question"):
            return "clarify"
        return "run_experts"

    async def reject(self, state: TeamState) -> dict[str, Any]:
        reason = state.get("rejected_reason") or "当前出行时间安排不合理，请调整日期后再试。"
        self._sink.emit("butler_status", {"phase": "rejected", "text": reason})
        self._sink.emit("delta", {
            "channel": "answer",
            "text": f"抱歉，无法按当前出行时间安排行程：{reason}",
        })
        return {}

    async def clarify(self, state: TeamState) -> dict[str, Any]:
        question = state.get("clarify_question") or (
            "好的，已按单程出行处理（只查询去程车票，不查询返程车票）。请问您计划单程游玩几天？"
        )
        self._sink.emit("butler_status", {"phase": "clarifying", "text": question})
        self._sink.emit("delta", {"channel": "answer", "text": question})
        return {}

    def _dependency_prior_text(self, task: dict[str, Any],
                              results_by_expert: dict[str, dict[str, Any]]) -> str:
        parts: list[str] = []
        for dependency in task.get("depends_on") or []:
            result = results_by_expert.get(dependency)
            if result is None:
                continue
            label = EXPERT_DEFS[dependency].label if dependency in EXPERT_DEFS else dependency
            content = (result.get("content") or "").strip()
            if result.get("ok") and content:
                parts.append(f"【{label}结论】\n{content[:MAX_PRIOR_CHARS]}")
            elif result.get("status") == "timeout":
                parts.append(f"【{label}结论】\n查询超时，未获取到结果。")
            else:
                parts.append(f"【{label}结论】\n查询失败，未获取到结果。")
        return "\n\n".join(parts)[:MAX_PRIOR_CHARS]

    async def _run_single_expert(self, task: dict[str, Any], index: int, total: int,
                                 request: ExpertRequest, tracker: Any,
                                 prior_text: str, deadline_at: float) -> dict[str, Any]:
        expert_id = task.get("expert", "")
        task_text = task.get("task", "")
        definition = EXPERT_DEFS.get(expert_id)
        if definition is None:
            return ExpertResult(
                expert=expert_id, task=task_text, ok=False, status="error",
                error="unknown_expert",
            ).model_dump()

        pseudo_tool = definition.pseudo_tool
        task_summary = sanitize_for_log(task_text)
        self._sink.emit("agent_start", {
            "agent": expert_id,
            "label": definition.label,
            "tool": pseudo_tool,
            "task": task_summary,
            "index": index,
            "total": total,
        })
        started = time.monotonic()
        ok = False
        status = "error"
        content = ""
        error: str | None = None

        def on_delta(channel: str, text: str) -> None:
            if text:
                self._sink.emit("agent_delta", {
                    "agent": expert_id,
                    "channel": channel,
                    "text": text,
                })

        try:
            remaining = deadline_at - time.monotonic() if deadline_at else 0.0
            timeout = min(resolve_expert_timeout(self._settings, definition), max(0.0, remaining))
            if timeout <= 0:
                raise asyncio.TimeoutError()
            with self._registry.active_agent(expert_id):
                execution = await asyncio.wait_for(
                    run_expert(
                        definition,
                        task_text,
                        request,
                        self._sub_model(),
                        self._registry,
                        tracker,
                        prior_text=prior_text,
                        max_iterations=self._settings.max_expert_iterations,
                        on_delta=on_delta,
                    ),
                    timeout=timeout,
                )
            status = execution.status
            content = execution.content
            ok = execution.ok and status == "ok"
            if not ok:
                error = status
        except asyncio.TimeoutError:
            status = "timeout"
            error = "timeout"
        except asyncio.CancelledError:
            status = "cancelled"
            error = "cancelled"
            raise
        except Exception as exc:  # noqa: BLE001 - single expert failure must degrade
            log.warning("expert %s failed: %s", expert_id, type(exc).__name__)
            status = "error"
            error = type(exc).__name__
        finally:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            final_status = status if status in ("ok", "timeout", "error", "cancelled") else "error"
            end_payload: dict[str, Any] = {
                "agent": expert_id,
                "label": definition.label,
                "tool": pseudo_tool,
                "ok": ok,
                "status": final_status,
                "ms": elapsed_ms,
                "output": content[:8000],
            }
            if error:
                end_payload["error"] = error
            self._sink.emit("agent_end", end_payload)

        final_status = status if status in ("ok", "timeout", "error", "cancelled") else "error"
        return ExpertResult(
            expert=expert_id,
            task=task_text,
            ok=ok,
            status=final_status,
            content=content,
            error=error,
            ms=int((time.monotonic() - started) * 1000),
        ).model_dump()

    async def run_experts(self, state: TeamState) -> dict[str, Any]:
        tasks: list[dict[str, Any]] = list(state.get("tasks") or [])
        if not tasks:
            return {"results": [], "pending_tasks": []}
        request = state["request"]
        tracker = state["tracker"]
        deadline_at = state.get("deadline_at", 0.0)
        total = len(tasks)
        results_by_expert: dict[str, dict[str, Any]] = {}
        pending_indices: set[int] = set(range(total))
        running: dict[asyncio.Task[dict[str, Any]], int] = {}

        def dependencies_ready(task: dict[str, Any]) -> bool:
            return all(dep in results_by_expert for dep in (task.get("depends_on") or []))

        def can_launch_more() -> bool:
            if deadline_at and time.monotonic() >= deadline_at:
                return False
            return tracker.total < self._settings.max_total_tokens

        while True:
            if can_launch_more():
                ready = [index for index in sorted(pending_indices)
                         if dependencies_ready(tasks[index])]
                for index in ready:
                    task = tasks[index]
                    prior_text = self._dependency_prior_text(task, results_by_expert)
                    child = asyncio.create_task(self._run_single_expert(
                        task,
                        index + 1,
                        total,
                        request,
                        tracker,
                        prior_text,
                        deadline_at,
                    ))
                    running[child] = index
                    pending_indices.discard(index)
            if not running:
                break
            try:
                done, _ = await asyncio.wait(
                    running.keys(), return_when=asyncio.FIRST_COMPLETED)
            except asyncio.CancelledError:
                for child in running:
                    child.cancel()
                await asyncio.gather(*running.keys(), return_exceptions=True)
                raise
            for child in done:
                index = running.pop(child)
                task = tasks[index]
                try:
                    result = child.result()
                except asyncio.CancelledError:
                    result = ExpertResult(
                        expert=task.get("expert", ""),
                        task=task.get("task", ""),
                        ok=False,
                        status="cancelled",
                        error="cancelled",
                    ).model_dump()
                except Exception as exc:  # noqa: BLE001 - scheduler must keep going
                    log.warning("expert task crashed: %s", type(exc).__name__)
                    result = ExpertResult(
                        expert=task.get("expert", ""),
                        task=task.get("task", ""),
                        ok=False,
                        status="error",
                        error=type(exc).__name__,
                    ).model_dump()
                results_by_expert[task.get("expert", "")] = result

        ordered_results = [
            results_by_expert[task.get("expert", "")]
            for task in tasks
            if task.get("expert", "") in results_by_expert
        ]
        pending_tasks = [tasks[index] for index in sorted(pending_indices)]
        if pending_tasks:
            log.info("experts not launched before deadline/budget: %s",
                     [task.get("expert", "") for task in pending_tasks])
        return {"results": ordered_results, "pending_tasks": pending_tasks}

    async def synthesize(self, state: TeamState) -> dict[str, Any]:
        request = state["request"]
        tracker = state["tracker"]
        results = state.get("results") or []
        pending = state.get("pending_tasks") or []
        unavailable: list[str] = []
        if is_complete_trip(request.trip):
            available = set(state.get("available") or [])
            unavailable = [expert_id for expert_id in ("itinerary", "transport", "hotel", "ticket", "weather")
                           if expert_id not in available]
        messages = build_synthesis_messages(
            request, results, pending, request.history, self._settings.max_history_messages,
            unavailable=unavailable,
        )
        self._sink.emit("butler_status", {
            "phase": "synthesizing",
            "text": "管家正在汇总各助手结果，生成最终回答…",
        })
        model = self._synth_model(request)
        try:
            answer, usage, _emitted = await _stream_answer(model, messages, self._sink)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            if request.thinking and _needs_retry_without_thinking(exc):
                fallback = self._deps.model_provider.create(thinking=False, streaming=True)
                answer, usage, _emitted = await _stream_answer(fallback, messages, self._sink)
            else:
                raise
        if usage is not None:
            tracker.add(*usage)
        else:
            prompt_est = estimate_tokens(message_texts(messages))
            completion_est = estimate_tokens(answer)
            tracker.add(prompt_est, completion_est, 0, prompt_est + completion_est, estimated=True)
        city_transport = is_city_transport_request(
            request.user_message or "", request.history,
        )
        if (
            is_complete_trip(request.trip)
            and not city_transport
            and any(result.get("expert") == "itinerary" for result in results)
            and CITY_TRANSPORT_OFFER_MARKER not in answer
        ):
            self._sink.emit("delta", {"channel": "answer", "text": CITY_TRANSPORT_OFFER})
        return {}

    def build(self) -> Any:
        builder = StateGraph(TeamState)
        builder.add_node("plan_dispatch", self.plan_dispatch)
        builder.add_node("reject", self.reject)
        builder.add_node("clarify", self.clarify)
        builder.add_node("run_experts", self.run_experts)
        builder.add_node("synthesize", self.synthesize)
        builder.add_edge(START, "plan_dispatch")
        builder.add_conditional_edges(
            "plan_dispatch",
            self.route_plan,
            {"reject": "reject", "clarify": "clarify", "run_experts": "run_experts"},
        )
        builder.add_edge("reject", END)
        builder.add_edge("clarify", END)
        builder.add_edge("run_experts", "synthesize")
        builder.add_edge("synthesize", END)
        return builder.compile()


async def execute_expert_stream(request: ExpertRequest, deps: TeamDependencies) -> None:
    settings = deps.settings
    tracker = UsageTracker()
    available = available_experts(deps.registry.tool_names, request.search_enabled)
    deadline_seconds = request.deadline_seconds if request.deadline_seconds and request.deadline_seconds > 0 else settings.default_deadline_seconds
    initial: TeamState = {
        "request": request,
        "available": available,
        "tasks": [],
        "results": [],
        "pending_tasks": [],
        "rejected_reason": "",
        "clarify_question": "",
        "tracker": tracker,
        "deadline_at": time.monotonic() + deadline_seconds,
        "planner_fallback": False,
    }
    graph = TeamGraph(deps).build()
    try:
        await graph.ainvoke(initial)
        deps.sink.emit("usage", tracker.snapshot())
        deps.sink.emit("done", {"finishReason": "stop"})
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.warning("expert stream failed: %s", type(exc).__name__)
        deps.sink.emit("usage", tracker.snapshot())
        message = sanitize_for_log(str(exc)) or type(exc).__name__
        deps.sink.emit("error", {"code": "EXPERT_ERROR", "message": message})
