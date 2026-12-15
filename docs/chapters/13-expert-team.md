# 第 13 章 多助手协作（EXPERT_TEAM）：Python + LangChain 侧车

## 目标

在原有会话/额度体系与 SSE 契约上新增第 5 个模式 `EXPERT_TEAM`（界面显示「多助手协作」）：把 26 个出行工具按 MCP/REST 来源拆成 6 个助手，由出行管家按需逐个调度、实时展示派活过程与各助手通道，再汇总答案；Java 继续做壳，Python `expert-team` 做无状态执行。

## 关键结构

```
浏览器 → Java /api/v1/chat/stream → ModeRouter(EXPERT_TEAM)
          ChatService（额度/会话/取消）→ PythonExpertTeamAdapter
             └─ POST http://expert-team:8001/internal/expert/stream (X-Internal-Token)
                   FastAPI → LangGraph StateGraph
                     plan_dispatch（管家规划，8s 超时/兜底 heuristic_plan）
                       └─ 条件边 → run_expert（每次 1 个助手，流式 ReAct ≤6 轮）
                             itinerary / transport / map / hotel / ticket / search
                       └─ synthesize（管家最终汇总）
                   ← SSE: butler_status/agent_start/agent_delta/tool_start/tool_end/agent_end/delta/usage/error/done
```

- **助手工具集两两不相交**（`app/tools/names.py`）：行程助手 itinerary 8（china-travel-kit REST）、车票助手 transport 4（12306 SSE MCP）、天气助手 map 6（百度 Streamable HTTP）、酒店助手 hotel 4 / 门票助手 ticket 4（RollingGo Streamable HTTP+Bearer）、搜索助手 search 2（DeepSeek REST，仅 `SMART_SEARCH` 且配置 Key 时）。
- **公共预算**（`app/registry.py` + `app/config.py`）：总工具 26、搜索/阅读各 3、单工具 20s、单助手 40s（搜索 30s）、总 token 200000、结果截断 8000 字；`ToolRegistry.active_agent(agent_id)` 为嵌套 `tool_start/tool_end` 打上 `agent` 标记；`map_*` 参数守卫与脱敏在 `app/tools/guards.py`。
- **编排**（`app/graph/`）：`TeamState` 记录 available/tasks/cursor/results/tracker/deadline；`route` 在 cursor 用尽、deadline 到期或 token 预算耗尽时转 synthesize；完整行程规范化强制 `itinerary` 首位并补齐可用助手；未执行/缺席助手在 `render_expert_results` 中明示。
- **Java 壳**：`ChatMode.EXPERT_TEAM`、`ModeRouter` 三选一互斥并复用 SMART_TRAVEL 提示词段、`ChatService` 在 acquire 前做 `expertTeamPort.available()` 预检（失败 503 不扣额度且提示「多助手协作暂时不可用」）、`PythonExpertTeamAdapter` 1:1 映射 `butler_status/agent_start/agent_delta/agent_end/tool_*/delta/usage/error/done` 并用 watchdog 每秒检查 `sink.cancelled()` 关闭上游流；`SseSink` 把助手与嵌套工具轨迹分组写入既有 `toolCalls` JSON（无表结构变更）。
- **前端交互**：`ModeBar` 新增「多助手协作」按钮与互斥；`ChatPage` 以 `isTravelMode` 复用 TripForm/plan/travelKitAvailable，并处理新 SSE 事件与中断状态收尾；`ChatMessage` 在 `EXPERT_TEAM` 下切换 `ExpertTeamTrace`：管家派活时间线（激活哪个助手、任务、耗时/状态）+ 可点击助手通道（面板展示任务、嵌套工具调用与实时思考/输出 SSE 流），刷新历史消息后从持久化轨迹重建；`Welcome` 示例卡为「长沙三日游 · 多助手」。

## 原理

- **为什么 Java 做壳**：JWT、Redis 额度单飞、MySQL 会话、对外 SSE 与取消语义都在 Java 已验证；Python 只处理一次请求内的 LLM 调度，重启无状态、不碰数据库，故障域隔离。
- **为什么顺序调度**：同一时刻只有一个助手处于 `agent_start → agent_end` 之间，嵌套工具按 `agent` + 工具名配对不会串；单助手失败/超时被隔离，汇总仍可降级作答；代价是完整行程耗时较长、token 较多。子助手也改为流式 `astream`，把推理/回答增量作为 `agent_delta` 推给前端；合并 chunk 时只保留最后一个 chunk 的累计 `usage_metadata`，避免兼容接口每帧返回累计 usage 被重复求和导致额度虚高。
- **硬约束单一来源**：`app/domain/prompts.py` 保留「实时价格参考」「未获取到实时报价」「未获取到具体报价」「只能查询 5 天内的天气预报」；Nacos 中 `EXPERT_TEAM` 提示词追加管家段并复用出行约束段。
- **降级路径**：RollingGo 禁用 → 酒店/门票助手不注册且不在任务中，汇总提示列出「本轮不可用的助手」；侧车停机 → Java health 缓存 30s 后 503；token 缺失用 `ESTIMATE` 并在错误路径先发 `usage` 再发 `error`。

## 动手

```bash
cd expert-team
py -3.12 -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q      # 56 passed
cd ../deploy
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml up -d --build --no-deps --force-recreate expert-team
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml up -d --no-deps --force-recreate backend frontend
docker compose --env-file .env exec -T expert-team python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/health').read().decode())"
```

本地联调可在 `deploy/.env` 生成随机 `EXPERT_INTERNAL_TOKEN`（不打印、不提交、保持无 BOM），并用 `compose.dev.yaml` 映射 `8001:8001`；不传 `-f compose.dev.yaml` 时该端口只在容器网络内暴露。

## 验收

- 本地 `mvn test`：新增 `ModeRouterTest`/`PythonExpertTeamAdapterTest`/`ChatServiceTest` 分支通过；仅保留既有 `knowledge.application` ArchUnit 基线违规。
- 前端 `npm run typecheck && npm run build` 通过。
- API：互斥组合 400；长沙三日游全链路按 `agent_start/agent_end` 依次激活行程/车票/酒店/门票/天气助手，嵌套工具带 `agent`，答案含四句硬约束措辞；多轮标题不变；断开流后消息 `PARTIAL` 且 Python 日志出现 cancel；停侧车返回 503 且额度不变；RollingGo 关闭答案明示无实时酒店/门票报价。
- 2026-12-15 本地真实 SSE 复验：`butler_status` 3 帧、行程助手与天气助手按序 `agent_start/agent_end`；嵌套工具 `plan_itinerary/list_covered_cities/discover_areas/search_spots` 带 `agent=itinerary`，`map_geocode/map_weather` 带 `agent=map`；`agent_delta` 774 帧；usage 20946/1000000；持久化 `toolCalls` 含 `kind:"agent"` 与分组工具轨迹，刷新可还原。
- 完整记录见 [docs/runbooks/expert-team-acceptance.md](../runbooks/expert-team-acceptance.md)。

## 面试讲解要点

讲清“壳与执行分离”的取舍：为什么不在 Java 里直接重写多 Agent（JWT/额度/会话已在 Java，Python 更适合 LangChain/LangGraph 生态与课堂支线）；如何用内部 token + health 预检 + 事件扩展映射保证旧客户端兼容；如何用管家派活事件、可点击助手通道、工具集不相交、顺序调度、预算/超时/取消与降级提示保证可解释与可运维；最后用 SMART_TRAVEL 与 EXPERT_TEAM 同请求对比说明延迟/token 与覆盖度/稳定性的权衡。
