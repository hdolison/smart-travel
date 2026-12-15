import io
import logging

from minio import Minio
from minio.deleteobjects import DeleteObject

from .config import Settings

logger = logging.getLogger(__name__)


class ObjectStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )

    @property
    def bucket(self) -> str:
        return self._settings.minio_bucket

    def ensure_bucket(self) -> None:
        if not self._client.bucket_exists(self.bucket):
            self._client.make_bucket(self.bucket)

    def healthy(self) -> bool:
        try:
            return self._client.bucket_exists(self.bucket)
        except Exception:
            return False

    def download(self, object_key: str) -> bytes:
        response = self._client.get_object(self.bucket, object_key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()

    def upload_bytes(self, object_key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(
            self.bucket,
            object_key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )

    def delete(self, object_key: str | None) -> None:
        if object_key:
            self._client.remove_object(self.bucket, object_key)

    def delete_prefix(self, prefix: str) -> None:
        objects = self._client.list_objects(self.bucket, prefix=prefix, recursive=True)
        batch = []
        for item in objects:
            batch.append(DeleteObject(item.object_name))
            if len(batch) >= 500:
                list(self._client.remove_objects(self.bucket, batch))
                batch = []
        if batch:
            list(self._client.remove_objects(self.bucket, batch))
