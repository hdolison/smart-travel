from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from ..contracts import ExpertRequest, ExpertResult, HistoryMessage
from ..domain.prompts import BUTLER_SYNTHESIS_GUIDE
from ..experts.definitions import EXPERT_DEFS


def _trip_line(request: ExpertRequest) -> str:
    trip = request.trip
    if trip is None:
        return ""
    parts: list[str] = []
    if trip.departure_city:
        parts.append(f"出发城市：{trip.departure_city}")
    if trip.city:
        parts.append(f"目的地：{trip.city}")
    if trip.start_date or trip.end_date:
        parts.append(f"日期：{trip.start_date or '未定'} ~ {trip.end_date or '未定'}")
    if trip.travelers:
        parts.append(f"人数：{trip.travelers}")
    if trip.budget:
        parts.append(f"预算档位：{trip.budget}")
    if trip.pace:
        parts.append(f"节奏：{trip.pace}")
    if trip.interests:
        parts.append(f"兴趣：{'、'.join(trip.interests)}")
    return "；".join(parts)


def render_expert_results(results: list[dict[str, Any]], pending: list[dict[str, str]],
                          unavailable: list[str] | None = None) -> str:
    blocks: list[str] = ["【各助手查询结果】"]
    if not results:
        blocks.append("（没有助手返回结果）")
    for result in results:
        expert_id = result.get("expert", "")
        label = EXPERT_DEFS[expert_id].label if expert_id in EXPERT_DEFS else expert_id
        status = result.get("status", "error")
        content = (result.get("content") or "").strip()
        if status == "ok" and content:
            blocks.append(f"### {label}（{expert_id}）\n{content}")
        elif status == "timeout":
            blocks.append(f"### {label}（{expert_id}）\n查询超时，未获取到结果；回答中请明确说明该项未获取到。")
        else:
            blocks.append(f"### {label}（{expert_id}）\n查询失败，未获取到结果；回答中请明确说明该项未获取到。")
    if pending:
        names = "、".join(
            (EXPERT_DEFS.get(task.get("expert", ""), None).label
             if task.get("expert") in EXPERT_DEFS else task.get("expert", ""))
            for task in pending
        )
        blocks.append(f"【未执行的助手】{names}（因时间或预算限制未查询，回答中请明确说明未获取到对应信息）")
    if unavailable:
        names = "、".join(
            EXPERT_DEFS.get(expert_id, None).label if expert_id in EXPERT_DEFS else expert_id
            for expert_id in unavailable
        )
        blocks.append(f"【本轮不可用的助手】{names}（所属工具未配置或连接失败，回答中请明确说明这些项未获取到，不要编造）")
    return "\n\n".join(blocks)


def build_synthesis_messages(request: ExpertRequest, results: list[dict[str, Any]],
                             pending: list[dict[str, str]], history: list[HistoryMessage],
                             max_history: int = 20,
                             unavailable: list[str] | None = None) -> list[Any]:
    system = request.system_prompt.strip()
    system = (system + "\n\n" + BUTLER_SYNTHESIS_GUIDE).strip()
    messages: list[Any] = [SystemMessage(content=system)]
    recent = history[-max_history:] if max_history > 0 else history
    for item in recent:
        if item.role == "assistant":
            messages.append(AIMessage(content=item.content))
        else:
            messages.append(HumanMessage(content=item.content))
    user_parts = [request.user_message or ""]
    trip = _trip_line(request)
    if trip:
        user_parts.append(f"[出行条件] {trip}")
    user_parts.append(render_expert_results(results, pending, unavailable))
    user_parts.append(
        "请基于以上助手结果与历史对话生成最终回答；不要声称查过未执行的助手。"
    )
    messages.append(HumanMessage(content="\n\n".join(part for part in user_parts if part)))
    return messages
