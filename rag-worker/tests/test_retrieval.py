from app.retrieval import Retrieval
from app.rerank import RerankError
from app.ingest.embed import EmbeddingError


class FakeEmbedder:
    def __init__(self, fail: bool = False, configured: bool = True) -> None:
        self.fail = fail
        self._configured = configured
        self.calls = 0

    def configured(self) -> bool:
        return self._configured

    def embed_query(self, text):
        self.calls += 1
        if self.fail:
            raise EmbeddingError("down")
        return [0.1, 0.2]


class FakeDatabase:
    def __init__(self, bm25_ready: bool = True, fallback: bool = False) -> None:
        self.bm25_ready = bm25_ready
        self.fallback = fallback
        self.last = None

    def hybrid_search(self, **kwargs):
        self.last = kwargs
        if self.fallback:
            assert kwargs["embedding"] is None
        return [
            {
                "chunkId": 10,
                "documentId": 20,
                "chunkType": "text",
                "titlePath": "北京 > 交通",
                "pageNo": 2,
                "content": "地铁一号线",
                "imageKeys": ["doc/20/image/a.png"],
                "bm25Rank": 1,
                "vectorRank": None,
                "fusionScore": 0.5,
            }
        ], self.fallback


def settings():
    return type(
        "S",
        (),
        {"recall_top_k": 8, "bm25_top_k": 50, "vector_top_k": 50, "rrf_k": 60},
    )()


def test_recall_maps_hits():
    database = FakeDatabase()
    retrieval = Retrieval(settings(), database, FakeEmbedder())
    hits, degraded = retrieval.recall(user_id="u1", kb_id=2, query="怎么去故宫", top_k=5)
    assert degraded is False
    assert hits[0].imageKeys == ["doc/20/image/a.png"]
    assert database.last["limit"] == 5
    assert database.last["embedding"] == [0.1, 0.2]


def test_recall_degrades_to_bm25_when_embedding_fails():
    database = FakeDatabase(fallback=True)
    retrieval = Retrieval(settings(), database, FakeEmbedder(fail=True))
    _, degraded = retrieval.recall(user_id="u1", kb_id=2, query="故宫", top_k=8)
    assert degraded is True
    assert database.last["embedding"] is None


def test_recall_rejects_when_no_retriever_available():
    retrieval = Retrieval(settings(), FakeDatabase(bm25_ready=False), FakeEmbedder(configured=False))
    try:
        retrieval.recall(user_id="u1", kb_id=2, query="故宫", top_k=8)
    except Exception as exc:
        assert exc.__class__.__name__ == "RetrievalUnavailable"
    else:
        raise AssertionError("expected RetrievalUnavailable")


class FakeReranker:
    def __init__(self, scores=None, fail: bool = False) -> None:
        self.scores = scores or []
        self.fail = fail
        self.documents = None

    def enabled(self) -> bool:
        return True

    def configured(self) -> bool:
        return True

    def rerank(self, query, documents):
        self.documents = documents
        if self.fail:
            raise RerankError("down")
        return self.scores[: len(documents)]


class MultiDatabase:
    def __init__(self, count: int) -> None:
        self.count = count
        self.bm25_ready = True
        self.last = None

    def hybrid_search(self, **kwargs):
        self.last = kwargs
        rows = [
            {
                "chunkId": i + 1,
                "documentId": 20,
                "chunkType": "text",
                "titlePath": f"北京 > 交通 {i}",
                "pageNo": i,
                "content": f"chunk-{i}",
                "imageKeys": [],
                "bm25Rank": i + 1,
                "vectorRank": None,
                "fusionScore": 1.0 / (i + 1),
            }
            for i in range(self.count)
        ]
        return rows, False


def rerank_settings():
    return type(
        "S",
        (),
        {
            "recall_top_k": 8,
            "bm25_top_k": 50,
            "vector_top_k": 50,
            "rrf_k": 60,
            "rerank_candidate_k": 30,
            "rerank_top_n": 5,
            "rerank_min_score": 0.3,
        },
    )()


def test_rerank_filters_by_threshold_and_limits_top_n():
    database = MultiDatabase(count=6)
    reranker = FakeReranker(scores=[0.9, 0.1, 0.7, 0.5, 0.2, 0.8])
    retrieval = Retrieval(rerank_settings(), database, FakeEmbedder(), reranker)
    hits, degraded = retrieval.recall(user_id="u1", kb_id=2, query="故宫", top_k=8)

    assert degraded is False
    assert database.last["limit"] == 30
    assert reranker.documents == [f"chunk-{i}" for i in range(6)]
    assert [hit.chunkId for hit in hits] == [1, 6, 3, 4]
    assert [hit.rerankScore for hit in hits] == [0.9, 0.8, 0.7, 0.5]


def test_rerank_keeps_at_most_configured_top_n():
    database = MultiDatabase(count=6)
    reranker = FakeReranker(scores=[0.9, 0.8, 0.7, 0.6, 0.5, 0.4])
    settings_obj = rerank_settings()
    settings_obj.rerank_top_n = 3
    retrieval = Retrieval(settings_obj, database, FakeEmbedder(), reranker)
    hits, _ = retrieval.recall(user_id="u1", kb_id=2, query="故宫", top_k=8)

    assert [hit.chunkId for hit in hits] == [1, 2, 3]


def test_rerank_failure_returns_rrf_order_degraded():
    database = MultiDatabase(count=3)
    retrieval = Retrieval(rerank_settings(), database, FakeEmbedder(), FakeReranker(fail=True))
    hits, degraded = retrieval.recall(user_id="u1", kb_id=2, query="故宫", top_k=8)

    assert degraded is True
    assert [hit.chunkId for hit in hits] == [1, 2, 3]
    assert all(hit.rerankScore is None for hit in hits)

