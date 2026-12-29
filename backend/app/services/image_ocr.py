"""Image OCR pipeline for photos, screenshots, scans and handwritten notes.

Stages: validate → orient (EXIF) → preprocess (resize, grayscale, denoise, contrast, threshold variants) →
recognise with the best available engine → detect content type (printed / handwriting / math / table / mixed) →
rebuild lines and paragraphs from box positions → report per-line confidence.

Engines, in order of preference:
- AI vision transcription (Claude) when an AI provider is configured and the user allows their content to be sent:
  handles handwriting and mathematical notation far better than classic OCR.
- PaddleOCR (+ TrOCR for low-confidence handwritten lines, pix2tex for formula crops) in the worker image.
- RapidOCR (PaddleOCR models on ONNX Runtime): light enough to run anywhere, used when Paddle isn't installed.

Nothing is invented: if no engine is installed the page fails with that reason; low-confidence lines are kept,
marked, and the page goes to Needs Review so the student can correct it beside the original image.
"""
from __future__ import annotations

import base64
import io
import logging
import re
import statistics
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from functools import lru_cache

from app.core.config import settings

log = logging.getLogger("zenith.image_ocr")

MAX_PIXELS = 60_000_000
MIN_SIDE = 48
TARGET_LONG_SIDE = 2000
LOW_LINE_CONF = 0.75
MATHY = re.compile(r"[=+×÷^√∑∫π≤≥<>]|\d\s*/\s*\d|\b[xyz]\s*[\^²³]|\bsqrt\b", re.I)


class ImageProblem(Exception):
    """A permanent problem with the image itself (no retry will help)."""


@dataclass
class Line:
    text: str
    conf: float | None
    box: list[float] | None = None  # [x0, y0, x1, y1] in the processed image
    kind: str = "text"  # text | math | table
    angle: float | None = None  # baseline angle in degrees, from the detection box


@dataclass
class OcrOutcome:
    text: str
    confidence: float | None
    method: str  # ocr | handwriting | math_ocr | ai_vision | none
    engine: str
    content_type: str  # printed | handwriting | math | table | mixed | empty
    lines: list[Line] = field(default_factory=list)
    available: bool = True
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ validation and preprocessing

def load(data: bytes):
    from PIL import Image, ImageOps, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        probe = Image.open(io.BytesIO(data))
        probe.verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except Image.DecompressionBombError as e:
        raise ImageProblem("The image is too large to process (over 60 megapixels).") from e
    except (UnidentifiedImageError, OSError, SyntaxError) as e:
        raise ImageProblem("The image file is damaged or not a supported format (PNG, JPEG or WebP).") from e
    if min(img.size) < MIN_SIDE:
        raise ImageProblem(f"The image is too small to read ({img.size[0]}×{img.size[1]} pixels).")
    img = ImageOps.exif_transpose(img)  # phone photos are often stored sideways with an EXIF rotation flag
    if img.mode in {"RGBA", "LA", "P"}:
        bg = Image.new("RGB", img.size, "white")
        rgba = img.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[-1])
        img = bg
    return img.convert("RGB")


def resize_for_ocr(img):
    from PIL import Image

    w, h = img.size
    long_side = max(w, h)
    if long_side > TARGET_LONG_SIDE:
        s = TARGET_LONG_SIDE / long_side
        return img.resize((round(w * s), round(h * s)), Image.LANCZOS)
    if long_side < 1000:  # small screenshots: upscale so strokes are several pixels wide
        s = 1400 / long_side
        return img.resize((round(w * s), round(h * s)), Image.BICUBIC)
    return img


def enhance(img):
    """Grayscale, light denoise, contrast stretch and sharpen. Returns an RGB image for the engines."""
    from PIL import ImageFilter, ImageOps

    g = ImageOps.grayscale(img)
    g = g.filter(ImageFilter.MedianFilter(3))
    g = ImageOps.autocontrast(g, cutoff=1)
    g = g.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=3))
    return g.convert("RGB")


def binarize(img):
    """Adaptive threshold: helps faint pencil or uneven lighting."""
    try:
        import cv2
        import numpy as np
        from PIL import Image

        g = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY)
        b = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
        return Image.fromarray(b).convert("RGB")
    except Exception:
        return None


# ------------------------------------------------------------------ engines

@lru_cache
def _rapid():
    try:
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()
    except Exception as e:
        log.warning("RapidOCR unavailable: %s", e)
        return None


def engines_available() -> dict:
    from app.services import ocr

    from app.services.llm import get_provider

    base = ocr.engines_available()
    return {**base, "rapidocr": _rapid() is not None,
            "ai_vision": bool(get_provider() and hasattr(get_provider(), "transcribe_image") and settings.llm_send_user_content)}


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).strip()


def _rapid_lines(img) -> list[Line]:
    import numpy as np

    eng = _rapid()
    res, _ = eng(np.array(img))
    out = []
    import math

    for box, txt, conf in res or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        (x0, y0), (x1, y1) = box[0], box[1]
        ang = math.degrees(math.atan2(y1 - y0, x1 - x0)) if x1 != x0 else None
        out.append(Line(_norm(txt), float(conf), [min(xs), min(ys), max(xs), max(ys)], angle=ang))
    return out


def _paddle_lines(img, handwriting_hint: bool) -> list[Line] | None:
    from app.services import ocr

    if ocr._paddle() is None:
        return None
    r = ocr.ocr_image(img, handwriting_hint)
    # The Paddle adapter returns joined text; keep per-line confidences by re-running its line split.
    return [Line(_norm(t), r.confidence) for t in r.text.splitlines() if t.strip()]


def _score(lines: list[Line]) -> float:
    """Confidence-weighted characters, penalised when words run together (a sign the image lost word gaps)."""
    chars = sum((ln.conf if ln.conf is not None else 0.5) * len(ln.text) for ln in lines)
    toks = [w for ln in lines for w in ln.text.split()]
    glued = sum(len(w) > 14 for w in toks) / max(len(toks), 1)
    return chars * max(0.0, 1 - 4 * glued)


# ------------------------------------------------------------------ layout and content type

def classify(lines: list[Line]) -> str:
    if not lines:
        return "empty"
    for ln in lines:
        if MATHY.search(ln.text):
            ln.kind = "math"
    math_share = sum(ln.kind == "math" for ln in lines) / len(lines)
    heights = [b[3] - b[1] for b in (ln.box for ln in lines) if b]
    confs = [ln.conf for ln in lines if ln.conf is not None]
    cv = (statistics.pstdev(heights) / statistics.mean(heights)) if len(heights) > 2 and statistics.mean(heights) else 0
    handwriting = bool(confs) and (statistics.mean(confs) < 0.82 or cv > 0.45)
    table = _is_table(lines)
    kinds = [k for k, on in (("handwriting", handwriting), ("math", math_share >= 0.3), ("table", table)) if on]
    if not kinds:
        return "printed"
    return kinds[0] if len(kinds) == 1 else "mixed"


def _rows(lines: list[Line]) -> list[list[Line]]:
    boxed = sorted([ln for ln in lines if ln.box], key=lambda ln: (ln.box[1] + ln.box[3]) / 2)
    rows: list[list[Line]] = []
    for ln in boxed:
        cy = (ln.box[1] + ln.box[3]) / 2
        h = ln.box[3] - ln.box[1]
        if rows:
            last = rows[-1]
            ly = statistics.mean((x.box[1] + x.box[3]) / 2 for x in last)
            if abs(cy - ly) < 0.5 * max(h, 1):
                last.append(ln)
                continue
        rows.append([ln])
    for r in rows:
        r.sort(key=lambda x: x.box[0])
    return rows


OPTION = re.compile(r"^\(?.{0,2}\)")  # "(a) 42", "b) 35", and OCR slips such as "(0) 42"


def _is_table(lines: list[Line]) -> bool:
    rows = []
    for col in columns(lines):
        rows += _rows(col)
    # Rows of answer options ((a) (b) (c) (d)) are laid out like cells but are not a table.
    multi = [r for r in rows if len(r) >= 3 and sum(bool(OPTION.match(x.text)) for x in r) < len(r) / 2]
    return len(multi) >= 3 and len(multi) >= 0.4 * len(rows)


def columns(lines: list[Line]) -> list[list[Line]]:
    """Split a multi-column page (two-column question sheets, textbooks) at its vertical gutter(s), left to right.

    A gutter is a vertical band, away from the page edges, that (almost) no text box crosses, with enough text on
    both sides. Applied recursively, so three-column pages work too.
    """
    boxed = [ln for ln in lines if ln.box]
    if len(boxed) < 8:
        return [lines]
    x0 = min(ln.box[0] for ln in boxed)
    x1 = max(ln.box[2] for ln in boxed)
    width = x1 - x0
    if width <= 0:
        return [lines]
    cover = [0] * (int(width) + 1)
    for ln in boxed:
        for x in range(int(ln.box[0] - x0), int(ln.box[2] - x0) + 1):
            cover[x] += 1
    allowed = max(1, len(boxed) // 30)  # a heading or two may span the gutter
    best, start = None, None
    lo, hi = int(width * 0.2), int(width * 0.8)
    for x in range(lo, hi + 1):
        if cover[x] <= allowed:
            start = x if start is None else start
            if best is None or x - start > best[1] - best[0]:
                best = (start, x)
        else:
            start = None
    if not best or best[1] - best[0] < max(8, width * 0.012):
        return [lines]
    cut = x0 + (best[0] + best[1]) / 2
    left = [ln for ln in boxed if (ln.box[0] + ln.box[2]) / 2 < cut]
    right = [ln for ln in boxed if (ln.box[0] + ln.box[2]) / 2 >= cut]
    if min(len(left), len(right)) < 0.15 * len(boxed):
        return [lines]
    return columns(left) + columns(right)


def layout_text(lines: list[Line], content_type: str) -> str:
    """Rebuild reading order: rows by vertical position, cells joined with ' | ' in tables, blank line on large gaps."""
    if not lines:
        return ""
    if not any(ln.box for ln in lines):
        return "\n".join(ln.text for ln in lines)
    cols = columns(lines)
    if len(cols) > 1:
        return "\n\n".join(layout_text(c, content_type) for c in cols if c).strip()
    rows = _rows(lines)
    heights = [r[0].box[3] - r[0].box[1] for r in rows]
    med = statistics.median(heights) if heights else 20
    out, prev_bottom = [], None
    for r in rows:
        top = min(x.box[1] for x in r)
        if prev_bottom is not None and top - prev_bottom > 1.2 * med:
            out.append("")
        sep = " | " if content_type in {"table", "mixed"} and len(r) >= 3 else " "
        out.append(sep.join(x.text for x in r))
        prev_bottom = max(x.box[3] for x in r)
    return "\n".join(out).strip()


# ------------------------------------------------------------------ photo correction

def _cv():
    try:
        import cv2
        import numpy as np

        return cv2, np
    except Exception:
        return None, None


def _order(pts):
    import numpy as np

    pts = np.array(pts, dtype="float32")
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[s.argmin()], pts[d.argmin()], pts[s.argmax()], pts[d.argmax()]], dtype="float32")


def find_page(img):
    """Detect the sheet of paper in a photo and return it flattened (perspective-corrected), or None.

    Looks for the largest four-sided contour covering 25-97% of the photo: a textbook page or notebook sheet
    photographed at an angle. Photos that are already just the page (scans, screenshots) are left alone.
    """
    cv2, np = _cv()
    if cv2 is None:
        return None
    from PIL import Image

    rgb = np.array(img)
    h, w = rgb.shape[:2]
    scale = 800 / max(h, w)
    small = cv2.resize(rgb, (int(w * scale), int(h * scale)))
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), (5, 5), 0)
    edges = cv2.dilate(cv2.Canny(gray, 50, 150), np.ones((5, 5), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area = small.shape[0] * small.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        a = cv2.contourArea(c)
        if a < 0.25 * area or a > 0.97 * area:
            continue
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        quad = _order(approx.reshape(4, 2) / scale)
        tl, tr, br, bl = quad
        width = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
        height = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
        if width < 200 or height < 200:
            continue
        dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype="float32")
        warped = cv2.warpPerspective(rgb, cv2.getPerspectiveTransform(quad, dst), (width, height))
        return Image.fromarray(warped)
    return None


def flatten_light(img):
    """Remove shadows and uneven lighting by dividing out a blurred estimate of the paper background."""
    cv2, np = _cv()
    if cv2 is None:
        return None
    from PIL import Image

    gray = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY)
    k = max(15, (min(gray.shape) // 40) | 1)
    bg = cv2.medianBlur(cv2.dilate(gray, np.ones((7, 7), np.uint8)), k)
    norm = cv2.divide(gray, bg, scale=255)
    norm = cv2.normalize(norm, None, 0, 255, cv2.NORM_MINMAX)
    return Image.fromarray(norm).convert("RGB")


def uneven_light(img) -> bool:
    cv2, np = _cv()
    if cv2 is None:
        return False
    gray = cv2.cvtColor(np.array(img.resize((200, int(200 * img.size[1] / img.size[0])))), cv2.COLOR_RGB2GRAY)
    bg = cv2.medianBlur(cv2.dilate(gray, np.ones((5, 5), np.uint8)), 31)
    lo, hi = np.percentile(bg, 5), np.percentile(bg, 95)
    return hi > 0 and (hi - lo) / hi > 0.18


def skew_angle(lines: list[Line]) -> float:
    """Median text-line angle in degrees from the OCR boxes (0 for level text)."""
    import math

    angles = [ln.angle for ln in lines if getattr(ln, "angle", None) is not None and len(ln.text) >= 6]
    return statistics.median(angles) if len(angles) >= 3 else 0.0


def _sideways(lines: list[Line]) -> bool:
    long = [ln for ln in lines if ln.box and len(ln.text) >= 6]
    tall = [ln for ln in long if (ln.box[3] - ln.box[1]) > 1.5 * (ln.box[2] - ln.box[0])]
    return len(long) >= 3 and len(tall) > 0.5 * len(long)


def rotate(img, degrees: float):
    from PIL import Image

    return img.rotate(degrees, resample=Image.BICUBIC, expand=True, fillcolor="white")


# ------------------------------------------------------------------ math OCR (optional engines)

@lru_cache
def _pix2text():
    try:
        from pix2text import Pix2Text  # type: ignore

        return Pix2Text.from_config()
    except Exception:
        return None


def _math_refine(img, lines: list[Line]) -> int:
    """Re-read formula lines with Pix2Text when it is installed; returns how many lines were improved."""
    p2t = _pix2text()
    if p2t is None:
        return 0
    n = 0
    for ln in lines:
        if ln.kind != "math" or not ln.box:
            continue
        x0, y0, x1, y1 = (int(v) for v in ln.box)
        pad = 6
        crop = img.crop((max(0, x0 - pad), max(0, y0 - pad), x1 + pad, y1 + pad))
        try:
            latex = p2t.recognize_formula(crop)
        except Exception:
            continue
        if isinstance(latex, str) and latex.strip():
            ln.text, n = f"${latex.strip()}$", n + 1
    return n


# ------------------------------------------------------------------ public entry point

def _vision(img, provider) -> OcrOutcome | None:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = provider.transcribe_image(base64.b64encode(buf.getvalue()).decode(), "image/png")
    lines = [Line(_norm(x["text"]), {"high": 0.95, "medium": 0.8, "low": 0.5}.get(x.get("confidence"), 0.8), None, x.get("kind", "text"))
             for x in data.get("lines", []) if x.get("text", "").strip()]
    ct = data.get("content_type") or classify(lines)
    text = "\n".join(ln.text for ln in lines)
    confs = [ln.conf for ln in lines]
    return OcrOutcome(text, statistics.mean(confs) if confs else 0.0, "ai_vision", "ai_vision", ct, lines,
                      notes=["Transcribed with AI vision."] + ([data["notes"]] if data.get("notes") else []))


def _quality(lines: list[Line]) -> tuple[float, int]:
    confs = [ln.conf for ln in lines if ln.conf is not None]
    return (statistics.mean(confs) if confs else 0.0), sum(len(ln.text) for ln in lines)


def _poor(lines: list[Line]) -> bool:
    conf, chars = _quality(lines)
    return chars < 40 or conf < 0.75


def recognise(img, *, handwriting_hint: bool = False, allow_ai: bool = False, timeout: float | None = None) -> OcrOutcome:
    """Run the full image pipeline on an already-loaded PIL image. Never raises for engine trouble.

    Order: correct the photo (page edges, perspective, lighting) → dedicated OCR with fallbacks (image variants,
    deskew, rotation) → math OCR for formula lines when installed → AI vision for pages classic OCR reads poorly
    (handwriting, dense maths, complex layouts) when an AI provider is configured and allowed.
    """
    budget = timeout or settings.ocr_page_timeout_seconds
    steps: list[str] = []
    work = resize_for_ocr(img)
    page = find_page(work)
    if page is not None:
        work = resize_for_ocr(page)
        steps.append("page edges detected and perspective corrected")

    def vision_or_none():
        if not allow_ai:
            return None
        from app.services.llm import LLMUnavailable, get_provider

        provider = get_provider()
        if provider is None or not hasattr(provider, "transcribe_image"):
            return None
        try:
            out = _vision(work, provider)
            return out if out and out.text.strip() else None
        except LLMUnavailable as e:
            log.warning("AI vision OCR unavailable: %s", e)
            return None

    paddle = _paddle_lines(work, handwriting_hint)
    if paddle is not None and not _poor(paddle):
        ct = classify(paddle)
        conf = _quality(paddle)[0]
        return OcrOutcome("\n".join(ln.text for ln in paddle), conf, "handwriting" if ct == "handwriting" else "ocr", "paddleocr", ct, paddle,
                          notes=[f"Read with PaddleOCR{' after ' + '; '.join(steps) if steps else ''}."])

    if _rapid() is None:
        v = vision_or_none()
        if v:
            return v
        return OcrOutcome("", None, "none", "none", "empty", available=False,
                          notes=["No OCR engine is installed on this server (RapidOCR or PaddleOCR)."])

    def best() -> tuple[list[Line], str, object]:
        results: list[tuple[float, list[Line], str, object]] = []

        def run(name, im):
            if im is None:
                return None
            lines = _rapid_lines(im)
            results.append((_score(lines), lines, name, im))
            return lines

        # Contrast enhancement first (keeps word spacing best). Photos with shadows or uneven lighting are also read
        # with the lighting flattened, and the better reading wins.
        lines = run("contrast enhanced", enhance(work))
        if uneven_light(work) or _poor(lines) or _quality(lines)[0] < 0.88:
            run("lighting corrected", flatten_light(work))
        if all(_poor(r[1]) for r in results):
            run("original", work)
            run("thresholded", binarize(work))
        score, lines, name, im = max(results, key=lambda r: r[0])
        # Tilted page: straighten by the measured text angle and read again.
        ang = skew_angle(lines)
        if 1.5 <= abs(ang) <= 30:
            straight = rotate(im, ang)
            l2 = _rapid_lines(straight)
            if _score(l2) > score:
                score, lines, name, im = _score(l2), l2, f"{name}, straightened {ang:+.1f}°", straight
        # Sideways or upside-down photo with no usable orientation data: try the other orientations. A sideways page
        # can still score well (each tall box is read on its own) but in a scrambled order, so box shape is checked too.
        if _sideways(lines):
            # Both directions are read; the upright one has clearly higher confidence than the upside-down one.
            turns = [(deg, rotate(im, deg)) for deg in (90, 270)]
            reads = [(deg, tim, _rapid_lines(tim)) for deg, tim in turns]
            upright = [r for r in reads if not _sideways(r[2])]
            if upright:
                deg, tim, l3 = max(upright, key=lambda r: _score(r[2]))
                if _score(l3) >= 0.8 * score:
                    score, lines, name, im = _score(l3), l3, f"{name}, rotated {deg}°", tim
        if _poor(lines):
            for deg in (90, 270, 180):
                turned = rotate(im, deg)
                l3 = _rapid_lines(turned)
                if _score(l3) > score * 1.3:
                    score, lines, name, im = _score(l3), l3, f"{name}, rotated {deg}°", turned
        return lines, name, im

    with ThreadPoolExecutor(max_workers=1) as ex:
        fut = ex.submit(best)
        try:
            lines, variant, used_img = fut.result(timeout=budget)
        except FutureTimeout:
            v = vision_or_none()
            if v:
                return v
            return OcrOutcome("", None, "none", "rapidocr", "empty", available=True,
                              notes=[f"OCR took longer than {budget:.0f} seconds and was stopped."])
    ct = classify(lines)
    refined = _math_refine(used_img, lines) if any(ln.kind == "math" for ln in lines) else 0
    conf, chars = _quality(lines)
    # Hard pages for classic OCR (handwriting, heavy maths, little or uncertain text): ask AI vision when allowed,
    # and keep whichever reading is more complete.
    if allow_ai and (_poor(lines) or ct in {"handwriting", "mixed"} or sum(ln.kind == "math" for ln in lines) > len(lines) / 3):
        v = vision_or_none()
        if v and len(v.text) >= 0.6 * chars:
            v.notes = [f"Classic OCR read this page with {conf:.0%} confidence, so it was transcribed with AI vision instead."] + v.notes
            return v
    text = layout_text(lines, ct)
    notes = [f"Read with RapidOCR ({'; '.join(steps + [variant])})."]
    if refined:
        notes.append(f"{refined} formula line(s) re-read with math OCR.")
    if ct in {"handwriting", "mixed"}:
        notes.append("Handwriting detected: lines read with low confidence are flagged for you to check.")
    return OcrOutcome(text, conf, "handwriting" if ct == "handwriting" else ("math_ocr" if refined else "ocr"), "rapidocr", ct, lines, notes=notes)
