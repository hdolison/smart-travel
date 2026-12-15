import logging

from .config import Settings
from .contracts import RecallHit
from .db import Database
from .ingest.embed import Embedder, EmbeddingError
from .rerank import Reranker, RerankError

logger = logging.getLogger(__name__)


class RetrievalUnavailable(RuntimeError):
    pass


class Retrieval:
    def __init__(self, settings: Settings, database: Database, embedder: Embedder,
                 reranker: Reranker | None = None) -> None:
        self._settings = settings
        self._db = database
        self._embedder = embedder
        self._reranker = reranker

    def _rerank_active(self) -> bool:
        reranker = self._reranker
        return bool(reranker and reranker.enabled() and reranker.configured())

    def recall(self, *, user_id: str, kb_id: int, query: str, top_k: int) -> tuple[list[RecallHit], bool]:
        limit = max(1, min(top_k or self._settings.recall_top_k, 20))
        candidate_limit = limit
        if self._rerank_active():
            candidate_k = int(getattr(self._settings, "rerank_candidate_k", 20))
            candidate_limit = min(50, max(limit, candidate_k))
        degraded = False
        embedding: list[float] | None = None
        if self._embedder.configured():
            try:
                embedding = self._embedder.embed_query(query)
            except EmbeddingError as exc:
                logger.warning("Query embedding failed, falling back to BM25: %s", exc)
                degraded = True
        else:
            degraded = True

        if embedding is None and not self._db.bm25_ready:
            raise RetrievalUnavailable("向量与 BM25 检索均不可用")

        try:
            rows, fallback = self._db.hybrid_search(
                user_id=user_id,
                kb_id=kb_id,
                query=query,
                embedding=embedding,
                limit=candidate_limit,
                bm25_limit=self._settings.bm25_top_k,
                vector_limit=self._settings.vector_top_k,
                rrf_k=self._settings.rrf_k,
            )
        except Exception as exc:
            raise RetrievalUnavailable(f"知识库检索失败：{exc}") from exc

        hits = [
            RecallHit(
                chunkId=int(row["chunkId"]),
                documentId=int(row["documentId"]),
                chunkType=str(row["chunkType"]),
                titlePath=row.get("titlePath"),
                pageNo=row.get("pageNo"),
                content=str(row["content"]),
                imageKeys=list(row.get("imageKeys") or []),
                bm25Rank=row.get("bm25Rank"),
                vectorRank=row.get("vectorRank"),
                fusionScore=float(row.get("fusionScore") or 0),
            )
            for row in rows
        ]
        if self._rerank_active() and hits:
            try:
                scores = self._reranker.rerank(query, [hit.content for hit in hits])
                ranked = sorted(zip(hits, scores), key=lambda item: item[1], reverse=True)
                threshold = float(getattr(self._settings, "rerank_min_score", 0.3))
                kept = max(1, min(int(getattr(self._settings, "rerank_top_n", 5)), limit))
                hits = [
                    hit.model_copy(update={"rerankScore": score})
                    for hit, score in ranked
                    if score >= threshold
                ][:kept]
            except RerankError as exc:
                logger.warning("Rerank failed, keeping RRF order: %s", exc)
                degraded = True
        return hits, degraded or fallback
