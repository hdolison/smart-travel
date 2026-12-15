from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Block:
    type: str
    text: str = ""
    level: int = 0
    page_no: int | None = None
    image_key: str | None = None


@dataclass
class ParseResult:
    blocks: list[Block] = field(default_factory=list)
    page_count: int = 0


@dataclass
class ParseContext:
    add_image: Callable[[bytes, str, int | None, str, str], str]
    vlm_describe: Callable[[bytes, str], str]
    max_pdf_pages: int
    max_images: int
    max_image_bytes: int
