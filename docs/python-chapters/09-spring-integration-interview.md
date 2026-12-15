# 第 9 章 接入 Spring Boot 与前端 + 面试串讲

## 目标

把 Python 侧车接入既有 Spring Boot 壳与 React 前端，兼容既有对外协议并扩展多助手过程事件：模式路由与互斥、健康预检与降级、内部 SSE 事件 1:1 映射、额度结算与取消、前端管家时间线与单助手活动通道，并形成可讲述的双实现对比。

## 端到端链路总览

```mermaid
sequenceDiagram
    participant U as 浏览器 React
    participant J as Java ChatService / SseSink
    participant A as PythonExpertTeamAdapter
    participant P as expert-team FastAPI
    participant G as LangGraph 管家图
    U->>J: POST 聊天流式接口（modes 含 EXPERT_TEAM）
    J->>J: ModeRouter 互斥校验 / travelMode
    J->>A: available() 预检（默认缓存 30s）
    A->>P: GET /health
    P-->>A: 200 或 503
    alt 预检失败
        J-->>U: HTTP 503 EXPERT_TEAM_UNAVAILABLE<br/>不占额度、不建会话
    else 预检通过
        J->>J: quota acquire + 建会话 + 发 meta
        J->>A: stream(command, sink)
        A->>P: POST /internal/expert/stream<br/>X-Internal-Token
        P->>P: 校验 ExpertRequest 与 token
        P->>G: QueueSink + 后台任务
        loop SSE 事件流
            G-->>P: butler_status / agent_start / agent_delta / agent_end / tool_*
            P-->>A: text/event-stream
            A-->>J: dispatch 成 ChatEvent
            J-->>U: SseSink 转发 JSON 事件
        end
        P-->>A: usage + done / error
        A-->>J: 终态
        J->>J: finish(): 落库 + quota settle
    end
    U--xJ: 浏览器断连 / 点击停止
    J->>J: SseSink.cancelled = true
    J->>A: watchdog 每秒检查并关闭上游流
    A-->>P: HTTP 连接关闭
    P->>G: event_generator finally → task.cancel()
```

```mermaid
flowchart LR
    subgraph FE["前端 React"]
        UI["ChatPage 维护消息与助手轨迹"]
        CM["ChatMessage 渲染"]
        ET["ExpertTeamTrace<br/>管家时间线 + 子智能体列表 + 单活动通道"]
        UI --> CM --> ET
    end
    subgraph BE["Java Spring Boot"]
        CS["ChatService + SseSink<br/>meta / 额度 / 落库"]
        MR["ModeRouter"]
        AD["PythonExpertTeamAdapter<br/>HTTP + watchdog"]
        MR --> CS --> AD
    end
    subgraph PY["Python expert-team"]
        FA["FastAPI /internal/expert/stream"]
        LG["LangGraph 管家图"]
        EX["六位助手 + ToolRegistry"]
        FA --> LG --> EX
    end
    UI <-->|"SSE 事件"| CS
    AD <-->|"内部 SSE"| FA
```

## 关键代码位置

### Java 侧（`backend/src/main/java/com/smarttravel/`）

| 文件与行号 | 关键点 |
|---|---|
| `chat/domain/ChatMode.java:10,17` | 新增 `EXPERT_TEAM` 枚举及按名称解析 |
| `chat/application/ModeRouter.java:18-45` | `SMART_TRAVEL` / `EXPERT_TEAM` / `KNOWLEDGE` 两两互斥，冲突抛 `DomainException` 返回 400 |
| `chat/application/ModeRouter.java:69-77,116-130` | `travelMode` 同时认 `SMART_TRAVEL` 与 `EXPERT_TEAM`；据此计算 `travelKitAvailable` 并拼管家提示词 |
| `chat/domain/port/ExpertTeamPort.java:9-21` | 端口：`stream(command, sink)`、`available()`、`ExpertTeamCommand(requestId, traceId, userId, model, thinking, searchEnabled, systemPrompt, userMessage, trip, history, deadlineSeconds)`、`ExpertTeamUnavailableException` |
| `chat/infrastructure/PythonExpertTeamAdapter.java:34-59` | JDK `HttpClient`（HTTP/1.1）、读配置、单线程守护 watchdog 调度器 |
| `PythonExpertTeamAdapter.java:62-97` | `available()`：`enabled` 判断 + 30s 缓存 + `/health` 3s 超时探测 |
| `PythonExpertTeamAdapter.java:100-134` | `stream()`：序列化请求体，带 `X-Internal-Token`，非 200 或连接失败抛 `ExpertTeamUnavailableException` |
| `PythonExpertTeamAdapter.java:136-196` | 按行解析 SSE：忽略 `:` 注释、支持多行 `data:`；watchdog 每秒检查 `sink.cancelled()` 并关闭上游 body；缺少终态抛“响应不完整” |
| `PythonExpertTeamAdapter.java:198-295` | `dispatch` 事件映射：`butler_status/agent_start/agent_delta/agent_end/tool_start/tool_end/delta/usage/error/done` → `ChatEvent` |
| `PythonExpertTeamAdapter.java:306-314,341-344` | `toRequest` 把历史消息转成内部 `HistoryMessage`，构造 `InternalRequest`（camelCase JSON） |
| `chat/application/ChatService.java:94-142` | `stream()`：先 `modeRouter.resolve`，再检查 `expertTeamPort.available()`；通过后才 `quotaService.acquire`、建会话、发 `meta` 并启动虚拟线程 `run` |
| `ChatService.java:144-197` | `run()`：发 `meta`；`EXPERT_TEAM` 分支组装 command 调 `expertTeamPort.stream`，失败写入 `result.failure`；非多助手走原 Java ChatModel 路径 |
| `ChatService.java:198-251` | `finish()`：额度结算与用量落库；状态 `PARTIAL`/`ERROR`/`OK`；发 `usage`/`error`/`done` |
| `ChatService.java:475-595` | `SseSink`：把助手/工具事件写入 `result.toolTraces` 供落库，同时转成对外 JSON 事件 |
| `ChatService.java:313-323,626-668` | `toolCallsJson` 持久化轨迹，以及 `MetaEvent`、`AgentStartEvent/AgentDeltaEvent/AgentEndEvent/ButlerStatusEvent/ToolStartEvent/ToolEndEvent` 记录 |
| `config/AppProperties.java:82-145` | `ExpertTeam` 配置：`enabled`、`baseUrl`、`internalToken`、超时、`healthCacheSeconds=30`、`deadlineSeconds=170` |
| `shared/error/ErrorCode.java:19` | `EXPERT_TEAM_UNAVAILABLE(503, "多助手协作暂时不可用")` |
| `application.yml:112-115,209`、`deploy/nacos/smart-travel.yaml:17-20,102` | `app.expert-team` 与 `app.agent.modes.EXPERT_TEAM`（tools 为空，提示词追加管家约束）；改 Nacos 后重跑 `nacos-init` 发布 |

### 前端侧（`frontend/src/`）

| 文件与行号 | 关键点 |
|---|---|
| `shared/api/types.ts:1` | `ChatMode` 增加 `'EXPERT_TEAM'` |
| `shared/api/types.ts:106-130` | `ToolTrace` 增加 `kind/agent/label/task/index/total/status/output/thinking`；`AgentDeltaPayload`、`ButlerStatusPayload` |
| `features/chat/components/ModeBar.tsx:31-44` | 新增 `TeamOutlined` 按钮「多助手协作」与 `tip`；`TRAVEL_CLASS_MODES` 三选一互斥 |
| `features/chat/pages/ChatPage.tsx:40-52` | `normalizeModes` 同步互斥；`isTravelMode` 覆盖 `SMART_TRAVEL` 与 `EXPERT_TEAM` |
| `ChatPage.tsx:368-369,761-775` | `activePlan`、`travelKitAvailable` 提示与出行表单复用 |
| `ChatPage.tsx:458-539` | 处理 `agent_start/agent_delta/agent_end/butler_status`：追加/更新助手轨迹、累计 thinking/output、更新管家状态 |
| `ChatPage.tsx:62-85,576-590` | 中断/出错时 `settleRunningAgents` 把仍在运行的助手标记为 `cancelled/error` |
| `features/chat/components/ChatMessage.tsx:8,11-15,28,48,62` | `MODE_LABELS` 增加 `EXPERT_TEAM: '多助手协作'`；有助手轨迹或 `butler` 时渲染 `ExpertTeamTrace`；`remarkGfm({ singleTilde: false })` |
| `features/chat/components/ExpertTeamTrace.tsx:86-189` | `AgentChannelPanel`：展示任务、工具调用列表、实时思考/输出流 |
| `ExpertTeamTrace.tsx:191-246,300-324` | 管家时间线与状态；按 `butler.phase` 显示 rejected/clarifying/调度中/已完成 |
| `ExpertTeamTrace.tsx:210-218,259-297` | 子智能体列表：只有运行中的助手可点击；`displayedAgent` 决定当前展示哪一个运行中助手通道，默认 `runningIds[0]`；流转结束时清空选中，不再展示通道面板 |
| `features/chat/components/Welcome.tsx:35-47` | 新增「长沙三日游 · 多助手」建议卡（完整 `plan`，`modes: ['EXPERT_TEAM']`） |

## 关键代码讲解

### 1. Java 预检与资源保护

代码位置：`backend/src/main/java/com/smarttravel/chat/application/ChatService.java:94-101`

```java
    public SseEmitter stream(String userId, ChatRequest request) {
        ModePlan plan = modeRouter.resolve(request.modes());
        if (plan.modes().contains(ChatMode.EXPERT_TEAM) && !expertTeamPort.available()) {
            throw new DomainException(ErrorCode.EXPERT_TEAM_UNAVAILABLE);
        }
        String requestId = UUID.randomUUID().toString().replace("-", "");
        String traceId = MDC.get(TraceIdFilter.MDC_KEY);
        quotaService.acquire(userId, requestId);
```

- 预检位于 `quotaService.acquire` 与建会话之前：`expert-team` 不可用时直接抛 503，不扣额度、不创建空会话、不写用户消息。
- `available()` 带 30s 缓存，避免每条请求都同步探测 `/health`；缓存窗口内短暂抖动仍可能放行，此时 `stream()` 抛 `ExpertTeamUnavailableException`，在 `run()` 里写成 `result.failure`，随后 `finish()` 通过 SSE `error` 帧返回同一错误码，额度按 0 结算。
- `EXPERT_TEAM` 模式下 Java 不调用本地 ChatModel：`plan.toolNames()` 被 `ModeRouter` 过滤为空，真正的模型调用、工具调用与计量全部在 Python 侧完成，Java 只做壳层协议、额度、落库与取消。

### 2. 内部 SSE 事件 1:1 映射

```mermaid
flowchart LR
    subgraph PY["Python 侧事件（无 meta）"]
        P1["butler_status"]
        P2["agent_start"]
        P3["agent_delta"]
        P4["agent_end"]
        P5["tool_start / tool_end<br/>含可选 agent"]
        P6["delta / usage / error / done"]
    end
    subgraph JAVA["Java ChatEvent 与 SseSink"]
        J1["ButlerStatus"]
        J2["AgentStarted"]
        J3["AgentDelta"]
        J4["AgentFinished"]
        J5["ToolStarted / ToolFinished"]
        J6["Answer/Thinking / Usage / Failed / Finished"]
    end
    subgraph FE["前端效果"]
        F1["管家状态条与 rejected/clarifying"]
        F2["助手列表增加 running 轨迹"]
        F3["对应 agent 的 thinking/output 追加"]
        F4["落定 ok/status/ms/output"]
        F5["嵌套到对应 agent 的 tool 轨迹"]
        F6["正文/思考流、额度、终止状态"]
    end
    P1 --> J1 --> F1
    P2 --> J2 --> F2
    P3 --> J3 --> F3
    P4 --> J4 --> F4
    P5 --> J5 --> F5
    P6 --> J6 --> F6
```

| Python 事件 | 关键字段 | Java 侧处理 | 前端表现 |
|---|---|---|---|
| `butler_status` | `phase`, `text` | `ChatEvent.ButlerStatus` → `butler_status` | 状态条文案；`rejected` / `clarifying` 特殊样式 |
| `agent_start` | `agent,label,tool,task,index,total` | `AgentStarted`，写入 `result.toolTraces`（`kind:"agent"`）后转发 | 助手列表新增一项，状态 running |
| `agent_delta` | `agent,channel,text` | `AgentDelta` → `agent_delta` | 按 `agent` 找轨迹，追加 `thinking` 或 `output` |
| `agent_end` | `agent,label,tool,ok,status,ms,output` | `AgentFinished`，回填对应 agent 轨迹 | 状态图标变为成功/超时/失败/取消，耗时与输出写回轨迹 |
| `tool_start` | `tool,argsSummary,agent?` | `ToolStarted` → 若带 `agent` 写入嵌套轨迹（`kind:"tool"`） | 挂到对应助手的工具调用列表 |
| `tool_end` | `tool,ok,ms,agent?` | `ToolFinished` 按 `agent` + 工具名配对更新 | 显示耗时或失败标记 |
| `delta` | `channel=thinking\|answer`, `text` | `Thinking` / `Answer` | 管家汇总正文/思考流 |
| `usage` | `prompt,completion,reasoning,total,source` | `Usage`；`finish()` 用 `total` 结算额度 | 更新体验额度/用量 |
| `error` | `code,message` | `Failed`，终态 | 消息状态 error，托盘提示 |
| `done` | `finishReason` | `Finished`，终态 | 消息状态 done |

- Python 侧不发送 `meta`；`meta` 只由 Java 在 `run()` 开头发出，包含 `requestId/conversationId/assistantId/modes/model/thinking/searchFallback/travelKitAvailable/knowledgeAvailable`（`ChatService.java:153-157`）。
- 工具事件里 `agent` 为可选字段：多助手路径必带，Java 侧用 `optionalText(node,"agent")` 兼容普通单 Agent 工具事件（`PythonExpertTeamAdapter.java:297-304`）。
- 助手轨迹持久化在消息 `toolCalls` JSON 中（`kind:"agent"` + 嵌套 `kind:"tool"`），没有数据库 schema 变更；刷新后前端 `parseTools(message.toolCalls)` 重建各助手轨迹与嵌套工具（`frontend/src/features/chat/types.ts:29,54-59`，`ChatService.java:313-323`）。`butler` 状态只在实时事件期间保存在前端内存，刷新后以消息正文与助手轨迹为准。

### 3. 前端：并行事件下的“单活动助手通道”

```mermaid
flowchart TD
    A["收到 agent_start（可同时多个）"] --> L["工具列表追加 agent 轨迹 status=running"]
    B["收到 agent_delta agent=X"] --> C["只追加到 X 的 thinking / output"]
    D["收到 tool_start / tool_end agent=X"] --> E["挂载或更新 X 下的嵌套 tool"]
    L --> F{"存在 running 助手?"}
    F -->|是| G["activeId = displayedAgent（若仍在 running）<br/>否则 runningIds[0]"]
    G --> H["只渲染一个 AgentChannelPanel<br/>点击其他 running 助手可切换 displayedAgent"]
    F -->|否| I["不渲染活动通道<br/>状态条显示管家汇总/调度已结束/中断"]
    C --> F
    E --> F
```

- 后端并发调度时，同一时刻可能有多位助手同时输出 `agent_delta`；每条 delta 都带 `agent`，前端按 `agent` 精确追加，不会串频道。
- UI 只显示**一个**活动通道：`displayedAgent` 选中某个 running 助手则显示它，否则显示第一个 running 助手；点击其他 running 助手行切换。该策略让界面保持稳定，又允许用户在并行阶段查看不同助手（`ExpertTeamTrace.tsx:210-218,259-297`）。
- 所有助手结束后 `activeAgent` 为空，不再渲染通道面板，只保留助手列表与管家状态；各助手 `output` 与 `toolCalls` 仍随消息持久化保存，当前界面在调度结束后展示助手列表与最终回答。

## 取消、失败与降级链路

```mermaid
flowchart TD
    A["浏览器停止生成 / 断开"] --> B["Java SseSink.cancelled=true"]
    B --> C["watchdog 每秒检查<br/>关闭 Python HTTP body"]
    C --> D["Python event_generator finally<br/>task.cancel()"]
    D --> E["LangGraph / 助手收到 CancelledError<br/>agent_end status=cancelled"]
    E --> F["Java finish(): status=PARTIAL<br/>usage settle 后落库"]
    G["预检失败或运行中上游报错"] --> H["DomainException 503 或 result.failure"]
    H --> I["对外 503 或 SSE error<br/>EXPERT_TEAM_UNAVAILABLE"]
    J["RollingGo 禁用 / MCP 加载失败"] --> K["Python 组件缺席<br/>助手列表不含 hotel/ticket"]
    K --> L["汇总提示不可用助手<br/>回答明确未获取实时报价"]
```

- 断流后 `finish()` 把助手消息状态记为 `PARTIAL`，并保留已生成的 `answer`、`thinking` 与已产生的轨迹；下一次请求不受影响。
- 预检失败是 HTTP 503；流已建立后上游失败是 SSE `error` 帧（`code` 可能为 `EXPERT_TEAM_UNAVAILABLE` 或 `EXPERT_ERROR`），前端分别进入 `error` 状态。
- `ROLLINGGO_MCP_ENABLED=false` 时 `hotel/ticket` 不可用：管理员视角 `/health` 组件为 false；用户侧轨迹没有这两个助手，答案明确说明未获取到实时酒店/门票报价，不编造。

## 验收

```bash
# 构建与测试
cd backend && mvn test                      # 新增测试全过；既有 knowledge.application ArchUnit 基线违规记录见 runbook
cd frontend && npm run typecheck && npm run build
cd expert-team && PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q

# 本地 Compose（仅重建所需服务）
cd deploy
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml up -d --build --no-deps --force-recreate expert-team
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml up -d --no-deps --force-recreate backend frontend
```

- 当前 Python 全量测试本次本地运行已全部通过；重点回归 `tests/test_concurrency.py`、`tests/test_single_trip_graph.py`、`tests/test_travel_dates.py`、`tests/test_butler.py`、`tests/test_graph_itinerary.py`。
- 历史验收步骤与完整记录见 `docs/runbooks/expert-team-acceptance.md`。并发升级后手工复验建议按以下项目检查：
  - 模式互斥：任意互斥组合返回 400；缺少/错误内部 token 直连 Python 返回 401。
  - 完整行程：`butler_status` 依次出现 `planning → dispatched → synthesizing`；`map` 与 `transport` 的 `agent_start` 可交错，`map.agent_end < itinerary.agent_start`，`itinerary.agent_end < hotel/ticket.agent_start`；所有 `tool_start/tool_end` 带同一 `agent` 且成对。
  - 日期与单程：2 天往返只返回拒绝文案且无 `agent_start`；单程未给天数只返回 `clarifying` 追问；补充“玩3天”后按重算后的结束日期规划，车票任务含“不查返程”，车票助手只查去程。
  - 交互与持久化：助手 `agent_delta` 增量进入对应通道；运行中可点击切换活动助手；刷新后 `toolCalls` 可重建各助手轨迹与嵌套工具调用，管家最终回答由消息正文保留。
  - 断流与降级：停止生成后消息状态 `PARTIAL`，Python 日志出现断连/取消日志；停 `expert-team` 后请求 503 `EXPERT_TEAM_UNAVAILABLE`，额度 `used` 不变、无新会话；禁用 RollingGo 后答案明确无实时酒店/门票报价且轨迹不含 `hotel/ticket`。
  - 额度：`finish()` 统一按 Python `usage.total` 结算；Python 失败或断流仍走同一结算入口，不出现重复扣费或漏结算。

历史串行版本对比（数据来自串行调度阶段实测，仅作工程权衡参考；并发升级后延迟与 token 需重新实测）：同请求 `SMART_TRAVEL` 95.9s / 139328 tokens，未调地图天气且重复 `plan_itinerary`；旧版 `EXPERT_TEAM` 串行 204.6s / 124733 tokens，五个工具域完整覆盖、硬约束更稳定。当前版本通过依赖感知并发缩短首层等待，覆盖度与约束保障不变。

## 面试讲解要点

按“为什么—怎么做—怎么验证”讲：

1. **为什么 Java 做壳、Python 做执行**：Java 已有 JWT、额度、会话、SSE 契约零改动；Python 生态适合 LangChain/LangGraph，且作为独立进程故障域隔离，挂了不影响主站。
2. **内部协议如何保证兼容**：共享 `X-Internal-Token`（Fail-Closed + 常量时间比较）+ `/health` 30s 预检缓存 + 事件 1:1 映射；`meta` 只由 Java 发，Python 只发增量事件；`toolCalls` 复用既有 JSON 列兼容刷新还原。
3. **编排升级**：管家先做日期/单程校验（可拒绝或追问）→ 生成带 `dependsOn` 的任务 → LangGraph 条件边进入 `reject/clarify/run_experts/synthesize` → 依赖感知并发调度；工具集合两两不相交 + `ContextVar` 标注 `agent`；前端按 `agent` 归并 delta，只展示一个活动通道。
4. **取消与结算**：浏览器断连 → Java `SseSink.cancelled` → watchdog 关闭 Python 流 → FastAPI 生成器 `finally` 取消图任务 → 助手 `agent_end cancelled`；无论成功、失败、断流、预检失败，额度都由 Java `finish()` 或预检前逻辑统一处理。
5. **验证方式**：Fake 模型单测覆盖并发交错、依赖顺序、日期规则、单程追问、超时/取消、预算与 usage；Compose 手工验收覆盖 503 降级、SSE 轨迹持久化与刷新还原；最后用同请求对比说明延迟、token 与覆盖度/稳定性的工程权衡。
