from typing import Callable

import pytest

from app.ingest.models import ParseContext


class RecordingContext:
    def __init__(self) -> None:
        self.images: list[dict] = []

    def add_image(self, data: bytes, mime_type: str, page_no: int | None, figure_ref: str,
                  caption: str) -> str:
        key = f"img/{len(self.images) + 1}.{mime_type.split('/')[-1]}"
        self.images.append(
            {
                "key": key,
                "data": data,
                "mime": mime_type,
                "pageNo": page_no,
                "figureRef": figure_ref,
                "caption": caption,
            }
        )
        return key

    @staticmethod
    def describe(data: bytes, mime_type: str) -> str:
        return "图片说明"

    def context(self) -> tuple[ParseContext, "RecordingContext"]:
        return (
            ParseContext(
                add_image=self.add_image,
                vlm_describe=self.describe,
                max_pdf_pages=20,
                max_images=10,
                max_image_bytes=5 * 1024 * 1024,
            ),
            self,
        )


@pytest.fixture
def recording_context() -> tuple[ParseContext, RecordingContext]:
    return RecordingContext().context()
