"""The VARC library in the database: loading, importing and searching.

Only entries that pass every check in varc_text.py are stored. The bundled files (app/data/varc/*.txt) are original texts written
for Zenith; more can be added by an administrator, with their source and licence.

    python -m app.services.varc_bank                                   # load the bundled files, print what the library holds
    python -m app.services.varc_bank --check FILE                      # check a file, store nothing
    python -m app.services.varc_bank --import FILE --source S --licence L
"""
from __future__ import annotations

import argparse
import logging
import re
from collections import Counter
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import VarcItem, VarcPassage
from app.services import varc_text as vt

log = logging.getLogger("zenith.varc")
DATA = Path(__file__).resolve().parents[1] / "data" / "varc"
SOURCE, LICENCE = "Zenith library", "Original text written for Zenith"


class ImportRejected(ValueError):
    def __init__(self, message: str, problems: dict[str, list[str]] | None = None):
        super().__init__(message)
        self.problems = problems or {}


def bundled() -> tuple[list[dict], list[dict]]:
    passages, items = [], []
    for f in sorted(DATA.glob("*.txt")):
        p, i = vt.parse(f.read_text(encoding="utf-8"))
        passages += p
        items += i
    return passages, items


def _put(db: Session, model, have: dict, slug: str, digest: str, **fields):
    row = have.get(slug)
    if row is None:
        row = have[slug] = model(slug=slug, content_hash=digest, status="active", **fields)
        db.add(row)
        return row, 1
    if row.content_hash != digest or row.status != "active":
        for k, v in {**fields, "content_hash": digest, "status": "active"}.items():
            setattr(row, k, v)
        return row, 1
    return row, 0


def store(db: Session, passages: list[dict], items: list[dict], source: str, licence: str) -> int:
    """Adds new entries and updates changed ones. Sessions already made keep their own copy, so they never change."""
    have_p = {p.slug: p for p in db.scalars(select(VarcPassage))}
    have_i = {i.slug: i for i in db.scalars(select(VarcItem))}
    changed, origin = 0, {"source": source, "licence": licence}
    for p in passages:
        text = {k: v for k, v in p.items() if k != "questions"}
        row, n = _put(db, VarcPassage, have_p, p["slug"], vt.content_hash({**text, **origin}), title=p["title"], area=p["area"], difficulty=p["level"],
                      text=p["text"], word_count=len(vt.words(p["text"])),
                      metrics={**vt.reading(p["text"]), "score": vt.score(p["text"], True)}, **origin)
        db.flush()
        changed += n
        slugs = set()
        for q in p["questions"]:
            slug = f"{p['slug']}:{q['type'].lower()}"
            slugs.add(slug)
            changed += _put(db, VarcItem, have_i, slug, vt.content_hash({**q, "level": p["level"], **origin}), passage_id=row.id, kind="rc",
                            topic_code=vt.RC_TYPES[q["type"]], area=p["area"], difficulty=p["level"], payload=q,
                            metrics={"option_closeness": vt.closeness(q), "evidence_match": round(vt.overlap(q["correct"], " ".join(q["evidence"])), 2)},
                            **origin)[1]
        for i in have_i.values():  # a question taken out of a passage
            if i.passage_id == row.id and i.slug not in slugs and i.status == "active":
                i.status = "retired"
                changed += 1
    for it in items:
        text = vt.full_text(it)
        changed += _put(db, VarcItem, have_i, it["slug"], vt.content_hash({**it, **origin}), passage_id=None, kind=it["kind"], topic_code=vt.VA_TYPES[it["kind"]],
                        area=it["area"], difficulty=it["level"], payload=it,
                        metrics={**vt.reading(text), "score": vt.score(text, False), **({"option_closeness": vt.closeness(it)} if it.get("wrong") else {})},
                        **origin)[1]
    db.commit()
    return changed


def seed(db: Session) -> dict:
    """Load the bundled files. An entry that fails a check is left out and logged, never shown to a student."""
    passages, items = bundled()
    bad = vt.check_all(passages, items)
    for slug, why in bad.items():
        log.error("VARC entry %s left out: %s", slug, "; ".join(why))
    passages, items = [p for p in passages if p["slug"] not in bad], [i for i in items if i["slug"] not in bad]
    changed = store(db, passages, items, SOURCE, LICENCE)
    keep = {p["slug"] for p in passages} | {i["slug"] for i in items}
    for model in (VarcPassage, VarcItem):
        for row in db.scalars(select(model).where(model.source == SOURCE, model.status == "active")):
            if row.slug.split(":")[0] not in keep:
                row.status = "retired"
                changed += 1
    db.commit()
    return {"passages": len(passages), "verbal": len(items), "changed": changed, "left_out": bad}


def import_text(db: Session, raw: str, source: str, licence: str, dry_run: bool = False) -> dict:
    """All or nothing: one entry with a problem stops the import, and the answer says what to correct."""
    if len(source.strip()) < 3 or len(licence.strip()) < 3:
        raise ImportRejected("Say where the text comes from and what allows its use.")
    if source.strip() == SOURCE:
        raise ImportRejected("Choose another source name; this one is kept for the bundled files.")
    try:
        passages, items = vt.parse(raw)
    except (vt.FormatError, IndexError, KeyError) as e:
        raise ImportRejected(f"The file could not be read: {e}") from e
    if not passages and not items:
        raise ImportRejected("The file has no entries.")
    bad = vt.check_all(passages, items)
    new = {d["slug"] for d in [*passages, *items]}
    for d in new:
        if not re.fullmatch(r"[a-z0-9-]{3,50}", d):
            bad.setdefault(d or "(no name)", []).append("names use small letters, digits and hyphens (3 to 50)")
    old = [(p.slug, p.text, p.source) for p in db.scalars(select(VarcPassage))]
    old += [(i.slug, vt.full_text(i.payload), i.source) for i in db.scalars(select(VarcItem).where(VarcItem.passage_id.is_(None)))]
    for slug, _t, src in old:
        if slug in new and src != source.strip():
            bad.setdefault(slug, []).append(f"this name already belongs to an entry from {src}")
    for line in vt.repeats([(s, t) for s, t, _ in old if s not in new] + [(p["slug"], p["text"]) for p in passages] + [(i["slug"], vt.full_text(i)) for i in items if i["slug"] not in bad]):
        slug, _, why = line.partition(": ")
        if slug in new and why not in bad.get(slug, []):
            bad.setdefault(slug, []).append(why)
    if bad:
        raise ImportRejected(f"{len(bad)} of {len(new)} entries did not pass the checks, so nothing was added.", bad)
    if not dry_run:
        store(db, passages, items, source.strip()[:200], licence.strip()[:200])
    return {"passages": len(passages), "questions_on_passages": sum(len(p["questions"]) for p in passages), "verbal": len(items), "stored": not dry_run}


def search(db: Session, q: str = "", *, area: str | None = None, level: str | None = None, topic_code: str | None = None, limit: int = 50) -> dict:
    ps, its = select(VarcPassage).where(VarcPassage.status == "active"), select(VarcItem).where(VarcItem.status == "active", VarcItem.passage_id.is_(None))
    if area:
        ps, its = ps.where(VarcPassage.area == area), its.where(VarcItem.area == area)
    if level:
        ps, its = ps.where(VarcPassage.difficulty == level), its.where(VarcItem.difficulty == level)
    if topic_code:
        its = its.where(VarcItem.topic_code == topic_code)
        ps = ps.where(VarcPassage.id.in_(select(VarcItem.passage_id).where(VarcItem.topic_code == topic_code, VarcItem.status == "active")))
    if q.strip():
        like = f"%{q.strip()}%"
        ps = ps.where(or_(VarcPassage.title.ilike(like), VarcPassage.text.ilike(like)))
    items = [i for i in db.scalars(its.order_by(VarcItem.slug)) if q.strip().lower() in vt.full_text(i.payload).lower()]
    return {"passages": [{"slug": p.slug, "title": p.title, "area": p.area, "difficulty": p.difficulty, "word_count": p.word_count, "metrics": p.metrics,
                          "source": p.source, "licence": p.licence, "excerpt": p.text[:200]} for p in db.scalars(ps.order_by(VarcPassage.slug).limit(limit))],
            "verbal": [{"slug": i.slug, "topic_code": i.topic_code, "area": i.area, "difficulty": i.difficulty, "metrics": i.metrics, "source": i.source,
                        "licence": i.licence, "excerpt": vt.full_text(i.payload)[:200]} for i in items[:limit]]}


def main() -> None:
    from app.db import Base, SessionLocal, engine

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", type=Path)
    ap.add_argument("--import", dest="file", type=Path)
    ap.add_argument("--source", default="")
    ap.add_argument("--licence", default="")
    a = ap.parse_args()
    if a.check:
        p, i = vt.parse(a.check.read_text(encoding="utf-8"))
        bad = vt.check_all(p, i)
        for slug, why in bad.items():
            print(slug, *why, sep="\n    ")
        print(f"{len(p)} passages, {len(i)} verbal questions, {len(bad)} with problems")
        raise SystemExit(bool(bad))
    Base.metadata.create_all(engine, tables=[VarcPassage.__table__, VarcItem.__table__])
    with SessionLocal() as db:
        if a.file:
            try:
                print(import_text(db, a.file.read_text(encoding="utf-8"), a.source, a.licence))
            except ImportRejected as e:
                print(e, *(f"{k}: {'; '.join(v)}" for k, v in e.problems.items()), sep="\n")
                raise SystemExit(1) from e
            return
        print(seed(db))
        for k, n in sorted(Counter((i.topic_code, i.difficulty) for i in db.scalars(select(VarcItem).where(VarcItem.status == "active"))).items()):
            print(*k, n)


if __name__ == "__main__":
    main()
