from app.ingest.chunker import chunk_blocks, clean_cell, split_markdown_row_windows, split_text
from app.ingest.models import Block


def test_heading_stack_becomes_title_path():
    blocks = [
        Block("heading", "出行", level=1),
        Block("heading", "北京", level=2),
        Block("paragraph", "故宫需要提前预约。"),
    ]
    chunks = chunk_blocks(blocks, max_chars=800, overlap=100)
    assert len(chunks) == 1
    assert chunks[0]["title_path"] == "出行 > 北京"
    assert "故宫" in chunks[0]["content"]


def test_split_text_respects_boundary_and_overlap():
    text = "第一句。" * 200
    pieces = split_text(text, max_chars=120, overlap=20)
    assert len(pieces) > 1
    assert all(len(piece) <= 120 for piece in pieces)
    assert all(piece.endswith("。") for piece in pieces)
    assert pieces[0][-20:] == pieces[1][:20]


def test_image_block_keeps_placeholder():
    blocks = [Block("image", "一张地图", image_key="doc/1/image/a.png")]
    chunks = chunk_blocks(blocks, max_chars=800, overlap=100)
    assert chunks[0]["chunk_type"] == "image"
    assert "[[IMG:doc/1/image/a.png]]" in chunks[0]["content"]
    assert chunks[0]["image_keys"] == ["doc/1/image/a.png"]


def test_markdown_row_windows_repeat_header():
    windows = split_markdown_row_windows(["城市", "景点"], [["北京", "故宫"], ["上海", "外滩"]],
                                         rows_per_chunk=1)
    assert len(windows) == 2
    assert windows[0].startswith("| 城市 | 景点 |")
    assert "北京" in windows[0] and "上海" in windows[1]


def test_clean_cell_collapses_whitespace():
    assert clean_cell("  a \n b  ") == "a b"
    assert clean_cell(None) == ""
