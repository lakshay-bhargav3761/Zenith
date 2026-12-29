"""Builds VARC practice sets from the library. No AI model is involved: passages, questions, keys and explanations are stored
and checked in advance (varc_text.py), and this module chooses which ones a student gets, in which order, and with which labels.

A provider, when one is configured, only adds to this (see write_new): the library alone can always make a set.
"""
from __future__ import annotations

import hashlib
import logging
import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PracticeQuestion, PracticeSession, VarcItem, VarcPassage
from app.services import concepts, taxonomy, validation
from app.services import varc_text as vt

log = logging.getLogger("zenith.varc")
GENERATOR = "library:varc-v1"
RC_ORDER = [vt.RC_TYPES[k] for k in ("MAINIDEA", "DETAIL", "INFER", "TONE", "ARGUE")]
MAX_PER_PASSAGE = 5
RUBRIC = {
    "easy": "Accessible passages in everyday words; answers follow from what the text says; wrong options are clearly at odds with it.",
    "medium": "Moderate vocabulary and layered arguments; the answer has to be inferred or put into other words.",
    "hard": "Dense, abstract texts; several options look close, and choosing between them takes careful reading of a nuance.",
}


class Shortage(Exception):
    """The library cannot make what was asked for. The message says what it can make instead."""


@dataclass
class Gap:
    """Something still missing from a set: a passage with `size` questions, or one verbal question on `topic`."""
    level: str
    size: int = 0
    topic: str | None = None


@dataclass
class Library:
    passages: list[VarcPassage]
    on_passage: dict[str, list[VarcItem]]
    verbal: list[VarcItem]
    seen: dict[str, datetime] = field(default_factory=dict)  # item slug -> when this student last had it
    wrong: set[str] = field(default_factory=set)


def load(db: Session, user_id: str | None = None, wrong: set[str] | None = None) -> Library:
    items = list(db.scalars(select(VarcItem).where(VarcItem.status == "active").order_by(VarcItem.slug)))
    on: dict[str, list[VarcItem]] = {}
    for i in items:
        if i.passage_id:
            on.setdefault(i.passage_id, []).append(i)
    lib = Library([p for p in db.scalars(select(VarcPassage).where(VarcPassage.status == "active").order_by(VarcPassage.slug)) if p.id in on],
                  on, [i for i in items if not i.passage_id], wrong=wrong or set())
    if user_id:
        for meta, at in db.execute(select(PracticeQuestion.meta, PracticeSession.created_at).join(PracticeSession, PracticeSession.id == PracticeQuestion.session_id)
                                   .where(PracticeSession.user_id == user_id, PracticeQuestion.subject == "VARC").order_by(PracticeSession.created_at)):
            if meta and meta.get("bank_id"):
                lib.seen[meta["bank_id"]] = at
    return lib


def options(db: Session) -> dict:
    """What the library holds, for the form: verbal questions by type and level, passages by area and level."""
    lib = load(db)
    per = {t: {lvl: 0 for lvl in vt.LEVELS} for t in vt.VA_TYPES.values()}
    for i in lib.verbal:
        per[i.topic_code][i.difficulty] += 1
    areas = {a: {lvl: 0 for lvl in vt.LEVELS} for a in vt.AREAS}
    for p in lib.passages:
        areas[p.area][p.difficulty] += 1
    return {"verbal": [{"code": c, "name": taxonomy.get(c).subtopic, "counts": n, "total": sum(n.values())} for c, n in per.items()],
            "areas": [{"code": a, "name": vt.AREAS[a], "counts": n, "total": sum(n.values())} for a, n in areas.items()],
            "passages": {lvl: sum(n[lvl] for n in areas.values()) for lvl in vt.LEVELS}, "max_per_passage": MAX_PER_PASSAGE,
            "passage_questions": sum(len(v) for v in lib.on_passage.values())}


def revision_limit(db: Session, topic_code: str, diff: str) -> int:
    """How many different questions a revision set on this topic can have."""
    lib = load(db)
    if topic_code.startswith("VARC.RC."):
        return sum(min(len(lib.on_passage[p.id]), MAX_PER_PASSAGE) for p in lib.passages if diff in ("mixed", p.difficulty)
                   and any(i.topic_code == topic_code for i in lib.on_passage[p.id]))
    return sum(i.topic_code == topic_code and diff in ("mixed", i.difficulty) for i in lib.verbal)


# --- how a set is laid out --------------------------------------------------------------------------------------------
def _spread(count: int, passages: int) -> list[int]:
    base, extra = divmod(count, passages)
    return [base + (i < extra) for i in range(passages)]


def layout(topics: list[str], count: int, rc_passages: int | None, per_passage: int | None, revision: bool = False) -> tuple[list[int], int]:
    """(questions on each passage, number of verbal questions). They always add up to `count`."""
    rc, va = [t for t in topics if ".RC." in t], [t for t in topics if ".VA." in t]
    if not rc:
        if rc_passages:
            raise Shortage("Reading passages belong to Reading Comprehension. Choose that chapter, or leave the number of passages empty.")
        return [], count
    if rc_passages == 0:
        if not va:
            raise Shortage("Reading Comprehension needs at least one passage.")
        return [], count
    if rc_passages and per_passage:
        total = rc_passages * per_passage
        if total != count and (not va or total > count):
            raise Shortage(f"{rc_passages} passage{'s' * (rc_passages > 1)} with {per_passage} questions each make {total} questions, not {count}.")
        return [per_passage] * rc_passages, count - total
    if va:
        if rc_passages:
            on = min(count, rc_passages * 4)
        else:  # about two thirds of the set on passages, as in the CAT section
            on = 0 if count < 3 else max(3, round(count * 2 / 3))
            rc_passages = max(1, -(-on // per_passage) if per_passage else round(on / 4))
        if not on:
            return [], count
    else:
        on = count
        if per_passage:
            rc_passages = -(-count // per_passage)
        rc_passages = rc_passages or max(1, count // 3 if revision and len(rc) == 1 else round(count / 4))
    if on < rc_passages:
        raise Shortage(f"{count} questions are too few for {rc_passages} passages.")
    sizes = _spread(on, rc_passages)
    if sizes[0] > MAX_PER_PASSAGE:
        raise Shortage(f"A passage has at most {MAX_PER_PASSAGE} questions, so {count} questions need at least {-(-on // MAX_PER_PASSAGE)} passages.")
    return sizes, count - on


def _nearest(level: str) -> list[str]:
    return sorted(vt.LEVELS, key=lambda x: abs(vt.LEVELS.index(x) - vt.LEVELS.index(level)))


@dataclass
class Set_:
    """What has been chosen so far."""
    passages: list[tuple[VarcPassage, list[VarcItem]]] = field(default_factory=list)
    verbal: list[VarcItem] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)


def choose(lib: Library, topics: list[str], diff: str, sizes: list[int], verbal: int, rng: random.Random, *, area: str | None = None,
           fresh_only: bool = False) -> Set_:
    """Pick passages and questions: earlier mistakes first (revision), then what this student has not had, then what they had longest ago."""
    out, never = Set_(), datetime.min
    rc, va = {t for t in topics if ".RC." in t}, [t for t in topics if ".VA." in t]
    pool = [p for p in lib.passages if (not area or p.area == area) and any(i.topic_code in rc for i in lib.on_passage[p.id])]
    areas: Counter = Counter()

    def last(p: VarcPassage) -> datetime:
        return max((lib.seen.get(i.slug, never) for i in lib.on_passage[p.id]), default=never)

    def take_passage(p: VarcPassage, size: int) -> None:
        its = sorted(lib.on_passage[p.id], key=lambda i: (i.topic_code not in rc, i.slug not in lib.wrong, lib.seen.get(i.slug, never), rng.random()))[:size]
        out.passages.append((p, sorted(its, key=lambda i: RC_ORDER.index(i.topic_code))))
        pool.remove(p)
        areas[p.area] += 1

    left = sorted(sizes, reverse=True)
    if lib.wrong:
        missed = [p for p in pool if diff in ("mixed", p.difficulty) and any(i.slug in lib.wrong and i.topic_code in rc for i in lib.on_passage[p.id])]
        rng.shuffle(missed)
        for p in missed[: (len(left) + 1) // 2]:
            if len(lib.on_passage[p.id]) >= left[0]:
                take_passage(p, left.pop(0))
    for size, lvl in zip(left, concepts.level_mix(len(left), rng) if diff == "mixed" else [diff] * len(left)):
        for level in _nearest(lvl) if diff == "mixed" else [lvl]:
            fit = [p for p in pool if p.difficulty == level and len(lib.on_passage[p.id]) >= size and not (fresh_only and last(p) > never)]
            if fit:
                take_passage(min(fit, key=lambda p: (last(p), areas[p.area], rng.random())), size)
                break
        else:
            out.gaps.append(Gap(lvl, size))

    items = [i for i in lib.verbal if i.topic_code in va and (not area or i.area == area)]
    if lib.wrong and verbal:
        missed = [i for i in items if i.slug in lib.wrong and diff in ("mixed", i.difficulty)]
        rng.shuffle(missed)
        out.verbal += missed[: max(1, verbal // 2)]
        items = [i for i in items if i not in out.verbal]
    n = verbal - len(out.verbal)
    order = rng.sample(va, len(va))
    for k, lvl in enumerate(concepts.level_mix(n, rng) if diff == "mixed" else [diff] * n):
        topic = order[k % len(order)]
        for level, t in [(level, t) for t in [topic, *(x for x in order if x != topic)] for level in (_nearest(lvl) if diff == "mixed" else [lvl])]:
            fit = [i for i in items if i.topic_code == t and i.difficulty == level and not (fresh_only and i.slug in lib.seen)]
            if fit:
                pick = min(fit, key=lambda i: (lib.seen.get(i.slug, never), rng.random()))
                items.remove(pick)
                out.verbal.append(pick)
                break
        else:
            out.gaps.append(Gap(lvl, topic=topic))
    out.verbal.sort(key=lambda i: (order.index(i.topic_code), vt.LEVELS.index(i.difficulty)))
    return out


def shortage_text(lib: Library, topics: list[str], diff: str, sizes: list[int], verbal: int, area: str | None) -> str:
    """Why the library is not enough, and what to choose instead."""
    lvl = "" if diff == "mixed" else f"{diff.capitalize()} "
    where = f" on {vt.AREAS[area]}" if area else ""
    rc = [t for t in topics if ".RC." in t]
    fit = [p for p in lib.passages if diff in ("mixed", p.difficulty) and (not area or p.area == area)]
    if sizes and len([p for p in fit if len(lib.on_passage[p.id]) >= max(sizes) and any(i.topic_code in rc for i in lib.on_passage[p.id])]) < len(sizes):
        other = [n for n in vt.LEVELS if n != diff and any(p.difficulty == n and (not area or p.area == area) for p in lib.passages)] if diff != "mixed" else []
        tips = [f"{len(fit)} passages or fewer" if len(fit) > 1 else "1 passage"] if fit else []
        tips += ["Mixed difficulty"] if diff != "mixed" and other else []
        tips += ["any subject area"] if area else []
        return (f"Zenith's library has {len(fit) or 'no'} {lvl}passage{'s' * (len(fit) != 1)}{where}, and this set needs {len(sizes)}. "
                f"Choose {_or(tips)}.")
    va = [t for t in topics if ".VA." in t]
    have = sum(i.topic_code in va and diff in ("mixed", i.difficulty) and (not area or i.area == area) for i in lib.verbal)
    name = taxonomy.get(va[0]).subtopic if len(va) == 1 else "Verbal Ability"
    tips = [f"{have} questions or fewer" if have > 1 else "1 question"] if have else []
    tips += ["Mixed difficulty"] if diff != "mixed" else []
    tips += ["any subject area"] if area else []
    tips += ["more question types"] if len(va) < len(vt.VA_TYPES) else ["Reading Comprehension as well"] if not rc else []
    return (f"Zenith's library has {have or 'no'} different {lvl}{name} question{'s' * (have != 1)}{where}, and this set needs {verbal}. Choose {_or(tips)}.")


def _or(xs: list[str]) -> str:
    return " or ".join([", ".join(xs[:-1]), xs[-1]] if len(xs) > 1 else xs)


# --- one question as the student gets it ------------------------------------------------------------------------------
def fingerprint(slug: str) -> str:
    """The same for every copy of a library question, however its options are shuffled."""
    return hashlib.sha256(f"varc-library:{slug}".encode()).hexdigest()


def _choices(p: dict, rng: random.Random) -> tuple[list[str], str, str]:
    opts = [(p["correct"], None), *((w["text"], w["why"]) for w in p["wrong"])]
    rng.shuffle(opts)
    key = vt.LETTERS[[why for _, why in opts].index(None)]
    wrong = "\n".join(f"{vt.LETTERS[i]}: {why}" for i, (_, why) in enumerate(opts) if why)
    return [o for o, _ in opts], key, f"**Why the other options are wrong**\n{wrong}"


SEQUENCE = {"type": "sequence", "length": 4, "hint": "Type the four sentence numbers in order, without spaces."}
SENTENCE = {"type": "sentence", "length": 5, "hint": "Type the number of one sentence, from 1 to 5."}


def build(item: VarcItem, rng: random.Random, *, mistake: bool = False, seen: bool = False) -> dict:
    p, kind, fmt = item.payload, item.kind, {"type": "option", "hint": "Choose one option."}
    q: dict = {"options": [], "qtype": "mcq", "formulas": []}
    if kind == "rc":
        q["options"], key, wrong = _choices(p, rng)
        quote = "\n".join(f"“{e.strip(chr(34))}”" for e in p["evidence"])
        q |= {"stem": p["stem"], "correct_answer": key, "explanation": f"**Answer: {key}.** {p['explanation']}\n\n**From the passage**\n{quote}\n\n{wrong}"}
    elif kind in ("complete", "summary"):
        q["options"], key, wrong = _choices(p, rng)
        ask = ("The last sentence of this paragraph has been left out. Which option completes it best?" if kind == "complete"
               else "Which option best captures the main point of this paragraph?")
        q |= {"stem": f"{ask}\n\n{p['text']}{' ______' if kind == 'complete' else ''}", "correct_answer": key,
              "explanation": f"**Answer: {key}.** {p['explanation']}\n\n{wrong}"}
    elif kind == "place":
        body = " ".join(f"{s} **({i}) ____**" for i, s in enumerate(p["sentences"], 1))
        key = vt.LETTERS[p["gap"] - 1]
        q |= {"stem": f"A sentence has been taken out of the paragraph below. Decide which blank it belongs in.\n\n**Sentence:** {p['missing']}\n\n**Paragraph:** {body}",
              "options": [f"Blank {i}" for i in range(1, 5)], "correct_answer": key,
              "explanation": f"**Answer: {key} (blank {p['gap']}).** {p['explanation']}\n\n**The complete paragraph**\n{vt.full_text(p)}"}
    else:
        sents = list(p["sentences"]) + ([p["odd"]["text"]] if kind == "odd" else [])
        order = list(range(len(sents)))
        while order == sorted(order):
            rng.shuffle(order)
        listed = "\n".join(f"{n}. {sents[i]}" for n, i in enumerate(order, 1))
        at = {i: n for n, i in enumerate(order, 1)}
        q["qtype"] = "tita"
        if kind == "jumble":
            key, fmt = "".join(str(at[i]) for i in range(4)), SEQUENCE
            links = "\n".join(f"{at[i]} → {at[i + 1]}: “{c}” in sentence {at[i + 1]} follows from sentence {at[i]}." for i, c in enumerate(p["cues"]))
            q |= {"stem": f"The four sentences below form a paragraph, but their order has been changed. Type the four numbers in the right order.\n\n{listed}",
                  "explanation": f"**Answer: {key}.**\n\n**The paragraph in order**\n{' '.join(p['sentences'])}\n\n**What links the sentences**\n{links}\n\n**Why this order** (sentences counted in the right order)\n{_no_ordinals(p['explanation'], at)}"}
        else:
            key, fmt = str(at[4]), SENTENCE
            rest = "".join(str(at[i]) for i in range(4))
            q |= {"stem": f"Four of the five sentences below form a paragraph when put in order. Type the number of the sentence that does not belong.\n\n{listed}",
                  "explanation": f"**Answer: {key}.** {p['odd']['why']}\n\n**The other four, in order ({rest})**\n{' '.join(p['sentences'])}\n\n{p['explanation']}"}
        q["correct_answer"] = key
    node, c = taxonomy.get(item.topic_code), concepts.BY_ID[vt.CONCEPTS[item.topic_code]]
    q |= {"topic_code": item.topic_code, "difficulty": item.difficulty, "fingerprint": fingerprint(item.slug), "concept_id": c.id,
          "validation": {"status": "library_checked", "checks": [{"check": n} for n in ("text", "answer key", "explanation", "difficulty", "duplicates")]}}
    ok, problems, _ = validation.validate_question(q, "VARC")
    if not ok:  # cannot happen for a stored entry; never pass a broken question on
        raise RuntimeError(f"library entry {item.slug}: {problems}")
    q["meta"] = {"answer_format": fmt, "subject": "VARC", "chapter": node.chapter, "subtopic": node.subtopic, "concept_id": c.id, "concept": c.name,
                 "tested_skill": c.skill, "pattern": c.skill, "template_id": None, "kind": item.slug, "bank_id": item.slug, "source": item.source,
                 "licence": item.licence, "difficulty": {"requested": item.difficulty, "final": item.difficulty, "accepted": True, "measures": item.metrics},
                 "duplicate_check": "passed", **({"from_mistake": True} if mistake else {}), **({"seen_before": True} if seen else {})}
    return q


def _no_ordinals(text: str, at: dict[int, int]) -> str:
    """The stored note speaks of "sentence 1" in the right order; on screen the sentences carry other numbers."""
    import re

    return re.sub(r"\b([Ss]entence) ([1-4])\b", lambda m: f"{m.group(1)} {at[int(m.group(2)) - 1]}", text)


def groups_of(lib: Library, chosen: Set_, rng: random.Random) -> list[dict]:
    """In the shape generation.generate() saves: one group per passage, then the verbal questions."""
    out = []
    for p, its in chosen.passages:
        out.append({"title": p.title, "context": p.text, "questions": [build(i, rng, mistake=i.slug in lib.wrong, seen=i.slug in lib.seen) for i in its],
                    "data": {"bank_id": p.slug, "area": vt.AREAS[p.area], "difficulty": p.difficulty, "word_count": p.word_count, "source": p.source}})
    if chosen.verbal:
        out.append({"title": "", "context": "", "questions": [build(i, rng, mistake=i.slug in lib.wrong, seen=i.slug in lib.seen) for i in chosen.verbal]})
    return out


# --- new questions from an AI model -----------------------------------------------------------------------------------
WRITER = """You write original practice material for the verbal section of the CAT (India).
- Reading Comprehension: an original, complete passage in `context` (easy 220-280 words, medium 290-350, hard 370-430; at least three paragraphs) and exactly the number of multiple-choice questions asked for. Every question must depend on that passage, and no two may ask the same thing.
- Stand-alone questions have an empty context, one question per group:
  VARC.VA.PARAJUMBLE: the stem lists four sentences on lines "1. ..." to "4. ..." in a wrong order; qtype "tita"; the answer is the four digits in the right order. Only one order may work.
  VARC.VA.ODDOUT: the stem lists five sentences on lines "1. ..." to "5. ..."; qtype "tita"; the answer is the digit of the one that does not belong.
  VARC.VA.SUMMARY, VARC.VA.PLACEMENT, VARC.VA.COMPLETION: qtype "mcq" with four options.
- Exactly one option may be defensible. Wrong options must be plausible, similar in length, and wrong for a reason you can state.
- The explanation says why the answer is right, and why each other option is wrong.
- Never copy or closely imitate a published passage, a past CAT question or coaching material. State no doubtful facts.
- formulas is empty, answer_expression is ""."""

SOLVE_SCHEMA = {"type": "object", "properties": {"answers": {"type": "array", "items": {
    "type": "object", "properties": {"index": {"type": "integer"}, "answer": {"type": "string"}, "ambiguous": {"type": "boolean"}},
    "required": ["index", "answer", "ambiguous"], "additionalProperties": False}}}, "required": ["answers"], "additionalProperties": False}


def sequence_format(topic_code: str) -> dict | None:
    return {"VARC.VA.PARAJUMBLE": SEQUENCE, "VARC.VA.ODDOUT": SENTENCE}.get(topic_code)


def problems_with(q: dict, context: str) -> list[str]:
    """Checks on a question written by a model, on top of validation.validate_question."""
    out, topic, key = [], q.get("topic_code") or "", str(q.get("correct_answer") or "").strip()
    if topic.startswith("VARC.RC.") and (len(vt.words(context)) < 180 or context.count("\n\n") < 2):
        out.append("the passage is missing or too short")
    if topic.startswith("VARC.VA.") and context:
        out.append("a stand-alone question must not have a passage")
    if topic == "VARC.VA.PARAJUMBLE" and (sorted(key) != list("1234") or key == "1234"):
        out.append("the answer is not an order of the four sentences")
    if topic == "VARC.VA.ODDOUT" and key not in set("12345"):
        out.append("the answer is not one of the five sentences")
    if (topic in ("VARC.VA.PARAJUMBLE", "VARC.VA.ODDOUT")) != (q.get("qtype") == "tita"):
        out.append("wrong kind of answer for this question type")
    return out


def write_new(provider, gaps: list[Gap], topics: list[str], material: str, avoid: list[str], schema: dict) -> list[dict]:
    """Ask the configured model for exactly the missing pieces."""
    lines = []
    for n, g in enumerate(gaps, 1):
        if g.size:
            kinds = ", ".join(t for t in RC_ORDER if t in topics) or ", ".join(RC_ORDER)
            lines.append(f"{n}. a {g.level} reading passage with exactly {g.size} questions; topic codes from: {kinds}")
        else:
            lines.append(f"{n}. one {g.level} question, topic_code {g.topic}")
    prompt = ("Subject: VARC\nWrite one group for each line, in this order, and label every question with its line's difficulty:\n" + "\n".join(lines)
              + "\n\nLevels:\n" + "\n".join(f"- {k}: {v}" for k, v in RUBRIC.items())
              + ("\n\nSet each question's concept_id: " + "; ".join(f"{t} = {vt.CONCEPTS[t]}" for t in topics))
              + (f"\n\nDo not repeat these recent questions:\n" + "\n".join(f"- {a[:140]}" for a in avoid[:15]) if avoid else "") + material)
    return provider.generate_json(WRITER, prompt, schema).get("groups", [])


def solve(provider, context: str, qs: list[dict]) -> list[bool]:
    """Answer the questions in a separate request, without being shown the key. True where that answer matches and is the only one."""
    shown = "\n\n".join(f"[{i}] {q['stem']}\n" + "\n".join(f"{vt.LETTERS[k]}. {o}" for k, o in enumerate(q.get("options") or [])) for i, q in enumerate(qs))
    data = provider.generate_json("You check exam questions. Answer each from the text alone: a letter for options, digits otherwise. Set ambiguous to true when "
                                  "more than one answer could be defended.", (f"Passage:\n{context}\n\n" if context else "") + shown, SOLVE_SCHEMA, max_tokens=4000)
    got = {a.get("index"): a for a in data.get("answers", [])}
    return [i in got and not got[i].get("ambiguous") and validation.answers_match(str(got[i].get("answer", "")), str(q["correct_answer"]), q["qtype"])
            for i, q in enumerate(qs)]
