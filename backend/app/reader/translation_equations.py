"""Display verified, unchanged numbered PDF equations from their original glyphs.

Only candidate lines copied into a saved translation are considered. Native
PDFium geometry and rasterization run in an isolated, bounded worker.
"""

import base64
from collections import Counter
import io
import json
import math
from pathlib import Path
import re
import sys
import time
import unicodedata


MAX_EQUATIONS = 16
MAX_LINE_CHARS = 400
MAX_TEXT_CHARS = 500_000
MAX_PAGE_GLYPHS = 50_000
MAX_OPTIONS_BYTES = 48 * 1024
MAX_CROP_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 1024 * 1024
MAX_RENDER_SECONDS = 10
RENDER_SCALE = 2.5
MAX_EDGE = 2048
CROP_PADDING = 2.0
# A copied standalone equation with its numeric label may have flattened
# positioning; already formatted TeX and inline references need no raster.
_LABEL = re.compile(r"(?:\([0-9]+(?:\.[0-9]+)*\)|（[0-9]+(?:\.[0-9]+)*）)$")
_OPERATOR = re.compile(r"[=<>≤≥≠≈∼≃≡∝∈∑∫∥]")
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_NORMAL_LABEL = re.compile(r"\([0-9]+(?:\.[0-9]+)*\)$")


def _no_whitespace(text):
    return "".join(text.split())


def _normal(text):
    # PDF extractors represent mathematical glyphs and ligatures differently.
    # Normalization only matches geometry; the stored equation remains exact.
    return _no_whitespace(unicodedata.normalize("NFKC", text))


def _candidate(line):
    return (0 < len(line) <= MAX_LINE_CHARS and _LABEL.search(line) is not None
            and _OPERATOR.search(line) is not None and not _CJK.search(line)
            and not any(char in line for char in ("$", "\\", chr(96))))


def copied_lines(source, translated):
    """Keep unambiguous literal lines shared by the frozen source and result."""
    if (not isinstance(source, str) or not isinstance(translated, str)
            or max(len(source), len(translated)) > MAX_TEXT_CHARS):
        return []
    source_counts = Counter(_no_whitespace(line.strip()) for line in source.splitlines()
                            if _candidate(line.strip()))
    candidates = [line.strip() for line in translated.splitlines() if _candidate(line.strip())]
    translated_counts = Counter(_no_whitespace(line) for line in candidates)
    return [line for line in candidates
            if source_counts[_no_whitespace(line)] == translated_counts[_no_whitespace(line)] == 1][:MAX_EQUATIONS]


def render(raw, page, total_pages, lines):
    """Best-effort, no-network read presentation. No DB or saved image writes."""
    from ..vision import images

    if not lines or not isinstance(raw, bytes) or len(raw) > images.MAX_PDF_BYTES:
        return []
    options = json.dumps({"page": page, "total_pages": total_pages, "lines": lines},
                         ensure_ascii=True).encode()
    if len(options) > MAX_OPTIONS_BYTES:
        return []
    # Sharing the page-image slot limits native parsing work. Readers do not
    # wait indefinitely behind analysis jobs to display their already saved text.
    deadline = time.monotonic() + MAX_RENDER_SECONDS
    if not images._PDF_SLOT.acquire(timeout=0.5):
        return []
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return []
        value = images._invoke(
            "--equation-worker", len(options).to_bytes(4, "big") + options + raw,
            timeout=remaining, worker_path=Path(__file__), max_images=MAX_EQUATIONS,
        )
        selected = set(lines)
        return [{
            "line": image["line"],
            "data": base64.b64encode(image["data"]).decode("ascii"),
            "width": image["width"], "height": image["height"],
        } for image in value["images"] if image.get("line") in selected and image["mime"] == "image/png"]
    except images.ImageError:
        return []
    finally:
        images._PDF_SLOT.release()


def _page_glyphs(textpage):
    """Map the normalized text stream to PDFium's actual character indices."""
    import pypdfium2.raw as pdfium

    count = textpage.count_chars()
    if not 0 < count <= MAX_PAGE_GLYPHS:
        return "", [], {}
    pieces, positions, boxes = [], [], {}
    for index in range(count):
        code = pdfium.FPDFText_GetUnicode(textpage, index)
        # Do not silently bridge a glyph whose Unicode mapping is unknown.
        char = chr(code) if 0 < code <= 0x10ffff and not 0xd800 <= code <= 0xdfff else "\ufffd"
        normalized = _normal(char)
        if not normalized:
            continue
        pieces.append(normalized)
        positions.extend([index] * len(normalized))
        try:
            left, bottom, right, top = textpage.get_charbox(index)
        except Exception:
            continue
        rect = (left, bottom, right, top)
        if right > left and top > bottom and all(math.isfinite(value) for value in rect):
            boxes[index] = rect
    return "".join(pieces), positions, boxes


def _union(rects):
    return (min(rect[0] for rect in rects), min(rect[1] for rect in rects),
            max(rect[2] for rect in rects), max(rect[3] for rect in rects))


def _overlap(first, second):
    return (min(first[2], second[2]) - max(first[0], second[0]) > 0.1
            and min(first[3], second[3]) - max(first[1], second[1]) > 0.1)


def _equation_rect(line, normalized, positions, boxes, page_bbox):
    target = _normal(line)
    start = normalized.find(target)
    if not target or start < 0 or normalized.find(target, start + 1) != -1:
        return None
    end = start + len(target)
    # A ligature or compatibility character can expand to multiple Unicode
    # units. Accept the glyph only if its whole normalized form participated.
    if ((start and positions[start - 1] == positions[start])
            or (end < len(positions) and positions[end - 1] == positions[end])):
        return None
    label = _NORMAL_LABEL.search(target)
    if label is None:
        return None
    selected = set(positions[start:end])
    if not selected <= boxes.keys():
        return None
    label_indices = set(positions[start + label.start():end])
    body_indices = selected - label_indices
    if not body_indices:
        return None
    body_boxes = [boxes[index] for index in body_indices]
    body, number = _union(body_boxes), _union([boxes[index] for index in label_indices])
    left, bottom, right, top = _union([body, number])
    page_left, page_bottom, page_right, page_top = page_bbox
    height = top - bottom
    # Reject spans that bridge unrelated lines or columns. The equation's
    # original numeric label may be distant horizontally, but must share its
    # vertical band and sit after the body.
    if (not 0 < height <= min(70, (page_top - page_bottom) * 0.18)
            or min(body[3], number[3]) - max(body[1], number[1]) <= 0.1
            or number[0] < body[2] - 0.5):
        return None
    ordered = sorted(body_boxes, key=lambda box: box[0])
    segment_right = ordered[0][2]
    max_gap = max(28, 3 * max(rect[3] - rect[1] for rect in body_boxes))
    for rect in ordered[1:]:
        if rect[0] - segment_right > max_gap:
            return None
        segment_right = max(segment_right, rect[2])
    if (left < page_left or bottom < page_bottom or right > page_right or top > page_top):
        return None
    # Check all other glyphs on the page, including text from another column
    # which might geometrically fall inside this union. Tightening the margin
    # is safe provided no selected glyph is cut off.
    for padding in (CROP_PADDING, 1.0, 0.0):
        padded = (max(page_left, left - padding), max(page_bottom, bottom - padding),
                  min(page_right, right + padding), min(page_top, top + padding))
        if not any(_overlap(padded, rect) for index, rect in boxes.items() if index not in selected):
            return padded
    return None


def _image_rect(converter, rect, width, height):
    left, bottom, right, top = rect
    points = [converter.to_bitmap(x, y) for x in (left, right) for y in (bottom, top)]
    x0, y0 = max(0, min(p[0] for p in points)), max(0, min(p[1] for p in points))
    x1, y1 = min(width, max(p[0] for p in points)), min(height, max(p[1] for p in points))
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def _render_core(raw, page, total_pages, lines):
    import pypdfium2 as pdfium

    if not (type(page) is int and type(total_pages) is int
            and 1 <= page <= total_pages <= 1000):
        return {"images": []}
    with pdfium.PdfDocument(raw) as document:
        if len(document) != total_pages:
            return {"images": []}
        source = document[page - 1]
        textpage = bitmap = image = None
        try:
            width, height = source.get_size()
            if not all(math.isfinite(value) and 0 < value <= 32768 for value in (width, height)):
                return {"images": []}
            textpage = source.get_textpage()
            normalized, positions, boxes = _page_glyphs(textpage)
            bbox = source.get_bbox()
            found = [(line, rect) for line in lines
                     if (rect := _equation_rect(line, normalized, positions, boxes, bbox)) is not None]
            if not found:
                return {"images": []}
            bitmap = source.render(scale=min(RENDER_SCALE, MAX_EDGE / max(width, height)),
                                   may_draw_forms=False, draw_annots=False)
            image = bitmap.to_pil()
            converter = bitmap.get_posconv(source)
            images, total_bytes = [], 0
            for line, rect in found:
                pixels = _image_rect(converter, rect, image.width, image.height)
                if pixels is None:
                    continue
                with image.crop(pixels).convert("RGB") as crop:
                    crop.info.clear()
                    output = io.BytesIO()
                    crop.save(output, format="PNG", compress_level=6)
                    data = output.getvalue()
                    if len(data) > MAX_CROP_BYTES or total_bytes + len(data) > MAX_TOTAL_BYTES:
                        continue
                    images.append({"line": line, "data": data, "mime": "image/png",
                                   "page": page, "width": crop.width, "height": crop.height})
                    total_bytes += len(data)
            return {"images": images}
        finally:
            if image is not None:
                image.close()
            if bitmap is not None:
                bitmap.close()
            if textpage is not None:
                textpage.close()
            source.close()


def _worker_main():
    # The isolated process deliberately imports only this trusted local
    # renderer package and has no application settings or credentials.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from app.vision import images

    try:
        images._limits()
        incoming = sys.stdin.buffer.read(images.MAX_PDF_BYTES + MAX_OPTIONS_BYTES + 5)
        option_size = int.from_bytes(incoming[:4], "big")
        if not 1 <= option_size <= MAX_OPTIONS_BYTES:
            return 1
        options = json.loads(incoming[4:4 + option_size])
        raw = incoming[4 + option_size:]
        lines = options["lines"]
        if (not raw.startswith(b"%PDF-") or len(raw) > images.MAX_PDF_BYTES
                or not isinstance(lines, list) or not 1 <= len(lines) <= MAX_EQUATIONS
                or not all(isinstance(line, str) and _candidate(line) for line in lines)):
            return 1
        result = _render_core(raw, options["page"], options["total_pages"], lines)
        sys.stdout.buffer.write(images._pack(result))
        return 0
    except Exception:
        # Rendering is optional presentation. No worker output contains PDF
        # contents in diagnostic errors, process environment, or log messages.
        return 1


if __name__ == "__main__":
    raise SystemExit(_worker_main())
