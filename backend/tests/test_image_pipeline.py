"""Images go through the same pipeline as PDFs: OCR -> structure -> syllabus/concept classification -> index ->
grounded practice generation with page references."""
import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services import image_ocr, structure
from app.services.processing import process_resource
from tests.test_image_ocr import detail
from tests.test_resources import upload

needs_ocr = pytest.mark.skipif(image_ocr._rapid() is None and not image_ocr.engines_available().get("paddleocr"),
                               reason="no OCR engine installed")

SHEET = [
    "Percentages",
    "1. A price rises by 20% and then falls by 10%.",
    "What is the net percentage change?",
    "(a) 8% (b) 10% (c) 12% (d) 6%",
    "2. In an election, a candidate got 55% of the votes",
    "and won by 1200 votes. Find the total votes.",
    "(a) 10000 (b) 12000 (c) 14000 (d) 15000",
]


def sheet(lines=SHEET, tilt: float = 0.0, size=(1300, 820), shadow=False) -> bytes:
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=40)
    for i, line in enumerate(lines):
        d.text((60, 40 + i * 105), line, fill="black", font=font)
    if shadow:
        # A soft shadow across the right side, as when a phone is held over the page.
        over = Image.new("L", size, 0)
        od = ImageDraw.Draw(over)
        for x in range(size[0] // 2, size[0]):
            od.line([(x, 0), (x, size[1])], fill=int(110 * (x - size[0] / 2) / (size[0] / 2)))
        img = Image.composite(Image.new("RGB", size, (90, 90, 90)), img, over)
    if tilt:
        img = img.rotate(tilt, expand=True, fillcolor="white")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    return buf.getvalue()


# ------------------------------------------------------------------ structure (no OCR needed)

def test_segment_keeps_questions_with_their_options():
    blocks = structure.segment("\n".join(SHEET))
    qs = [b for b in blocks if b.kind == "question"]
    assert [q.number for q in qs] == [1, 2]
    assert qs[0].options == ["8%", "10%", "12%", "6%"]
    assert "net percentage change" in qs[0].text and "(d) 6%" in qs[0].text
    assert blocks[0].kind == "heading" and blocks[0].text == "Percentages"


def test_concepts_detected_from_content():
    found = {f["id"] for f in structure.detect_concepts("\n".join(SHEET), "QA.ARITH.PERCENT")}
    assert {"PCT.SUCCESSIVE", "PCT.ELECTION"} <= found
    code, conf, in_scope, concepts = structure.classify_block("A dishonest milkman mixes 1 litre of water with every 3 litres of milk.")
    assert in_scope and code and code.startswith("QA.ARITH") and concepts


# ------------------------------------------------------------------ full pipeline

@needs_ocr
def test_photo_is_read_structured_classified_and_completed(user):
    res = upload(user, "percent sheet.jpg", sheet(tilt=6, shadow=True))
    process_resource(res["id"], 0)
    d = detail(user, res["id"])
    assert d["status"] == "completed", (d["status"], d.get("status_detail"))
    stages = [x["stage"] for x in d["jobs"][0]["log"]]
    assert stages[:3] == ["preprocessing", "ocr_processing", "extracting"] and {"structuring", "embedding", "indexing"} <= set(stages)
    assert "QA" in d["classification"]["subjects"]
    assert d["classification"]["structure"]["questions"] == 2
    assert {"PCT.SUCCESSIVE", "PCT.ELECTION"} & {c["id"] for c in d["classification"]["concepts"]}
    page = user.get(f"/api/v1/resources/{res['id']}/pages/1").json()
    assert "net percentage change" in page["text"].lower()
    assert page["ocr_meta"]["notes"] and any(b["kind"] == "question" and b.get("options") for b in page["blocks"])
    chunks = user.get(f"/api/v1/resources/{res['id']}/chunks").json()
    assert chunks and chunks[0]["topic_code"] == "QA.ARITH.PERCENT" and chunks[0]["concepts"]


@needs_ocr
def test_generator_is_grounded_in_the_uploaded_image(user):
    res = upload(user, "election notes.jpg", sheet())
    process_resource(res["id"], 0)
    r = user.post("/api/v1/practice/generate", json={"subject": "QA", "resource_ids": [res["id"]], "difficulty": "medium", "count": 4})
    assert r.status_code == 201, r.text
    s = r.json()
    g = s["generation_report"]["grounding"]
    assert g["resources"] == [res["display_name"]] and g["questions_grounded"] >= 1
    assert all(q["topic_code"].startswith("QA.ARITH.PERCENT") for q in s["questions"]), "topics come from the file"
    plan = [p["concept_id"] for p in s["generation_report"]["plan"]]
    found = {c["id"] for c in g["concepts_in_material"]}
    # Every concept from the material that has a medium-level pattern is used (PCT.CHANGE has none at medium).
    assert {"PCT.ELECTION", "PCT.SUCCESSIVE"} <= found and {"PCT.ELECTION", "PCT.SUCCESSIVE"} <= set(plan)
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import PracticeQuestion

    with SessionLocal() as db:
        stored = list(db.scalars(select(PracticeQuestion).where(PracticeQuestion.session_id == s["id"])))
    cited = [q for q in stored if q.source_refs]
    assert cited and all(ref["resource_id"] == res["id"] and ref["page_start"] == 1 for q in cited for ref in q.source_refs)
    assert all(q.meta["grounding"]["chunk_id"] in q.meta["source_chunk_ids"] for q in cited if q.meta.get("grounding"))


@needs_ocr
def test_partly_unreadable_page_still_indexes_readable_text(user):
    img = Image.open(io.BytesIO(sheet())).convert("RGB")
    d = ImageDraw.Draw(img)
    # Scribble over one line: that part is unreadable, the rest is not.
    for k in range(0, 1200, 7):
        d.line([(60 + k, 455), (75 + k, 510)], fill="black", width=3)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    res = upload(user, "scribbled.jpg", buf.getvalue())
    process_resource(res["id"], 0)
    d = detail(user, res["id"])
    assert d["status"] in {"completed", "needs_review"} and d["status"] != "failed"
    assert user.get(f"/api/v1/resources/{res['id']}/chunks").json(), "readable content is indexed"
    page = user.get(f"/api/v1/resources/{res['id']}/pages/1").json()
    assert "net percentage change" in page["text"].lower()


@needs_ocr
def test_combine_images_into_ordered_document(user):
    a = upload(user, "page one.jpg", sheet(SHEET[:4]))
    b = upload(user, "page two.jpg", sheet(["Ratio and proportion", "3. Divide 900 in the ratio 2 : 3 : 4.", "(a) 200 (b) 300 (c) 400 (d) 450"]))
    r = user.post("/api/v1/resources/combine", json={"resource_ids": [b["id"], a["id"]], "name": "Mixed notes"})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["kind"] == "pdf" and doc["page_count"] == 2
    process_resource(doc["id"], 0)
    p1 = user.get(f"/api/v1/resources/{doc['id']}/pages/1").json()
    p2 = user.get(f"/api/v1/resources/{doc['id']}/pages/2").json()
    assert "ratio" in p1["text"].lower() and "percentage" in p2["text"].lower(), "pages keep the chosen order"
    assert user.get(f"/api/v1/resources/{a['id']}").status_code == 200, "originals are kept unless removal was asked for"
    bad = user.post("/api/v1/resources/combine", json={"resource_ids": [a["id"], a["id"]], "name": "x"})
    assert bad.status_code == 422
