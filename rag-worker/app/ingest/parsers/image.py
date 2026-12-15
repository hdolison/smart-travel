from ..models import Block, ParseContext, ParseResult


def parse_image(data: bytes, ctx: ParseContext, file_name: str) -> ParseResult:
    mime = detect_mime(data)
    if mime is None:
        raise ValueError("无法识别的图片格式")
    if len(data) > ctx.max_image_bytes:
        raise ValueError("图片超过大小限制")
    caption = ctx.vlm_describe(data, mime)
    key = ctx.add_image(data, mime, None, file_name, caption)
    blocks = [Block("image", caption or file_name or "图片", image_key=key)]
    return ParseResult(blocks=blocks, page_count=1)


def detect_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None
