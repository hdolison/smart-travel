from io import BytesIO

import fitz
from docx import Document
from openpyxl import Workbook
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app.ingest.parsers import parse_document


def test_text_markdown_headings(recording_context):
    context, _ = recording_context
    result = parse_document("# 北京\n故宫\n## 交通\n地铁一号线".encode("utf-8"), "md", context)
    assert [block.type for block in result.blocks] == ["heading", "paragraph", "heading", "paragraph"]
    assert result.blocks[0].level == 1


def test_text_gb18030_fallback(recording_context):
    context, _ = recording_context
    result = parse_document("中文内容".encode("gb18030"), "txt", context)
    assert result.blocks[0].text == "中文内容"


def test_pdf_extracts_text(recording_context):
    context, _ = recording_context
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Beijing travel guide")
    data = document.tobytes()
    result = parse_document(data, "pdf", context)
    assert result.page_count == 1
    joined = "\n".join(block.text for block in result.blocks)
    assert "Beijing" in joined


def test_docx_extracts_heading_and_table(recording_context):
    context, _ = recording_context
    document = Document()
    document.add_heading("行程", level=1)
    document.add_paragraph("第一天去故宫。")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "城市"
    table.cell(0, 1).text = "景点"
    table.cell(1, 0).text = "北京"
    table.cell(1, 1).text = "故宫"
    buffer = BytesIO()
    document.save(buffer)
    result = parse_document(buffer.getvalue(), "docx", context)
    types = [block.type for block in result.blocks]
    assert "heading" in types
    assert "table" in types
    assert any("故宫" in block.text for block in result.blocks)


def test_xlsx_merged_cells_and_header(recording_context):
    context, _ = recording_context
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "预算"
    sheet["A1"] = "项目"
    sheet["B1"] = "金额"
    sheet["A2"] = "门票"
    sheet["B2"] = 120
    sheet.merge_cells("A3:B3")
    sheet["A3"] = "合计 120"
    buffer = BytesIO()
    workbook.save(buffer)
    result = parse_document(buffer.getvalue(), "xlsx", context)
    joined = "\n".join(block.text for block in result.blocks)
    assert "预算" in joined
    assert "| 项目 | 金额 |" in joined
    assert "合计 120 | 合计 120" in joined


def test_pptx_extracts_title_and_body(recording_context):
    context, _ = recording_context
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "路线"
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(2))
    box.text_frame.text = "上午故宫，下午景山。"
    buffer = BytesIO()
    presentation.save(buffer)
    result = parse_document(buffer.getvalue(), "pptx", context)
    texts = [block.text for block in result.blocks]
    assert "路线" in texts
    assert any("故宫" in text for text in texts)
    assert result.page_count == 1


def test_image_uses_vlm_and_registers_asset(recording_context):
    context, recorder = recording_context
    buffer = BytesIO()
    Image.new("RGB", (20, 20), "red").save(buffer, format="PNG")
    result = parse_document(buffer.getvalue(), "png", context, "门票.png")
    assert result.blocks[0].type == "image"
    assert result.blocks[0].text == "图片说明"
    assert len(recorder.images) == 1
    assert result.blocks[0].image_key == recorder.images[0]["key"]


def test_unsupported_format_raises(recording_context):
    context, _ = recording_context
    try:
        parse_document(b"legacy", "doc", context)
    except ValueError as exc:
        assert "不支持" in str(exc)
    else:
        raise AssertionError("expected ValueError")
