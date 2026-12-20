"""Offline tests of original PDF equation presentation, with real glyph layout."""

import base64
import io
import json
import re
from urllib.parse import quote

import pytest
from PIL import Image, ImageChops
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.reader import translation_equations as equations
from test_analysis_management import dump, harness, setup_user
from test_reader_translation import (
    ROOT, _body, _drive, _ledger, _post, _snapshot, translations,
)


def equation_pdf(*, duplicate=False, intruder=False):
    """A PDF with a real raised/lowered math line and separated equation label."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=220)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })

    def formula(y):
        return (
            f"BT /F1 12 Tf 1 0 0 1 115 {y} Tm (A) Tj "
            "/F1 8 Tf -3 Ts (t) Tj 0 Ts /F1 12 Tf ( = x) Tj "
            "/F1 8 Tf 4 Ts (2) Tj 0 Ts "
            f"/F1 12 Tf 1 0 0 1 345 {y} Tm (\\(1\\)) Tj ET\n"
        )

    contents = (
        "BT /F1 12 Tf 1 0 0 1 36 185 Tm (First paragraph introduces a calculation.) Tj ET\n"
        + formula(140)
        + "BT /F1 12 Tf 1 0 0 1 36 90 Tm (Second paragraph reports a result.) Tj ET\n"
    )
    if duplicate:
        contents += formula(45)
    if intruder:
        contents += "BT /F1 12 Tf 1 0 0 1 225 140 Tm (Unrelated text) Tj ET\n"
    stream = DecodedStreamObject()
    stream.set_data(contents.encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


def equation_line(raw):
    """The exact flattened equation line from the production text extractor."""
    text = PdfReader(io.BytesIO(raw)).pages[0].extract_text()
    return next(line.strip() for line in text.splitlines()
                if "=" in line and re.search(r"\(1\)\s*$", line))


def _uploaded(harness, data):
    response = harness.clients["alice"].post(
        "/api/v1/library/local", content=data,
        headers={"Content-Type": "application/pdf", "X-Filename": quote("equation.pdf")},
    )
    assert response.status_code == 201, response.text
    return "local/" + response.json()["item"]["id"]


def _query(harness, path, document, page=1, language="zh", user="alice"):
    return harness.clients[user].get(f"{ROOT}/equations/{path}", params={
        "version": document["version"], "language": language, "page": page,
    })


def test_equations_read_saved_exact_page_without_spending_model_allowance(translations):
    t = translations
    setup_user(t)
    data = equation_pdf()
    line = equation_line(data)
    path = _uploaded(t, data)
    document = _snapshot(t, path)
    assert _query(t, path, document).json() == {"equations": []}

    def reply(_data):
        translated = "首先介绍计算。\n\n" + line + "\n\n其次报告结果。"
        content = {"translations": [{"page": 1, "text": translated}]}
        return {"content": json.dumps(content, ensure_ascii=False), "usage": {"input_tokens": 2, "output_tokens": 3}}

    t.translation_response = reply
    task = _post(t, path, _body(document, "page", 1))
    _drive(t)
    prompt = t.translation_calls[0][1]
    assert "blank lines" in prompt
    assert "$...$" in prompt and "$$...$$" in prompt
    assert "copy that complete line verbatim" in prompt
    assert "do not guess" in prompt

    before = dump(t.settings.database_path)
    result = _query(t, path, document)
    assert result.status_code == 200 and "no-store" in result.headers["cache-control"]
    items = result.json()["equations"]
    assert len(items) == 1 and items[0]["line"] == line
    item = items[0]
    assert set(item) == {"line", "data", "width", "height"}
    with Image.open(io.BytesIO(base64.b64decode(item["data"], validate=True))) as image:
        assert image.format == "PNG" and image.size == (item["width"], item["height"])
        assert image.width > 450 and 25 < image.height < 80
        rgb = image.convert("RGB")
        difference = ImageChops.difference(rgb, Image.new("RGB", rgb.size, "white"))
        assert difference.crop((0, 0, 125, image.height)).getbbox()
        # The right-hand equation number is also present.
        assert difference.crop((image.width - 55, 0, image.width, image.height)).getbbox()

    assert _query(t, path, document).json() == result.json()
    assert _query(t, path, document, language="en").json() == {"equations": []}
    assert _query(t, path, document, user="bob").status_code == 404
    different = {"version": "pdf-" + "0" * 64}
    assert _query(t, path, different).status_code == 409
    assert _query(t, path, document, page=2).status_code == 422
    assert len(t.translation_calls) == 1
    assert _ledger(t, task["id"]) == ["completed"]
    assert dump(t.settings.database_path) == before


def test_equations_skip_changed_formula_and_ambiguous_or_adjacent_source(translations, monkeypatch):
    t = translations
    setup_user(t)
    data = equation_pdf()
    line = equation_line(data)
    path = _uploaded(t, data)
    document = _snapshot(t, path)
    monkeypatch.setattr(equations, "render",
                        lambda *args: pytest.fail("unmatched equation must not start a renderer"))
    t.translation_response = lambda _: {"content": json.dumps({"translations": [
        {"page": 1, "text": line.replace("=", "+=")}
    ]}), "usage": {}}
    _post(t, path, _body(document, "page", 1))
    _drive(t)
    assert _query(t, path, document).json() == {"equations": []}
    assert equations.copied_lines(line, line + "\n" + line) == []
    assert equations.copied_lines(line + "\n" + line, line) == []
    assert equations.copied_lines("We found A = 2 (1).", "We found A = 2 (1).") == []
    assert equations.copied_lines("$x=2$ (1)", "$x=2$ (1)") == []


def test_equation_worker_omits_repeated_and_geometrically_unsafe_matches():
    line = equation_line(equation_pdf())
    repeated = equation_pdf(duplicate=True)
    unsafe = equation_pdf(intruder=True)
    assert equations.render(repeated, 1, 1, [line]) == []
    assert equations.render(unsafe, 1, 1, [line]) == []


def test_many_equations_are_bounded_to_worker_count():
    lines = "\n".join(f"x = {index} ({index})" for index in range(1, equations.MAX_EQUATIONS + 4))
    assert len(equations.copied_lines(lines, lines)) == equations.MAX_EQUATIONS
