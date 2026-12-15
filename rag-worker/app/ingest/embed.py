import logging
import math
import time
from typing import Iterable

import httpx

from ..config import Settings

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    pass


class Embedder:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.Client(
            base_url=settings.siliconflow_base_url.rstrip("/"),
            timeout=settings.http_timeout_seconds,
            headers={"Authorization": f"Bearer {settings.siliconflow_api_key}"},
        )

    @property
    def model(self) -> str:
        return self._settings.embed_model

    def configured(self) -> bool:
        return bool(self._settings.siliconflow_api_key)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if not self.configured():
            raise EmbeddingError("SILICONFLOW_API_KEY 未配置")
        vectors: list[list[float]] = []
        batch_size = max(1, self._settings.embed_batch_size)
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            vectors.extend(self._embed_batch(batch))
        if len(vectors) != len(texts):
            raise EmbeddingError("Embedding 返回数量不匹配")
        return [normalize(vector) for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed([text])[0]

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        payload = {
            "model": self._settings.embed_model,
            "input": batch,
            "encoding_format": "float",
        }
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self._client.post("/v1/embeddings", json=payload)
                response.raise_for_status()
                data = response.json().get("data", [])
                ordered = sorted(data, key=lambda item: item.get("index", 0))
                if len(ordered) != len(batch):
                    raise EmbeddingError("Embedding 返回数量不匹配")
                return [list(map(float, item["embedding"])) for item in ordered]
            except Exception as exc:
                last_error = exc
                logger.warning("Embedding batch failed (attempt %s): %s", attempt + 1, exc)
                if attempt < 2:
                    time.sleep(1.5 * (2 ** attempt))
        raise EmbeddingError(str(last_error))


def normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm <= 0:
        return vector
    return [value / norm for value in vector]
