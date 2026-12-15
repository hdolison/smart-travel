# 第 3 章 地图、12306 与 RollingGo MCP 接入

## 目标

通过标准 MCP client 接入三类异构 MCP：百度地图（远程 Streamable HTTP）、12306（本地 Node sidecar，SSE）、RollingGo（远程 Streamable HTTP + Bearer 鉴权）；服务端按用户选择的能力模式裁剪 `ToolCallback`，客户端无法直接指定工具名。

## 关键代码

- `application.yml`：`spring.ai.mcp.client` 下按传输方式配置连接：
  - `streamable-http.connections.baidu.url=https://mcp.map.baidu.com`，endpoint `/mcp?ak=${BAIDU_MAP_AK}`；
  - `sse.connections.train.url=${TRAIN_MCP_URL}/sse`；
  - RollingGo 需要自定义 `Authorization` 头，而 Spring AI 1.1.2 的 streamable-http 连接属性只支持 `url`/`endpoint`，因此改为在 `RollingGoMcpConfig` 中编程式创建客户端。
- `chat/infrastructure/RollingGoMcpConfig`：`HttpClientStreamableHttpTransport.builder(url).endpoint("/mcp").httpRequestCustomizer(...Bearer token...)` + `McpClient.sync(...)`，启动时 `initialize()` 并用 `SyncMcpToolCallbackProvider` 注册为 `ToolCallbackProvider`；`ROLLINGGO_MCP_ENABLED=false` 时整个配置不生效。
- `deploy/train-mcp/Dockerfile`：基于 `node:22-alpine` 全局安装 `12306-mcp@0.3.10`，以 HTTP 模式监听 8080；Compose 中作为独立 sidecar，不侵入后端镜像。
- `chat/infrastructure/McpToolNames`：MCP 工具白名单。地图工具保留 `map_*`（排除 `map_poi_extract`）；12306 只暴露 4 个必要工具：`get_tickets`、`get_interline_tickets`、`get_train_route_stations`、`get_station_code_of_citys`；RollingGo 暴露酒店/门票 8 个工具（`searchHotels`、`getHotelDetail`、`getHotelStaticInfo`、`getHotelSearchTags`、`searchTicketDestinations`、`searchTicketProducts`、`getTicketProductDetail`、`getTicketPriceCalendar`）。
  - 注意：12306 服务原生工具名是 `get-tickets` 这类短横线格式，Spring AI 注册 `ToolCallback` 时会统一归一化为下划线，模式白名单必须按下划线名字配置。
- `chat/infrastructure/AgentMcpToolFilter`：把白名单交给 Spring AI 的 `McpToolFilter`，在工具发现阶段就丢弃无用工具，避免 schema 占用上下文。
- `chat/infrastructure/ToolCatalogAdapter`：
  - `availableToolNames()` = 白名单内 MCP 工具 +（DeepSeek Key 存在时的）`deepseek_web_search / deepseek_read_url` + china-travel-kit 的 8 个工具；
  - `bind(toolNames)` 只把交集包装成 `AgentTool`，统一做预算扣减、结果截断和 `tool_start/tool_end` 事件；
  - `ApplicationReadyEvent` 打印工具目录，便于确认两个 MCP 都连上了。
- `chat/application/ModeRouter`：从 Nacos 读取模式白名单，与 `availableToolNames()` 求交集；未知模式抛 `VALIDATION_ERROR`（400）。
- `chat/infrastructure/BaiduToolGuard`：只对 `map_*` 生效，`map_weather` 缺 `district_id/location` 时直接返回“请先 geocode”的文案，不发往百度（避免 40s 挂起）。

## 能力矩阵（服务端强制）

| 用户选择 | 工具 | thinking |
|---|---|---|
| 不选 | 无 | 关 |
| 深度思考 | 无 | 开 |
| 智能搜索 | web search/fetch（有 Key）+ 百度地点类 | 关 |
| 智能出行 | china-travel-kit 8 工具 + 百度天气/路线/路况 + 12306 4 工具 + RollingGo 酒店/门票 8 工具 | 关 |
| 多选 | 取并集 | 任一含深度思考即为开 |

## 验收

- 启动日志出现 `Tool catalog ready: 36 tools [...]`，其中包含 4 个 12306 工具与 `searchHotels` 等 8 个 RollingGo 工具；
- `modes=[]` 的请求不产生 `tool_start`；
- `modes=["BAD_MODE"]` 返回 400 ProblemDetail；
- `modes=["SMART_TRAVEL"]` 的 `meta.travelKitAvailable=true`；`SMART_SEARCH` 无 DeepSeek Key 时 `meta.searchFallback=true`；
- 询问“12 月 20 日广州南到长沙南的高铁”能触发 `get_tickets`，返回真实车次、余票与票价；
- 询问“长沙五一广场附近 500 元以内的酒店”能触发 `searchHotels` 并按酒店调用 `getHotelDetail`，返回真实房型与每晚价格；
- 询问“橘子洲 12 月 20 日门票”能触发 `searchTicketProducts` → `getTicketProductDetail` → `getTicketPriceCalendar`，返回真实票价与余量；
- 规划“长沙两日游”时，答案末尾出现「实时价格参考」，酒店与门票金额均来自 RollingGo 工具，未查到则标注“未获取到实时报价”；
- 表单填写出发城市“广州”、目的地“长沙”与日期后生成行程，会自动查询往返 `get_tickets`，推荐车次并给出二等座票价，预算按“往返车票 + 住宿 + 门票 + 餐饮/市内交通”拆分；
- 查询超过预售期的日期时，助手明确说明限制，不编造车次。

## 面试讲解要点

强调“前端状态不是安全边界”：工具裁剪发生在服务端，提示词按固定顺序叠加，客户端传工具名一律忽略。多 MCP 接入时用白名单而不是“全部暴露”，原因是工具 schema 会持续占用上下文，且模型选错工具的概率随工具数量上升。另一个考点是异构传输：12306 在 Spring AI 下用 SSE 才稳定（streamable-http 返回 405），RollingGo 需要 Bearer 头时属性配置不够用，只能下沉到编程式 `McpSyncClient`。
