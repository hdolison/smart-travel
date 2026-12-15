# 多助手协作（EXPERT_TEAM）本地验收

范围：**仅本地 Docker Compose 验证**；不部署腾讯云、不改 `deploy/tencent-cloud.md`。所有命令不打印任何密钥、token、AK 或访问密钥。

## 前置与产物

- 本地 `.env` 已写入随机 `EXPERT_INTERNAL_TOKEN`（无 BOM，不提交）；`ROLLINGGO_MCP_ENABLED=true`。
- 构建并启动：`cd deploy && docker compose --env-file .env up -d --build expert-team`；重建 `backend`/`frontend` 时使用 `--no-deps`，避免拉取本机未安装的知识库镜像。
- `docker compose --env-file .env ps expert-team` → `Up (healthy)`；容器内 `GET /health` → `{"status":"ok","components":{"model":true,"itinerary":true,"transport":true,"map":true,"hotel":true,"ticket":true,"search":true}}`。
- 自动化：`cd expert-team && PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` → **55 passed**；`frontend` → `npm run typecheck && npm run build` 通过；`docker compose config` 通过；`make verify` 已包含 `expert-test`。
- 日志脱敏：`docker compose logs expert-team | grep -cE "ak=|Bearer |sk-"` → `0`。

## 验收记录（2026-12-14 本地实测）

### 1. 模式互斥与内部鉴权

| 检查 | 结果 |
|---|---|
| `modes=["SMART_TRAVEL","EXPERT_TEAM"]` | HTTP 400，detail 含“智能出行与多助手协作不能同时开启” |
| `modes=["EXPERT_TEAM","KNOWLEDGE"]` | HTTP 400，detail 含“知识库问答与多助手协作不能同时开启” |
| `modes=["SMART_TRAVEL","KNOWLEDGE"]` | HTTP 400，detail 含“知识库问答与智能出行不能同时开启” |
| Python `/internal/expert/stream` 不带 token | HTTP 401 |

### 2. 完整行程全链路（conversationId=39，messageId=130）

请求：`modes=["EXPERT_TEAM"]`，广州出发长沙 2026-12-20 ~ 2026-12-22，2 人，中等预算，轻松节奏，美食/自然风光。

- 事件顺序：`meta` → `expert_itinerary` → `expert_transport` → `expert_hotel` → `expert_ticket` → `expert_map`（逐个 start/end，同一时刻仅一个专家）→ `delta(thinking/answer)` → `usage` → `done`。
- 专家耗时：itinerary 19252ms、transport 18818ms、hotel 23307ms、ticket 31019ms、map 24132ms，整请求约 204.6s。
- 内部工具：`list_covered_cities, plan_itinerary, search_spots, discover_areas, get_station_code_of_citys, get_tickets×2, searchHotels, getHotelDetail×2, searchTicketDestinations, searchTicketProducts×3, getTicketProductDetail, getTicketPriceCalendar, map_geocode, map_directions, map_weather`；仅 `plan_itinerary` 因长沙不在 8 城覆盖而 `ok=false`，属预期降级。
- 结果：status `OK`，正文 5290 字，usage `prompt=109688, completion=15045, reasoning=6788, total=124733, source=API`；正文包含「实时价格参考」「未获取到实时报价」「未获取到具体报价」「只能查询 5 天内的天气预报」并明示长沙未覆盖。

### 3. 多轮追问（conversationId=39，messageId=136）

请求 `conversationId=39`、`modes=["EXPERT_TEAM"]`、消息“把第二天改成亲子活动，其他安排不变”（不带 plan）。结果 50.5s 正常 `done`，assistant status `OK`、modes `["EXPERT_TEAM"]`；会话标题保持 `长沙 2026-12-20~2026-12-22` 不变。

### 4. 停止生成 / 断连取消（conversationId=40）

- 收到 `tool_start list_covered_cities` 后主动断开 HTTP 流；等待 20s 查询消息：assistant 状态 `PARTIAL`，正文为空，已保留 318 字符工具轨迹。
- Python 日志出现：
  - `client disconnected; cancelling expert task`
  - `expert stream cancelled`
- 随后同一用户发送单域问题（广州到长沙高铁票，无 plan）：22.3s 返回 `done`，`expert_transport` 成功，服务可继续使用。

### 5. 侧车停机降级（503 且不扣额度）

`docker compose --env-file .env stop expert-team` 后等待 36s（超过 30s health 缓存）：

- `POST /api/v1/chat/stream`（含 `EXPERT_TEAM`）→ HTTP 503，`code=EXPERT_TEAM_UNAVAILABLE`，`title=多助手协作暂时不可用`。
- `/api/v1/auth/me` 额度前后完全一致：`used=485264, limit=1000000, remaining=514736`；会话总数前后均为 7（未建会话、未扣额度）。
- 之后恢复：`docker compose --env-file .env up -d --no-deps --force-recreate expert-team`，health 全组件 true。

### 6. RollingGo 禁用降级

`ROLLINGGO_MCP_ENABLED=false docker compose --env-file .env up -d --no-deps --force-recreate expert-team`（shell 变量覆盖 `.env`）：

- `/health` → `hotel=false, ticket=false`，其余 true。
- 请求广州→杭州三天两晚并询问酒店/门票（conversationId=42，messageId=138）：102.4s `done`，status `OK`，正文 4419 字；工具轨迹仅 itinerary/transport/map（`plan_itinerary` 杭州成功）；正文明确写“酒店与门票专家本轮不可用（工具未配置或连接失败）”“未获取到实时报价”“未做任何估算或替代报价”，未编造酒店房价/门票价。
- 验证后恢复：`docker compose --env-file .env up -d --no-deps --force-recreate expert-team`，components 全 true。

### 7. 与 SMART_TRAVEL 等价性

同一请求体（长沙 3 天 2 晚、广州出发、2 人、中等/轻松、美食/自然风光）：

| 对比项 | EXPERT_TEAM（conv39/msg130） | SMART_TRAVEL（conv43/msg140） |
|---|---|---|
| 耗时 / token | ~204.6s / 124733 | ~95.9s / 139328 |
| 正文长度 | 5290 | 3762 |
| 行程 | `list_covered_cities, plan_itinerary×1, search_spots, discover_areas` | `plan_itinerary×2, list_covered_cities`（重复失败尝试） |
| 车票 | `get_station_code_of_citys, get_tickets×2` | `get_station_code_of_citys, get_tickets×2` |
| 酒店/门票 | `searchHotels, getHotelDetail×2, searchTicketDestinations, searchTicketProducts×3, getTicketProductDetail, getTicketPriceCalendar` | `searchHotels, getHotelDetail×3, searchTicketDestinations, searchTicketProducts×2, getTicketProductDetail×2, getTicketPriceCalendar×2` |
| 地图天气 | `map_geocode, map_directions, map_weather` | 未调用 `map_*` |
| 关键措辞 | 实时价格参考、未获取到实时报价、未获取到具体报价、只能查询 5 天内的天气预报 全部出现 | 实时价格参考、未获取到实时报价 出现；未覆盖天气/具体报价措辞 |
| 结论 | 工具域覆盖完整、逐个可解释、硬约束更稳定；耗时与 token 更高 | 单 Agent 更快，但存在重复调用且本轮漏掉地图天气 |

### 8. Java / 前端自动化

- `mvn -q test`：27 个测试运行；唯一失败为既有 ArchUnit 基线违规（`knowledge.application` 依赖 `RabbitKnowledgePublisher` 共 9 处，与本次无关）；`ModeRouterTest` 10、`ChatServiceTest` 3、`ThinkingStreamSplitterTest` 4、`PythonExpertTeamAdapterTest` 6 全部通过，无新增分层违规。
- 前端 `npm run typecheck && npm run build` 通过（Vite 仅有 chunk 体积提示）。
- 浏览器截图/点击验收：本次内置浏览器无可用 native viewport（`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`），未完成可视化点击回归；模式按钮/互斥/表单/SSE 行为已由 API 与构建验证覆盖，需在可用浏览器环境人工补勾：登录 → 5 个模式按钮 → TripForm → 工具轨迹 `expert_*` → 停止生成 → 会话标签与刷新。

## 回滚 / 清理

```bash
# 恢复默认 compose 配置（RollingGo 按 .env）
cd deploy && docker compose --env-file .env up -d --no-deps --force-recreate expert-team
# 仅停止多助手协作容器（后端 EXPERT_TEAM 会降级 503）
docker compose --env-file .env stop expert-team
# 完全移除多助手协作容器（保留镜像）
docker compose --env-file .env rm -sf expert-team
```

## 2026-12-15 多助手协作交互升级复验

范围仍为本地 Docker Compose；未部署腾讯云、未改 `deploy/tencent-cloud.md`。

- 自动化：`expert-team` pytest **56 passed**（新增流式 chunk 累计 usage 回归）；Java `PythonExpertTeamAdapterTest,ChatServiceTest` 通过；前端 `npm run build` 通过。
- 本地容器：使用 `-f compose.yaml -f compose.dev.yaml` 重建 `expert-team`（映射 8001）、`backend`（重新打包 `deploy/app/backend.jar`）与 `frontend`（8092→8080）。
- 真实 SSE（登录用户，`modes=["EXPERT_TEAM"]`，长沙两天行程 + 今日天气）：
  - `meta` → `butler_status(planning)` → `butler_status(dispatched, 管家已安排 2 位助手：行程助手、天气助手)` → `agent_start(itinerary, 1/2)` → 带 `agent=itinerary` 的 `tool_start/tool_end`（`plan_itinerary`, `list_covered_cities`, `discover_areas`, `search_spots`）→ `agent_end(itinerary, ok, 14075ms)` → `agent_start(map, 2/2)` → 带 `agent=map` 的 `tool_start/tool_end`（`map_geocode`, `map_weather`）→ `agent_end(map, ok, 9349ms)` → `butler_status(synthesizing)` → 汇总 `delta` → `usage` → `done`。
  - 帧统计：`butler_status` 3、`agent_start` 2、`agent_end` 2、`agent_delta` 774（行程 412 / 天气 362）、`tool_start` 6、`tool_end` 6、`delta` 1170、`usage` 1、`done` 1；总耗时 44.0s。
  - 用量：`prompt=17537, completion=3409, total=20946, source=API`；用户额度 `20946/1000000`，修复了流式 chunk 重复累计 usage 导致的额度虚高。
  - 持久化回读：GET 消息列表显示 assistant 消息 `toolCalls` 含 2 条 `kind="agent"` 助手轨迹（含 `label/task/index/total/status/ok/ms/output`）与 6 条 `kind="tool"` 嵌套工具轨迹（带 `agent/args/ok/ms`），刷新历史可重建派活时间线与助手通道。
- 日志检查：本次请求日志未打印 token/ak/Bearer。
- 浏览器可视化点击回归：仍受本地内置浏览器无可用 native viewport 限制未完成；前端已通过 TypeScript 构建，SSE 与持久化数据结构已由真实接口验证，建议在可用浏览器中人工补看：模式按钮「多助手协作」→ 派活时间线逐条激活/完成 → 点击各助手通道查看嵌套工具与实时流 → 刷新历史还原。
