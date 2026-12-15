import logging
import statistics
from typing import Any

import fitz

from ..models import Block, ParseContext, ParseResult

logger = logging.getLogger(__name__)


def parse_pdf(data: bytes, ctx: ParseContext) -> ParseResult:
    document = fitz.open(stream=data, filetype="pdf")
    if document.needs_pass:
        raise ValueError("PDF 已加密，无法解析")
    page_count = len(document)
    if page_count > ctx.max_pdf_pages:
        raise ValueError(f"PDF 页数超过限制（{ctx.max_pdf_pages}）")

    blocks: list[Block] = []
    image_total = 0
    for page_index in range(page_count):
        page = document.load_page(page_index)
        page_no = page_index + 1
        page_blocks, sizes = _text_blocks(page, page_no)
        median = statistics.median(sizes) if sizes else 0
        page_has_text = False
        for block, max_size in page_blocks:
            text = block.strip()
            if not text:
                continue
            page_has_text = True
            if median and max_size >= median * 1.25 and len(text) <= 80:
                blocks.append(Block("heading", text, level=2, page_no=page_no))
            else:
                blocks.append(Block("paragraph", text, page_no=page_no))

        for table in _tables(page):
            if table:
                blocks.append(Block("table", table, page_no=page_no))
                page_has_text = True

        if image_total < ctx.max_images:
            for image_block in _extract_images(document, page, page_no, ctx):
                blocks.append(image_block)
                image_total += 1
                if image_total >= ctx.max_images:
                    break

        if not page_has_text and image_total < ctx.max_images:
            png = _render_page(page)
            if png:
                caption = ctx.vlm_describe(png, "image/png") or f"第 {page_no} 页扫描内容"
                key = ctx.add_image(png, "image/png", page_no, f"p{page_no}", caption)
                blocks.append(Block("image", caption, page_no=page_no, image_key=key))
                image_total += 1

    return ParseResult(blocks=blocks, page_count=page_count)


def _text_blocks(page: fitz.Page, page_no: int) -> tuple[list[tuple[str, float]], list[float]]:
    result: list[tuple[str, float]] = []
    sizes: list[float] = []
    try:
        page_dict: dict[str, Any] = page.get_text("dict")
    except Exception:
        return result, sizes
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        lines: list[str] = []
        max_size = 0.0
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = "".join(span.get("text", "") for span in spans).strip()
            if text:
                lines.append(text)
            for span in spans:
                size = float(span.get("size", 0) or 0)
                max_size = max(max_size, size)
                if size:
                    sizes.append(size)
        text = "\n".join(lines).strip()
        if text:
            result.append((text, max_size))
    return result, sizes


def _tables(page: fitz.Page) -> list[str]:
    result: list[str] = []
    try:
        finder = page.find_tables()
    except Exception:
        return result
    for table in getattr(finder, "tables", []):
        try:
            rows = table.extract()
        except Exception:
            continue
        rows = [[str(cell).replace("\n", " ").strip() if cell is not None else "" for cell in row]
                for row in rows if row]
        if len(rows) < 2:
            continue
        header = rows[0]
        lines = ["| " + " | ".join(header) + " |",
                 "| " + " | ".join("---" for _ in header) + " |"]
        for row in rows[1:]:
            lines.append("| " + " | ".join(row) + " |")
        result.append("\n".join(lines))
    return result


def _extract_images(document: fitz.Document, page: fitz.Page, page_no: int,
                    ctx: ParseContext) -> list[Block]:
    result: list[Block] = []
    seen: set[int] = set()
    try:
        images = page.get_images(full=True)
    except Exception:
        return result
    for ordinal, image in enumerate(images, start=1):
        xref = image[0]
        if xref in seen:
            continue
        seen.add(xref)
        try:
            pixmap = fitz.Pixmap(document, xref)
            if pixmap.n > 4:
                pixmap = fitz.Pixmap(fitz.csRGB, pixmap)
            png = pixmap.tobytes("png")
        except Exception:
            continue
        if len(png) > ctx.max_image_bytes:
            continue
        caption = ctx.vlm_describe(png, "image/png")
        key = ctx.add_image(png, "image/png", page_no, f"p{page_no}-i{ordinal}", caption)
        result.append(Block("image", caption or "文档图片", page_no=page_no, image_key=key))
    return result


def _render_page(page: fitz.Page) -> bytes | None:
    try:
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        return pixmap.tobytes("png")
    except Exception:
        return None
