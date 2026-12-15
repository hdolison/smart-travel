# 第 4 章 SSE 契约与 DeepSeek 风格聊天壳

## 目标

用 Spring MVC + 虚拟线程 + `SseEmitter` 输出流式聊天；前端用 `fetch + ReadableStream` 手写 SSE 解析，实现 DeepSeek 风格界面与三个可多选能力按钮。

## 为什么不用 WebFlux

项目同时使用 MyBatis/JDBC 等阻塞组件；MVC + Java 21 虚拟线程已经能承载阻塞式流，避免 WebFlux 混用导致线程模型复杂化（见 ADR 0002）。

## SSE 事件契约

| event | data |
|---|---|
| `meta` | requestId、conversationId、modes、model、thinking、searchFallback、travelKitAvailable |
| `delta` | `{channel:"thinking"\|"answer", text}` |
| `tool_start` / `tool_end` | 工具名、参数摘要、耗时 |
| `usage` | tokens 与额度快照 |
| `quota_exceeded` | 流中途超限（`体验额度已超过限制`） |
| `done` / `error` | 终止事件 |
| `ping` | 15s 心跳注释帧 |

预检超限直接 HTTP 429 + `application/problem+json`。

## 关键代码

- `chat/api/ChatController`：`SseEmitter(300_000)`，注册取消回调；
- `chat/application/ChatService`：编排额度 → 模式 → 模型 → 结算 → 落库；
- `frontend/src/features/chat/api.ts`：手写 SSE 解析（多行 data、CRLF、注释心跳）；
- `frontend/src/features/chat/components/ModeBar.tsx`：`深度思考 / 智能搜索 / 智能出行` 多选胶囊。

## 验收

```bash
curl -N -X POST localhost:8080/api/v1/chat/stream \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"modes":[],"message":"你好"}'
```

逐帧出现 `meta` → `delta` → `usage` → `done`；纯聊天不出现 `tool_start`；点击“停止生成”后连接关闭。

## 面试讲解要点

讲清“为什么 SSE 而不是 WebSocket”：单向服务端推送、天然过 HTTP 代理、断线语义简单；Nginx 需关闭缓冲。
