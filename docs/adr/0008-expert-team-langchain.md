# 0008 多助手协作（EXPERT_TEAM）：Python + LangChain/LangGraph 侧车

## 背景

`SMART_TRAVEL` 把 26 个出行工具全部绑定在 Java 侧同一个模型上下文里，便于单 Agent 自主调用，但工具域之间没有隔离，且难以演示多 Agent 编排。课程需要一个「高级 Java 转 Python」的真实业务支线，同时不能破坏既有 JWT、额度、会话、对外 SSE 契约。

## 决策

- 新增第五个模式 `EXPERT_TEAM`（界面显示「多助手协作」），功能与智能出行对齐；后续交互升级新增 `butler_status/agent_start/agent_delta/agent_end` 事件与 `tool_*` 的 `agent` 字段，前端展示管家派活时间线与可点击助手通道，助手轨迹复用消息 `toolCalls` JSON 持久化（无 schema 变更）。
- **Java 仍是壳**：`ModeRouter` 负责互斥与提示词组合（复用 `SMART_TRAVEL` 约束段），`ChatService` 负责会话、额度预扣/结算、消息持久化、取消；`PythonExpertTeamAdapter` 通过 `POST /internal/expert/stream`（`X-Internal-Token`，`hmac.compare_digest`，空 token 一律 401）调用侧车并 1:1 映射内部事件。健康预检失败抛 `EXPERT_TEAM_UNAVAILABLE`（503），不建会话不扣额度。
- **Python 是无状态执行侧**：独立服务 `expert-team/`（端口 8001，`EXPERT_` 环境变量前缀，镜像 `smart-travel/expert-team:local`），不访问 MySQL/Redis，不对外暴露端口。
- 按 MCP/REST 来源拆分六个助手子 Agent：`itinerary`（china-travel-kit REST 8 工具）、`transport`（12306 SSE MCP 4）、`map`（百度 Streamable HTTP 6）、`hotel` / `ticket`（RollingGo Streamable HTTP + Bearer 各 4）、`search`（DeepSeek REST 可选 2）。六个工具集两两不相交；每个助手上下文只绑定自己的工具；嵌套工具事件通过 `ToolRegistry.active_agent` 带 `agent` 标记。
- **管家按需逐个调度（顺序图，不并行扇出）**：LangGraph `StateGraph` 节点 `plan_dispatch` → 条件边 `route` → `run_expert`（每次只执行 cursor 指向的 1 个助手，循环）→ `synthesize`（管家最终汇总节点）。规划失败/超时走规则兜底 `heuristic_plan`；完整行程强制 `itinerary` 第一位并补齐可用助手；未执行/缺席助手在汇总提示中明示，缺价写「未获取到实时报价」/「未获取到具体报价」，天气超 5 天写「只能查询 5 天内的天气预报」。
- 公共预算在 Python `ToolRegistry` 兜底：总工具 26 次、搜索/阅读各 3 次、单工具超时 20s、单助手 40s（搜索 30s）、规划 8s、整请求 deadline 170s、ReAct 迭代 ≤6、结果截断 8000 字、总 token 上限 200000；日志/异常/argsSummary 脱敏，关闭 httpx INFO 日志避免 `ak=` 泄露。

## 代价

- 顺序逐个调度更慢：完整长沙三日游耗时与 token 明显高于单 Agent；换来可解释的派活/通道过程、助手失败隔离和更小上下文。子助手流式合并 chunk 时只取最后一个 chunk 的累计 usage，避免兼容接口重复求和造成额度虚高。
- 多一个 Python 服务与依赖树（LangChain/LangGraph/MCP 适配器），需要维护 requirements 版本区间与 Fake 测试；但不与 `rag-worker` 合并，因为依赖、故障域、发布节奏完全不同。
- 内部协议与事件映射需要双端测试；Python 侧滚动更新期间 health 缓存（30s）会短暂影响可用性判断。

## 本地验证

见 [runbooks/expert-team-acceptance.md](../runbooks/expert-team-acceptance.md) 与 9 章 Python 支线 [python-chapters/README.md](../python-chapters/README.md)。范围仅本地 Compose 验证，不涉及腾讯云部署。
