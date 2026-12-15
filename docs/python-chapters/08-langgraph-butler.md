# 第 8 章 LangGraph 管家编排：状态图、依赖感知并发、日期校验与汇总

## 目标

理解 `expert-team` 的 LangGraph 编排图：`plan_dispatch` 生成带 `dependsOn` 的任务计划，并处理日期校验、拒绝与单程确认；路由到 `reject` / `clarify` / `run_experts`；`run_experts` 按依赖关系**并发调度**多个助手；最后由 `synthesize` 流式汇总。掌握超时、预算、取消、缺席助手与兜底策略。

## 本课代码地图

| 位置 | 作用 |
|---|---|
| `expert-team/app/graph/state.py:6-16` | `TeamState`：`request/available/tasks/results/pending_tasks/rejected_reason/clarify_question/tracker/deadline_at/planner_fallback` |
| `expert-team/app/graph/build.py:33-65` | `TeamDependencies`、`_needs_retry_without_thinking`、汇总流式 `_stream_answer` |
| `expert-team/app/graph/build.py:91-166` | `plan_dispatch`：发 `butler_status`、更新 `effective trip`、输出任务/拒绝/澄清 |
| `expert-team/app/graph/build.py:168-190` | `route_plan` 条件路由、`reject`、`clarify` 节点 |
| `expert-team/app/graph/build.py:192-306` | `_dependency_prior_text` 与单个助手执行 `_run_single_expert` |
| `expert-team/app/graph/build.py:308-389` | `run_experts`：依赖感知并发调度器 |
| `expert-team/app/graph/build.py:391-426` | `synthesize`：汇总结果、缺失助手说明、thinking 降级与 usage |
| `expert-team/app/graph/build.py:428-476` | 构图 `build()` 与入口 `execute_expert_stream` |
| `expert-team/app/graph/butler.py:24-44` | 助手简介与 `HARD_DEPENDENCIES`（`itinerary←map`、`hotel←itinerary`、`ticket←itinerary`） |
| `expert-team/app/graph/butler.py:47-124` | `DispatchDecision`、完整行程判定、单程识别与约束追加 |
| `expert-team/app/graph/butler.py:131-177` | `resolve_dependencies`：硬依赖 + 规划依赖 + 环检测 |
| `expert-team/app/graph/butler.py:180-263` | `heuristic_plan` 规则兜底、`normalize_tasks` 清洗与补全 |
| `expert-team/app/graph/butler.py:266-379` | 解析规划 JSON、`_planner_conditions`、`plan_tasks` 主流程 |
| `expert-team/app/domain/travel_dates.py:30-144` | 单程上下文、天数解析、单程结束日期重算、往返日期规则 |
| `expert-team/app/graph/synthesize.py:32-86` | 结果/未执行/不可用助手渲染与汇总消息构造 |
| `expert-team/app/experts/runner.py:53-74` | 助手提示词拼接（含单程车票硬约束） |

## LangGraph 拓扑

```mermaid
flowchart TD
    START([START]) --> PLAN["plan_dispatch<br/>管家规划 + 日期校验 + 单程处理"]
    PLAN --> ROUTE{"route_plan"}
    ROUTE -->|"rejected_reason 非空"| REJECT["reject<br/>butler_status=rejected<br/>delta answer 说明原因"]
    ROUTE -->|"clarify_question 非空"| CLARIFY["clarify<br/>butler_status=clarifying<br/>delta answer 询问单程天数"]
    ROUTE -->|"正常任务"| RUN["run_experts<br/>依赖感知并发调度"]
    REJECT --> END([END])
    CLARIFY --> END
    RUN --> SYN["synthesize<br/>管家汇总流式回答"]
    SYN --> END
```

- `TeamState` 是唯一共享状态（`expert-team/app/graph/state.py:6-16`）：没有旧版 `cursor`，任务完成情况用 `results` + `pending_tasks` 表达；`rejected_reason` / `clarify_question` 决定条件边走向。
- `reject` 和 `clarify` 都不调度任何助手，直接发一条 `butler_status` 与一条 `delta(answer)` 后结束；`execute_expert_stream` 仍统一追加 `usage` 与 `done`。
- 构图代码：`expert-team/app/graph/build.py:428-445`。

```python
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
```

## 规划流程：日期校验与单程确认

```mermaid
flowchart TD
    A["plan_tasks"] --> B{"single_trip_context?<br/>当前消息 / 历史确认"}
    B -->|"是，未提取到天数"| C["先校验日期格式与起止顺序<br/>返回 clarifying + SINGLE_TRIP_DAYS_QUESTION"]
    B -->|"是，提取到天数"| D["apply_single_trip_days<br/>结束日期=开始日期+天数-1"]
    D --> E["validate_trip_dates(single_trip=True)<br/>只校验格式/逆序，不套往返天数规则"]
    B -->|否| F["validate_trip_dates(single_trip=False)"]
    F --> G{"往返还要求且日历天数少于 3 天?"}
    G -->|是| H1["rejected<br/>往返交通至少占用 2 天，请延长或改单程"]
    G -->|否| I["调用规划模型<br/>JSON: tasks / rejected / reason"]
    E --> I
    I --> J{"解析成功?"}
    J -->|"rejected=true 且非单程"| H2["rejected<br/>输出规划模型给出的拒绝原因，不派助手"]
    J -->|"rejected=true 但已确认单程"| K["忽略拒绝，继续规划"]
    J -->|"tasks 有效"| L["normalize_tasks 清洗/去重/补齐"]
    J -->|"解析失败/超时/异常"| M["heuristic_plan 规则兜底"]
    K --> L
    L --> N["resolve_dependencies<br/>硬依赖 + 规划依赖 + 破环"]
    M --> N
    N --> O["butler_status dispatched<br/>带 dependsOn 派活清单"]
```

### 1. 单程上下文与天数

代码位置：`expert-team/app/domain/travel_dates.py:30-47`

```python
def prefers_single_trip(message: str = "") -> bool:
    text = message or ""
    return any(word in text for word in SINGLE_TRIP_WORDS)


def single_trip_context(message: str = "", history: list | None = None) -> bool:
    text = message or ""
    if prefers_single_trip(text):
        return True
    if any(word in text for word in SINGLE_TRIP_CANCEL_WORDS):
        return False
    for item in reversed((history or [])[-4:]):
        if getattr(item, "role", "") != "assistant":
            continue
        content = getattr(item, "content", "") or ""
        if "单程" in content and "几天" in content:
            return True
    return False
```

- 单程触发词包括“单程/只去不回/只查去程/不查返程/不需要返程/取消返程”等（`travel_dates.py:8-19`）；用户说“往返/双程/要返程/恢复往返”可取消单程上下文。
- 多轮追问的识别靠历史助手消息里同时出现“单程”和“几天”，不需要额外会话状态。
- 天数解析 `extract_trip_days`（`travel_dates.py:50-76`）支持阿拉伯数字、中文数字（一到十）与“周”；`apply_single_trip_days`（`79-92`）用开始日期重算结束日期 `start + timedelta(days=days - 1)`。

### 2. 往返最少 3 个日历日规则

代码位置：`expert-team/app/domain/travel_dates.py:129-144`

```python
def validate_trip_dates(trip: TripPlan | None, message: str = "",
                        single_trip: bool | None = None) -> str | None:
    try:
        parsed = parse_trip_dates(trip)
    except ValueError as exc:
        return str(exc)
    if parsed is None:
        return None
    start, end = parsed
    days = (end - start).days + 1
    if requires_round_trip(trip, message, single_trip) and days < MIN_ROUND_TRIP_DAYS:
        return (
            f"往返交通至少需要占用 2 天，而本次行程仅 {days} 天，无法安排游玩。"
            "请延长行程天数，或改为单程出行。"
        )
    return None
```

- `MIN_ROUND_TRIP_DAYS = 3`（`travel_dates.py:19`）。2 天的往返行程只有 0 天可游玩，直接拒绝；3 天 = 2 天往返交通占位 + 1 天游玩，允许。
- 是否按往返校验由 `requires_round_trip`（`95-107`）判断：非单程 +（异地出发到达 或 文本含“往返/返程/回程”）。
- `parse_trip_dates`（`110-126`）同时拒绝格式错误、非法日期、结束早于开始；单程确认只跳过“往返 2 天占位”规则，不跳过这些基础校验。

### 3. `plan_tasks` 主流程

代码位置：`expert-team/app/graph/butler.py:324-349`

```python
async def plan_tasks(request: ExpertRequest, available: list[str], model: Any,
                     tracker: UsageTracker, timeout_seconds: float) -> DispatchDecision:
    if not available:
        return DispatchDecision()
    message = request.user_message or ""
    single_trip = _single_trip_mode(request)
    days = extract_trip_days(message) if single_trip else None
    effective_request = request
    adjusted_trip: TripPlan | None = None
    if single_trip:
        if days is None:
            date_error = validate_trip_dates(request.trip, message, single_trip=True)
            if date_error:
                return DispatchDecision(rejected=True, reason=date_error)
            return DispatchDecision(clarifying=True, reason=SINGLE_TRIP_DAYS_QUESTION)
        new_trip = apply_single_trip_days(request.trip, days)
        if new_trip is not None and new_trip != request.trip:
            effective_request = request.model_copy(update={"trip": new_trip})
            adjusted_trip = new_trip
        date_error = validate_trip_dates(effective_request.trip, message, single_trip=True)
        if date_error:
            return DispatchDecision(rejected=True, reason=date_error, trip=adjusted_trip)
    else:
        date_error = validate_trip_dates(request.trip, message, single_trip=False)
        if date_error:
            return DispatchDecision(rejected=True, reason=date_error)
```

- 未给天数时直接返回 `clarifying`，消息来自 `SINGLE_TRIP_DAYS_QUESTION`（`butler.py:96-100`），不调用规划模型、不消耗 token。
- 给了天数后，先调整 `effective_request.trip.end_date`，后续规划、助手执行与汇总都使用新日期；`plan_dispatch` 发现 `decision.trip` 非空时更新 `state["request"]`（`build.py:108-109`）。

代码位置：`expert-team/app/graph/butler.py:354-379`

```python
    try:
        bound = _bind_json_mode(model)
        response = await asyncio.wait_for(bound.ainvoke(messages), timeout=timeout_seconds)
        prompt_text = messages[0].content + "\n" + messages[1].content
        record_response_usage(tracker, response, prompt_text, message_text(response))
        parsed = parse_plan_text(message_text(response))
        if parsed is not None:
            if parsed.rejected and not single_trip:
                reason = (parsed.reason or "").strip() or "当前出行时间安排不合理，请调整日期后再试。"
                return DispatchDecision(rejected=True, reason=reason, trip=adjusted_trip)
            if parsed.rejected and single_trip:
                log.info("ignoring planner rejection after user confirmed single trip")
            normalized = normalize_tasks(parsed.tasks, effective_request, available)
            if normalized:
                return DispatchDecision(
                    tasks=resolve_dependencies(normalized), trip=adjusted_trip,
                )
    except asyncio.CancelledError:
        raise
    except Exception:
        pass
    return DispatchDecision(
        tasks=heuristic_plan(effective_request, available),
        fallback=True,
        trip=adjusted_trip,
    )
```

- 规划模型 JSON 契约在 `contracts.py:43-56`（`tasks[{expert,task,dependsOn}]`、`rejected`、`reason`）；`parse_plan_text`（`butler.py:266-281`）去掉 Markdown 代码围栏并截取 `{...}` 后校验。
- `_planner_conditions`（`butler.py:302-321`）注入出行条件、行程天数与单程确认提示；`_bind_json_mode`（`292-299`）尝试 `response_format={"type":"json_object"}`，上游不支持则退回普通调用。
- 已确认单程时忽略规划模型的 `rejected`（`361-365`），但若是日期格式/逆序错误早已在调用模型前被 `validate_trip_dates` 拒绝。
- 模型超时、非法 JSON、空任务或异常统一回退 `heuristic_plan`（`180-225`）：完整行程默认选 `itinerary + transport(异地) + hotel + ticket + map (+search)`，简单问题按关键词选助手，缺席助手剔除。

### 4. 任务清洗、硬依赖与破环

代码位置：`expert-team/app/graph/butler.py:24-37`

```python
EXPERT_SUMMARIES = {
    "itinerary": "china-travel-kit 行程草案、景点样本、住宿区域与行前准备（完整行程必选，依赖天气结果）",
    "transport": "12306 车票：城市车站编码、去程/返程余票与票价",
    "map": "百度地图：地理编码、未来 5 天天气、路线规划、路况",
    "hotel": "RollingGo 酒店搜索与详情（实时房价，依赖行程草案）",
    "ticket": "RollingGo 景点门票产品、详情与价格日历（依赖行程草案）",
    "search": "DeepSeek 联网搜索与网页读取（补充最新公开信息）",
}

HARD_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "itinerary": ("map",),
    "hotel": ("itinerary",),
    "ticket": ("itinerary",),
}
```

- `normalize_tasks`（`butler.py:228-263`）：过滤未知/不可用/重复助手；空任务文本用 `_task_text` 补全；完整行程时按固定清单补齐助手；最后调用 `_apply_single_trip_constraints`（`107-124`）给 `transport` 任务追加“不查返程”后缀，并复制 `depends_on`。
- `resolve_dependencies`（`131-177`）分两轮构图：
  1. 只对**本次存在的助手**补 `HARD_DEPENDENCIES` 硬边（如地图助手缺席时，`itinerary` 不会被挂上永远等不到的依赖）；
  2. 加入规划器给出的 `dependsOn`，用 DFS 检查是否成环，成环则丢弃该条边并记 warning。
- 输出的 `depends_on` 按 `EXPERT_ORDER` 顺序稳定排列，保证事件与测试可预测。

## 依赖感知并发调度

```mermaid
flowchart LR
    subgraph L1["第 1 层：可同时启动"]
        direction TB
        MAP["map 天气助手<br/>无依赖"]
        TR["transport 车票助手<br/>无依赖"]
        SE["search 搜索助手<br/>按需，无依赖"]
    end
    subgraph L2["第 2 层：等待 map 完成"]
        IT["itinerary 行程助手<br/>dependsOn: map"]
    end
    subgraph L3["第 3 层：等待 itinerary 完成，可同时启动"]
        direction TB
        HO["hotel 酒店助手<br/>dependsOn: itinerary"]
        TI["ticket 门票助手<br/>dependsOn: itinerary"]
    end
    MAP --> IT
    IT --> HO
    IT --> TI
```

- 典型完整行程：第 1 批 `map` 与 `transport`（及按需 `search`）并发；`map` 完成后启动 `itinerary`，并把天气结论作为 `prior_text` 注入；`itinerary` 完成后再并发启动 `hotel` 与 `ticket`。
- 这样既比“全部串行”降低等待时间，又保证行程依赖天气、酒店/门票依赖行程草案的业务约束；上游不依赖彼此的助手不会被强行串行。

### 1. 调度器实现

代码位置：`expert-team/app/graph/build.py:308-355`

```python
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
```

```mermaid
flowchart TD
    A["run_experts 开始"] --> B["pending_indices = 全部下标<br/>results_by_expert = 空"]
    B --> C{"can_launch_more?<br/>deadline 未到且 token 未超 max_total_tokens"}
    C -->|是| D["筛选 ready：所有 depends_on<br/>都在 results_by_expert 中"]
    D --> E["为每个 ready 创建子 Task<br/>注入依赖助手结论 prior_text"]
    E --> F{"running 为空?"}
    F -->|是| H["结束循环"]
    F -->|否| G["asyncio.wait FIRST_COMPLETED<br/>谁先完成先收谁"]
    G --> I["写回 results_by_expert"]
    I --> C
    C -->|否| F
    G -->|"外部取消"| J["取消全部子 Task<br/>gather return_exceptions 后重抛"]
    H --> K["按 tasks 原顺序输出 results<br/>未启动下标写入 pending_tasks"]
```

- 每轮先启动所有 `ready` 任务（可多个并发），再 `asyncio.wait(..., FIRST_COMPLETED)` 等待任意一个完成；完成后回到循环顶部解锁下一层依赖。循环退出后按任务原始顺序整理 `results`，未启动的进入 `pending_tasks`（`build.py:380-389`）。
- 达到 `deadline_at` 或累计 token 达到 `max_total_tokens` 时只**停止启动新任务**，不会强行杀掉已经在跑的助手；已启动助手仍受各自超时/剩余 deadline 限制。
- 子任务异常在 `356-378` 被转换为 `status=error`，保证调度器继续；收到外部 `CancelledError` 时取消全部运行中的子任务并重抛。
- `_dependency_prior_text`（`build.py:192-207`）把依赖助手结果渲染为 `【XX助手结论】...`，成功取内容截断到 3000 字符，超时/失败写入明确原因，再通过 `prior_text` 传给 `build_expert_messages`（`runner.py:59-60`）。

### 2. 单个助手的超时、事件与取消

代码位置：`expert-team/app/graph/build.py:245-295`

```python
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
```

- 每个助手事件：开始时 `agent_start {agent,label,tool,task,index,total}`（`build.py:223-230`），流式输出 `agent_delta {agent,channel,text}`（`237-243`），结束 `finally` 必发 `agent_end {ok,status,ms,output,error?}`。
- `index/total` 来自任务在原计划中的序号与总数；并发时多个 `agent_start` 可以在同一批出现，事件顺序不等于 `index` 顺序。
- 超时时间 = `min(resolve_expert_timeout(settings, definition), 剩余 deadline)`；搜索助手默认 30s、其他助手默认 40s（默认值见 `expert-team/app/config.py:32-33`，解析逻辑见 `runner.py:169-172`）。超时后 `ok=false, status=timeout`，不阻塞其他助手，汇总会明确写“查询超时，未获取到结果”。
- `CancelledError` 先写入 `status=cancelled` 并在 `finally` 发 `agent_end`，随后**重抛**，让调度器和 FastAPI 断连链路正确传播取消。
- 单程车票约束有两道保险：任务文本追加后缀（`butler.py:107-124`），以及 `build_expert_messages` 在 `transport` 助手系统提示里注入“只调用一次 `get_tickets` 查询去程车票，禁止查询返程车票，也不要推荐返程车次”（`runner.py:61-66`）。

## 管家汇总 `synthesize`

```mermaid
sequenceDiagram
    participant S as synthesize
    participant V as build_synthesis_messages
    participant M as 汇总模型
    participant Q as QueueSink
    S->>Q: butler_status phase=synthesizing
    S->>V: results + pending_tasks + unavailable
    V-->>S: system + 历史 + 用户问题 + 助手结果块
    S->>M: astream(messages)
    loop 汇总流式输出
        M-->>S: chunk reasoning / content
        S->>Q: delta channel=thinking / answer
    end
    S->>S: usage 有值则 tracker.add，否则 estimate_tokens 兜底
```

代码位置：`expert-team/app/graph/build.py:391-426`

```python
    async def synthesize(self, state: TeamState) -> dict[str, Any]:
        request = state["request"]
        tracker = state["tracker"]
        results = state.get("results") or []
        pending = state.get("pending_tasks") or []
        unavailable: list[str] = []
        if is_complete_trip(request.trip):
            available = set(state.get("available") or [])
            unavailable = [expert_id for expert_id in ("itinerary", "transport", "hotel", "ticket", "map")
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
        return {}
```

- 汇总消息由 `build_synthesis_messages`（`synthesize.py:64-86`）组装，结果渲染由 `render_expert_results`（`32-61`）完成：成功助手给原文；超时写“未获取到结果”；失败写“查询失败”；`pending_tasks` 写“因时间或预算限制未查询”；完整行程缺失的助手（`unavailable`）要求模型明确说未获取、不要编造。
- 汇总流式输出统一走 `_stream_answer`（`build.py:48-65`）：`reasoning` 发 `delta {channel:"thinking"}`，正文发 `delta {channel:"answer"}`；`astream` 每个 chunk 的 usage 只保留最后一个非空值。
- 若请求开启 `thinking` 而上游返回 400/`enable_thinking` 不支持，`_needs_retry_without_thinking`（`build.py:43-45`）识别后自动用 `thinking=False` 模型重试一次。

## 验收

```bash
cd expert-team
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q tests/test_butler.py tests/test_travel_dates.py tests/test_single_trip_graph.py tests/test_concurrency.py tests/test_graph_itinerary.py tests/test_timeouts.py tests/test_stream_route.py
```

- `tests/test_concurrency.py:37-105`：无依赖的 `transport` 与 `map` 并发执行且事件交错；`map` 完成后才启动 `itinerary`，且行程助手系统提示收到“天气助手结论”；断连取消时所有运行中助手标记 `cancelled`。
- `tests/test_butler.py:31-310`：规划 JSON 解析/清洗/拒绝透传、非法 JSON 与超时回退启发式、2 天往返在调用模型前被拒、单程确认后跳过拒绝并只查去程、单程未给天数先追问、补充天数后基于历史更新结束日期、可取消单程回到往返、依赖成环被丢弃、硬依赖 `map→itinerary` 补齐。
- `tests/test_travel_dates.py:16-66`：2 天往返拒绝、3 天允许、单程跳过往返天数规则、单程仍拒绝非法/逆序日期、中英文天数解析、单程结束日期重算。
- `tests/test_single_trip_graph.py:28-99`：未给单程天数只发 `clarifying + delta` 不启动任何助手；追问“玩3天”后规划消息含“游玩天数=3天 / 日期=2026-12-20~2026-12-22”，车票助手系统提示含“【单程约束】禁止查询返程车票”。
- `tests/test_graph_itinerary.py:172-...`：长沙 3 日游全链路 Fake：六位助手 `agent_start/agent_end` 成对、工具按 `agent` 归属配对、`map→itinerary→hotel/ticket` 依赖顺序满足、工具调用次数受限、汇总含价格参考与未获取说明。
- `tests/test_timeouts.py`：助手超时后继续、deadline 到达停止继续调度、关闭流时取消图任务。

## 面试讲解要点

把 LangGraph 讲成“带状态的显式工作流”而非黑盒 Agent：`TeamState` 是唯一状态，条件边把**拒绝、澄清、执行、汇总**四条路径画在明面上。并发上强调**依赖感知**：`HARD_DEPENDENCIES` 保证天气先于行程、行程先于酒店/门票；规划器可追加 `dependsOn` 并由 `resolve_dependencies` 破环；`run_experts` 用 `asyncio.create_task + FIRST_COMPLETED` 让互不依赖的助手并行、谁先完成先推进下一层，同时受总 deadline 与 token 预算约束。业务上补充日期规则（往返至少 3 个日历日）、单程确认追问/重算日期/只查去程，以及拒绝与兜底（规则兜底、单助手超时降级、缺失助手声明）。对比旧版串行逐个调度：并发降低首层等待、职责隔离不变、事件通过 `agent` 字段仍可配对；代价是同一时刻可能有多个助手的 `agent_delta` 交错，前端只展示当前运行中助手通道（第 9 章）。
