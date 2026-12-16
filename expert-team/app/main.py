import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from typing import Any, Callable

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from .auth import token_valid
from .config import Settings, get_settings
from .contracts import ExpertRequest
from .graph.build import TeamDependencies, execute_expert_stream
from .model import ModelProvider
from .registry import ToolRegistry
from .sse import QueueSink
from .tools.catalog import ToolCatalog, load_catalog
from .tools.compress import ToolResultCompressor
from .tools.guards import redact_text

log = logging.getLogger(__name__)


def build_streaming_response(settings: Settings, request: ExpertRequest,
                             catalog: ToolCatalog, model_provider: Any,
                             runner: Callable[..., Any]) -> StreamingResponse:
    sink = QueueSink()
    compressor = (ToolResultCompressor(settings, model_provider)
                  if settings.tool_compress_enabled else None)
    registry = ToolRegistry(settings, catalog.specs.values(), sink, compressor=compressor)
    deps = TeamDependencies(
        settings=settings,
        sink=sink,
        registry=registry,
        model_provider=model_provider,
    )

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

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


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


def create_app(settings: Settings | None = None, *,
               catalog: ToolCatalog | None = None,
               model_provider: Any | None = None,
               mcp_loader: Callable[..., Any] | None = None,
               runner: Callable[..., Any] | None = None) -> FastAPI:
    resolved = settings or get_settings()
    provider = model_provider if model_provider is not None else ModelProvider(resolved)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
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


app = create_app()
