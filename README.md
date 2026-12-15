# 智能出行 Agent（面试作品）

一个可运行的生产级练手项目：用户选择能力并输入出发城市、目的地/日期，Agent 调用百度地图 MCP 与本地旅行数据 sidecar 生成行程；也支持纯聊天、深度思考与联网搜索。

> 本网站只是作者用于面试的作品演示，已实现对话历史持久化。请勿发送任何涉及违法、个人隐私、机密的信息。登录密钥请找作者获取。

## 功能

- 登录：任意 `userId` + 统一访问密钥；密钥存 Redis，可由作者通过隐藏接口轮换。
- 能力开关（服务端强制裁剪工具）：
  - `深度思考`：SiliconFlow `enable_thinking`，原生 reasoning 或 `<thinking>` 标签兜底。
  - `智能搜索`：DeepSeek 官方 Search/Fetch API 封装为 `deepseek_web_search` / `deepseek_read_url`；未配置 Key 时降级百度地点检索并在 UI 明示。
  - `智能出行`：china-travel-kit 负责景点/区域/行程/准备/应急；百度地图负责天气/路线/路况/坐标；12306 MCP 负责火车票余票/票价/中转/经停；RollingGo MCP 负责酒店房价与景点门票价格。表单可填出发城市，生成完整行程时自动推荐往返车次并附带车票、酒店、门票实时价格与预算拆分。
  - `多助手协作`：功能与智能出行对齐，但执行侧由 Python + LangChain/LangGraph 侧车 `expert-team` 承担：出行管家按需逐个调度行程、车票、天气、酒店、门票、搜索助手（工具集两两不相交），输出派活过程并支持点击助手通道查看其工具调用与实时 SSE 流，最后流式汇总答案；助手轨迹随消息持久化，刷新可还原。Java 仍负责 JWT、额度、会话持久化、对外 SSE 与取消，内网调用带 `X-Internal-Token`，侧车不可用时降级 503。
- 多选能力取工具并集；不选任何能力 = 纯聊天、零工具。
- SSE 流式输出：`thinking` / `answer` 双通道、工具轨迹、usage、停止生成、心跳。
- 会话与消息持久化（MySQL + Flyway）；按用户永久累计 token 额度（Redis Lua + 单飞锁），超限提示“体验额度已超过限制”。
- 公开的 `/author` 招聘作者页：简历仅在线展示，不提供下载/打印。
- Nacos 配置中心：额度、模型参数、模式工具白名单、提示词动态刷新。
- Docker Compose 一键启动核心服务（14 个服务定义，含可选知识库栈与 Python 侧车）；Nginx 同域反代并关闭 SSE 缓冲。

## 技术栈

后端：Java 21、Spring Boot 3.5.8、Spring AI 1.1.2 / Spring AI Alibaba 1.1.2.2、Spring Cloud Alibaba（仅 Nacos Config）、Spring MVC + 虚拟线程 + `SseEmitter`、MyBatis-Plus 3.5.12、Flyway、MySQL 8.4、Redis 7.4、Spring Security + JWT、MapStruct、springdoc、ArchUnit。

前端：React 19、Vite 7、TypeScript、Ant Design 5、React Router 7、Zustand、react-markdown。

Python 侧车：`expert-team`（Python 3.12、FastAPI、uvicorn、httpx、pydantic-settings、LangChain + LangGraph、langchain-mcp-adapters、pytest）与知识库 `rag-worker`。

外部服务：SiliconFlow OpenAI 兼容接口（对话）、百度地图 MCP（Streamable HTTP）、12306 MCP（本地 Node sidecar，SSE）、RollingGo MCP（远程 Streamable HTTP，酒店与门票）、DeepSeek 官方 Search/Fetch（可选联网）、china-travel-kit（本地 HTTP sidecar，8 城 alpha 数据）。

## 架构

```
浏览器 React
   │ 同域 /api/v1（Nginx 反代，SSE 不缓冲）
   ▼
Spring Boot（MVC + 虚拟线程）
   ├─ auth / quota / conversation / chat（api → application → domain ← infrastructure）
   ├─ ChatModelPort → SiliconFlow（enable_thinking）
   ├─ ToolCatalogPort → 百度地图 MCP + 12306 MCP + RollingGo MCP + DeepSeek Search/Fetch + china-travel-kit
   ├─ ExpertTeamPort → expert-team（Python FastAPI + LangChain/LangGraph，内网 8001，SSE）
   ├─ MySQL（会话/消息/token_usage）
   ├─ Redis（访问密钥/额度/单飞锁/限流）
   └─ Nacos Config（非敏感动态配置）
```

依赖边界由 ArchUnit 强制：`api` 不依赖 `infrastructure`，`application` 不依赖 `infrastructure`，`domain` 不依赖 Spring/MyBatis/Redis/Spring AI。

## 本地开发

前置：JDK 21、Maven 3.9+、Node 24、Docker（MySQL/Redis/china-travel-kit/12306-mcp 可用 Docker 启动）。

```bash
# 1. 启动依赖（仅 MySQL/Redis/china-travel-kit/12306-mcp）
docker compose -f deploy/compose.yaml -f deploy/compose.dev.yaml up -d mysql redis china-travel-kit train-mcp

# 2. 后端（local profile，不连 Nacos）
cd backend
export SILICONFLOW_API_KEY=sk-...
export BAIDU_MAP_AK=...
export DEEPSEEK_API_KEY=...        # 可选
export INITIAL_ACCESS_KEY=...      # 空则启动时随机生成并打印一次
mvn spring-boot:run -Dspring-boot.run.profiles=local

# 3. 前端
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

Python 侧车可单独运行或直接由 Compose 构建：

```bash
cd expert-team
py -3.12 -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest                    # 无网络 Fake 测试
docker compose -f ../deploy/compose.yaml -f ../deploy/compose.dev.yaml up -d expert-team
# 本地直连调试：EXPERT_INTERNAL_TOKEN=... .venv/Scripts/python -m uvicorn app.main:app --port 8001
```

`expert-team` 环境变量统一使用 `EXPERT_` 前缀（默认容器内 `http://train-mcp:8080`、`http://china-travel-kit:8765`），`EXPERT_INTERNAL_TOKEN` 必须与后端一致；为空时内部 SSE 一律 401、后端预检降级 503。

登录页输入任意 `userId` 与当前统一访问密钥。密钥轮换接口由调用方传入新密钥：

```bash
curl -X POST http://localhost:8080/api/v1/internal/access-key/rotate \
  -H 'Content-Type: application/json' \
  -d '{"accessKey":"<new-access-key>"}'
```

该接口按需求不校验 JWT，因此仅限演示：有 Redis 限流（2 次/分钟/IP）与可选 `ROTATE_ALLOWED_IPS` 白名单；生产必须改为管理后台鉴权。轮换只影响后续登录，已签发 JWT 在过期前仍有效。

## Docker Compose

```bash
cd deploy
cp .env.example .env
# 填写 SILICONFLOW_API_KEY、BAIDU_MAP_AK、INITIAL_ACCESS_KEY、JWT_SECRET（>=32 字节）
# 可选：DEEPSEEK_API_KEY、ROTATE_ALLOWED_IPS
docker compose up -d --build
```

访问 `http://<服务器IP>/`。Nacos 控制台不对外暴露；如需调试使用 SSH 隧道。首个启动会由 `nacos-init` 服务发布 `smart-travel.yaml`。

服务与端口：frontend 对公网发布 `${HTTP_PORT:-80}`；backend/MySQL/Redis/Nacos/china-travel-kit/12306-mcp 仅内网 `expose`。

### 关键环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `SILICONFLOW_API_KEY` | 是 | 对话模型 Key |
| `BAIDU_MAP_AK` | 是 | 百度地图 MCP AK；缺失时启动失败（MCP 初始化 400） |
| `INITIAL_ACCESS_KEY` | 是（演示） | 登录统一密钥；空则随机生成并打印一次 |
| `JWT_SECRET` | 是 | ≥32 字节；为空时应用启动失败 |
| `DEEPSEEK_API_KEY` | 否 | 缺失时智能搜索降级百度地点检索 |
| `ROLLINGGO_MCP_TOKEN` | 否 | RollingGo MCP 的 Bearer Token；`ROLLINGGO_MCP_ENABLED=true` 时必填 |
| `ROLLINGGO_MCP_ENABLED` | 否 | 是否启用 RollingGo 酒店/门票工具，默认 `false` |
| `EXPERT_INTERNAL_TOKEN` | 是 | backend 与 `expert-team` 共用内部令牌（`openssl rand -hex 32`）；为空则内部 SSE 401 / 后端 503 |
| `EXPERT_TEAM_ENABLED` | 否 | 后端是否启用 `EXPERT_TEAM` 模式，默认 `true` |
| `NACOS_AUTH_TOKEN` | 是 | Nacos 3.x 必填（Base64，解 Base64 后 ≥32 字节）；`openssl rand -base64 32` 生成 |
| `ROTATE_ALLOWED_IPS` | 否 | 逗号分隔的轮换接口 IP 白名单 |
| `MYSQL_*` / `REDIS_*` | 是 | 数据库连接 |

密钥只通过环境变量注入，不写入 Nacos、不进入镜像、不进入 git。

## 能力与工具矩阵

| 选择 | 暴露工具 | thinking |
|---|---|---|
| 不选 | 无 | 否 |
| 深度思考 | 无 | 是 |
| 智能搜索 | `deepseek_web_search`、`deepseek_read_url`、百度地点工具 | 否 |
| 智能出行 | china-travel-kit 8 个工具 + 百度天气/路线/路况/坐标 + 12306 余票/中转/经停/车站 4 个工具 + RollingGo 酒店/门票 8 个工具 | 否 |
| 多助手协作 | 同智能出行 26 个工具域，由 Python 侧车按助手拆分（行程/车票/天气/酒店/门票 + 可选 DeepSeek 2 工具），管家逐个调度、展示派活过程与助手 SSE 通道后汇总；与智能出行、知识库互斥 | 可叠加 |
| 智能搜索 + 智能出行 / 多助手协作 | 并集（多助手协作场景由搜索助手承担搜索 3+3 预算） | 否 |
| 深度思考 + 智能搜索 | 搜索/阅读 + 百度地点 | 是 |
| 深度思考 + 智能出行 | 出行工具 | 是 |
| 全选 | 全部 | 是 |

客户端只提交模式枚举；即使请求夹带工具名也会被忽略。服务端从 Nacos 白名单与当前可用工具求交集后裁剪 `ToolCallback`。

## API 摘要

- `POST /api/v1/auth/login` → `{token, expiresIn, userId, quota}`
- `GET /api/v1/auth/me`
- `POST /api/v1/chat/stream`（SSE）
- `GET /api/v1/conversations?page=1&size=20`
- `GET /api/v1/conversations/{id}/messages?page=1&size=50`
- `DELETE /api/v1/conversations/{id}`
- `POST /api/v1/internal/access-key/rotate`（无 JWT，body `{"accessKey":"..."}`）
- `GET /actuator/health`

SSE 事件契约见 [docs/api/sse.md](docs/api/sse.md)；13 章教学教程见 [docs/chapters/README.md](docs/chapters/README.md)；Python 部署/FastAPI/LangChain 支线 9 章见 [docs/python-chapters/README.md](docs/python-chapters/README.md)；运维手册见 [docs/runbooks/README.md](docs/runbooks/README.md)（含 [多助手协作本地验收](docs/runbooks/expert-team-acceptance.md)）。

## 测试与质量

```bash
cd backend && mvn test              # 含 ArchUnit 分层边界
cd frontend && npm run typecheck && npm run build
cd expert-team && python -m pytest  # 56 个无网络 Fake 测试
docker compose -f deploy/compose.yaml config
make verify                         # backend-test + frontend-build + expert-test + compose-config
```

CI 不调用真实 LLM/MCP；外部依赖使用 fake/WireMock（扩展测试时）。

## 已知限制

- china-travel-kit 为 8 城 56 地点的 alpha 数据，不是实时票务/导航；未覆盖城市会明示并降级。
- 12306 MCP 走公开查询接口而非官方开放平台，仅用于演示；车次/余票/票价随查询时刻变化，以 12306 下单页为准。
- RollingGo MCP 为第三方远程服务，当前只做酒店/门票查询展示，不执行下单；房价与票价为查询快照，以预订页为准。
- 百度地图 AK 仅服务端使用，本期不做地图可视化。
- 统一访问密钥轮换接口是练手级安全边界，生产需接入管理后台/IAM。
- 简历只在 `/author` 在线展示，不提供下载/打印；打印预览仅显示提示。
- 本项目为单机 Docker Compose 部署，未引入 K8s/微服务。
- 多助手协作按助手逐个顺序调度（不做并行扇出），完整行程耗时受模型与 MCP 响应速度影响；RollingGo 未启用时答案会明示无实时酒店/门票报价。

## 目录

```
backend/     Spring Boot 单模块、feature-first 分层
frontend/    React + Vite
expert-team/ Python FastAPI + LangChain/LangGraph 多助手协作侧车（与 rag-worker 平行）
rag-worker/  知识库 Python 侧车（RabbitMQ 入库 + ParadeDB 召回）
deploy/      compose、Nginx、Nacos 配置与初始化脚本
tools/       china-travel-kit（vendored upstream，保留 LICENSE/NOTICE）
docs/        SSE 契约、13 章 Java 教程（chapters/）、9 章 Python 支线（python-chapters/）、架构决策（adr/）、运维 runbook（runbooks/）
```

## 许可与上游

china-travel-kit 代码遵循 MIT，数据遵循 CC BY-SA 4.0；见 `tools/china-travel-kit/LICENSE`、`DATA_LICENSE.md`、`NOTICE.md`。本项目不是其官方发行版。

## 腾讯云部署

见 [deploy/tencent-cloud.md](deploy/tencent-cloud.md)。
