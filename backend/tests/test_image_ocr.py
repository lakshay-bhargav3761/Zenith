"""Image and scanned-PDF processing through the real OCR engine (RapidOCR in development)."""
import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services import image_ocr
from app.services.processing import process_resource
from tests.test_resources import upload

pytestmark = pytest.mark.skipif(image_ocr._rapid() is None and not image_ocr.engines_available().get("paddleocr"),
                                reason="no OCR engine installed")

LINES = ["Percentages", "Successive change formula", "Net change = a + b + ab/100", "Price up 20 then down 10 gives 8 percent"]


def note_image(lines=LINES, fmt="PNG", size=(1400, 900), rotate_exif=False) -> bytes:
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=52)
    for i, line in enumerate(lines):
        d.text((70, 60 + i * (size[1] - 100) // max(len(lines), 1)), line, fill="black", font=font)
    buf = io.BytesIO()
    if rotate_exif:
        # Stored sideways, with an EXIF flag telling viewers to rotate it back (as phone cameras do).
        img = img.rotate(90, expand=True)
        exif = Image.Exif()
        exif[0x0112] = 8
        img.save(buf, format=fmt, exif=exif)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def small(lines=LINES) -> bytes:
    """A compact JPEG version of a note (the test quota is 200 KB)."""
    return note_image(lines, fmt="JPEG", size=(1100, 650))


def scanned_pdf(pages: list[bytes | None]) -> bytes:
    import fitz

    doc = fitz.open()
    for png in pages:
        page = doc.new_page(width=595, height=842)
        if png:
            page.insert_image(fitz.Rect(30, 30, 565, 380), stream=png)
    return doc.tobytes()


def detail(c, rid):
    return c.get(f"/api/v1/resources/{rid}").json()


def test_image_goes_through_ocr_and_is_indexed(user):
    res = upload(user, "percent notes.png", note_image(rotate_exif=False))
    assert res["kind"] == "image" and res["mime_type"] == "image/png"
    process_resource(res["id"], 0)
    d = detail(user, res["id"])
    assert d["status"] in {"completed", "needs_review"}, d
    stages = [x["stage"] for x in d["jobs"][0]["log"]]
    assert stages[:2] == ["preprocessing", "ocr_processing"] and "indexing" in stages
    page = user.get(f"/api/v1/resources/{res['id']}/pages/1").json()
    assert "percentages" in page["text"].lower() and page["lines"] and page["method"] in {"ocr", "handwriting"}
    assert user.get(f"/api/v1/resources/{res['id']}/chunks").json(), "extracted text is chunked and indexed"
    img = user.get(f"/api/v1/resources/{res['id']}/pages/1/image")
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"


def test_exif_rotation_and_jpeg_named_png(user):
    res = upload(user, "sideways.png", note_image(fmt="JPEG", rotate_exif=True))
    assert res["mime_type"] == "image/jpeg", "type comes from the content, not the name"
    process_resource(res["id"], 0)
    page = user.get(f"/api/v1/resources/{res['id']}/pages/1").json()
    assert "formula" in page["text"].lower(), page["text"]


def test_scanned_pdf_pages_fail_independently(user):
    pdf = scanned_pdf([small(), None, small(["Ratio and proportion", "a : b = c : d means ad = bc"])])
    res = upload(user, "scan.pdf", pdf)
    process_resource(res["id"], 0)
    d = detail(user, res["id"])
    assert d["page_count"] == 3
    assert d["failed_pages"] == [2], "the blank page fails on its own"
    assert d["status"] == "needs_review" and "Page 2" in d["status_detail"]
    assert d["pages"][0]["status"] in {"ok", "low_confidence"} and d["pages"][2]["chars"] > 10
    assert user.get(f"/api/v1/resources/{res['id']}/pages/3/image").status_code == 200


def test_damaged_image_fails_with_reason_and_can_be_retried(user):
    bad = b"\xff\xd8\xff\xe0" + b"\x00" * 3000
    res = upload(user, "broken.jpg", bad)
    process_resource(res["id"], 0)  # permanent problem: recorded, not raised
    d = detail(user, res["id"])
    assert d["status"] == "failed" and "damaged" in d["error"]
    r = user.post(f"/api/v1/resources/{res['id']}/reprocess")
    assert r.status_code == 200 and r.json()["status"] == "queued"


def test_correcting_a_page_reindexes(user):
    pdf = scanned_pdf([small(), None])
    res = upload(user, "two pages.pdf", pdf)
    process_resource(res["id"], 0)
    assert detail(user, res["id"])["status"] == "needs_review"
    r = user.put(f"/api/v1/resources/{res['id']}/pages/2", json={"text": "Time and work: work = rate x time. Two pipes fill a tank together."})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["failed_pages"] == [] and d["pages"][1]["status"] == "corrected"
    p2 = user.get(f"/api/v1/resources/{res['id']}/pages/2").json()
    assert p2["original_text"] == "" and "pipes" in p2["text"]
    if d["low_confidence_pages"] == []:
        assert d["status"] == "completed"


def test_same_file_twice_is_stored_once(user):
    data = small(["Averages", "Sum equals average times count"])
    before = user.get("/api/v1/resources/storage").json()["used_bytes"]
    a = upload(user, "avg.png", data)
    b = upload(user, "avg copy.png", data)
    assert b["id"] == a["id"] and b.get("duplicate") is True
    after = user.get("/api/v1/resources/storage").json()["used_bytes"]
    assert after - before == len(data), "storage counts the file once"
    lst = user.get("/api/v1/resources", params={"kind": "txt"}).json()
    assert lst["total"] == 0 and lst["library_total"] >= 1, "filters can be told apart from an empty library"
