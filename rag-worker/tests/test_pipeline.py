from types import SimpleNamespace

import pytest

from app.contracts import TaskMessage
from app.ingest.embed import EmbeddingError
from app.ingest.pipeline import IngestPipeline, PipelineError


class FakeStorage:
    def __init__(self, data: bytes = b"hello world") -> None:
        self.data = data
        self.uploads: dict[str, bytes] = {}
        self.deleted_prefixes: list[str] = []

    def download(self, object_key: str) -> bytes:
        return self.data

    def upload_bytes(self, object_key: str, data: bytes, content_type: str) -> None:
        self.uploads[object_key] = data

    def delete_prefix(self, prefix: str) -> None:
        self.deleted_prefixes.append(prefix)


class FakeDatabase:
    def __init__(self, written: bool = True) -> None:
        self.written = written
        self.chunks = None
        self.deleted: list[int] = []

    def replace_chunks(self, *, document_id, kb_id, user_id, chunks, embeddings, embed_model):
        self.chunks = chunks
        return self.written

    def delete_document(self, document_id: int) -> None:
        self.deleted.append(document_id)


class FakeEmbedder:
    model = "fake-embed"

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def configured(self) -> bool:
        return True

    def embed(self, texts):
        if self.fail:
            raise EmbeddingError("embedding down")
        return [[0.1, 0.2, 0.3] for _ in texts]

    def embed_query(self, text):
        return [0.1, 0.2, 0.3]


class FakeVlm:
    def describe(self, data: bytes, mime_type: str) -> str:
        return "图片描述"


def settings(**overrides):
    values = {
        "chunk_size": 800,
        "chunk_overlap": 100,
        "max_pdf_pages": 20,
        "max_images": 5,
        "max_image_bytes": 5 * 1024 * 1024,
        "max_images_total_bytes": 10 * 1024 * 1024,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def pipeline(storage=None, database=None, embedder=None, published=None):
    events = published if published is not None else []
    instance = IngestPipeline(
        settings(),
        storage or FakeStorage(),
        database or FakeDatabase(),
        embedder or FakeEmbedder(),
        FakeVlm(),
        events.append,
    )
    return instance, events


def task(file_ext: str = "txt", data: str = "北京故宫需要预约") -> TaskMessage:
    return TaskMessage(
        eventId="doc:1:task:0",
        documentId=1,
        kbId=2,
        userId="u1",
        objectKey=f"doc/1/source/a.{file_ext}",
        fileName=f"a.{file_ext}",
        fileExt=file_ext,
        attempt=0,
    )


def test_text_pipeline_emits_progress_and_ready():
    database = FakeDatabase()
    instance, events = pipeline(storage=FakeStorage("北京故宫需要预约".encode("utf-8")),
                                database=database)
    instance.process(task())
    types = [event["type"] for event in events]
    assert types == [
        "document.progress",
        "document.progress",
        "document.progress",
        "document.progress",
        "document.ready",
    ]
    ready = events[-1]
    assert ready["chunkCount"] == 1
    assert ready["imageCount"] == 0
    assert database.chunks[0]["content"].endswith("北京故宫需要预约")


def test_image_pipeline_uploads_asset_and_emits_images_event():
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (10, 10), "blue").save(buffer, format="PNG")
    storage = FakeStorage(buffer.getvalue())
    instance, events = pipeline(storage=storage)
    instance.process(task("png"))
    types = [event["type"] for event in events]
    assert "document.images" in types
    images_event = next(event for event in events if event["type"] == "document.images")
    assert len(images_event["images"]) == 1
    assert images_event["images"][0]["objectKey"] in storage.uploads
    assert events[-1]["type"] == "document.ready"
    assert events[-1]["imageCount"] == 1


def test_empty_document_fails_permanently():
    instance, events = pipeline(storage=FakeStorage(b""))
    with pytest.raises(PipelineError) as error:
        instance.process(task())
    assert error.value.code == "EMPTY_CONTENT"
    assert error.value.retryable is False
    assert [event["type"] for event in events].count("document.failed") == 0


def test_parse_error_is_permanent():
    instance, _ = pipeline(storage=FakeStorage(b"legacy"))
    with pytest.raises(PipelineError) as error:
        instance.process(task("doc"))
    assert error.value.code == "PARSE_FAILED"
    assert error.value.retryable is False


def test_embedding_failure_is_retryable():
    instance, _ = pipeline(embedder=FakeEmbedder(fail=True))
    with pytest.raises(PipelineError) as error:
        instance.process(task())
    assert error.value.code == "EMBEDDING_FAILED"
    assert error.value.retryable is True


def test_deleted_during_processing_skips_ready():
    instance, events = pipeline(database=FakeDatabase(written=False))
    instance.process(task())
    assert events[-1]["type"] == "document.progress"
    assert all(event["type"] != "document.ready" for event in events)


def test_delete_removes_prefix_and_emits_deleted():
    storage = FakeStorage()
    database = FakeDatabase()
    instance, events = pipeline(storage=storage, database=database)
    instance.delete(task())
    assert database.deleted == [1]
    assert storage.deleted_prefixes == ["doc/1/"]
    assert events[-1]["type"] == "document.deleted"
