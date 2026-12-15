import json
import logging
import sys

from .config import get_settings


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stdout,
        format='{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":%(message)s}',
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("pika").setLevel(logging.WARNING)
    logging.getLogger("minio").setLevel(logging.WARNING)


def log_json(logger: logging.Logger, message: str, **fields) -> None:
    logger.info(json.dumps({"message": message, **fields}, ensure_ascii=False))


def settings_summary() -> dict:
    settings = get_settings()
    return {
        "embedModel": settings.embed_model,
        "vlmEnabled": settings.vlm_enabled,
        "vlmModel": settings.vlm_model,
        "bucket": settings.minio_bucket,
    }
