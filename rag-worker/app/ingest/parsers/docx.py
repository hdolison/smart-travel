from io import BytesIO

from docx import Document
from docx.document import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph

from ..models import Block, ParseContext, ParseResult


def parse_docx(data: bytes, ctx: ParseContext) -> ParseResult:
    document = Document(BytesIO(data))
    blocks: list[Block] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = (paragraph.style.name if paragraph.style else "") or ""
        if style.lower().startswith("heading"):
            level = _heading_level(style)
            blocks.append(Block("heading", text, level=level))
        else:
            blocks.append(Block("paragraph", text))

    for table in document.tables:
        markdown = _table_markdown(table)
        if markdown:
            blocks.append(Block("table", markdown))

    seen: set[str] = set()
    for relationship in document.part.rels.values():
        if "image" not in relationship.reltype:
            continue
        try:
            part = relationship.target_part
            blob = part.blob
            name = str(part.partname)
        except Exception:
            continue
        if name in seen or len(blob) > ctx.max_image_bytes:
            continue
        seen.add(name)
        mime = _mime(name)
        if mime is None:
            continue
        caption = ctx.vlm_describe(blob, mime)
        key = ctx.add_image(blob, mime, None, name.rsplit("/", 1)[-1], caption)
        blocks.append(Block("image", caption or "文档图片", image_key=key))
    return ParseResult(blocks=blocks, page_count=0)


def _heading_level(style: str) -> int:
    digits = "".join(char for char in style if char.isdigit())
    if digits:
        return max(1, min(int(digits), 6))
    return 1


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


def _mime(name: str) -> str | None:
    lower = name.lower()
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if lower.endswith(".gif"):
        return "image/gif"
    if lower.endswith(".webp"):
        return "image/webp"
    return None
