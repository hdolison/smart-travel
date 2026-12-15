# 第 4 章 asyncio 与 SSE 流式：从 `SseEmitter` 到 `StreamingResponse`

## 目标

理解 Python 异步事件循环如何实现 SSE：生产者把事件放进 `asyncio.Queue`，HTTP 响应生成器逐帧 `yield`；无事件时发注释心跳；客户端断开时取消后台图任务并释放资源。

## 本课代码地图

| 位置 | 作用 |
|---|---|
| `expert-team/app/sse.py:10-12` | `format_event`：生成单帧 SSE 文本 |
| `expert-team/app/sse.py:15-41` | `QueueSink`：入队 `emit`、关闭哨兵 `close`、心跳与退出 `stream` |
| `expert-team/app/main.py:23-71` | `build_streaming_response`：后台任务、响应生成器、断连取消与 SSE 响应头 |
| `expert-team/app/graph/build.py:448-476` | `execute_expert_stream`：正常发 `usage + done`，异常发 `usage + error` |
| `expert-team/app/graph/build.py:209-306` | `_run_single_expert`：助手事件与 `CancelledError` 收尾 |
| `expert-team/tests/test_sse.py`、`tests/test_timeouts.py` | 帧格式、心跳、关闭、断连取消回归测试 |

## 核心结构

```mermaid
flowchart LR
    subgraph HTTP["FastAPI 请求处理"]
        REQ["POST /internal/expert/stream"] --> B["build_streaming_response"]
        B --> T["asyncio.create_task(run_safely)"]
        B --> G["event_generator 生成器"]
        B --> R["StreamingResponse<br/>text/event-stream"]
    end
    subgraph PIPE["QueueSink 管道"]
        Q[("asyncio.Queue")]
        S["sink.emit 同步入队"] --> Q
        Q --> G
    end
    T --> GRAPH["LangGraph 管家图与助手"]
    GRAPH -->|"emit(event, data)"| S
    G -->|"yield SSE 帧"| JAVA["Java PythonExpertTeamAdapter"]
    G -.->|"等待超时发送 ping 注释帧"| JAVA
```

一张图记住角色分工：**图任务只负责生产事件，响应生成器只负责消费并 `yield`，两者通过 `QueueSink` 解耦**。

## 时序：一次流式请求

```mermaid
sequenceDiagram
    participant J as Java Adapter
    participant F as FastAPI StreamingResponse
    participant G as event_generator
    participant Q as QueueSink
    participant T as run_safely / 管家图
    J->>F: POST /internal/expert/stream
    F->>T: create_task(run_safely)
    F->>G: 开始迭代 event_generator
    T->>Q: emit("butler_status", ...)
    G->>Q: await queue.get()
    Q-->>G: SSE 帧
    G-->>J: yield frame
    Note over G,Q: heartbeat_seconds 内无事件<br/>yield ping 注释帧
    T->>Q: emit("agent_delta" / "tool_start" ...)
    G-->>J: 持续流式回车
    alt 图任务正常完成
        T->>Q: emit("usage") + emit("done")
        T->>Q: finally: close() 放入 None 哨兵
        Q-->>G: 取出 None
        G-->>J: 流结束
    else 客户端断开
        J--xG: 关闭连接
        G->>T: finally: task.cancel()
        T->>T: 节点收到 CancelledError
    end
```

## 关键代码

### 1. 帧格式与队列

代码位置：`expert-team/app/sse.py:10-12`

```python
def format_event(event: str, data: dict[str, Any]) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"
```

代码位置：`expert-team/app/sse.py:15-41`

```python
class QueueSink:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.closed = False

    def emit(self, event: str, data: dict[str, Any]) -> None:
        if not self.closed:
            self._queue.put_nowait(format_event(event, data))

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self._queue.put_nowait(None)

    async def stream(self, heartbeat_seconds: float = 10.0) -> AsyncIterator[str]:
        try:
            while True:
                try:
                    item = await asyncio.wait_for(self._queue.get(), timeout=heartbeat_seconds)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                if item is None:
                    return
                yield item
        finally:
            self.closed = True
```

- `emit` 是同步方法，内部 `put_nowait`，因此工具/图节点可以随手发事件，不必到处 `await`。
- `close()` 先置 `closed=True` 再放入 `None` 哨兵；`stream` 读到 `None` 正常结束，`finally` 兜底置 `closed=True`，close 之后的事件会被忽略。
- `asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)` 超时不是错误，而是发送 SSE 注释帧 `: ping\n\n`，防止 Nginx/代理因空闲断开连接。

### 2. 后台任务、响应生成器与取消

代码位置：`expert-team/app/main.py:35-61`

```python
    async def run_safely() -> None:
        try:
            await runner(request, deps)
        except asyncio.CancelledError:
            log.info("expert stream cancelled")
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("expert runner failed: %s", type(exc).__name__)
            sink.emit("usage", {"prompt": 0, "completion": 0, "reasoning": 0,
                                "total": 0, "source": "ESTIMATE"})
            message = redact_text(str(exc))[:200] if str(exc) else type(exc).__name__
            sink.emit("error", {"code": "EXPERT_ERROR", "message": message})
        finally:
            sink.close()

    task = asyncio.create_task(run_safely())

    async def event_generator():
        try:
            async for frame in sink.stream(heartbeat_seconds=settings.sse_heartbeat_seconds):
                yield frame
        finally:
            if not task.done():
                log.info("client disconnected; cancelling expert task")
                task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
```

- 响应头定义在 `expert-team/app/main.py:63-71`：`media_type="text/event-stream"`、`Cache-Control: no-cache`、`X-Accel-Buffering: no`、`Connection: keep-alive`，避免 Nginx 缓冲 SSE。
- `event_generator` 的 `finally` 是关键：客户端断开时 ASGI 关闭生成器，触发 `task.cancel()`，并 `await task` 等待后台任务真正收尾，避免“已取消但还在写日志/继续请求上游”的悬挂任务。
- `run_safely` 是第二道保险：如果 `runner` 本身抛出未捕获异常，先补一条 `ESTIMATE` usage，再发脱敏后的 `error`，最后 `sink.close()` 保证流一定终止。

### 3. 图内事件收尾

代码位置：`expert-team/app/graph/build.py:448-476`

```python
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
```

- 正常路径固定为图运行结束 → `usage` → `done`；异常路径发 `usage` → `error`，**不会发 `done`**。
- `CancelledError` 直接重抛，不转换成 `error` 帧，由上层断连逻辑收尾。
- 工具与助手事件由 `ToolRegistry._invoke`（`expert-team/app/registry.py:108-153`）和 `_run_single_expert`（`expert-team/app/graph/build.py:209-306`）分别写入同一个 `sink`。

## 断连取消传播链

```mermaid
flowchart LR
    A["浏览器断开连接"] --> B["Java SseSink.cancelled 置位"]
    B --> C["watchdog 关闭 Python HTTP 流"]
    C --> D["ASGI 关闭 event_generator"]
    D --> E["finally: task.cancel()"]
    E --> F["管家图节点收到 CancelledError"]
    F --> G["助手 finally 发 agent_end cancelled<br/>再把 CancelledError 向上抛"]
    G --> H["run_safely 记录 cancelled 并 sink.close"]
```

```mermaid
flowchart TD
    A["SSE 事件循环"] --> B{"队列在心跳时间内有事件?"}
    B -->|有事件| C["取出 item"]
    B -->|超时| D["yield ': ping' 注释帧"] --> A
    C --> E{"item 是 None 哨兵?"}
    E -->|是| F["return 正常结束流"]
    E -->|否| G["yield SSE 帧"] --> A
    F --> H["stream finally: closed=True"]
    G --> I{"客户端断开?"}
    I -->|是| J["event_generator finally:<br/>task.cancel + await task"]
    I -->|否| A
```

- Java 对照：`SseEmitter` 的 `onCompletion/onError + watchdog` 对应生成器 `finally → task.cancel`；`emitter.send` 对应 `sink.emit` 入队；调度线程心跳对应 `wait_for` 超时 `yield ": ping"`。
- 日志中出现两条取消线索属于预期：`client disconnected; cancelling expert task`（`main.py:58`）与 `expert stream cancelled`（`main.py:39`）；助手若在运行还会发出 `agent_end status=cancelled`。

## 验收

```bash
cd expert-team
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q tests/test_sse.py tests/test_timeouts.py tests/test_usage.py
```

- `tests/test_sse.py:7-63`：验证单帧格式、事件后关闭、心跳后继续发事件、close 后忽略新事件。
- `tests/test_timeouts.py`：覆盖客户端断开取消图任务；手工断连后消息落库应为 `PARTIAL`，容器日志出现断连/取消日志，下一次请求不受影响。
- `tests/test_usage.py:90-117`：错误路径先 `usage` 后 `error`、且无 `done`。

## 面试讲解要点

讲 SSE 的三个工程点：**心跳**防代理超时、**终止**（队列 + 哨兵 + `closed` 标志）、**取消传播**（生成器 `finally` → `task.cancel` → 图/助手 `CancelledError` → 子任务取消）。asyncio 单线程协作式调度对 I/O 密集的 Agent 调用更轻量，但所有外部调用（LLM/MCP/httpx）必须异步；异常处理必须写进 `try/finally`，否则任务、HTTP 连接和队列都会泄漏。
