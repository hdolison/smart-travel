# 13 章教学教程

本目录按交付顺序记录每一章的目标、关键代码、原理讲解、动手步骤与验收标准。建议顺序阅读，每章都已可运行。

| 章 | 主题 | 关键产出 |
|---|---|---|
| [01](01-skeleton.md) | 工程骨架与分层 | 模块化单体、ArchUnit、Flyway、健康检查、CI |
| [02](02-chat-model-port.md) | ChatModelPort 适配 SiliconFlow | 端口/适配器、usage 统计、thinking 参数 |
| [03](03-mcp-tools.md) | 地图、12306 与 RollingGo MCP 接入 | 多 MCP 客户端、工具白名单、按模式裁剪 |
| [04](04-sse-chat-shell.md) | SSE 契约与 DeepSeek 风格聊天壳 | SseEmitter、事件流、三个能力按钮 |
| [05](05-search-travel-thinking.md) | 智能搜索 / 智能出行 / 深度思考 | DeepSeek Search-Fetch、china-travel-kit、Thinking 切流 |
| [06](06-auth-and-keys.md) | 登录、JWT 与统一密钥轮换 | SecurityFilterChain、ProblemDetail、限流 |
| [07](07-persistence.md) | 会话与消息持久化 | MyBatis-Plus、短事务、多轮上下文 |
| [08](08-quota.md) | Token 额度体系 | Redis Lua、单飞锁、超限 429 |
| [09](09-frontend-polish.md) | 前端打磨与作者页 | 思考面板、行程表单、打印隐藏 |
| [10](10-nacos.md) | Nacos 配置中心 | 动态刷新、配置发布脚本 |
| [11](11-docker.md) | Docker 打包与 Compose | 多阶段镜像、Nginx SSE、健康检查 |
| [12](12-deploy.md) | 腾讯云部署与运行 | CVM、HTTPS、备份、CI、指标 |
| [13](13-expert-team.md) | 多助手协作（Python LangChain 侧车） | 第五模式、管家顺序调度、派活与助手通道、事件映射、本地验收 |

本地开发入口见根目录 `README.md`；部署细节见 `deploy/tencent-cloud.md`；架构决策见 `docs/adr/`；Python 支线课堂见 [docs/python-chapters/README.md](../python-chapters/README.md)。
