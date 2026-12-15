import logging
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import Settings

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._dim = settings.embed_dim
        self._pool = ConnectionPool(
            settings.pg_dsn,
            min_size=1,
            max_size=4,
            open=False,
            kwargs={"row_factory": dict_row},
        )
        self.bm25_ready = False

    def open(self) -> None:
        self._pool.open(wait=True, timeout=30)

    def close(self) -> None:
        self._pool.close()

    def healthy(self) -> bool:
        try:
            with self._pool.connection(timeout=3) as conn:
                conn.execute("SELECT 1")
            return True
        except Exception:
            return False

    def init_schema(self) -> None:
        with self._pool.connection() as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            try:
                with conn.transaction():
                    conn.execute("CREATE EXTENSION IF NOT EXISTS pg_search")
                self.bm25_ready = True
            except Exception as exc:
                logger.warning("pg_search extension unavailable, BM25 disabled: %s", exc)
                self.bm25_ready = False

            statements = [
                """
                CREATE TABLE IF NOT EXISTS knowledge_deleted_document (
                  document_id BIGINT PRIMARY KEY,
                  deleted_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """,
                f"""
                CREATE TABLE IF NOT EXISTS knowledge_chunk (
                  id BIGSERIAL PRIMARY KEY,
                  document_id BIGINT NOT NULL,
                  kb_id BIGINT NOT NULL,
                  user_id VARCHAR(64) NOT NULL,
                  chunk_index INT NOT NULL,
                  chunk_type VARCHAR(16) NOT NULL,
                  title_path TEXT,
                  page_no INT,
                  content TEXT NOT NULL,
                  image_keys TEXT[] NOT NULL DEFAULT '{{}}',
                  embed_model VARCHAR(64) NOT NULL,
                  embedding vector({self._dim}) NOT NULL,
                  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                  UNIQUE (document_id, chunk_index)
                )
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_chunk_scope
                  ON knowledge_chunk (user_id, kb_id)
                """,
                """
                CREATE INDEX IF NOT EXISTS idx_chunk_doc
                  ON knowledge_chunk (document_id)
                """,
            ]
            for statement in statements:
                conn.execute(statement)

            try:
                with conn.transaction():
                    conn.execute(
                        """
                        CREATE INDEX IF NOT EXISTS idx_chunk_hnsw
                        ON knowledge_chunk
                        USING hnsw (embedding vector_cosine_ops)
                        WITH (m = 16, ef_construction = 64)
                        """
                    )
            except Exception as exc:
                logger.warning("Unable to create HNSW index: %s", exc)

            if self.bm25_ready:
                try:
                    with conn.transaction():
                        conn.execute(
                            """
                            CREATE INDEX IF NOT EXISTS idx_chunk_bm25
                            ON knowledge_chunk
                            USING paradedb (id, user_id, kb_id, (content::pdb.ngram(2, 3)))
                            WITH (key_field = 'id')
                            """
                        )
                except Exception as exc:
                    logger.warning("Unable to create BM25 index: %s", exc)
                    self.bm25_ready = False

    def replace_chunks(
        self,
        *,
        document_id: int,
        kb_id: int,
        user_id: str,
        chunks: list[dict[str, Any]],
        embeddings: list[list[float]],
        embed_model: str,
    ) -> bool:
        if len(chunks) != len(embeddings):
            raise ValueError("chunk/embedding count mismatch")
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    (str(document_id),),
                )
                deleted = conn.execute(
                    "SELECT 1 FROM knowledge_deleted_document WHERE document_id = %s",
                    (document_id,),
                ).fetchone()
                if deleted:
                    logger.info("Document %s deleted while parsing; skip write", document_id)
                    return False
                conn.execute(
                    "DELETE FROM knowledge_chunk WHERE document_id = %s",
                    (document_id,),
                )
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO knowledge_chunk
                          (document_id, kb_id, user_id, chunk_index, chunk_type, title_path,
                           page_no, content, image_keys, embed_model, embedding)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                        """,
                        [
                            (
                                document_id,
                                kb_id,
                                user_id,
                                chunk["chunk_index"],
                                chunk["chunk_type"],
                                chunk.get("title_path"),
                                chunk.get("page_no"),
                                chunk["content"],
                                chunk.get("image_keys") or [],
                                embed_model,
                                _vector_literal(embedding),
                            )
                            for chunk, embedding in zip(chunks, embeddings)
                        ],
                    )
        return True

    def delete_document(self, document_id: int) -> None:
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """
                    INSERT INTO knowledge_deleted_document(document_id)
                    VALUES (%s)
                    ON CONFLICT (document_id) DO UPDATE SET deleted_at = now()
                    """,
                    (document_id,),
                )
                conn.execute(
                    "DELETE FROM knowledge_chunk WHERE document_id = %s",
                    (document_id,),
                )

    def count_chunks(self, document_id: int) -> int:
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT count(*) AS total FROM knowledge_chunk WHERE document_id = %s",
                (document_id,),
            ).fetchone()
            return int(row["total"]) if row else 0

    def hybrid_search(
        self,
        *,
        user_id: str,
        kb_id: int,
        query: str,
        embedding: list[float] | None,
        limit: int,
        bm25_limit: int,
        vector_limit: int,
        rrf_k: int,
    ) -> tuple[list[dict[str, Any]], bool]:
        errors: list[Exception] = []
        if embedding is not None:
            try:
                return self._hybrid_sql(
                    user_id=user_id,
                    kb_id=kb_id,
                    query=query,
                    embedding=embedding,
                    limit=limit,
                    bm25_limit=bm25_limit,
                    vector_limit=vector_limit,
                    rrf_k=rrf_k,
                ), False
            except Exception as exc:
                errors.append(exc)
                logger.warning("Hybrid BM25+vector query failed: %s", exc)
                try:
                    return self._vector_sql(
                        user_id=user_id,
                        kb_id=kb_id,
                        embedding=embedding,
                        limit=limit,
                        rrf_k=rrf_k,
                    ), True
                except Exception as vec_exc:
                    errors.append(vec_exc)
                    logger.warning("Vector-only query failed: %s", vec_exc)
        try:
            return self._bm25_sql(
                user_id=user_id,
                kb_id=kb_id,
                query=query,
                limit=limit,
                bm25_limit=bm25_limit,
                rrf_k=rrf_k,
            ), True
        except Exception as bm25_exc:
            errors.append(bm25_exc)
            logger.warning("BM25-only query failed: %s", bm25_exc)
        if errors:
            raise errors[-1]
        return [], True

    def _hybrid_sql(
        self,
        *,
        user_id: str,
        kb_id: int,
        query: str,
        embedding: list[float],
        limit: int,
        bm25_limit: int,
        vector_limit: int,
        rrf_k: int,
    ) -> list[dict[str, Any]]:
        sql = """
        WITH bm25 AS (
          SELECT id, paradedb.score(id) AS bm25_score
          FROM knowledge_chunk
          WHERE content ||| %s AND user_id = %s AND kb_id = %s
          ORDER BY bm25_score DESC
          LIMIT %s
        ), bm25_ranked AS (
          SELECT id, row_number() OVER (ORDER BY bm25_score DESC) AS rn FROM bm25
        ), vec AS (
          SELECT id, 1 - (embedding <=> %s::vector) AS vec_score
          FROM knowledge_chunk
          WHERE user_id = %s AND kb_id = %s
          ORDER BY embedding <=> %s::vector
          LIMIT %s
        ), vec_ranked AS (
          SELECT id, row_number() OVER (ORDER BY vec_score DESC) AS rn FROM vec
        ), fused AS (
          SELECT COALESCE(b.id, v.id) AS id,
                 b.rn AS bm25_rank,
                 v.rn AS vector_rank,
                 COALESCE(1.0 / (%s + b.rn), 0) + COALESCE(1.0 / (%s + v.rn), 0) AS score
          FROM bm25_ranked b
          FULL OUTER JOIN vec_ranked v ON b.id = v.id
        )
        SELECT c.id, c.document_id, c.chunk_type, c.title_path, c.page_no,
               c.content, c.image_keys, f.score, f.bm25_rank, f.vector_rank
        FROM fused f
        JOIN knowledge_chunk c ON c.id = f.id
        ORDER BY f.score DESC
        LIMIT %s
        """
        with self._pool.connection() as conn:
            with conn.transaction():
                conn.execute("SET LOCAL hnsw.ef_search = 100")
                rows = conn.execute(
                    sql,
                    (
                        query,
                        user_id,
                        kb_id,
                        bm25_limit,
                        _vector_literal(embedding),
                        user_id,
                        kb_id,
                        _vector_literal(embedding),
                        vector_limit,
                        rrf_k,
                        rrf_k,
                        limit,
                    ),
                ).fetchall()
        return [_map_row(row) for row in rows]

    def _vector_sql(
        self,
        *,
        user_id: str,
        kb_id: int,
        embedding: list[float],
        limit: int,
        rrf_k: int,
    ) -> list[dict[str, Any]]:
        sql = """
        SELECT id, document_id, chunk_type, title_path, page_no, content, image_keys,
               (1 - (embedding <=> %s::vector)) AS score,
               NULL::bigint AS bm25_rank,
               row_number() OVER (ORDER BY embedding <=> %s::vector) AS vector_rank
        FROM knowledge_chunk
        WHERE user_id = %s AND kb_id = %s
        ORDER BY embedding <=> %s::vector
        LIMIT %s
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                sql,
                (
                    _vector_literal(embedding),
                    _vector_literal(embedding),
                    user_id,
                    kb_id,
                    _vector_literal(embedding),
                    limit,
                ),
            ).fetchall()
        return [_map_row(row) for row in rows]

    def _bm25_sql(
        self,
        *,
        user_id: str,
        kb_id: int,
        query: str,
        limit: int,
        bm25_limit: int,
        rrf_k: int,
    ) -> list[dict[str, Any]]:
        sql = """
        WITH bm25 AS (
          SELECT id, paradedb.score(id) AS bm25_score
          FROM knowledge_chunk
          WHERE content ||| %s AND user_id = %s AND kb_id = %s
          ORDER BY bm25_score DESC
          LIMIT %s
        ), ranked AS (
          SELECT id, row_number() OVER (ORDER BY bm25_score DESC) AS rn FROM bm25
        )
        SELECT c.id, c.document_id, c.chunk_type, c.title_path, c.page_no,
               c.content, c.image_keys,
               (1.0 / (%s + r.rn)) AS score,
               r.rn AS bm25_rank,
               NULL::bigint AS vector_rank
        FROM ranked r
        JOIN knowledge_chunk c ON c.id = r.id
        ORDER BY score DESC
        LIMIT %s
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                sql,
                (query, user_id, kb_id, bm25_limit, rrf_k, limit),
            ).fetchall()
        return [_map_row(row) for row in rows]


def _vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def _map_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "chunkId": row["id"],
        "documentId": row["document_id"],
        "chunkType": row["chunk_type"],
        "titlePath": row["title_path"],
        "pageNo": row["page_no"],
        "content": row["content"],
        "imageKeys": row["image_keys"] or [],
        "fusionScore": float(row["score"] or 0),
        "bm25Rank": int(row["bm25_rank"]) if row.get("bm25_rank") else None,
        "vectorRank": int(row["vector_rank"]) if row.get("vector_rank") else None,
    }
