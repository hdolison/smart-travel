from ..models import Block


def parse_text(data: bytes) -> list[Block]:
    text = decode_text(data)
    blocks: list[Block] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            paragraph = "\n".join(buffer).strip()
            if paragraph:
                blocks.append(Block("paragraph", paragraph))
            buffer.clear()

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped.startswith("#"):
            level = 0
            while level < len(stripped) and stripped[level] == "#":
                level += 1
            heading = stripped[level:].strip()
            if heading and level <= 6:
                flush()
                blocks.append(Block("heading", heading, level=level))
                continue
        buffer.append(line)
    flush()
    if not blocks and text.strip():
        blocks.append(Block("paragraph", text.strip()))
    return blocks


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")
