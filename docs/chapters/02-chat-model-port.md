# 第 2 章 ChatModelPort 适配 SiliconFlow

## 目标

把对话模型封装成 `ChatModelPort` 端口，infrastructure 用 Spring AI 的 `ChatClient` 适配 SiliconFlow OpenAI 兼容端点，流式产出 `ChatEvent`。

## 关键代码

- `chat/domain/port/ChatModelPort.java`：`stream(request, listener)`，不出现任何 Spring AI 类型。
- `chat/infrastructure/SpringAiChatModelAdapter.java`：
  - 每次请求构造 `OpenAiChatOptions`：`model / temperature / maxTokens`、`streamUsage(true)`、`parallelToolCalls(false)`；
  - 深度思考时追加 `extraBody(Map.of("enable_thinking", true))`；
  - 模型不支持 `enable_thinking` 时捕获 4xx，去掉参数重试一次并记录降级。
- `application/ThinkingStreamSplitter.java`：若网关不透出 `reasoning_content`，用 `<thinking>…</thinking>` 标签切流，跨 chunk 缓冲。

## 原理

- **为什么用端口**：单元测试用 fake 实现，不在 CI 里消耗真实 token；换模型只改适配器。
- **usage 从哪来**：最后一帧 `ChatResponse.metadata` 的 usage；缺失时用 jtokkit 估算，`token_usage.source=ESTIMATE`。
- **attention**：`SILICONFLOW_API_KEY` 只用于对话；不要与 `DEEPSEEK_API_KEY`（联网搜索）混用。

## 动手

```bash
export SILICONFLOW_API_KEY=sk-...
cd backend && mvn spring-boot:run -Dspring-boot.run.profiles=local
```

> 计划中的 `POST /api/v1/demo/chat` 最小验证端点已显式跳过：`/api/v1/chat/stream` 已经覆盖同一适配器与 usage 路径，单独 demo 端点只会增加无价值代码。

## 验收

- 配置真实 Key 后，`/api/v1/chat/stream` 能收到 `delta` 帧；
- 日志/`usage` 事件包含 prompt/completion tokens；
- 无 Key 时模型错误被优雅降级为 `MODEL_ERROR`（不中断 SSE 连接）。

## 面试讲解要点

讲“端口隔离 + 降级策略”：模型不可用时前端收到结构化错误与 traceId，而不是裸异常。
