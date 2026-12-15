import re
from typing import Any

from .models import Block


def chunk_blocks(blocks: list[Block], max_chars: int, overlap: int) -> list[dict[str, Any]]:
    max_chars = max(200, max_chars)
    overlap = max(0, min(overlap, max_chars // 2))
    headings: list[tuple[int, str]] = []
    chunks: list[dict[str, Any]] = []
    index = 0

    def title_path() -> str:
        return " > ".join(text for _, text in headings[-4:])

    for block in blocks:
        if block.type == "heading":
            level = block.level if block.level > 0 else 1
            while headings and headings[-1][0] >= level:
                headings.pop()
            headings.append((level, block.text.strip()))
            continue
        text = (block.text or "").strip()
        if not text and not block.image_key:
            continue
        if block.type == "image":
            content = f"[图片]\n{text}" if text else "[图片]"
            if block.image_key:
                content += f"\n[[IMG:{block.image_key}]]"
            chunks.append(
                {
                    "chunk_index": index,
                    "chunk_type": "image",
                    "title_path": title_path() or None,
                    "page_no": block.page_no,
                    "content": content,
                    "image_keys": [block.image_key] if block.image_key else [],
                }
            )
            index += 1
            continue

        prefix = title_path()
        chunk_type = "table" if block.type == "table" else "text"
        for piece in split_text(text, max_chars, overlap):
            content = f"{prefix}\n{piece}" if prefix else piece
            chunks.append(
                {
                    "chunk_index": index,
                    "chunk_type": chunk_type,
                    "title_path": prefix or None,
                    "page_no": block.page_no,
                    "content": content,
                    "image_keys": [],
                }
            )
            index += 1
    return chunks


def split_text(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    pieces: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + max_chars, length)
        if end < length:
            boundary = _find_boundary(text, start, end)
            if boundary > start + max_chars // 2:
                end = boundary
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return pieces


def _find_boundary(text: str, start: int, end: int) -> int:
    for pattern in ("\n\n", "\n", "。", "！", "？", ". ", "; "):
        position = text.rfind(pattern, start, end)
        if position > start:
            return position + len(pattern)
    return end


def split_markdown_row_windows(
    header: list[str],
    rows: list[list[str]],
    rows_per_chunk: int = 20,
) -> list[str]:
    if not rows:
        return []
    header_line = "| " + " | ".join(header) + " |"
    separator = "| " + " | ".join("---" for _ in header) + " |"
    result = []
    for start in range(0, len(rows), rows_per_chunk):
        window = rows[start:start + rows_per_chunk]
        lines = [header_line, separator]
        for row in window:
            padded = [str(value or "").replace("|", "\\|").replace("\n", " ") for value in row]
            padded += [""] * (len(header) - len(padded))
            lines.append("| " + " | ".join(padded[: len(header)]) + " |")
        result.append("\n".join(lines))
    return result


def clean_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return re.sub(r"\s+", " ", text)
