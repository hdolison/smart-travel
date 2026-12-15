import logging
import time

import httpx

from .config import Settings

logger = logging.getLogger(__name__)


class RerankError(RuntimeError):
    pass


class Reranker:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.Client(
            base_url=settings.siliconflow_base_url.rstrip("/"),
            timeout=settings.http_timeout_seconds,
            headers={"Authorization": f"Bearer {settings.siliconflow_api_key}"},
        )

    @property
    def model(self) -> str:
        return self._settings.rerank_model

    def enabled(self) -> bool:
        return self._settings.rerank_enabled

    def configured(self) -> bool:
        return bool(self._settings.siliconflow_api_key)

    def rerank(self, query: str, documents: list[str]) -> list[float]:
        if not documents:
            return []
        if not self.configured():
            raise RerankError("SILICONFLOW_API_KEY 未配置")
        payload = {
            "model": self._settings.rerank_model,
            "query": query,
            "documents": documents,
            "top_n": len(documents),
            "return_documents": False,
        }
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = self._client.post("/v1/rerank", json=payload)
                response.raise_for_status()
                results = response.json().get("results", [])
                scores = [0.0] * len(documents)
                for item in results:
                    index = int(item.get("index", -1))
                    if 0 <= index < len(scores):
                        scores[index] = float(item.get("relevance_score", 0.0))
                return scores
            except Exception as exc:
                last_error = exc
                logger.warning("Rerank batch failed (attempt %s): %s", attempt + 1, exc)
                if attempt < 2:
                    time.sleep(1.5 * (2 ** attempt))
        raise RerankError(str(last_error))
