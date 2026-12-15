# 第 6 章 LangChain 基础：ChatOpenAI 调 SiliconFlow、bind_tools、ReAct 与 usage

## 目标

理解 `expert-team` 如何用 LangChain 做模型调用：OpenAI 兼容客户端指向 SiliconFlow；`bind_tools` 把工具 schema 绑定给模型；手写 ReAct 循环控制迭代、超时与事件；从 `usage_metadata` 提取 token 并避坑。

## 本课代码地图

| 位置 | 作用 |
|---|---|
| `expert-team/app/model.py:14-43` | `ModelProvider`：收口 `ChatOpenAI` 创建、配置检查、thinking/streaming 开关 |
| `expert-team/app/model.py:46-68` | `extract_usage`：兼容 `usage_metadata` 与 `response_metadata.token_usage` |
| `expert-team/app/model.py:71-85` | `estimate_tokens` 与 `record_response_usage`：真实 usage 缺失时估算兜底 |
| `expert-team/app/model.py:97-137` | `message_text`、`chunk_reasoning_text`、`message_texts` 解析模型输出 |
| `expert-team/app/experts/runner.py:53-74` | `build_expert_messages`：拼装出行条件、前序结论与单程约束 |
| `expert-team/app/experts/runner.py:81-121` | `_invoke_model`：流式合并 chunk、转发 delta、保留最终 usage 快照 |
| `expert-team/app/experts/runner.py:124-166` | `run_expert`：ReAct 循环、工具执行、`ToolMessage` 回填 |
| `expert-team/app/registry.py:84-153` | `StructuredTool` 包装与守卫/预算/超时/截断/事件 |
| `expert-team/app/contracts.py:69-95` | `UsageTracker`：多节点累计与 `API`/`ESTIMATE` 快照 |
| `expert-team/app/graph/build.py:48-65` | 管家汇总的 `_stream_answer`：发 `delta(thinking/answer)` 并记录最后 usage |

## 结构总览

```mermaid
flowchart LR
    S["Settings<br/>siliconflow_* / model<br/>max_output_tokens / timeout"] --> MP["ModelProvider"]
    MP -->|"thinking=false, streaming=true"| SUB["规划与子助手模型<br/>TeamGraph._sub_model"]
    MP -->|"thinking=request.thinking, streaming=true"| SYN["汇总模型<br/>TeamGraph._synth_model"]
    SUB --> LC["ChatOpenAI<br/>base_url 自动补 /v1<br/>temperature / max_tokens / max_retries=1"]
    SYN --> LC
    LC --> SF["SiliconFlow OpenAI 兼容 API"]
```

```mermaid
flowchart TD
    A["run_expert 开始"] --> B["bind_tools 绑定助手专属工具"]
    B --> C["_invoke_model 调用模型<br/>流式返回 AIMessageChunk"]
    C --> D["合并 chunk，保留最后一个 usage 快照"]
    D --> E{"response.tool_calls 为空?"}
    E -->|是| F["返回最终文本<br/>ok=true, status=ok"]
    E -->|否| G["逐个执行 tool_calls"]
    G --> H["工具结果包成 ToolMessage 追加到 messages"]
    H --> I{"达到 max_iterations?"}
    I -->|否| C
    I -->|是| J["返回最后文本或迭代上限提示"]
```

## ReAct 时序

```mermaid
sequenceDiagram
    participant R as run_expert
    participant M as ChatOpenAI bound_tools
    participant T as StructuredTool / ToolRegistry
    participant S as QueueSink
    R->>M: astream(messages)
    loop 每个流式 chunk
        M-->>R: AIMessageChunk
        R->>S: agent_delta channel=thinking/answer
    end
    R->>R: 合并 chunk 并保留最终 usage
    alt 没有 tool_calls
        R-->>R: 最终回答，退出循环
    else 有 tool_calls
        R->>T: tool.ainvoke(args)
        T->>S: tool_start / tool_end 带 agent
        T-->>R: 工具结果文本（截断 + 脱敏）
        R->>M: 追加 ToolMessage 后再次推理
    end
```

## 关键代码

### 1. 模型工厂

代码位置：`expert-team/app/model.py:22-43`

```python
    def create(self, *, thinking: bool = False, streaming: bool = False) -> ChatOpenAI:
        settings = self._settings
        if not self.configured:
            raise ModelNotConfigured("EXPERT_SILICONFLOW_API_KEY is not configured")
        base_url = settings.siliconflow_base_url.rstrip("/")
        if not base_url.endswith("/v1"):
            base_url = base_url + "/v1"
        kwargs: dict[str, Any] = {
            "model": settings.model,
            "api_key": settings.siliconflow_api_key,
            "base_url": base_url,
            "temperature": settings.temperature,
            "max_tokens": settings.max_output_tokens,
            "timeout": settings.http_timeout_seconds,
            "max_retries": 1,
        }
        if streaming:
            kwargs["streaming"] = True
            kwargs["stream_usage"] = True
        if thinking:
            kwargs["extra_body"] = {"enable_thinking": True}
        return ChatOpenAI(**kwargs)
```

- 只有 `model.py` 直接 import `langchain_openai`；`runner.py`、`graph/build.py` 依赖 `BaseChatModel` 风格接口，测试可注入 Fake 模型。
- `configured` 是属性（`model.py:18-20`），只看是否配置了 `SILICONFLOW_API_KEY`，驱动 `/health` 503 判定；不打印 api_key。
- `max_retries=1` 避免上游抖动时请求链无限重试；所有流式模型都打开 `stream_usage=True` 请求用量信息。

### 2. ReAct 循环

代码位置：`expert-team/app/experts/runner.py:124-166`

```python
async def run_expert(definition: ExpertDef, task: str, request: ExpertRequest,
                     model: Any, registry: ToolRegistry, tracker: UsageTracker,
                     prior_text: str = "", max_iterations: int | None = None,
                     on_delta: DeltaCallback | None = None) -> ExpertExecution:
    tool_names = [name for name in definition.tools if registry.has(name)]
    if not tool_names:
        return ExpertExecution(content="", ok=False, status="error")
    tools = registry.build_tools(tool_names)
    bound = model.bind_tools(tools)
    messages = build_expert_messages(definition, task, request, prior_text)
    limit = max_iterations or 6
    last_text = ""

    for _ in range(limit):
        started = time.monotonic()
        response = await _invoke_model(bound, messages, on_delta)
        output_text = message_text(response)
        prompt_text = message_texts(messages)
        record_response_usage(tracker, response, prompt_text, output_text)
        messages.append(response)
        calls = getattr(response, "tool_calls", None) or []
        if not calls:
            return ExpertExecution(content=output_text.strip(), ok=True, status="ok")
        last_text = output_text.strip() or last_text
        for call in calls:
            name = call.get("name", "")
            call_id = call.get("id") or f"call_{int(time.monotonic() * 1000)}"
            args = call.get("args")
            if not isinstance(args, dict):
                args = {}
            if name in tool_names:
                tool = next(t for t in tools if t.name == name)
                try:
                    result = await tool.ainvoke(args)
                except Exception as exc:  # noqa: BLE001 - surface failure to the model
                    result = f'{{"error":"工具调用失败: {type(exc).__name__}"}}'
                result_text = result if isinstance(result, str) else str(result)
            else:
                result_text = '{"error":"未提供该工具，请只使用已绑定的工具"}'
            messages.append(ToolMessage(content=tool_output_for_llm(result_text),
                                        tool_call_id=call_id, name=name))
    return ExpertExecution(content=last_text or "已达到最大推理轮次，未形成完整结论",
                           ok=True, status="ok")
```

- 模型返回 `tool_calls` 时逐个执行工具，把结果作为 `ToolMessage` 追加到消息列表再推理；没有 `tool_calls` 即最终结论。
- `max_iterations` 默认 6，实际由 `config.max_expert_iterations=6`（`expert-team/app/config.py:41`）传入，防止死循环；模型若调用未绑定的工具，返回错误 JSON 让模型自我纠正，不直接崩溃。
- `messages` 构造在 `expert-team/app/experts/runner.py:53-74`：包含出行条件、前序助手结论；当助手是 `transport` 且识别为单程时追加“只查询去程、禁止查返程”的硬约束（第 8 章）。
- 工具调用的守卫、预算、超时、结果截断与脱敏都在 `ToolRegistry._invoke`（`expert-team/app/registry.py:108-153`），失败也以文本（JSON error）回喂模型，不中断 ReAct 循环。

### 3. 流式调用与 delta 推送

代码位置：`expert-team/app/experts/runner.py:88-121`

```python
    try:
        async for chunk in bound.astream(messages):
            accumulated = chunk if accumulated is None else accumulated + chunk
            usage = getattr(chunk, "usage_metadata", None)
            if isinstance(usage, dict) and usage:
                last_usage = usage
            meta = getattr(chunk, "response_metadata", None) or {}
            if isinstance(meta, dict):
                token_usage = meta.get("token_usage") or meta.get("usage")
                if isinstance(token_usage, dict) and token_usage:
                    last_token_usage = token_usage
            reasoning = chunk_reasoning_text(chunk)
            if reasoning:
                on_delta("thinking", reasoning)
            text = message_text(chunk)
            if text:
                on_delta("answer", text)
    except Exception:
        if accumulated is None:
            return await bound.ainvoke(messages)
        raise
    if accumulated is None:
        return await bound.ainvoke(messages)
    # Some OpenAI-compatible providers repeat cumulative usage on every chunk;
    # chunk addition would sum them, so keep only the final snapshot.
    if last_usage is not None:
        accumulated = accumulated.model_copy(update={"usage_metadata": last_usage})
    if last_token_usage is not None:
        meta = dict(getattr(accumulated, "response_metadata", None) or {})
        if "usage" in meta:
            meta["usage"] = last_token_usage
        meta["token_usage"] = last_token_usage
        accumulated = accumulated.model_copy(update={"response_metadata": meta})
    return accumulated
```

- `on_delta(channel, text)` 由 `_run_single_expert` 转成 `agent_delta {"agent","channel","text"}`；`channel` 取 `thinking` 或 `answer`，最终回到 `run_expert` 的合并响应里仍保留 `tool_calls`。
- **累计 usage 陷阱**：部分 OpenAI 兼容服务（SiliconFlow 实测）会在每个流式 chunk 返回累计 `usage_metadata`；LangChain 的 `chunk + chunk` 会把 usage 相加，导致 token 被放大几十倍并提前触发额度上限。这里只保留最后一个非空 chunk 的 usage / token_usage 快照，并覆盖回合并后的消息。

### 4. usage 提取与兜底

代码位置：`expert-team/app/model.py:46-55`、`71-85`

```python
def extract_usage(response: Any) -> tuple[int, int, int, int] | None:
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict) and usage:
        prompt = _as_int(usage.get("input_tokens"))
        completion = _as_int(usage.get("output_tokens"))
        total = _as_int(usage.get("total_tokens"))
        details = usage.get("output_token_details") or {}
        reasoning = _as_int(details.get("reasoning") if isinstance(details, dict) else None)
        if total > 0 or prompt > 0 or completion > 0:
            return prompt, completion, reasoning, total or prompt + completion
    # 继续尝试 response_metadata.token_usage / usage，见 model.py:56-68
```

```python
def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, (len(text) + 1) // 2)


def record_response_usage(tracker: UsageTracker, response: Any, prompt_text: str,
                          output_text: str) -> None:
    usage = extract_usage(response)
    if usage is not None:
        tracker.add(*usage)
        return
    prompt = estimate_tokens(prompt_text)
    completion = estimate_tokens(output_text)
    tracker.add(prompt, completion, 0, prompt + completion, estimated=True)
```

```mermaid
flowchart TD
    A["模型节点结束"] --> B{"extract_usage 有值?"}
    B -->|是| C["tracker.add 真实 usage<br/>estimated 不变"]
    B -->|否| D["estimate_tokens 估算<br/>estimated=True"]
    C --> E["UsageTracker.snapshot"]
    D --> E
    E --> F{"estimated=True 或 calls=0?"}
    F -->|是| G["source=ESTIMATE"]
    F -->|否| H["source=API"]
```

- `UsageTracker.add` 累加 `prompt/completion/reasoning/total` 并统计调用次数；`snapshot` 在 `expert-team/app/contracts.py:87-95`。
- 汇总节点自己计算 usage：`expert-team/app/graph/build.py:48-65` 的 `_stream_answer` 取最后一个非空 chunk 的 `extract_usage(chunk)`；`synthesize` 在 `build.py:420-425` 有 usage 就 `tracker.add`，否则用 `estimate_tokens` 估算。
- 错误路径发 `usage` 时使用 `ESTIMATE` 兜底，保证前端额度展示有值（第 4 章）。

## 验收

```bash
cd expert-team
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q tests/test_usage.py tests/test_prompts.py tests/test_registry.py
```

- `tests/test_usage.py:28-145`：覆盖多节点累计、`usage_metadata` 缺失回退 `ESTIMATE`、错误路径先 usage 后 error、单助手无 usage 仍成功、流式累计 usage 不重复求和。
- 真实 SiliconFlow 环境下问“查明天广州到长沙的火车票”，日志应出现 `get_station_code_of_citys` 与 `get_tickets` 调用，且返回 usage 非零。

## 面试讲解要点

不要只讲“调了个 API”。讲四点：**抽象隔离**（`ModelProvider` 收口第三方 SDK，业务依赖 `BaseChatModel` / Fake 接口）、**工具调用协议**（`bind_tools` → `tool_calls` → 本地执行 → `ToolMessage` → 再推理）、**可控性**（迭代上限、工具预算、超时、截断都在自己代码里，不交给框架黑盒）、**可观测与计量**（usage 聚合、`ESTIMATE` 兜底、流式 chunk 合并去重与 reasoning token 提取）。
