from io import BytesIO

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.table import Table
from pptx.text.text import _Paragraph

from ..models import Block, ParseContext, ParseResult


def parse_pptx(data: bytes, ctx: ParseContext) -> ParseResult:
    presentation = Presentation(BytesIO(data))
    blocks: list[Block] = []
    image_total = 0
    for slide_index, slide in enumerate(presentation.slides, start=1):
        title_shape = slide.shapes.title
        title = title_shape.text.strip() if title_shape is not None else ""
        if title:
            blocks.append(Block("heading", title, level=2, page_no=slide_index))
        for shape in slide.shapes:
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            if image_total >= ctx.max_images:
                break
            image_total += _append_shape(shape, slide_index, ctx, blocks, image_total)
    return ParseResult(blocks=blocks, page_count=len(presentation.slides))


def _append_shape(shape, slide_no: int, ctx: ParseContext, blocks: list[Block],
                  image_total: int) -> int:
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        added = 0
        for child in shape.shapes:
            if image_total + added >= ctx.max_images:
                break
            added += _append_shape(child, slide_no, ctx, blocks, image_total + added)
        return added

    if getattr(shape, "has_table", False) and shape.has_table:
        markdown = _table_markdown(shape.table)
        if markdown:
            blocks.append(Block("table", markdown, page_no=slide_no))
        return 0

    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE and hasattr(shape, "image"):
        try:
            blob = shape.image.blob
            ext = shape.image.ext
        except Exception:
            return 0
        if not blob or len(blob) > ctx.max_image_bytes:
            return 0
        mime = _mime(ext)
        if mime is None:
            return 0
        caption = ctx.vlm_describe(blob, mime)
        key = ctx.add_image(blob, mime, slide_no, f"slide{slide_no}-i{image_total + 1}", caption)
        blocks.append(Block("image", caption or "幻灯片图片", page_no=slide_no, image_key=key))
        return 1

    if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        _append_text_frame(shape.text_frame.paragraphs, slide_no, blocks)
    return 0


def _append_text_frame(paragraphs: list[_Paragraph], slide_no: int, blocks: list[Block]) -> None:
    buffer: list[str] = []

    def flush() -> None:
        text = "\n".join(buffer).strip()
        if text:
            blocks.append(Block("paragraph", text, page_no=slide_no))
        buffer.clear()

    for paragraph in paragraphs:
        text = paragraph.text.strip()
        if text:
            buffer.append(text)
        else:
            flush()
    flush()


def _table_markdown(table: Table) -> str:
    rows = []
    for row in table.rows:
        cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
        if any(cells):
            rows.append(cells)
    if len(rows) < 2:
        return ""
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    lines = ["| " + " | ".join(rows[0]) + " |",
             "| " + " | ".join("---" for _ in range(width)) + " |"]
    for row in rows[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _mime(ext: str | None) -> str | None:
    value = (ext or "").lower()
    if value == "png":
        return "image/png"
    if value in ("jpg", "jpeg"):
        return "image/jpeg"
    if value == "gif":
        return "image/gif"
    if value == "webp":
        return "image/webp"
    return None
