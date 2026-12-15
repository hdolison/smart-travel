from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RAG_", extra="ignore")

    rabbit_url: str = "amqp://guest:guest@rabbitmq:5672/%2F"
    pg_dsn: str = "postgresql://rag:rag@postgres:5432/knowledge"
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "smart-travel-knowledge"
    minio_secure: bool = False

    siliconflow_base_url: str = "https://api.siliconflow.cn"
    siliconflow_api_key: str = ""
    embed_model: str = "BAAI/bge-m3"
    embed_dim: int = 1024
    embed_batch_size: int = 16
    vlm_enabled: bool = True
    vlm_model: str = "Qwen/Qwen2.5-VL-32B-Instruct"

    chunk_size: int = 800
    chunk_overlap: int = 100
    recall_top_k: int = 8
    bm25_top_k: int = 50
    vector_top_k: int = 50
    rrf_k: int = 60

    rerank_enabled: bool = True
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    rerank_candidate_k: int = 30
    rerank_top_n: int = 5
    rerank_min_score: float = 0.1

    max_pdf_pages: int = 200
    max_images: int = 50
    max_image_bytes: int = 5 * 1024 * 1024
    max_images_total_bytes: int = 50 * 1024 * 1024

    internal_token: str = "change-me"
    http_timeout_seconds: float = 60.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
