# 第 7 章 MCP 客户端与助手子 Agent：SSE、Streamable HTTP、Bearer

## 目标

把不同来源的 MCP/REST 工具拆成六个工具集合两两不相交的助手（行程/车票/天气/酒店/门票/搜索）；理解三路 MCP 传输方式、白名单过滤、启动容错、统一工具注册表、预算、超时、地图参数守卫、SSRF 守卫与脱敏日志。

## 本课代码地图

| 位置 | 作用 |
|---|---|
| `expert-team/app/tools/names.py:1-60` | 六组工具名元组、`ALL_TRAVEL_TOOLS`、MCP 白名单与百度过滤规则 |
| `expert-team/app/experts/definitions.py:21-99` | `ExpertDef`、六位助手定义、`available_experts` 可用性判定 |
| `expert-team/app/tools/spec.py:15-24` | `ToolSpec`：名称、描述、schema、来源、调用函数、类别、超时、错误文案 |
| `expert-team/app/tools/mcp.py:27-58` | `build_connections`：train SSE、baidu/rollinggo Streamable HTTP 与鉴权头 |
| `expert-team/app/tools/mcp.py:61-109` | `canonical_name` 白名单规范名、`load_mcp_group` 3 次重试与过滤 |
| `expert-team/app/tools/mcp.py:112-166` | `load_mcp_tools` 并行加载三组；`specs_from_mcp` 转成 `ToolSpec` |
| `expert-team/app/tools/catalog.py:40-70` | `load_catalog` 汇总 REST 与 MCP 工具，单项失败不阻塞启动 |
| `expert-team/app/tools/deepseek.py:26-69` | `validate_url`：网页阅读 SSRF 防护 |
| `expert-team/app/tools/deepseek.py:79-205` | DeepSeek 搜索/阅读客户端与两个 `ToolSpec` |
| `expert-team/app/tools/guards.py:13-91` | 脱敏、截断、参数摘要、地图参数守卫、error JSON |
| `expert-team/app/registry.py:19-63` | 预算文案、`_Counter`、`ToolRegistry` 初始化与 `active_agent` ContextVar |
| `expert-team/app/registry.py:84-153` | `StructuredTool` 缓存与 `_invoke` 守卫/预算/超时/事件 |

## 工具来源与助手划分

```mermaid
flowchart LR
    subgraph SRC["工具来源（启动时加载，失败可缺席）"]
        CTK["china-travel-kit REST<br/>8 个行程工具"]
        TRN["train-mcp<br/>SSE 4 个"]
        BAI["百度地图 MCP<br/>Streamable HTTP 6 个"]
        ROL["RollingGo MCP<br/>Streamable HTTP 8 个"]
        DSK["DeepSeek REST<br/>搜索/阅读 2 个"]
    end
    subgraph ASST["六位助手（工具集两两不相交）"]
        IT["itinerary 行程助手"]
        TP["transport 车票助手"]
        MP["map 天气助手"]
        HT["hotel 酒店助手"]
        TK["ticket 门票助手"]
        SR["search 搜索助手"]
    end
    CTK --> IT
    TRN --> TP
    BAI --> MP
    ROL --> HT
    ROL --> TK
    DSK --> SR
    IT --> REG["ToolRegistry<br/>StructuredTool + 守卫 + 预算 + 超时"]
    TP --> REG
    MP --> REG
    HT --> REG
    TK --> REG
    SR --> REG
```

| 助手 | 展示标签 | 规范工具名（`names.py`） | 来源 / 传输 |
|---|---|---|---|
| `itinerary` | 行程助手 | `ITINERARY_TOOLS`（8 个，`names.py:1-10`）：`list_covered_cities`、`check_data_freshness`、`recommend_trip`、`search_spots`、`discover_areas`、`plan_itinerary`、`get_trip_preparation`、`get_emergency_help` | china-travel-kit REST（httpx，非 MCP） |
| `transport` | 车票助手 | `TRANSPORT_TOOLS`（4 个，`names.py:12-17`）：`get_station_code_of_citys`、`get_tickets`、`get_interline_tickets`、`get_train_route_stations` | train-mcp，MCP SSE |
| `map` | 天气助手 | `MAP_TOOLS`（6 个，`names.py:19-26`）：`map_geocode`、`map_weather`、`map_directions`、`map_directions_matrix`、`map_road_traffic`、`map_ip_location` | 百度地图，MCP Streamable HTTP |
| `hotel` | 酒店助手 | `HOTEL_TOOLS`（4 个，`names.py:28-33`）：`searchHotels`、`getHotelDetail`、`getHotelStaticInfo`、`getHotelSearchTags` | RollingGo，MCP Streamable HTTP + Bearer |
| `ticket` | 门票助手 | `TICKET_TOOLS`（4 个，`names.py:35-40`）：`searchTicketDestinations`、`searchTicketProducts`、`getTicketProductDetail`、`getTicketPriceCalendar` | RollingGo，MCP Streamable HTTP + Bearer |
| `search` | 搜索助手 | `SEARCH_TOOLS`（2 个，`names.py:42-45`）：`deepseek_web_search`、`deepseek_read_url` | DeepSeek REST；需 `search_enabled` 且两个工具都存在 |

- 助手标识保留 `expert_*` 作为内部协议 `pseudo_tool`（`expert_itinerary` 等），供前端展示、历史记录与测试识别；工具归属与提示词在 `expert-team/app/experts/definitions.py:32-82`。
- `available_experts`（`definitions.py:87-99`）：普通助手只需至少 1 个工具可用；`search` 还要求 `search_enabled=True` 且**两个** DeepSeek 工具都注册。
- 三路 MCP 与 REST 工具在 `expert-team/app/tools/catalog.py:40-70` 汇总、去重；MCP 加载抛异常只记 warning，不导致服务启动失败。

## 工具调用流水线

```mermaid
flowchart TD
    A["模型返回 tool_call"] --> B["StructuredTool 调用 ToolRegistry._invoke"]
    B --> C["emit tool_start<br/>含 agent 与脱敏 argsSummary"]
    C --> D{"map_* 地图参数守卫通过?"}
    D -->|否| X["返回 error JSON"]
    D -->|是| E{"类别预算足够?<br/>search 3 / fetch 3"}
    E -->|否| X
    E -->|是| F{"总预算 26 次足够?"}
    F -->|否| X
    F -->|是| G["按 spec 超时 asyncio.wait_for 调用上游"]
    G --> H{"上游成功?"}
    H -->|否| X
    H -->|是| I["ok=true<br/>redact_text + 截断 8000 字符"]
    I --> J["finally: emit tool_end"]
    X --> J
    J --> K["结果文本回喂模型（ToolMessage）"]
```

- `tool_start` 在守卫/预算判断**之前**发出，`tool_end` 在 `finally` 发出；因此即使因守卫、预算或超时失败，轨迹里也有成对的 `tool_start` / `tool_end`，`ok=false` 表示失败。
- 三层预算：`max_search_calls=3`、`max_fetch_calls=3`、`max_tool_calls=26`（默认值见 `expert-team/app/config.py:37-39`，由 `Settings` 传入 `ToolRegistry`），仅 `search` / `fetch` 类别分别消耗专用计数，其他工具只消耗总预算。
- 预算超限文案集中在 `registry.py:21-23`：`TOTAL_LIMIT_MESSAGE = "工具调用次数已达上限，请基于已有信息给出结论"`，搜索/阅读同理；都以 `{"error": ...}` JSON 返回，模型可据此收尾。

## 关键代码

### 1. MCP 连接、重试与白名单

代码位置：`expert-team/app/tools/mcp.py:27-58`

```python
def build_connections(settings: Settings) -> dict[str, dict[str, Any]]:
    connections: dict[str, dict[str, Any]] = {}
    train_url = settings.train_mcp_url.rstrip("/")
    if not train_url.endswith("/sse"):
        train_url = train_url + "/sse"
    connections["train"] = {
        "transport": "sse",
        "url": train_url,
        "timeout": settings.mcp_timeout_seconds,
        "sse_read_timeout": max(60.0, settings.mcp_timeout_seconds * 3),
    }
    ak = settings.baidu_map_ak.strip()
    if ak:
        endpoint = settings.baidu_mcp_url.rstrip("/") + "/mcp?ak=" + quote(ak, safe="")
        connections["baidu"] = {
            "transport": "streamable_http",
            "url": endpoint,
            "timeout": settings.mcp_timeout_seconds,
            "sse_read_timeout": settings.mcp_timeout_seconds,
        }
    token = settings.rollinggo_mcp_token.strip()
    if settings.rollinggo_mcp_enabled and token:
        endpoint = (settings.rollinggo_mcp_url.rstrip("/") + "/"
                    + settings.rollinggo_mcp_endpoint.lstrip("/"))
        connections["rollinggo"] = {
            "transport": "streamable_http",
            "url": endpoint,
            "headers": {"Authorization": f"Bearer {token}"},
            "timeout": settings.mcp_timeout_seconds,
            "sse_read_timeout": settings.mcp_timeout_seconds,
        }
    return connections
```

代码位置：`expert-team/app/tools/mcp.py:72-109`

```python
async def load_mcp_group(group: str, settings: Settings,
                         client_factory: Callable[[dict[str, Any]], Any] | None = None
                         ) -> dict[str, BaseTool]:
    connections = build_connections(settings)
    connection = connections.get(group)
    if connection is None:
        return {}
    if client_factory is None:
        from langchain_mcp_adapters.client import MultiServerMCPClient
        client_factory = lambda conns: MultiServerMCPClient(conns)  # noqa: E731
    raw_tools: list[BaseTool] | None = None
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            client = client_factory({group: connection})
            raw_tools = await asyncio.wait_for(
                client.get_tools(server_name=group),
                timeout=settings.mcp_timeout_seconds,
            )
            break
        except Exception as exc:  # noqa: BLE001 - retry transient MCP startup failures
            last_exc = exc
            if attempt < 2:
                await asyncio.sleep(0.8 * (attempt + 1))
    if raw_tools is None:
        log.warning("MCP group %s unavailable: %s", group,
                    type(last_exc).__name__ if last_exc else "unknown")
        return {}
    loaded: dict[str, BaseTool] = {}
    for tool in raw_tools or []:
        raw_name = getattr(tool, "name", "")
        canonical = canonical_name(group, raw_name)
        if canonical is None or canonical in loaded:
            continue
        loaded[canonical] = tool
    if not loaded:
        log.warning("MCP group %s exposed no allowed tools", group)
    return loaded
```

- `train`：SSE `{TRAIN_MCP_URL}/sse`，默认 `http://train-mcp:8080/sse`；`baidu`：Streamable HTTP `{BAIDU_MCP_URL}/mcp?ak=...`，未配 AK 则整组不建连；`rollinggo`：Streamable HTTP `{ROLLINGGO_MCP_URL}/{ROLLINGGO_MCP_ENDPOINT}` + `Authorization: Bearer <token>`，仅在 `ROLLINGGO_MCP_ENABLED=true` 且有 token 时启用。
- 连接失败重试 3 次（间隔 0.8s、1.6s），仍失败则返回空字典并只记录 `MCP group <name> unavailable: <ExceptionType>`，**不打印 URL 或 headers**；对应助手不注册、`/health` 组件为 false，不影响其他助手。
- `canonical_name`（`mcp.py:61-69`）：`train` 把 `-` 换成 `_` 后查 `TRAIN_ALLOWED`；`baidu` 由 `is_baidu_allowed`（`names.py:59-60`）只接受 `map_` 前缀且排除 `map_poi_extract`；`rollinggo` 只接受酒店+门票 8 个白名单。
- `load_mcp_tools`（`mcp.py:112-119`）用 `asyncio.gather` 并行加载三组；`specs_from_mcp`（`mcp.py:147-166`）给每组规格设置超时与统一中文错误文案。

### 2. 六位助手的工具集合

代码位置：`expert-team/app/tools/names.py:1-60`

```python
ITINERARY_TOOLS = (
    "list_covered_cities", "check_data_freshness", "recommend_trip", "search_spots",
    "discover_areas", "plan_itinerary", "get_trip_preparation", "get_emergency_help",
)

TRANSPORT_TOOLS = (
    "get_station_code_of_citys", "get_tickets",
    "get_interline_tickets", "get_train_route_stations",
)

MAP_TOOLS = (
    "map_geocode", "map_weather", "map_directions",
    "map_directions_matrix", "map_road_traffic", "map_ip_location",
)

HOTEL_TOOLS = ("searchHotels", "getHotelDetail", "getHotelStaticInfo", "getHotelSearchTags")
TICKET_TOOLS = (
    "searchTicketDestinations", "searchTicketProducts",
    "getTicketProductDetail", "getTicketPriceCalendar",
)
SEARCH_TOOLS = ("deepseek_web_search", "deepseek_read_url")
```

> 上述为便于阅读合并了换行，原始元组逐项换行见 `names.py:1-45`。

- `ALL_TRAVEL_TOOLS = ITINERARY_TOOLS + TRANSPORT_TOOLS + MAP_TOOLS + HOTEL_TOOLS + TICKET_TOOLS`（共 26 个）；`TRAIN_ALLOWED`、`ROLLINGGO_ALLOWED` 由这些元组生成。
- `tests/test_registry.py:15` 断言六组工具集合两两不相交且集合完整，保证每个工具只属于一个助手，工具轨迹可按 `agent` 稳定归属。

### 3. 注册表、预算、ContextVar 与 `_invoke`

代码位置：`expert-team/app/registry.py:33-63`

```python
@dataclass
class _Counter:
    limit: int
    used: int = 0

    def try_acquire(self) -> bool:
        if self.used >= max(0, self.limit):
            return False
        self.used += 1
        return True


class ToolRegistry:
    def __init__(self, settings: Settings, specs: Iterable[ToolSpec], sink: EventSink) -> None:
        self._settings = settings
        self._sink = sink
        self._specs = {spec.name: spec for spec in specs}
        self._total = _Counter(settings.max_tool_calls)
        self._search = _Counter(settings.max_search_calls)
        self._fetch = _Counter(settings.max_fetch_calls)
        self._lc_tools: dict[str, BaseTool] = {}
        self._active_agent: contextvars.ContextVar[str | None] = contextvars.ContextVar(
            f"active_agent_{id(self)}", default=None)

    @contextmanager
    def active_agent(self, expert_id: str):
        token = self._active_agent.set(expert_id)
        try:
            yield
        finally:
            self._active_agent.reset(token)
```

代码位置：`expert-team/app/registry.py:108-153`

```python
    async def _invoke(self, spec: ToolSpec, args: dict[str, Any]) -> str:
        agent = self._active_agent.get()
        start_payload: dict[str, Any] = {"tool": spec.name, "argsSummary": summarize_args(args)}
        if agent:
            start_payload["agent"] = agent
        self._sink.emit("tool_start", start_payload)
        started = time.monotonic()
        ok = False
        try:
            if spec.name.startswith("map_"):
                guard_error = validate_map_tool(spec.name, args)
                if guard_error is not None:
                    return error_json(guard_error)
            if spec.category == "search":
                if not self._search.try_acquire():
                    return error_json(SEARCH_LIMIT_MESSAGE)
            elif spec.category == "fetch":
                if not self._fetch.try_acquire():
                    return error_json(FETCH_LIMIT_MESSAGE)
            if not self._total.try_acquire():
                return error_json(TOTAL_LIMIT_MESSAGE)
            timeout = spec.timeout_seconds
            if timeout is None:
                timeout = (self._settings.mcp_timeout_seconds
                           if spec.source in MCP_SOURCES
                           else self._settings.http_timeout_seconds)
            result = await asyncio.wait_for(spec.call(args), timeout=timeout)
            ok = True
            text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
            return truncate_result(redact_text(text), self._settings.tool_result_max_chars)
        except ToolInputError as exc:
            return error_json(str(exc))
        except ToolUpstreamError as exc:
            return error_json(exc.message or spec.error_message or "工具暂时不可用，请说明限制")
        except asyncio.TimeoutError:
            label = SOURCE_LABELS.get(spec.source, spec.source)
            return error_json(f"{label}工具调用超时，请说明限制或改用其他方式")
        except Exception as exc:
            log.warning("tool %s failed: %s", spec.name, type(exc).__name__)
            return error_json(spec.error_message or "工具调用失败，请说明限制")
        finally:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            end_payload: dict[str, Any] = {"tool": spec.name, "ok": ok, "ms": elapsed_ms}
            if agent:
                end_payload["agent"] = agent
            self._sink.emit("tool_end", end_payload)
```

- `build_tools`（`registry.py:84-95`）按工具名懒创建并缓存 `StructuredTool`；`_make_tool`（`97-106`）把 `spec.call` 包成 `coroutine`，模型拿到的工具 schema 来自 `spec.schema`。
- `active_agent` 用 `ContextVar` 而非实例属性：**并发执行多位助手时，每个 `asyncio.Task` 拥有独立上下文副本**，工具事件里的 `agent` 不会互相覆盖。使用位置在 `expert-team/app/graph/build.py:250` 的 `with self._registry.active_agent(expert_id):`。
- 成功结果统一走 `redact_text` 去敏 + `truncate_result` 截断到 `tool_result_max_chars`（默认 8000）；异常按类型转换为中文错误 JSON，回喂模型让它说明限制或换工具。

```mermaid
sequenceDiagram
    participant S as run_experts 调度器
    participant A1 as Task 天气助手
    participant A2 as Task 车票助手
    participant R as ToolRegistry
    S->>A1: create_task(_run_single_expert map)
    S->>A2: create_task(_run_single_expert transport)
    A1->>A1: active_agent("map")
    A2->>A2: active_agent("transport")
    A1->>R: tool.ainvoke(map_weather)
    R-->>A1: tool_start/tool_end agent=map
    A2->>R: tool.ainvoke(get_tickets)
    R-->>A2: tool_start/tool_end agent=transport
    Note over A1,A2: 从 ContextVar 取当前 agent<br/>不同 Task 互不干扰
```

### 4. 地图守卫、脱敏与 SSRF 防护

代码位置：`expert-team/app/tools/guards.py:68-87`

```python
def validate_map_tool(tool_name: str, args: Any) -> str | None:
    parsed, error = parse_args(args)
    if error is not None:
        return error
    assert parsed is not None
    if tool_name == "map_weather":
        district = parsed.get("district_id")
        location = parsed.get("location")
        has_district = district is not None and str(district).strip() != ""
        has_location = location is not None and str(location).strip() != ""
        if not has_district and not has_location:
            return "map_weather 需要 6 位 district_id 或 location=经度,纬度；请先调用 map_geocode 获取坐标"
    if tool_name == "map_road_traffic" and parsed.get("model") is None:
        return "map_road_traffic 需要 model=road|bound|polygon|around"
    if tool_name == "map_directions":
        if not parsed.get("origin") or not parsed.get("destination"):
            return "map_directions 需要 origin 与 destination"
    if tool_name == "map_search_places" and not parsed.get("query"):
        return "map_search_places 需要 query"
    return None
```

- 守卫失败直接返回 `{"error": ...}`，不发起上游请求，节省时间与预算；这是 Java 侧 `BaiduToolGuard` 的 Python 复刻。
- `redact_text`（`guards.py:5-19`）清理 `Bearer ...`、`ak=`/`api_key=`/`token=`/`secret=`/`password=` 等键值；`summarize_args`（`39-49`）在写入 `tool_start.argsSummary` 前先压缩空白、脱敏并截断到 200 字符。
- `truncate_result`（`22-28`）超过上限时追加 `\n...[truncated by expert-team]`，防止长网页/长 JSON 撑爆模型上下文。
- DeepSeek 阅读工具 `deepseek_read_url` 在请求前调用 `validate_url`（`expert-team/app/tools/deepseek.py:26-69`）：只允许 `http/https`，拒绝带用户名密码的 URL、`localhost`、回环/链路本地/私网/保留/多播/非全局 IP，解析结果任一地址不安全就拒绝；正文超过 `MAX_CONTENT_CHARS=8000` 再次截断（`deepseek.py:142-160`）。
- DeepSeek 搜索参数在 `deepseek.py:110-140` 校验并 clamp `count` 到 1~10，结果只映射 `title/url/snippet/summary/date/authority`；两个 `ToolSpec` 在 `deepseek.py:183-205`，未配置 key 或 `SEARCH_PROVIDER` 非 `deepseek` 时返回空规格（`configured` 见 `deepseek.py:91-93`）。

## 验收

```bash
cd expert-team
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q tests/test_registry.py tests/test_guards.py tests/test_prompts.py
```

- `tests/test_registry.py:15-175`：六位助手工具两两不相交且完整；第 27 次调用被拒且不触发后端；搜索 3 次 + 阅读 3 次预算相互独立；完整行程不可用助手会写入汇总提示；RollingGo 禁用时 `available_experts` 剔除 `hotel/ticket`；搜索需 `search_enabled` 且两个工具齐全；MCP 启动瞬时失败会自动重试。
- `tests/test_guards.py:18-107`：地图参数守卫、截断标记、脱敏（Key/Bearer）、参数摘要、SSRF 不安全 URL 拒绝、DeepSeek 端点映射。
- 容器 `/health`：RollingGo 启用时 `hotel=true, ticket=true`；禁用时两者 false 且服务仍正常启动。

## 面试讲解要点

讲“多来源工具怎么工程化接入”：每个来源一种传输/鉴权（SSE、Streamable HTTP、Bearer、内部 REST），统一规范名、白名单、守卫、预算、超时、截断与脱敏；**启动容错**（重试后缺席助手）优于整体崩溃。多助手并发时靠**工具集合两两不相交 + `ContextVar` 标注 `agent`** 保证 SSE 轨迹可配对；网页抓取做 SSRF 防护，日志与事件做脱敏，都是生产防泄漏和防上下文爆炸的关键。招聘方常追问 SSE 与 Streamable HTTP 区别、为什么结果要截断、为什么用 `ContextVar` 而不是实例字段——答案分别是“长连接服务端推送 vs 可流式的 HTTP POST”、“防止上下文溢出与成本失控”、“并发子任务需要任务级上下文隔离”。
