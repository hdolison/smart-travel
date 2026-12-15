from io import BytesIO

from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from ..chunker import clean_cell, split_markdown_row_windows
from ..models import Block, ParseContext, ParseResult

MAX_ROWS = 2000
MAX_COLS = 50


def parse_xlsx(data: bytes, ctx: ParseContext) -> ParseResult:
    workbook = load_workbook(BytesIO(data), data_only=True, read_only=False)
    blocks: list[Block] = []
    image_total = 0
    for sheet_index, name in enumerate(workbook.sheetnames, start=1):
        sheet = workbook[name]
        blocks.append(Block("heading", f"工作表：{name}", level=3, page_no=sheet_index))
        rows = _sheet_rows(sheet)
        if rows:
            header = [_header_cell(value, index) for index, value in enumerate(rows[0])]
            body = rows[1:]
            while body and not any(body[-1]):
                body.pop()
            for window in split_markdown_row_windows(header, body):
                blocks.append(Block("table", window, page_no=sheet_index))
        if image_total < ctx.max_images:
            for image_block in _sheet_images(sheet, sheet_index, ctx):
                blocks.append(image_block)
                image_total += 1
                if image_total >= ctx.max_images:
                    break
    return ParseResult(blocks=blocks, page_count=len(workbook.sheetnames))


def _sheet_rows(sheet: Worksheet) -> list[list[str]]:
    max_row = min(sheet.max_row or 0, MAX_ROWS)
    max_col = min(sheet.max_column or 0, MAX_COLS)
    if max_row <= 0 or max_col <= 0:
        return []
    merged_values: dict[tuple[int, int], str] = {}
    for merged in sheet.merged_cells.ranges:
        top = clean_cell(sheet.cell(merged.min_row, merged.min_col).value)
        for row in range(merged.min_row, min(merged.max_row, max_row) + 1):
            for col in range(merged.min_col, min(merged.max_col, max_col) + 1):
                merged_values[(row, col)] = top
    rows: list[list[str]] = []
    for row_index, values in enumerate(
        sheet.iter_rows(min_row=1, max_row=max_row, max_col=max_col, values_only=True),
        start=1,
    ):
        row = [
            merged_values.get((row_index, col_index)) or clean_cell(value)
            for col_index, value in enumerate(values, start=1)
        ]
        while row and not row[-1]:
            row.pop()
        rows.append(row)
    while rows and not any(rows[0]):
        rows.pop(0)
    return rows


def _header_cell(value: str, index: int) -> str:
    return value or f"列{index + 1}"


def _sheet_images(sheet: Worksheet, page_no: int, ctx: ParseContext) -> list[Block]:
    result: list[Block] = []
    for ordinal, image in enumerate(getattr(sheet, "_images", []) or [], start=1):
        try:
            blob = image._data()
        except Exception:
            continue
        if not blob or len(blob) > ctx.max_image_bytes:
            continue
        mime = _mime(getattr(image, "format", None))
        if mime is None:
            continue
        caption = ctx.vlm_describe(blob, mime)
        key = ctx.add_image(blob, mime, page_no, f"s{page_no}-i{ordinal}", caption)
        result.append(Block("image", caption or "工作表图片", page_no=page_no, image_key=key))
    return result


def _mime(fmt: str | None) -> str | None:
    value = (fmt or "").lower()
    if value in ("png",):
        return "image/png"
    if value in ("jpeg", "jpg"):
        return "image/jpeg"
    if value == "gif":
        return "image/gif"
    if value == "webp":
        return "image/webp"
    return None
