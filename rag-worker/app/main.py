import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse

from .config import Settings, get_settings
from .contracts import RecallRequest, RecallResponse
from .db import Database
from .ingest.embed import Embedder
from .ingest.images import VlmClient
from .ingest.pipeline import IngestPipeline
from .mq import RabbitConsumer
from .observability import configure_logging, settings_summary
from .rerank import Reranker
from .retrieval import Retrieval, RetrievalUnavailable
from .storage import ObjectStore

logger = logging.getLogger(__name__)


class Worker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = ObjectStore(settings)
        self.database = Database(settings)
        self.embedder = Embedder(settings)
        self.reranker = Reranker(settings)
        self.vlm = VlmClient(settings)
        self.consumer = RabbitConsumer(settings)
        self.pipeline = IngestPipeline(
            settings,
            self.storage,
            self.database,
            self.embedder,
            self.vlm,
            self.consumer.publish_event,
        )
        self.retrieval = Retrieval(settings, self.database, self.embedder, self.reranker)
        self.consumer.bind(self.pipeline)

    def start(self) -> None:
        configure_logging()
        logger.info("Starting rag-worker %s", settings_summary())
        self.database.open()
        self.database.init_schema()
        try:
            self.storage.ensure_bucket()
        except Exception as exc:
            logger.warning("Unable to ensure MinIO bucket: %s", exc)
        self.consumer.start()

    def stop(self) -> None:
        self.consumer.stop()
        self.database.close()

    def components(self) -> dict[str, bool]:
        embedding_ready = self.embedder.configured()
        vlm_ready = (not self.settings.vlm_enabled) or embedding_ready
        rerank_ready = (not self.settings.rerank_enabled) or embedding_ready
        return {
            "database": self.database.healthy(),
            "storage": self.storage.healthy(),
            "rabbitmq": self.consumer.connected,
            "embedding": embedding_ready,
            "rerank": bool(rerank_ready),
            "vlm": bool(vlm_ready),
        }


def create_app() -> FastAPI:
    settings = get_settings()
    worker = Worker(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        worker.start()
        try:
            yield
        finally:
            worker.stop()

    app = FastAPI(title="smart-travel-rag-worker", lifespan=lifespan)

    @app.get("/health")
    def health() -> JSONResponse:
        components = worker.components()
        healthy = all(components.values())
        return JSONResponse(
            status_code=200 if healthy else 503,
            content={"status": "ok" if healthy else "degraded", "components": components},
        )

    @app.get("/ready")
    def ready() -> JSONResponse:
        components = worker.components()
        ready_state = components["database"] and components["storage"] and components["rabbitmq"]
        return JSONResponse(
            status_code=200 if ready_state else 503,
            content={"status": "ready" if ready_state else "not-ready", "components": components},
        )

    @app.post("/internal/recall", response_model=RecallResponse)
    def recall(request: RecallRequest, x_internal_token: str = Header(default="")) -> RecallResponse:
        if not hmac.compare_digest(x_internal_token, settings.internal_token):
            raise HTTPException(status_code=401, detail="invalid internal token")
        try:
            hits, degraded = worker.retrieval.recall(
                user_id=request.userId,
                kb_id=request.kbId,
                query=request.query,
                top_k=request.topK,
            )
        except RetrievalUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return RecallResponse(hits=hits, degraded=degraded)

    return app


app = create_app()
