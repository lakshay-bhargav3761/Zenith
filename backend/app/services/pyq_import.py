"""Import authentic CAT previous-year papers from a JSON file (see docs/PYQ_FORMAT.md).

Zenith ships with no PYQ content: papers must come from a source you are permitted to
redistribute, with the answer key source recorded. Each slot is labelled verified or
reconstructed, and incomplete slots are flagged rather than padded.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PyqGroup, PyqQuestion, PyqSlot, PyqYear
from app.services import taxonomy


class PQuestion(BaseModel):
    number: int = Field(ge=1)
    topic_code: str
    difficulty: str = Field("medium", pattern="^(easy|medium|hard)$")
    qtype: str = Field(pattern="^(mcq|tita)$")
    stem: str = Field(min_length=5)
    options: list[str] = Field(default_factory=list)
    correct_answer: str
    solution: str = ""
    group: str | None = None  # key of a group in the section

    @model_validator(mode="after")
    def _check(self):
        if not taxonomy.is_valid(self.topic_code):
            raise ValueError(f"Q{self.number}: unknown topic {self.topic_code}")
        if self.qtype == "mcq" and (len(self.options) != 4 or self.correct_answer.upper() not in "ABCD"):
            raise ValueError(f"Q{self.number}: MCQ needs 4 options and an answer letter")
        return self


class PGroup(BaseModel):
    key: str
    kind: str = Field(pattern="^(dilr_set|rc_passage)$")
    title: str
    context: str = Field(min_length=20)


class PSection(BaseModel):
    subject: str = Field(pattern="^(QA|DILR|VARC)$")
    groups: list[PGroup] = Field(default_factory=list)
    questions: list[PQuestion]


class PSlot(BaseModel):
    slot_number: int = Field(ge=1, le=3)
    label: str
    verification: str = Field(pattern="^(verified|reconstructed)$")
    is_complete: bool
    source: str = Field(min_length=5)
    license_note: str = Field(min_length=5)
    answer_key_source: str = Field(min_length=3)
    sections: list[PSection]


class PPaper(BaseModel):
    year: int = Field(ge=1990, le=2100)
    source_note: str = ""
    slots: list[PSlot]


def import_paper(db: Session, data: dict, replace: bool = False) -> dict:
    paper = PPaper.model_validate(data)
    year = db.scalar(select(PyqYear).where(PyqYear.year == paper.year))
    if not year:
        year = PyqYear(year=paper.year, source_note=paper.source_note)
        db.add(year)
        db.flush()
    stats = {"year": paper.year, "slots": 0, "questions": 0}
    for s in paper.slots:
        slot = db.scalar(select(PyqSlot).where(PyqSlot.year_id == year.id, PyqSlot.slot_number == s.slot_number))
        if slot and not replace:
            raise ValueError(f"{paper.year} slot {s.slot_number} already exists (use --replace)")
        if slot:
            db.delete(slot)
            db.flush()
        slot = PyqSlot(year_id=year.id, slot_number=s.slot_number, label=s.label, verification=s.verification,
                       is_complete=s.is_complete, source=s.source, license_note=s.license_note)
        db.add(slot)
        db.flush()
        for sec in s.sections:
            gmap = {}
            for i, g in enumerate(sec.groups):
                row = PyqGroup(slot_id=slot.id, subject=sec.subject, kind=g.kind, title=g.title, context=g.context, order=i)
                db.add(row)
                db.flush()
                gmap[g.key] = row.id
            numbers = [q.number for q in sec.questions]
            if len(numbers) != len(set(numbers)):
                raise ValueError(f"{sec.subject}: duplicate question numbers")
            for q in sorted(sec.questions, key=lambda q: q.number):
                if taxonomy.get(q.topic_code).subject != sec.subject:
                    raise ValueError(f"{sec.subject} Q{q.number}: topic from another subject")
                if q.group and q.group not in gmap:
                    raise ValueError(f"{sec.subject} Q{q.number}: unknown group {q.group}")
                db.add(PyqQuestion(slot_id=slot.id, group_id=gmap.get(q.group), subject=sec.subject, number=q.number,
                                   topic_code=q.topic_code, difficulty=q.difficulty, qtype=q.qtype, stem=q.stem, options=q.options,
                                   correct_answer=q.correct_answer.strip().upper() if q.qtype == "mcq" else q.correct_answer.strip(),
                                   solution=q.solution, is_reconstructed=s.verification == "reconstructed",
                                   answer_key_source=s.answer_key_source))
                stats["questions"] += 1
        stats["slots"] += 1
    db.commit()
    return stats


if __name__ == "__main__":  # python -m app.services.pyq_import paper.json [--replace]
    from app.db import SessionLocal

    path = Path(sys.argv[1])
    with SessionLocal() as s:
        print(import_paper(s, json.loads(path.read_text(encoding="utf-8")), replace="--replace" in sys.argv))
