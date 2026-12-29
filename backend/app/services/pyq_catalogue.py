"""Bundled CAT paper catalogue (app/data/pyq/catalogue.json) and the coverage report.

The catalogue records every CAT 2015–2026 slot and every PDF that was downloaded and inspected for it. Seeding only adds
rows that are missing, so corrections an administrator makes later are never overwritten.

    python -m app.services.pyq_catalogue            # seed the database
    python -m app.services.pyq_catalogue --report   # also write docs/PYQ_COVERAGE.md
    python -m app.services.pyq_catalogue --refresh  # re-apply the catalogue to its own rows (overwrites manual corrections)
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PyqDocument, PyqSession
from app.services.pyq_archive import LAST_YEAR, coverage

CATALOGUE_FILE = Path(__file__).resolve().parents[1] / "data" / "pyq" / "catalogue.json"
DOC_FIELDS = ("year", "slot_number", "subject", "doc_type", "title", "file_name", "publisher", "source_url", "source_page_url",
              "verification", "verification_note", "permission", "license_note", "sha256", "size_bytes", "page_count", "pdf_title",
              "text_layer", "question_count", "expected_questions", "section_counts", "completeness", "completeness_checked",
              "has_answer_key", "answer_key_kind", "has_solutions", "published")


@lru_cache
def load() -> dict:
    return json.loads(CATALOGUE_FILE.read_text(encoding="utf-8"))


def seed(db: Session, refresh: bool = False) -> dict:
    cat = load()
    have = {(s.year, s.slot_number) for s in db.scalars(select(PyqSession))}
    added_s = 0
    for s in cat["sessions"]:
        if (s["year"], s["slot_number"]) not in have:
            db.add(PyqSession(year=s["year"], slot_number=s["slot_number"], exam_date=date.fromisoformat(s["exam_date"]),
                              time_window=s.get("time_window"), date_source=s.get("date_source", "")))
            added_s += 1
    existing = {d.source_url: d for d in db.scalars(select(PyqDocument))}
    added_d = updated = 0
    for d in cat["documents"]:
        if row := existing.get(d["source_url"]):
            if refresh:
                for k in DOC_FIELDS:
                    setattr(row, k, d.get(k))
                updated += 1
            continue
        row = PyqDocument(**{k: d.get(k) for k in DOC_FIELDS})
        row.downloaded_at = datetime.fromisoformat(d["downloaded_at"])
        row.checked_at = datetime.fromisoformat(d["checked_at"])
        db.add(row)
        added_d += 1
    db.commit()
    return {"sessions_added": added_s, "documents_added": added_d, "documents_refreshed": updated}


STATUS_TEXT = {
    "available": "Available in Zenith",
    "link_only": "Complete paper available (external link; permission to store in Zenith pending)",
    "memory_based": "Memory-based only",
    "reconstructed": "Reconstructed only",
    "partial": "Partial only",
    "unavailable": "Unavailable",
}
VER_TEXT = {"verified_source": "Verified source", "third_party_copy": "Third-party copy", "memory_based": "Memory-based",
            "partial": "Partial", "reconstructed": "Reconstructed", "unverified": "Unverified", "rejected": "Rejected"}
PERM_TEXT = {"rehost_permitted": "Stored in Zenith", "link_only": "Link only", "permission_pending": "Permission pending",
             "not_permitted": "Not permitted"}


def report_markdown(db: Session) -> str:
    cat = load()
    cov = coverage(db)
    out = [
        "# CAT previous-year papers: coverage report",
        "",
        f"Generated from the Zenith database. Sources checked on {cat['checked_on']}.",
        "",
        cat["about"],
        "",
        "## Summary",
        "",
        "| Year | Slots held | Slot status | Questions in practice bank |",
        "|---|---|---|---|",
    ]
    for y in cov:
        statuses = ", ".join(f"S{s['slot']}: {STATUS_TEXT[s['status']]}" for s in y["slots"]) or "No slots recorded"
        out.append(f"| {y['year']} | {len(y['slots'])} | {statuses} | {y['imported_questions']} |")
    counts = {}
    for y in cov:
        for s in y["slots"]:
            counts[s["status"]] = counts.get(s["status"], 0) + 1
    out += ["", "Slot totals: " + ", ".join(f"{STATUS_TEXT[k]}: {v}" for k, v in sorted(counts.items())) + ".", "",
            "**Not every slot is fully available inside Zenith.** No slot has a PDF or questions stored in Zenith, because no "
            "publisher grants permission to redistribute. Complete papers are available as external links for every "
            f"slot from 2017 to {LAST_YEAR}; 2015 and 2016 exist only as partial coaching-site reconstructions.", ""]
    for y in cov:
        out += [f"## CAT {y['year']}", ""]
        for s in y["slots"]:
            when = s["exam_date"] + (f", {s['time']}" if s["time"] else "")
            out += [f"### Slot {s['slot']} ({when}): {STATUS_TEXT[s['status']]}", "",
                    "Sections: " + ", ".join(f"{k} {v}" for k, v in s["subjects"].items()) + ".", ""]
            if s["missing"]:
                out += ["Missing: " + "; ".join(s["missing"]) + ".", ""]
            out += ["| File | Publisher | Type | Questions | Answer key | Verification | Permission |", "|---|---|---|---|---|---|---|"]
            for d in s["documents"]:
                q = f"{d['questions']} of {d['expected']}" if d["questions"] is not None else f"not confirmed (of {d['expected']})"
                ak = "yes (third-party)" if d["answer_key"] else "no"
                name = f"[{d['file_name']}]({d['source_url']})"
                out.append(f"| {name}{'' if d['published'] else ' (not published)'} | {d['publisher']} | {d['type'].replace('_', ' ')}"
                           f"{' · ' + d['subject'] if d['subject'] else ''} | {q} | {ak} | {VER_TEXT[d['verification']]} | {PERM_TEXT[d['permission']]} |")
            out.append("")
        for r in y["unassigned_or_rejected"]:
            out += [f"Rejected: [{r['file_name']}]({r['source_url']}) ({r['publisher']}). {r['note']}", ""]
    out += ["## Sources not used", ""]
    for s in cat["sources_not_used"]:
        out.append(f"- [{s['publisher']}]({s['url']}): {s['reason']}")
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    from app.db import SessionLocal

    with SessionLocal() as s:
        print(seed(s, refresh="--refresh" in sys.argv))
        if "--report" in sys.argv:
            path = Path(__file__).resolve().parents[3] / "docs" / "PYQ_COVERAGE.md"
            path.write_text(report_markdown(s), encoding="utf-8")
            print("wrote", path)


