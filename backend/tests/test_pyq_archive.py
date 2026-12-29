"""CAT paper archive: catalogue, PDF parsing, import pipeline, permissions, review and publication."""
import uuid

import fitz
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import PyqDocument, PyqDraftQuestion, PyqImportJob, PyqQuestionSource
from app.services import pyq_archive as pa

SLOTS = {2015: 2, 2016: 2, 2017: 2, 2018: 2, 2019: 2, **{y: 3 for y in range(2020, 2027)}}


def make_pdf(pages: list[str], tag: str = "") -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(36, 36, 560, 800), text + (f"\n{tag}" if tag else ""), fontsize=8)
    return doc.tobytes()


PASSAGE = ("Rivers carry sediment from the mountains to the plains, and the delta grows a little every year. "
           "Engineers who straighten rivers often find that the delta stops growing and begins to erode. ") * 2
DILR_SET = ("Five friends A, B, C, D and E sat in a row. Q.1\nA sat at one end and B sat next to C. "
            "D did not sit next to E. The friends then swapped seats in pairs so that nobody kept a neighbour. ") * 2


def iim_paper(year: int = 2024, slot: int = 1, tag: str = "") -> bytes:
    p1 = f"""CAT {year} - Slot {slot} | Question Paper
Section : VARC
Question Type : MCQ
Question ID : 111
Comprehension:
{PASSAGE}
Q.1
What happens when engineers straighten rivers?
Options 1. The delta grows faster
2. The delta stops growing and erodes
3. The river dries up
4. Sediment increases
Question Type : MCQ
Question ID : 112
Comprehension:
{PASSAGE}
Q.2
The passage is mainly about
Options 1. Rivers and deltas
2. Mountains
3. Engineering careers
4. Rainfall
Question Type : SA
Question ID : 113
Q.3
The four sentences given below, when properly sequenced, form a paragraph. Enter the sequence.
Type in the answer: ____________________"""
    p2 = f"""Section : DILR
Q.1
{DILR_SET}
Who sat at the other end?
Options 1. B
2. C
3. D
4. E
Q.2
{DILR_SET}
How many seatings are possible?
Type in the answer: ____________________
Section : QA
Q.1
Options 1.
2.
3.
4.
1 / 2"""
    return make_pdf([p1, p2], tag)


def test_parser_keeps_passages_and_sets_together_and_flags_images():
    items = pa.structure(pa.parse_iim_layout(fitz.open(stream=iim_paper(), filetype="pdf")))
    got = [(x.subject, x.number, x.qtype) for x in items]
    # The stray "Q.1" inside the DILR data is text, not a new question.
    assert got == [("VARC", 1, "mcq"), ("VARC", 2, "mcq"), ("VARC", 3, "tita"), ("DILR", 1, "mcq"), ("DILR", 2, "tita"), ("QA", 1, "mcq")]
    v1, v2, v3, d1, d2, q1 = items
    assert v1.group_key == v2.group_key and v1.group_kind == "rc_passage" and "delta" in v1.group_context
    assert v3.group_key is None
    assert d1.group_key == d2.group_key and d1.group_kind == "dilr_set" and "Five friends" in d1.group_context
    assert "Five friends" not in d1.stem and d1.stem.startswith("Who sat")
    assert v1.options[1] == "The delta stops growing and erodes"
    assert q1.needs_review and "image" in q1.note
    assert not v1.needs_review


def test_inspect_counts_and_completeness():
    info = pa.inspect_pdf(iim_paper(), 2024, None)
    assert info["section_counts"] == {"VARC": 3, "DILR": 2, "QA": 1}
    assert info["expected_questions"] == 68 and info["completeness"] == "partial"
    assert info["text_layer"] == "full" and info["year_matches"]
    with pytest.raises(pa.ImportProblem) as e:
        pa.inspect_pdf(b"%PDF-1.4 garbage", 2024, None)
    assert e.value.code == "corrupt"


def test_file_names_and_url_guard():
    assert pa.file_name_for(2024, 1, None, "full_paper", "third_party_copy") == "CAT_2024_SLOT_1.pdf"
    assert pa.file_name_for(2026, 2, None, "full_paper", "memory_based") == "CAT_2026_SLOT_2_MEMORY_BASED.pdf"
    assert pa.file_name_for(2016, 1, "QA", "section_with_solutions", "reconstructed") == "CAT_2016_SLOT_1_QA_WITH_SOLUTIONS_RECONSTRUCTED.pdf"
    for bad in ("http://127.0.0.1/x.pdf", "http://10.0.0.5/x.pdf", "ftp://example.org/x.pdf", "file:///etc/passwd"):
        with pytest.raises(pa.ImportProblem):
            pa._check_public_url(bad)


def test_archive_lists_every_year_and_real_slots(user):
    r = user.get("/api/v1/pyq/archive")
    assert r.status_code == 200, r.text
    years = r.json()["years"]
    assert [y["year"] for y in years] == list(range(2026, 2014, -1))
    for y in years:
        assert len(y["slots"]) == SLOTS[y["year"]], y["year"]
    docs = [d for y in years for s in y["slots"] for d in s["documents"]]
    assert len(docs) >= 160
    # Nothing is stored without permission, and nothing claims to be an official/verified source.
    assert not any(d["stored"] or d["actions"]["download"] for d in docs)
    assert all(d["actions"]["open"].startswith("https://") and d["actions"]["open_external"] for d in docs)
    assert not any(d["verification"] in ("verified_source", "rejected") for d in docs)
    assert all(d["permission"] == "permission_pending" and d["license_note"] for d in docs)
    by_year = {y["year"]: y for y in years}
    # Every 2017-2026 slot has a complete paper (as an external link); 2015/2016 are reconstructions only.
    for y in range(2017, 2027):
        assert all(s["status"] == "link_only" for s in by_year[y]["slots"]), y
    for y in (2015, 2016):
        assert all(s["status"] in ("partial", "reconstructed") for s in by_year[y]["slots"]), y
    s26 = by_year[2026]["slots"]
    assert [str(s["exam_date"]) for s in s26] == ["2026-11-29"] * 3
    full26 = [d for d in s26[0]["documents"] if d["subject"] is None and d["completeness"] == "complete"]
    assert full26 and full26[0]["question_count"] == 68 and full26[0]["section_counts"] == {"VARC": 24, "DILR": 22, "QA": 22}
    # The mislabelled BYJU'S file is not shown.
    assert not any("byjus" in d["actions"]["open"] for d in docs)


def fake_fetch(data: bytes):
    return lambda url: data


def new_job(db, **over) -> PyqImportJob:
    req = dict(source_url=f"https://example.org/{uuid.uuid4()}.pdf", year=2024, slot_number=1, subject=None, doc_type="full_paper",
               publisher="Test Publisher", verification="third_party_copy", permission="link_only",
               license_note="Publisher allows linking only.", has_answer_key=False, answer_key_kind="none", has_solutions=False)
    req.update(over)
    job = PyqImportJob(request=req, log=[])
    db.add(job)
    db.commit()
    return job


def test_link_only_import_checks_then_discards_file(client_factory):
    with SessionLocal() as db:
        job = pa.run_import(db, new_job(db).id, fetch=fake_fetch(iim_paper(tag=str(uuid.uuid4()))))
        assert job.status == "done", job.log
        doc = db.get(PyqDocument, job.document_id)
        assert doc.storage_key is None and not doc.published
        assert doc.page_count == 2 and doc.sha256 and doc.file_name == "CAT_2024_SLOT_1.pdf"
        assert doc.section_counts == {"VARC": 3, "DILR": 2, "QA": 1} and doc.completeness == "partial"
        assert not db.scalars(select(PyqDraftQuestion).where(PyqDraftQuestion.document_id == doc.id)).first()
        assert any("discarded" in e["msg"] for e in job.log)


def test_duplicates_wrong_year_and_non_pdf_fail_cleanly(client_factory):
    data = iim_paper(tag=str(uuid.uuid4()))
    with SessionLocal() as db:
        first = pa.run_import(db, new_job(db).id, fetch=fake_fetch(data))
        dup = pa.run_import(db, new_job(db).id, fetch=fake_fetch(data))
        assert dup.status == "duplicate" and dup.document_id == first.document_id
        wrong = pa.run_import(db, new_job(db, year=2019).id, fetch=fake_fetch(iim_paper(2024, tag=str(uuid.uuid4()))))
        assert wrong.status == "failed" and wrong.error == "year_mismatch"

        def not_pdf(url):
            raise pa.ImportProblem("not_pdf", "The link did not return a PDF file.")

        bad = pa.run_import(db, new_job(db).id, fetch=not_pdf)
        assert bad.status == "failed" and bad.error == "not_pdf" and bad.document_id is None


def test_permitted_import_review_approve_and_practice(user):
    with SessionLocal() as db:
        job = pa.run_import(db, new_job(db, year=2022, slot_number=2, permission="rehost_permitted",
                                        license_note="Written permission from Test Publisher, 2026-12-01, ref TP-7.").id,
                            fetch=fake_fetch(iim_paper(2022, 2, tag=str(uuid.uuid4()))))
        assert job.status == "done", job.log
        doc = db.get(PyqDocument, job.document_id)
        assert doc.storage_key and doc.storage_key.endswith("CAT_2022_SLOT_2.pdf")
        doc_id = doc.id
    drafts = user.get(f"/api/v1/admin/pyq/documents/{doc_id}/drafts").json()
    assert [(d["subject"], d["number"]) for d in drafts][:3] == [("VARC", 1), ("VARC", 2), ("VARC", 3)]
    v1 = drafts[0]
    from app.services import taxonomy
    varc_topic = next(c for c, tp in taxonomy.topics().items() if tp.subject == "VARC")
    qa_topic = next(c for c, tp in taxonomy.topics().items() if tp.subject == "QA")
    # A topic from another section is refused.
    assert user.patch(f"/api/v1/admin/pyq/drafts/{v1['id']}", json={"topic_code": qa_topic}).status_code == 200
    r = user.post(f"/api/v1/admin/pyq/drafts/{v1['id']}/approve")
    assert r.status_code == 422 and "topic" in r.json()["detail"]
    # No answer, no approval: nothing is invented.
    assert user.patch(f"/api/v1/admin/pyq/drafts/{v1['id']}", json={"topic_code": varc_topic}).status_code == 200
    r = user.post(f"/api/v1/admin/pyq/drafts/{v1['id']}/approve")
    assert r.status_code == 422 and "answer" in r.json()["detail"]
    # Answers can't be called official for a third-party document.
    r = user.patch(f"/api/v1/admin/pyq/drafts/{v1['id']}", json={"correct_answer": "B", "answer_kind": "official"})
    assert r.status_code == 422
    r = user.patch(f"/api/v1/admin/pyq/drafts/{v1['id']}", json={"correct_answer": "B", "answer_kind": "third_party"})
    assert r.status_code == 200, r.text
    r = user.post(f"/api/v1/admin/pyq/drafts/{v1['id']}/approve")
    assert r.status_code == 200, r.text
    qid = r.json()["question_id"]
    with SessionLocal() as db:
        src = db.get(PyqQuestionSource, qid)
        assert src.document_id == doc_id and src.page_number == 1 and src.answer_kind == "third_party"
    # The question is practisable through the normal PYQ flow and records an attempt.
    page = user.get("/api/v1/pyq/questions", params={"year": 2022, "subject": "VARC"}).json()
    q = next(x for x in page["items"] if x["id"] == qid)
    assert q["group_id"] and any("delta" in g["context"] for g in page["groups"])
    r = user.post(f"/api/v1/pyq/questions/{qid}/attempt", json={"answer": "B", "time_seconds": 30})
    assert r.status_code == 200 and r.json()["is_correct"] is True
    assert "Third-party answer key" in r.json()["question"]["answer_key_source"]
    # A failed MCQ with image options cannot be approved.
    qa = next(d for d in drafts if d["subject"] == "QA")
    assert qa["needs_review"] and "image" in qa["review_note"]


def test_admin_import_api_validates_slots_and_publication(user):
    body = dict(source_url=f"https://example.org/{uuid.uuid4()}.pdf", year=2017, slot_number=3, doc_type="full_paper",
                publisher="X Publisher", verification="third_party_copy", permission="link_only", license_note="Linking only.")
    r = user.post("/api/v1/admin/pyq/imports", json=body)
    assert r.status_code == 422 and "no slot 3" in r.json()["detail"]
    r = user.post("/api/v1/admin/pyq/imports", json=body | {"year": 2026, "slot_number": 3})
    assert r.status_code == 202 and r.json()["status"] == "queued"
    r = user.post("/api/v1/admin/pyq/imports", json=body | {"year": 2026, "slot_number": 3, "answer_key_kind": "official"})
    assert r.status_code == 422
    with SessionLocal() as db:
        rejected = db.scalar(select(PyqDocument).where(PyqDocument.verification == "rejected"))
        rid = rejected.id
    assert user.post(f"/api/v1/admin/pyq/documents/{rid}/publish", json={"published": True}).status_code == 409
    cov = user.get("/api/v1/admin/pyq/coverage").json()
    assert [c["year"] for c in cov] == list(range(2015, 2027))
    assert cov[1]["unassigned_or_rejected"]  # the rejected 2016 file is reported, not hidden
    md = user.get("/api/v1/admin/pyq/coverage.md").text
    assert "## CAT 2026" in md and "Rejected:" in md


def test_paper_status_is_the_students_own_and_can_be_cleared(user):
    def slot():
        y = next(y for y in user.get("/api/v1/pyq/archive").json()["years"] if y["year"] == 2024)
        return y["slots"][0]["progress"]
    assert slot() == {"status": "not_attempted", "tracked": False, "attempted": 0}
    for s in ("in_progress", "completed", "not_attempted"):
        assert user.put("/api/v1/pyq/papers/2024/1/status", json={"status": s}).status_code == 200
        assert slot()["status"] == s
    assert user.put("/api/v1/pyq/papers/2024/9/status", json={"status": "completed"}).status_code == 404
    assert user.put("/api/v1/pyq/papers/2024/1/status", json={"status": "done"}).status_code == 422
