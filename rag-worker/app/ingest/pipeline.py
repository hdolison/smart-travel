import logging
import time
import uuid
from typing import Callable

from ..config import Settings
from ..contracts import TaskMessage, event_payload
from ..db import Database
from ..storage import ObjectStore
from .chunker import chunk_blocks
from .embed import Embedder, EmbeddingError
from .images import VlmClient
from .models import ParseContext
from .parsers import parse_document

logger = logging.getLogger(__name__)

MIME_EXT = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
}


class PipelineError(Exception):
    def __init__(self, code: str, message: str, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class IngestPipeline:
    def __init__(
        self,
        settings: Settings,
        storage: ObjectStore,
        database: Database,
        embedder: Embedder,
        vlm: VlmClient,
        publish: Callable[[dict], None],
    ) -> None:
        self._settings = settings
        self._storage = storage
        self._db = database
        self._embedder = embedder
        self._vlm = vlm
        self._publish = publish

    def process(self, task: TaskMessage) -> None:
        started = time.monotonic()
        if not task.objectKey:
            raise PipelineError("MISSING_OBJECT", "缺少源文件对象", retryable=False)
        self._emit(task, "document.progress", "PARSING", "RUNNING", "开始解析", started)

        try:
            data = self._storage.download(task.objectKey)
        except Exception as exc:
            raise PipelineError("SOURCE_UNAVAILABLE", f"无法读取源文件：{exc}", retryable=True) from exc

        assets = _ImageCollector(task, self._storage, self._settings, self._vlm)
        context = ParseContext(
            add_image=assets.add,
            vlm_describe=self._describe,
            max_pdf_pages=self._settings.max_pdf_pages,
            max_images=self._settings.max_images,
            max_image_bytes=self._settings.max_image_bytes,
        )
        try:
            parsed = parse_document(data, task.fileExt, context, task.fileName)
        except PipelineError:
            raise
        except Exception as exc:
            raise PipelineError("PARSE_FAILED", f"解析失败：{exc}", retryable=False) from exc

        self._emit(task, "document.progress", "CHUNKING", "RUNNING", "开始切分", started)
        chunks = chunk_blocks(parsed.blocks, self._settings.chunk_size, self._settings.chunk_overlap)
        if not chunks:
            raise PipelineError("EMPTY_CONTENT", "文档没有可索引的文本或图片", retryable=False)

        self._emit(task, "document.progress", "EMBEDDING", "RUNNING",
                   f"向量化 {len(chunks)} 个片段", started)
        try:
            embeddings = self._embedder.embed([chunk["content"] for chunk in chunks])
        except EmbeddingError as exc:
            raise PipelineError("EMBEDDING_FAILED", str(exc), retryable=True) from exc

        self._emit(task, "document.progress", "INDEXING", "RUNNING", "写入向量库", started)
        try:
            written = self._db.replace_chunks(
                document_id=task.documentId,
                kb_id=task.kbId,
                user_id=task.userId,
                chunks=chunks,
                embeddings=embeddings,
                embed_model=self._embedder.model,
            )
        except Exception as exc:
            raise PipelineError("INDEX_FAILED", f"向量库写入失败：{exc}", retryable=True) from exc
        if not written:
            logger.info("Document %s was deleted during processing; skip ready event", task.documentId)
            return

        if assets.assets:
            self._emit(task, "document.images", "IMAGES", "OK", None, started,
                       images=assets.assets, critical=True)

        self._emit(
            task,
            "document.ready",
            "READY",
            "OK",
            "知识库文档已就绪",
            started,
            critical=True,
            pageCount=parsed.page_count,
            chunkCount=len(chunks),
            imageCount=len(assets.assets),
        )

    def delete(self, task: TaskMessage) -> None:
        self._db.delete_document(task.documentId)
        try:
            self._storage.delete_prefix(f"doc/{task.documentId}/")
        except Exception as exc:
            logger.warning("Unable to delete MinIO objects for %s: %s", task.documentId, exc)
        self._emit(
            task,
            "document.deleted",
            "DELETED",
            "OK",
            "知识库文档已删除",
            time.monotonic(),
            critical=True,
        )

    def _describe(self, data: bytes, mime_type: str) -> str:
        try:
            return self._vlm.describe(data, mime_type)
        except Exception as exc:
            logger.warning("VLM describe failed: %s", exc)
            return ""

    def _emit(self, task: TaskMessage, event_type: str, stage: str, status: str,
              message: str | None, started: float, critical: bool = False, **extra) -> None:
        payload = event_payload(
            task,
            event_type=event_type,
            stage=stage,
            status=status,
            message=message,
            attempt=task.attempt,
            duration_ms=int((time.monotonic() - started) * 1000),
            **extra,
        )
        try:
            self._publish(payload)
        except Exception as exc:
            logger.warning("Unable to publish event %s: %s", payload.get("eventId"), exc)
            if critical:
                raise PipelineError("EVENT_PUBLISH_FAILED", "进度事件发布失败", retryable=True) from exc


class _ImageCollector:
    def __init__(self, task: TaskMessage, storage: ObjectStore, settings: Settings,
                 vlm: VlmClient) -> None:
        self._task = task
        self._storage = storage
        self._settings = settings
        self._vlm = vlm
        self._total_bytes = 0
        self.assets: list[dict] = []

    def add(self, data: bytes, mime_type: str, page_no: int | None, figure_ref: str,
            caption: str) -> str:
        if len(self.assets) >= self._settings.max_images:
            return ""
        if self._total_bytes + len(data) > self._settings.max_images_total_bytes:
            logger.warning("Image budget exhausted for document %s", self._task.documentId)
            return ""
        ext = MIME_EXT.get(mime_type, "bin")
        key = f"doc/{self._task.documentId}/image/{uuid.uuid4().hex}.{ext}"
        try:
            self._storage.upload_bytes(key, data, mime_type)
        except Exception as exc:
            logger.warning("Unable to upload extracted image %s: %s", key, exc)
            return ""
        self._total_bytes += len(data)
        self.assets.append(
            {
                "objectKey": key,
                "figureRef": figure_ref,
                "pageNo": page_no,
                "mimeType": mime_type,
                "fileSize": len(data),
                "caption": (caption or "")[:500] or None,
            }
        )
        return key
