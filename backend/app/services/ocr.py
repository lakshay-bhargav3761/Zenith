"""OCR adapters (best effort).

- PaddleOCR for printed scanned pages.
- TrOCR (microsoft/trocr-base-handwritten) re-reads low-confidence line crops, for handwriting.
- pix2tex (LaTeX-OCR) for crops that look like formulas.

All engines are optional. If an engine is missing, the page is reported as needing review
instead of silently producing empty text.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache

log = logging.getLogger("zenith.ocr")


@dataclass
class OcrResult:
    text: str
    confidence: float | None
    method: str  # ocr | handwriting | math_ocr | none
    available: bool


@lru_cache
def _paddle():
    try:
        from paddleocr import PaddleOCR

        return PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    except Exception as e:
        log.warning("PaddleOCR unavailable: %s", e)
        return None


@lru_cache
def _trocr():
    try:
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        name = "microsoft/trocr-base-handwritten"
        return TrOCRProcessor.from_pretrained(name), VisionEncoderDecoderModel.from_pretrained(name)
    except Exception as e:
        log.warning("TrOCR unavailable: %s", e)
        return None


@lru_cache
def _latex_ocr():
    try:
        from pix2tex.cli import LatexOCR

        return LatexOCR()
    except Exception as e:
        log.warning("pix2tex unavailable: %s", e)
        return None


MATHY = re.compile(r"[=+\-×÷^√∑∫π≤≥<>]|\d\s*/\s*\d")


def engines_available() -> dict:
    return {"paddleocr": _paddle() is not None, "trocr": _trocr() is not None, "pix2tex": _latex_ocr() is not None}


def ocr_image(pil_image, handwriting_hint: bool = False) -> OcrResult:
    import numpy as np

    paddle = _paddle()
    if paddle is None:
        return OcrResult("", None, "none", False)
    result = paddle.ocr(np.array(pil_image.convert("RGB")), cls=True) or []
    lines = result[0] if result and result[0] else []
    texts, confs, method = [], [], "ocr"
    trocr = _trocr() if handwriting_hint else None
    latex = _latex_ocr()
    for box, (txt, conf) in lines:
        if conf < 0.75 and (trocr or latex):
            xs, ys = [p[0] for p in box], [p[1] for p in box]
            crop = pil_image.crop((max(min(xs) - 4, 0), max(min(ys) - 4, 0), max(xs) + 4, max(ys) + 4)).convert("RGB")
            if latex and MATHY.search(txt):
                try:
                    txt, conf, method = f"$${latex(crop)}$$", max(conf, 0.6), "math_ocr"
                except Exception:
                    pass
            elif trocr:
                proc, model = trocr
                try:
                    ids = model.generate(proc(images=crop, return_tensors="pt").pixel_values, max_new_tokens=64)
                    txt, method = proc.batch_decode(ids, skip_special_tokens=True)[0], "handwriting"
                except Exception:
                    pass
        texts.append(txt)
        confs.append(float(conf))
    conf = sum(confs) / len(confs) if confs else 0.0
    return OcrResult("\n".join(texts), conf, method, True)
