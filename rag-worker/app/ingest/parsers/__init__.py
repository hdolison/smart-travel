from ..models import ParseContext, ParseResult
from .docx import parse_docx
from .image import parse_image
from .pdf import parse_pdf
from .pptx import parse_pptx
from .text import parse_text
from .xlsx import parse_xlsx


def parse_document(data: bytes, ext: str, ctx: ParseContext, file_name: str = "") -> ParseResult:
    normalized = ext.lower().lstrip(".")
    if normalized in ("txt", "md"):
        return ParseResult(blocks=parse_text(data), page_count=0)
    if normalized == "pdf":
        return parse_pdf(data, ctx)
    if normalized == "docx":
        return parse_docx(data, ctx)
    if normalized == "xlsx":
        return parse_xlsx(data, ctx)
    if normalized == "pptx":
        return parse_pptx(data, ctx)
    if normalized in ("png", "jpg", "jpeg", "gif", "webp"):
        return parse_image(data, ctx, file_name)
    raise ValueError(f"不支持的格式：{ext}")
