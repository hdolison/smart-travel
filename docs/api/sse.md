# SSE 契约

`POST /api/v1/chat/stream`，`Content-Type: application/json`，响应 `text/event-stream`。

## 请求

```json
{
  "conversationId": null,
  "modes": ["SMART_TRAVEL", "DEEP_THINKING"],
  "message": "帮我规划杭州三天行程",
  "plan": {
    "city": "杭州",
    "startDate": "2026-12-20",
    "endDate": "2026-12-22",
    "travelers": 2,
    "budget": "中等",
    "pace": "轻松",
    "interests": ["自然风光", "美食"]
  }
}
```

- `modes` 只接受 `DEEP_THINKING`、`SMART_SEARCH`、`SMART_TRAVEL`、`EXPERT_TEAM`、`KNOWLEDGE`，未知值返回 400 ProblemDetail。
- `SMART_TRAVEL`、`EXPERT_TEAM`、`KNOWLEDGE` 两两互斥，同时出现返回 400；`DEEP_THINKING` 与 `SMART_SEARCH` 可叠加。
- 客户端不能指定工具；`plan` 仅在选中 `SMART_TRAVEL` 或 `EXPERT_TEAM` 时生效。
- 预检额度失败直接返回 HTTP 429（`QUOTA_EXCEEDED`）或 409（`CONCURRENT_REQUEST`）；`EXPERT_TEAM` 健康预检失败返回 HTTP 503（`EXPERT_TEAM_UNAVAILABLE`），不建会话、不扣额度。

## 事件

| event | data | 说明 |
|---|---|---|
| `meta` | `{requestId, conversationId, messageId, modes, model, thinking, searchProvider, searchFallback, travelKitAvailable}` | 首帧 |
| `delta` | `{channel:"thinking"\|"answer", text}` | 增量文本 |
| `tool_start` | `{tool, argsSummary, agent?}` | 工具开始；多助手协作嵌套工具带 `agent` |
| `tool_end` | `{tool, ok, ms, agent?}` | 工具结束；多助手协作嵌套工具带 `agent` |
| `butler_status` | `{phase:"planning"\|"dispatched"\|"synthesizing", text}` | 管家派活/汇总阶段说明 |
| `agent_start` | `{agent, label, tool, task, index, total}` | 激活助手并分配任务 |
| `agent_delta` | `{agent, channel:"thinking"\|"answer", text}` | 单个助手的实时 SSE 文本流 |
| `agent_end` | `{agent, label, tool, ok, status, ms, output}` | 助手完成；`status` 为 `ok/timeout/error/cancelled` |
| `usage` | `{prompt, completion, reasoning, total, source, quota:{used,limit,remaining,unlimited}}` | 结束时 |
| `done` | `{finishReason, messageId}` | 正常结束 |
| `error` | `{code, message, traceId}` | 失败 |
| 注释 | `: ping` | 15s 心跳 |

前端解析要求：兼容 CRLF、多行 `data:`、注释帧；`channel=thinking` 进入思考面板，`channel=answer` 进入正文。

## 多助手协作（`EXPERT_TEAM`）事件映射

用户界面显示名为「多助手协作」，内部模式枚举保持 `EXPERT_TEAM`。对外 SSE 在原有契约上新增部分事件：Java 仍是会话、额度、取消与对外事件壳，Python 侧车 `expert-team`（`POST /internal/expert/stream`，请求头 `X-Internal-Token`）以同名内部事件回报，由 `PythonExpertTeamAdapter` 1:1 映射：

- `butler_status`：`phase=planning` 管家分析需求；`phase=dispatched` 已安排助手；`phase=synthesizing` 管家正在汇总。仅用于前端过程提示，不持久化。
- `agent_start` / `agent_end`：六个助手 `itinerary`（行程助手）、`transport`（车票助手）、`map`（天气助手）、`hotel`（酒店助手）、`ticket`（门票助手）、`search`（搜索助手）按 `index/total` 逐个激活与结束；`tool` 为对应 `expert_*` 标识，超时或失败时 `ok=false`、`status=timeout/error/cancelled`，汇总答案仍继续生成并明示未获取项。
- `agent_delta`：子助手流式调用模型的增量，`channel=thinking` 进入该助手思考流，`channel=answer` 进入该助手输出流；前端点击助手通道可查看对应工具调用与该 SSE 流。
- `tool_start` / `tool_end`：助手内部的 MCP/REST 工具规范名（如 `plan_itinerary`、`get_tickets`、`searchHotels`、`map_weather`）均带 `agent` 字段，与所属 `agent_start/agent_end` 分组配对；不再为伪工具 `expert_*` 单独发 tool 事件。
- `delta`：`channel=answer|thinking` 管家最终汇总增量。
- `usage`：多助手与汇总 token 聚合，缺失 API usage 时 `source=ESTIMATE`；流式子助手合并 chunk 时只取最后一个 chunk 的累计 usage，避免兼容接口每个 chunk 返回累计用量被重复求和。
- `error`：内部 `EXPERT_ERROR` 或 `EXPERT_TEAM_UNAVAILABLE`；`done`：正常结束。

内部请求体字段为 `{requestId, traceId, userId, model, thinking, searchEnabled, systemPrompt, userMessage, trip, history, deadlineSeconds}`；`meta` 只由 Java 发送。Python 不可用或健康预检失败时返回 `EXPERT_TEAM_UNAVAILABLE`（「多助手协作暂时不可用」），流内异常返回 `error` 帧并按既有规则落库。

助手轨迹仍复用消息表的 `toolCalls` JSON 字段持久化（无 schema 变更）：助手记录为 `{kind:"agent", agent, label, tool, task, index, total, status, ok, ms, output, thinking}`，嵌套工具为 `{kind:"tool", tool, args, ok, ms, agent}`；刷新历史消息时前端据此重建管家派活时间线与可点击助手通道。

## 失败码

`INVALID_CREDENTIALS`、`TOKEN_INVALID`、`QUOTA_EXCEEDED`、`CONCURRENT_REQUEST`、`MODEL_ERROR`、`VALIDATION_ERROR`、`EXPERT_TEAM_UNAVAILABLE`、`INTERNAL_ERROR`。

流中断/异常时，assistant 消息持久化状态为 `ERROR` 或 `PARTIAL`，已产生的文本与工具轨迹保留。
