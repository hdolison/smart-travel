# 第 3 章 FastAPI 对照 Spring MVC：路由、校验、依赖、异常

## 目标

把 `@RestController` 经验迁移到 FastAPI：路由装饰器、Pydantic 替代 `@Valid`、状态码与错误返回、显式依赖注入替代 Spring 容器，并理解本项目的鉴权与健康检查边界。

## 本课代码地图

| 位置 | 作用 |
|---|---|
| `expert-team/app/main.py:23-71` | `build_streaming_response`：组装 `QueueSink`、`ToolRegistry`、后台图任务与 SSE 响应 |
| `expert-team/app/main.py:74-103` | 路由：`/health`、`/ready`、`/internal/expert/stream` |
| `expert-team/app/main.py:106-138` | `create_app` 工厂、`lifespan`、测试注入点与模块级 `app` |
| `expert-team/app/contracts.py:7-56` | `HistoryMessage`、`TripPlan`、`ExpertRequest`、`DispatchTask`、`DispatchPlan` |
| `expert-team/app/contracts.py:69-95` | `UsageTracker`：多节点 token 累计与 `API`/`ESTIMATE` 快照 |
| `expert-team/app/auth.py:4-7` | 内部 token 常量时间比较，空值一律拒绝 |
| `expert-team/app/tools/catalog.py:19-37` | `/health` 与 `/ready` 的组件判定标准 |

## 整体结构

```mermaid
flowchart LR
    J["Java PythonExpertTeamAdapter"] -->|"POST /internal/expert/stream<br/>X-Internal-Token"| R["FastAPI 路由层"]
    R --> V["Pydantic 反序列化与校验<br/>ExpertRequest"]
    R --> A["token_valid 鉴权"]
    V --> B["build_streaming_response"]
    A --> B
    B --> S["QueueSink + StreamingResponse"]
    B --> G["LangGraph 管家图"]
    G --> E["六位助手与工具"]
    S -->|"text/event-stream"| J
```

```mermaid
flowchart TB
    APP["create_app(settings, catalog, model_provider, mcp_loader, runner)"]
    LIFE["lifespan<br/>日志降噪 + 加载 ToolCatalog"]
    STATE["app.state<br/>settings / catalog / model_provider"]
    ROUTES["_install_routes<br/>/health /ready /internal/expert/stream"]
    RUNNER["runner 默认 execute_expert_stream<br/>测试可注入 Fake"]
    APP --> LIFE --> STATE
    APP --> ROUTES --> STATE
    ROUTES --> RUNNER
```

- 与 Spring 的 `@RestController` + `@Autowired` 不同，FastAPI 侧用**工厂函数 + 显式参数**组织组合根；`catalog`、`model_provider`、`mcp_loader`、`runner` 都可从外部注入，测试不需要启动容器。
- 同一条请求链路中，Pydantic 和鉴权都在返回 `StreamingResponse` **之前**完成；只有两者都通过才会创建队列和后台图任务。

## 请求生命周期

```mermaid
sequenceDiagram
    participant J as Java 后端
    participant F as FastAPI 路由
    participant P as Pydantic
    participant T as token_valid
    participant B as build_streaming_response
    J->>F: POST /internal/expert/stream
    F->>P: 解析并校验 ExpertRequest
    alt 字段类型错误或非法 JSON
        P-->>J: 422 校验失败
    else 校验通过
        F->>T: 校验 X-Internal-Token
        alt token 为空或不匹配
            T-->>J: 401 invalid internal token
        else token 通过
            F->>B: 构造队列、工具注册表与后台任务
            B-->>J: 200 text/event-stream
        end
    end
```

## 关键代码

### 1. 路由、健康检查与内部流接口

代码位置：`expert-team/app/main.py:74-103`

```python
def _install_routes(app: FastAPI, settings: Settings, runner: Callable[..., Any]) -> None:
    @app.get("/health")
    async def health(request: Request) -> JSONResponse:
        state = request.app.state
        components = state.catalog.components(state.model_provider.configured)
        ok = components["model"]
        return JSONResponse(
            status_code=200 if ok else 503,
            content={"status": "ok" if ok else "unavailable", "components": components},
        )

    @app.get("/ready")
    async def ready(request: Request) -> JSONResponse:
        state = request.app.state
        is_ready = state.catalog.ready(state.model_provider.configured)
        return JSONResponse(
            status_code=200 if is_ready else 503,
            content={
                "status": "ready" if is_ready else "not_ready",
                "components": state.catalog.components(state.model_provider.configured),
            },
        )

    @app.post("/internal/expert/stream")
    async def expert_stream(request: ExpertRequest, raw_request: Request,
                            x_internal_token: str = Header(default="")) -> StreamingResponse:
        if not token_valid(x_internal_token, settings.internal_token):
            raise HTTPException(status_code=401, detail="invalid internal token")
        state = raw_request.app.state
        return build_streaming_response(settings, request, state.catalog, state.model_provider, runner)
```

- `/health` 只要求模型已配置；`/ready` 要求模型 + 至少一个旅行助手可用（判定见 `expert-team/app/tools/catalog.py:19-37`）。
- 健康检查响应只暴露布尔组件，不返回 API Key、上游地址或内部 token。
- `expert_stream` 只做鉴权与转交，真正的流式结构在 `build_streaming_response`（`expert-team/app/main.py:23-71`）。

### 2. 请求契约：camelCase 与 snake_case 双兼容

代码位置：`expert-team/app/contracts.py:27-40`

```python
class ExpertRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    request_id: str = Field(default="", alias="requestId")
    trace_id: str = Field(default="", alias="traceId")
    user_id: str = Field(default="", alias="userId")
    model: str = ""
    thinking: bool = False
    search_enabled: bool = Field(default=False, alias="searchEnabled")
    system_prompt: str = Field(default="", alias="systemPrompt")
    user_message: str = Field(default="", alias="userMessage")
    trip: TripPlan | None = None
    history: list[HistoryMessage] = Field(default_factory=list)
    deadline_seconds: int = Field(default=170, alias="deadlineSeconds")
```

- `TripPlan`（`contracts.py:14-24`）同样通过 `departureCity/startDate/endDate` 别名映射到 Python 内部的 `snake_case`。
- `populate_by_name=True` 允许字段名和别名双端传；`extra="ignore"` 让上游新增字段不会导致服务端 422。
- 规划器输出模型 `DispatchTask`（`contracts.py:43-48`）使用 `dependsOn` 别名，对应第 8 章的依赖调度。

### 3. 认证：Fail-Closed

代码位置：`expert-team/app/auth.py:4-7`

```python
def token_valid(provided: str | None, expected: str) -> bool:
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
```

- 服务端 `EXPERT_INTERNAL_TOKEN` 未配置或请求头为空时，一律返回 401；不会因为配置遗漏而变成开放接口。
- 使用 `hmac.compare_digest` 做常量时间比较，避免简单 `==` 的时序差异。

### 4. 组合根与生命周期

代码位置：`expert-team/app/main.py:106-138`

```python
def create_app(settings: Settings | None = None, *,
               catalog: ToolCatalog | None = None,
               model_provider: Any | None = None,
               mcp_loader: Callable[..., Any] | None = None,
               runner: Callable[..., Any] | None = None) -> FastAPI:
    resolved = settings or get_settings()
    provider = model_provider if model_provider is not None else ModelProvider(resolved)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpx2").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        loaded = catalog
        if loaded is None:
            loaded = await load_catalog(resolved, mcp_loader=mcp_loader)
        application.state.settings = resolved
        application.state.catalog = loaded
        application.state.model_provider = provider
        components = loaded.components(getattr(provider, "configured", False))
        log.info("expert-team started: components=%s", components)
        yield

    application = FastAPI(title="smart-travel-expert-team", version="1.0.0", lifespan=lifespan)
    _install_routes(application, resolved, runner or execute_expert_stream)
    return application
```

- `lifespan` 对应 Spring 的 `@PostConstruct` / `ApplicationRunner`：启动时加载工具目录、把 `httpx`/`httpcore` 日志调成 `WARNING`，避免上游 URL 里的 `ak=` 进入 INFO 日志。
- 模块级 `app = create_app()` 供 `uvicorn app.main:app` 使用；测试则调用 `create_app(...)` 注入 Fake。

## 与 Spring MVC / Java 的对照

| FastAPI / Python | Spring MVC / Java 近似物 | 本项目注意点 |
|---|---|---|
| `@app.get("/health")` | `@GetMapping` + `@RestController` | 返回 `JSONResponse` 可显式控制 200/503 |
| `ExpertRequest(BaseModel)` | `@RequestBody @Valid` DTO | 校验失败 FastAPI 默认返回 **422** |
| `Header(default="")` | `@RequestHeader` | 请求头名大小写不敏感，映射 `X-Internal-Token` |
| `HTTPException(401)` / `JSONResponse` | `ResponseStatusException` / `ResponseEntity` | 401 鉴权失败、503 组件不可用 |
| `create_app` 显式传参 | Spring 容器注入 | 测试可用 Fake 替换 `runner`、`catalog`、`model_provider` |
| `lifespan` | `@PostConstruct` / `ApplicationRunner` | 启动加载 MCP/REST 工具并记录组件矩阵 |
| `ModeRouter.resolve` 抛 `DomainException` | Java 全局异常处理器 | 模式互斥冲突返回 400（第 9 章） |

- 状态码速记：**422** = 请求体字段校验失败；**401** = 内部 token 缺失或错误；**503** = `/health` 模型未配置或 `/ready` 无可用助手，Java 侧转为 `EXPERT_TEAM_UNAVAILABLE` 对外 503；**400** = Java 侧模式互斥等业务校验错误。
- FastAPI 的类型注解同时驱动请求校验和 OpenAPI 文档；但配置、健康检查、鉴权、资源清理仍需自己显式写出来。

## 验收

```bash
cd expert-team
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q tests/test_auth.py tests/test_contracts.py tests/test_stream_route.py
curl -i -X POST http://127.0.0.1:8001/internal/expert/stream -H 'Content-Type: application/json' -d '{}'
```

- 覆盖点：空 token 必拒、camelCase 请求体解析、`/health` 与 `/ready` 状态码。
- 无 token 的 curl 应返回 401；配置 `EXPERT_INTERNAL_TOKEN` 后缺 token / 错 token 仍为 401。
- 能说明 422 / 401 / 503 / 400 各自边界，并对照 Java `ModeRouter` 互斥校验与 `GlobalExceptionHandler`。

## 面试讲解要点

FastAPI 的优势是“类型注解即契约”：请求模型、校验、依赖注入与 OpenAPI 文档同源；相比 Spring 注解 + 反射更直接，但组合根、配置、健康检查、鉴权必须显式编写。安全上强调内部接口的 Fail-Closed 与常量时间比较，健康检查只返回布尔组件；工程上强调工厂函数让集成测试可替换外部依赖，而不需要启动整套容器。
