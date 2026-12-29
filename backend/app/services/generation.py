"""AI Practice Generator: retrieval-augmented, validated CAT-style question generation."""
from __future__ import annotations

import logging
import random
from collections import Counter
from dataclasses import dataclass, field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.models import (
    DocumentChunk, PracticeGroup, PracticeQuestion, PracticeSession, QuestionAttempt, Resource, RevisionTask, TopicMastery,
    User, WeaknessPrediction,
)
from app.services import concept_templates, concepts, dedupe, difficulty, taxonomy, templates, validation, varc_engine, varc_text
from app.services.activity import record
from app.services.llm import QUESTION_SCHEMA, LLMUnavailable, get_provider

log = logging.getLogger("zenith.generation")


class GenerationError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@dataclass
class GenRequest:
    subject: str
    topic_codes: list[str] = field(default_factory=list)
    chapter_code: str | None = None
    difficulty: str = "mixed"
    count: int = 10
    mode: str = "custom"  # custom | adaptive | revision
    timer_minutes: int | None = None
    resource_ids: list[str] = field(default_factory=list)
    prefer_weak_topics: bool = False
    parent_session_id: str | None = None
    title: str | None = None
    # Revision sets: exactly `count` questions or an error, never fewer. `seeds` are earlier mistakes that open the set.
    exact: bool = False
    seeds: list[dict] = field(default_factory=list)
    revision_id: str | None = None
    # VARC only. None: chosen from the number of questions. source: auto = library first, AI for what is missing | library | ai.
    rc_passages: int | None = None
    questions_per_passage: int | None = None
    area: str | None = None
    source: str = "auto"


class AlreadyMade(Exception):
    """Another request finished making the set for this revision first."""

    def __init__(self, session_id: str):
        super().__init__(session_id)
        self.session_id = session_id


SYSTEM_PROMPT = """You write practice questions for the CAT (Common Admission Test, India) — sections DILR and QA only.
Rules:
- Stay strictly inside the requested CAT subject and topic codes. Never introduce calculus, matrices, advanced engineering mathematics, general knowledge, or topics from other exams.
- Match CAT style and difficulty: concise stems, realistic numbers, plausible distractors, one unambiguous correct answer.
- qtype "mcq": exactly 4 distinct options; correct_answer is the letter A, B, C or D. qtype "tita": options is an empty list and correct_answer is a plain number (no units).
- explanation: a step-by-step solution a student can follow. formulas: the key formulas used (may be empty).
- answer_expression: for numeric answers, a plain arithmetic expression (digits, + - * / ^ ( ), sqrt, binomial, factorial, log, Mod) that evaluates exactly to the correct numeric answer, so it can be verified with SymPy. Use "" if the answer is not numeric.
- QA: each group has an empty context and holds independent questions.
- DILR: each group is one complete set: a self-contained context (a markdown table, chart data written as a table, or a caselet / list of conditions) with 3-5 questions that can only be answered from it, with exactly one consistent solution.
- Source material, when provided, is the student's own notes: use it to align concepts, terminology and level, but write original questions. List the ids of chunks you relied on in source_chunk_ids.
- Do not reproduce previous-year CAT questions verbatim."""


def _topics_for(req: GenRequest, db: Session, user: User) -> list[str]:
    all_codes = [t.code for t in taxonomy.topics().values() if t.subject == req.subject]
    if req.topic_codes:
        bad = [c for c in req.topic_codes if c not in all_codes]
        if bad:
            raise GenerationError(f"Topics not in {req.subject}: {', '.join(bad)}")
        return req.topic_codes
    if req.chapter_code:
        codes = [c for c in all_codes if c.startswith(req.chapter_code + ".")]
        if not codes:
            raise GenerationError("Unknown chapter for this subject")
        return codes
    if req.resource_ids:
        # "Practise from this file": the topics are the ones the file actually covers.
        found = list(db.execute(select(DocumentChunk.topic_code, func.count()).where(
            DocumentChunk.user_id == user.id, DocumentChunk.resource_id.in_(req.resource_ids), DocumentChunk.in_scope.is_(True),
            DocumentChunk.topic_code.like(req.subject + ".%")).group_by(DocumentChunk.topic_code).order_by(func.count().desc())).all())
        if found:
            return [code for code, _ in found][:6]
        raise GenerationError(f"The selected file has no {req.subject} material that Zenith could classify. "
                              "Choose a topic, or pick a different subject or file.", 422)
    if req.mode == "revision":
        due = list(db.scalars(select(RevisionTask.topic_code).where(RevisionTask.user_id == user.id, RevisionTask.status == "pending",
                                                                    RevisionTask.topic_code.like(req.subject + ".%")).order_by(RevisionTask.due_date).limit(5)))
        if due:
            return list(dict.fromkeys(due))
    if req.mode == "adaptive" or req.prefer_weak_topics:
        weak = list(db.scalars(select(WeaknessPrediction.topic_code).where(
            WeaknessPrediction.user_id == user.id, WeaknessPrediction.is_weak.is_(True),
            WeaknessPrediction.topic_code.like(req.subject + ".%")).order_by(WeaknessPrediction.weakness_score.desc()).limit(4)))
        low = list(db.scalars(select(TopicMastery.topic_code).where(
            TopicMastery.user_id == user.id, TopicMastery.topic_code.like(req.subject + ".%"), TopicMastery.attempts > 0
        ).order_by(TopicMastery.p_known).limit(4)))
        picked = list(dict.fromkeys(weak + low))
        if picked:
            return picked[:5]
    return all_codes


def _adaptive_difficulty(db: Session, user: User, topics: list[str]) -> str:
    rows = list(db.scalars(select(TopicMastery).where(TopicMastery.user_id == user.id, TopicMastery.topic_code.in_(topics))))
    if not rows:
        return "easy"
    p = sum(r.p_known for r in rows) / len(rows)
    return "easy" if p < 0.4 else ("medium" if p < 0.7 else "hard")


def _performance_context(db: Session, user: User, topics: list[str]) -> str:
    rows = db.execute(select(QuestionAttempt.topic_code, QuestionAttempt.outcome, func.count()).where(
        QuestionAttempt.user_id == user.id, QuestionAttempt.topic_code.in_(topics)).group_by(QuestionAttempt.topic_code, QuestionAttempt.outcome)).all()
    stats: dict[str, dict] = {}
    for code, outcome, n in rows:
        stats.setdefault(code, {"correct": 0, "incorrect": 0, "unattempted": 0})[outcome] = n
    lines = []
    for code, s in stats.items():
        tot = s["correct"] + s["incorrect"]
        if tot:
            lines.append(f"- {taxonomy.label(code)}: {s['correct']}/{tot} correct")
    return "\n".join(lines) or "- No attempts recorded yet."


def _retrieve(db: Session, user: User, req: GenRequest, topics: list[str]) -> list[dict]:
    try:
        from app.services.vectors import search
    except Exception:
        return []
    owned = set(db.scalars(select(Resource.id).where(Resource.user_id == user.id, Resource.id.in_(req.resource_ids)))) if req.resource_ids else set()
    if req.resource_ids and len(owned) != len(set(req.resource_ids)):
        raise GenerationError("One or more selected resources were not found")
    query = f"{taxonomy.SUBJECT_NAMES[req.subject]}: " + "; ".join(taxonomy.label(t) for t in topics[:6])
    # In-scope passages on the chosen topics are read directly as well as by vector search, passages with recognised
    # concepts first. Without a chosen file this covers the student's whole library: grounding is automatic.
    stmt = select(DocumentChunk).where(DocumentChunk.user_id == user.id, DocumentChunk.in_scope.is_(True), DocumentChunk.topic_code.in_(topics))
    if owned:
        stmt = stmt.where(DocumentChunk.resource_id.in_(owned))
    rows = list(db.scalars(stmt.order_by(DocumentChunk.resource_id, DocumentChunk.ordinal).limit(300)))
    rows.sort(key=lambda c: -len(c.concepts or []))
    direct = [{"chunk_id": c.id, "score": 1.0} for c in rows[:10]]
    try:
        hits = direct + [h for h in search(user.id, query, subject=req.subject, topic_codes=topics, resource_ids=list(owned) or None, k=6)
                         if h["chunk_id"] not in {d["chunk_id"] for d in direct}]
        if len(hits) < 3:
            more = search(user.id, query, subject=req.subject, resource_ids=list(owned) or None, k=6)
            if not owned:
                # A short file is indexed under one topic even if it covers its neighbours, so the same chapter counts
                # as relevant. Anything further away does not: automatic grounding never cites unrelated notes.
                near = {c.rsplit(".", 1)[0] for c in topics}
                more = [h for h in more if (h.get("topic_code") or "").rsplit(".", 1)[0] in near]
            seen = {h["chunk_id"] for h in hits}
            hits += [h for h in more if h["chunk_id"] not in seen][: 6 - len(hits)]
    except Exception as e:
        log.warning("vector retrieval failed: %s", e)
        hits = direct
    if not hits:
        return []
    chunks = {c.id: c for c in db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_([h["chunk_id"] for h in hits]),
                                                                      DocumentChunk.user_id == user.id))}
    names = dict(db.execute(select(Resource.id, Resource.display_name).where(Resource.id.in_({c.resource_id for c in chunks.values()}))).all())
    out = []
    for h in hits:
        c = chunks.get(h["chunk_id"])
        if c:
            out.append({"chunk_id": c.id, "resource_id": c.resource_id, "resource_name": names.get(c.resource_id, ""),
                        "page_start": c.page_start, "page_end": c.page_end, "heading": c.heading, "topic_code": c.topic_code,
                        "score": round(h["score"], 4), "text": c.text, "concepts": c.concepts or []})
    return out


def _history(db: Session, user: User, topics: list[str]) -> tuple[list[dict], Counter]:
    """The student's recent questions on these topics, and how often each concept appeared in the last sessions."""
    rows = db.execute(select(PracticeQuestion.stem, PracticeQuestion.fingerprint, PracticeQuestion.meta, PracticeGroup.context,
                             PracticeSession.id).join(PracticeSession, PracticeSession.id == PracticeQuestion.session_id)
                      .outerjoin(PracticeGroup, PracticeGroup.id == PracticeQuestion.group_id)
                      .where(PracticeSession.user_id == user.id, PracticeQuestion.topic_code.in_(topics))
                      .order_by(PracticeSession.created_at.desc()).limit(300)).all()
    recent_sessions: list[str] = []
    seen: Counter = Counter()
    for _stem, _fp, meta, _ctx, sid in rows:
        if sid not in recent_sessions:
            recent_sessions.append(sid)
        if len(recent_sessions) <= 5 and meta and meta.get("concept_id"):
            seen[meta["concept_id"]] += 1
    return [{"stem": s, "fingerprint": fp, "context": ctx or "", "concept_id": (m or {}).get("concept_id")} for s, fp, m, ctx, _ in rows], seen


def _scope_label(req: GenRequest, topics: list[str]) -> str:
    if len(topics) == 1:
        t = taxonomy.get(topics[0])
        return f"{t.chapter} › {t.subtopic}"
    chapters = {taxonomy.get(x).chapter for x in topics}
    return next(iter(chapters)) if len(chapters) == 1 else "The selected topics"


SLOT_RULES = """Each question must be written for its assigned slot: test exactly that concept and tested skill, at exactly that
difficulty, and set its concept_id to the slot's concept_id. Two questions must never share a template: changing only numbers,
names or units does not make a new question. Write the explanation as numbered lines, "Step 1: ...", one reasoning step
per line, so the reasoning depth can be checked."""


def _material_concepts(retrieved: list[dict], topics: list[str]) -> dict[str, dict]:
    """Concepts found in the retrieved passages, each with the passage that shows it best."""
    best: dict[str, dict] = {}
    for c in retrieved:
        for f in c.get("concepts") or []:
            if f["topic"] not in topics:
                continue
            if f["id"] not in best or f["score"] > best[f["id"]]["score"]:
                best[f["id"]] = {"score": f["score"], "evidence": f.get("evidence"), "chunk": c}
    return best


def _grounding(slot: concepts.Slot, material: dict[str, dict]) -> dict | None:
    m = material.get(slot.concept.id)
    if not m:
        return None
    c = m["chunk"]
    return {"basis": "concept found in your material", "chunk_id": c["chunk_id"], "resource_id": c["resource_id"],
            "resource_name": c["resource_name"], "page_start": c["page_start"], "page_end": c["page_end"],
            "evidence": m.get("evidence"), "excerpt": c["text"][:300]}


def _llm_qa(provider, req: GenRequest, slots: list[concepts.Slot], retrieved: list[dict], perf: str, allow_ctx: bool,
            notes: dict[str, str], avoid: list[str], material: dict[str, dict] | None = None) -> list[dict]:
    lines = []
    material = material or {}
    for i, s in enumerate(slots, 1):
        d = s.as_dict()
        src = material.get(d["concept_id"]) if allow_ctx else None
        lines.append(f"{i}. concept_id={s.key} | topic_code={d['topic_code']} | concept: {d['concept']} | "
                     f"tested skill: {d['skill']} | difficulty: {d['difficulty']} ({difficulty.RUBRIC[d['difficulty']]})"
                     + (f" | GROUND IN [chunk {src['chunk']['chunk_id']}]: write a new question on the same idea as the material in that "
                        f"chunk (different numbers and situation, never a copy) and list that chunk id in source_chunk_ids" if src else "")
                     + (f" | previous attempt rejected: {notes[s.key]}" if s.key in notes else "")
                     + (" | this concept is also tested in another slot: use a different situation and line of reasoning" if s.repeat else ""))
    ctx = ""
    if retrieved and allow_ctx:
        ctx = "\n\nStudent's source material (retrieved excerpts):\n" + "\n\n".join(
            f"[chunk {c['chunk_id']}] ({c['resource_name']}, p.{c['page_start']}) {c['text'][:1500]}" for c in retrieved)
    avoid_txt = ("\n\nThe student has recently seen these questions; do not reuse their patterns:\n" +
                 "\n".join(f"- {a[:160]}" for a in avoid[:20])) if avoid else ""
    prompt = (f"Subject: QA (Quantitative Ability)\nWrite exactly {len(slots)} independent questions in one group with an empty "
              f"context, one per slot below. Mix MCQ and TITA like CAT.\n\nSlots:\n" + "\n".join(lines) + f"\n\n{SLOT_RULES}\n\n"
              f"Student's recent performance on these topics:\n{perf}{ctx}{avoid_txt}")
    data = provider.generate_json(SYSTEM_PROMPT, prompt, QUESTION_SCHEMA)
    return [q for g in data.get("groups", []) for q in g.get("questions", [])]


def _llm_groups(provider, req: GenRequest, topics: list[str], diff: str, count: int, retrieved: list[dict], perf: str,
                allow_ctx: bool, slots: list[concepts.Slot], avoid: list[str]) -> list[dict]:
    topic_lines = "\n".join(f"- {c}: {taxonomy.label(c)}" for c in topics)
    plan_lines = "\n".join(f"- concept_id={s.concept.id}: {s.concept.name} ({s.concept.skill})" for s in slots)
    shape = (f"Produce {len(slots)} complete DILR set(s) with about 4 questions each (about {count} questions). Give every set a "
             f"different structure from this plan, one set per concept, and use a different data representation and "
             f"reasoning approach in each set:\n{plan_lines}\nInside a set, each question must test a different deduction; "
             f"set every question's concept_id to its set's concept_id.")
    ctx = ""
    if retrieved and allow_ctx:
        ctx = "\n\nStudent's source material (retrieved excerpts):\n" + "\n\n".join(
            f"[chunk {c['chunk_id']}] ({c['resource_name']}, p.{c['page_start']}) {c['text'][:1500]}" for c in retrieved)
    avoid_txt = ("\n\nDo not repeat these recent questions or their patterns:\n" + "\n".join(f"- {a[:160]}" for a in avoid[:15])) if avoid else ""
    prompt = (f"Subject: {req.subject} ({taxonomy.SUBJECT_NAMES[req.subject]})\nAllowed topic codes (use these exact codes):\n{topic_lines}\n"
              f"Difficulty: {diff}{' (vary easy/medium/hard and label each question accurately)' if diff == 'mixed' else ''} "
              f"({difficulty.RUBRIC.get(diff, 'a deliberate spread of easy, medium and hard')})\n{shape}\n\n"
              f"Write each explanation as numbered lines, \"Step 1: ...\".\n\n"
              f"Student's recent performance on these topics:\n{perf}{ctx}{avoid_txt}")
    return provider.generate_json(SYSTEM_PROMPT, prompt, QUESTION_SCHEMA).get("groups", [])


def _judge(provider, subject: str, items: list[dict]) -> list[str | None]:
    """Independent difficulty review in a separate request with a rubric-only prompt. None where unavailable."""
    if provider is None or not items:
        return [None] * len(items)
    try:
        system, prompt = difficulty.judge_prompt(subject, items)
        data = provider.generate_json(system, prompt, difficulty.JUDGE_SCHEMA, max_tokens=4000)
        out: list[str | None] = [None] * len(items)
        for r in data.get("ratings", []):
            if 0 <= r.get("index", -1) < len(items):
                out[r["index"]] = r.get("level")
        return out
    except LLMUnavailable as e:
        log.warning("difficulty review unavailable: %s", e)
        return [None] * len(items)


def _structural(q: dict, subject: str, topics: list[str], restrict: bool) -> tuple[bool, list[str], dict]:
    q.setdefault("difficulty", "medium")
    if q["difficulty"] not in {"easy", "medium", "hard"}:
        q["difficulty"] = "medium"
    return validation.validate_question(q, subject, topics if restrict else None)


def _grounding_report(retrieved: list[dict], material: dict[str, dict], groups_out: list[dict], offline: bool, allow_ctx: bool,
                      req: GenRequest, slots: list | None = None) -> dict:
    qs = [q for g in groups_out for q in g["questions"]]
    grounded = [q for q in qs if (q.get("meta") or {}).get("grounding") or q.get("source_chunk_ids")]
    names = sorted({c["resource_name"] for c in retrieved})
    if not retrieved:
        note = ("None of your processed resources has material on these topics, so these questions come from the CAT syllabus only."
                if not req.resource_ids else "The selected file has no passages on these topics.")
    elif offline:
        note = (f"{len(grounded)} of {len(qs)} questions test a concept found in your material and link to the page it appears on. "
                "Without an AI model configured, the questions themselves are written from Zenith's verified templates for those concepts; "
                "with an AI model, new questions are written from the passages themselves.")
    elif not allow_ctx:
        note = "Sending excerpts of your resources to the AI is turned off in Settings, so the AI did not see your material."
    else:
        note = f"{len(grounded)} of {len(qs)} questions were written from passages in your material."
    planned = {s.concept.id for s in slots or []}
    left = [concepts.BY_ID[k] for k in material if k in concepts.BY_ID and k not in planned]
    levels = {s.difficulty for s in slots or []}
    skipped = [c.name for c in left if not offline or not (set(c.template_levels) & levels)]  # offline: no pattern at this level
    if skipped and offline:
        note += (f" {', '.join(skipped[:4])} {'also appears' if len(skipped) == 1 else 'also appear'} in your material, but Zenith has no "
                 f"verified offline template for {'it' if len(skipped) == 1 else 'them'} at this difficulty; an AI model is needed to write those questions.")
    elif skipped:
        note += f" Not used this time (the set was full): {', '.join(skipped[:4])}."
    return {"resources": names, "passages": len(retrieved), "skipped_concepts": skipped, "concepts_in_material": [
                {"id": k, "name": concepts.BY_ID[k].name, "page": v["chunk"]["page_start"], "resource": v["chunk"]["resource_name"]}
                for k, v in material.items() if k in concepts.BY_ID],
            "questions_grounded": len(grounded), "questions": len(qs), "mode": "template" if offline else "ai", "note": note}


def revision_options(topic_code: str, diff: str, db: Session) -> dict:
    """What a revision set on this topic can be, for the scheduling form. `types`: genuinely different question types without an
    AI model; a longer set repeats some of them with new numbers. `max`: the most questions a set can have. None: not limited."""
    subject, offline = taxonomy.get(topic_code).subject, get_provider() is None
    if not offline:
        return {"available": True, "types": None, "max": None, "levels": [*concepts.LEVELS, "mixed"], "reason": None}
    name = taxonomy.get(topic_code).subtopic
    if subject == "VARC":
        most = {lvl: varc_engine.revision_limit(db, topic_code, lvl) for lvl in [*concepts.LEVELS, "mixed"]}
        levels = [lvl for lvl, n in most.items() if n >= 5]
        ok = diff in levels
        return {"available": ok, "types": None, "max": most[diff], "levels": levels, "reason": None if ok else
                f"Zenith's library has too few {diff.capitalize()} questions on {name}." + (f" Choose {varc_engine._or([x.capitalize() for x in levels])}." if levels else "")}
    if subject == "DILR" and topic_code != "DILR.DI.TABLES":
        return {"available": False, "types": 0, "max": None, "levels": [], "reason": f"Practice sets on {name} need an AI model, which is not set up on this "
                "server. You can still schedule it, revise it yourself and mark it complete."}
    if subject == "DILR":
        levels, types = ["easy", "mixed"], 9  # question kinds of the table sets, all of them Easy
    else:
        levels = [lvl for lvl in [*concepts.LEVELS, "mixed"] if concepts.patterns([topic_code], lvl, offline=True)]
        types = len(concepts.patterns([topic_code], diff, offline=True))
    if diff not in levels:
        have = [lvl.capitalize() for lvl in levels]
        return {"available": False, "types": 0, "max": None, "levels": levels, "reason": f"Zenith has no verified {diff.capitalize()} questions on {name}. "
                f"Choose {' or '.join([', '.join(have[:-1]), have[-1]] if len(have) > 1 else have)}." if have else f"Zenith has no questions on {name} yet."}
    return {"available": True, "types": types, "max": None, "levels": levels, "reason": None}


def _level_name(diff: str) -> str:
    return "" if diff == "mixed" else f" {diff.capitalize()}"


def _no_level(req: GenRequest, topics: list[str], diff: str, offline: bool) -> str:
    have = [lvl.capitalize() for lvl in concepts.LEVELS if concepts.patterns(topics, lvl, offline=offline)]
    return (f"Zenith has no verified{_level_name(diff)} questions on {_scope_label(req, topics)}. "
            + (f"Choose {' or '.join([*have, 'Mixed'])} instead." if have else "Choose another topic."))


def _too_few(req: GenRequest, topics: list[str], diff: str, made: int) -> str:
    return (f"Only {made} of the {req.count}{_level_name(diff)} questions you asked for on {_scope_label(req, topics)} passed Zenith's checks, "
            f"so no set was made. "
            + (f"Set the number of questions to {made // 5 * 5} or choose a different difficulty." if made >= 5 else "Choose a different difficulty or topic."))


def _top_up(accepted: list[dict], slots: list, pending: list, topics: list[str], diff: str, rng: random.Random, index, admit) -> None:
    """Replace slots whose pattern had nothing new left to give. Least used patterns first; an exact repeat is never accepted, but a
    question last seen in an earlier session may come back once every new variant has been tried."""
    pool = concepts.patterns(topics, diff, offline=True)
    uses = Counter((q["concept_id"], q["difficulty"]) for q in accepted)
    for s in pending:
        slots.remove(s)
    missing, blocked, tried = len(pending), set(), {q["stem"] for q in accepted}
    for old_ok in (False, True):
        if old_ok:
            index.entries = [e for e in index.entries if e.source != "history"]
            blocked, tried = set(), {q["stem"] for q in accepted}
        while missing and len(blocked) < len(pool):
            c, lvl = min((p for p in pool if (p[0].id, p[1]) not in blocked), key=lambda p: (uses[p[0].id, p[1]], rng.random()))
            slot = concepts.Slot(c, lvl, f"@{lvl}+{len(accepted)}", uses[c.id, lvl] > 0)
            for _ in range(150):  # drawing a variant is cheap; only unseen ones are checked
                try:
                    q = concept_templates.generate(c.id, lvl, rng)
                except concept_templates.Unsupported:
                    break
                if q["stem"] in tried:
                    continue
                tried.add(q["stem"])
                q = templates.mixed_format(q, rng)
                ok, _problems, rep = _structural(q, "QA", topics, True)
                if not ok:
                    continue
                q["fingerprint"], q["validation"] = validation.fingerprint(q["stem"], ""), rep
                if admit(q, "", slot, None, True, repeat=slot.repeat):
                    accepted.append(q)
                    slots.append(slot)
                    uses[c.id, lvl] += 1
                    missing -= 1
                    break
            else:
                blocked.add((c.id, lvl))
                continue
            if q.get("slot") != slot.key:
                blocked.add((c.id, lvl))


def _composition(groups: list[dict]) -> dict:
    """What a revision set is made of, shown to the student: earlier mistakes, and question types that had to be repeated."""
    qs = [q for g in groups for q in g["questions"]]
    kinds = Counter((q["meta"].get("concept_id") or q["stem"], q["meta"].get("kind"), q["difficulty"]) for q in qs)
    return {"total": len(qs), "from_mistakes": sum(bool(q["meta"].get("from_mistake")) for q in qs), "types": len(kinds), "repeats": len(qs) - len(kinds)}


def _varc_set(db: Session, user: User, req: GenRequest, topics: list[str], diff: str, provider, rng: random.Random, admit, rejected: list[dict],
              material: list[dict], avoid: list[str]) -> tuple[list[dict], str, dict]:
    """A VARC set with exactly the requested number of questions: from the library, from the AI model, or both. An AI model that fails,
    or whose questions do not pass, never costs the student the set: the library fills the gap."""
    if req.area and req.area not in varc_text.AREAS:
        raise GenerationError("Unknown subject area")
    if req.source == "ai" and provider is None:
        raise GenerationError("No AI model is set up on this server. Choose Zenith's library: it has checked passages and questions and needs no AI.")
    lib = varc_engine.load(db, user.id, {b for q in req.seeds if (b := (q.get("meta") or {}).get("bank_id"))})
    widened = False
    if not (req.topic_codes or req.chapter_code or req.exact):
        # Zenith chose these topics (weak, adaptive or from a file), so Zenith also has to make them fit the set that was asked for.
        every = [t for t in taxonomy.topics() if t.startswith("VARC.")]
        if req.rc_passages and not any(".RC." in t for t in topics):
            topics += [t for t in every if ".RC." in t]
        if req.rc_passages and req.questions_per_passage and req.count > req.rc_passages * req.questions_per_passage and not any(".VA." in t for t in topics):
            topics += [t for t in every if ".VA." in t]
        levels = [diff] + (["mixed"] if req.mode == "adaptive" and req.difficulty == "mixed" and diff != "mixed" else [])
        for ts, lvl in [(ts, lvl) for ts in (list(topics), every) for lvl in levels]:
            try:
                enough = not varc_engine.choose(lib, ts, lvl, *varc_engine.layout(ts, req.count, req.rc_passages, req.questions_per_passage),
                                                random.Random(0), area=req.area).gaps
            except varc_engine.Shortage:
                enough = False
            if enough:
                widened, diff = ts != topics, lvl
                topics[:] = ts  # the session records the topics it really covers
                break
    try:
        sizes, verbal = varc_engine.layout(topics, req.count, req.rc_passages, req.questions_per_passage, revision=req.exact)
    except varc_engine.Shortage as e:
        raise GenerationError(str(e)) from e
    written: list[dict] = []
    ai_note = None
    if provider is None or req.source == "library":
        chosen = varc_engine.choose(lib, topics, diff, sizes, verbal, rng, area=req.area)
        if chosen.gaps:
            raise GenerationError(varc_engine.shortage_text(lib, topics, diff, sizes, verbal, req.area))
    else:
        if req.source == "ai":
            mix = concepts.level_mix(len(sizes), rng) + concepts.level_mix(verbal, rng) if diff == "mixed" else [diff] * (len(sizes) + verbal)
            va = [t for t in topics if ".VA." in t]
            chosen = varc_engine.Set_(gaps=[varc_engine.Gap(lvl, n) for lvl, n in zip(mix, sizes)]
                                      + [varc_engine.Gap(lvl, topic=va[i % len(va)]) for i, lvl in enumerate(mix[len(sizes):])])
        else:  # what the student has not seen yet comes from the library, the rest is written new
            chosen = varc_engine.choose(lib, topics, diff, sizes, verbal, rng, area=req.area, fresh_only=True)
        gaps, chosen.gaps = chosen.gaps, []
        extra = f"\n\nPassages must be about: {varc_text.AREAS[req.area]}." if req.area else ""
        if material:
            extra += "\n\nThe student's own material, for theme and level only. Never copy from it:\n" + "\n".join(c["text"][:900] for c in material[:4])
        rounds = 0
        while gaps and rounds < 2:
            rounds += 1
            try:
                got, gaps = _varc_written(provider, gaps, topics, extra, avoid, admit, rejected)
            except LLMUnavailable as e:
                ai_note = str(e)
                break
            written += got
        if gaps:
            used = {p.id for p, _ in chosen.passages} | {i.id for i in chosen.verbal}
            left = varc_engine.Library([p for p in lib.passages if p.id not in used], lib.on_passage, [i for i in lib.verbal if i.id not in used], lib.seen)
            more = varc_engine.choose(left, topics, diff, [g.size for g in gaps if g.size], sum(not g.size for g in gaps), rng, area=req.area)
            if more.gaps:
                raise GenerationError((f"{ai_note} " if ai_note else "") + varc_engine.shortage_text(lib, topics, diff, sizes, verbal, req.area))
            chosen.passages += more.passages
            chosen.verbal += more.verbal
    groups = varc_engine.groups_of(lib, chosen, rng)
    loose = [q for g in [*groups, *written] if not g["context"] for q in g["questions"]]
    groups = [g for g in [*groups, *written] if g["context"]] + ([{"title": "", "context": "", "questions": loose}] if loose else [])
    qs = [q for g in groups for q in g["questions"]]
    if len(qs) != req.count:
        raise GenerationError("The set could not be completed. Please try again.", 502)
    by_ai = sum(not q["meta"].get("bank_id") for q in qs)
    passages = [g for g in groups if g["context"]]
    on = [q for g in passages for q in g["questions"]]
    info = {"passages": [{"title": g["title"], "questions": len(g["questions"]), **{k: g["data"].get(k) for k in ("area", "difficulty", "word_count")}} for g in passages],
            "verbal": len(loose), "from_library": len(qs) - by_ai, "written_by_ai": by_ai, "seen_before": sum(bool(q["meta"].get("seen_before")) for q in qs),
            "from_mistakes": sum(bool(q["meta"].get("from_mistake")) for q in qs),
            # A passage is asked about as a whole, so a set on one question type also has the passage's other questions.
            "on_topic": sum(q["topic_code"] in topics for q in on) + len(loose), "levels": dict(Counter(q["difficulty"] for q in qs)), "ai_note": ai_note, "widened": widened}
    note = ("These passages and questions come from Zenith's library. They follow the topics of your file but were not written from it."
            if req.resource_ids and by_ai < len(qs) else "Original passages and questions, checked before use.")
    info["grounding"] = {"resources": [], "passages": 0, "skipped_concepts": [], "concepts_in_material": [], "questions_grounded": 0, "questions": len(qs),
                         "mode": "ai" if by_ai else "library", "note": note}
    info["plan"] = [{"concept_id": q["meta"]["concept_id"], "concept": q["meta"]["concept"], "skill": q["meta"]["tested_skill"], "topic_code": q["topic_code"],
                     "difficulty": q["difficulty"]} for q in qs]
    return groups, provider.name if by_ai else varc_engine.GENERATOR, info


def _varc_written(provider, gaps: list, topics: list[str], extra: str, avoid: list[str], admit, rejected: list[dict]) -> tuple[list[dict], list]:
    """One round of questions written by the model: (accepted groups, gaps still open). Each question has to pass the structural checks,
    be answered the same way by a separate request that is not shown the key, be rated at its level, and be no repeat."""
    raw = varc_engine.write_new(provider, gaps, topics, extra, avoid, QUESTION_SCHEMA)
    out, open_ = [], []
    for n, gap in enumerate(gaps):
        g = raw[n] if n < len(raw) else {"questions": []}
        ctx, want, good = (g.get("context") or "").strip(), gap.size or 1, []
        for q in g.get("questions", []):
            allowed = varc_engine.RC_ORDER if gap.size else [gap.topic]
            q["difficulty"], q["concept_id"] = gap.level, varc_text.CONCEPTS.get(q.get("topic_code") or "")
            _ok, problems, rep = validation.validate_question(q, "VARC", allowed)
            problems += varc_engine.problems_with(q, ctx)
            if gap.size and ctx:
                lo, hi = varc_text.PASSAGE_BANDS[gap.level]
                s = varc_text.score(ctx, True)
                if not lo - 2 <= s <= hi + 2:
                    problems.append(f"the passage reads at the wrong level for {gap.level} ({s})")
            if problems:
                rejected.append({"stem": (q.get("stem") or "")[:160], "problems": problems})
                continue
            q["fingerprint"], q["validation"] = validation.fingerprint(q["stem"], ctx), rep
            good.append(q)
        if good:
            solved = varc_engine.solve(provider, ctx, good)
            rejected += [{"stem": q["stem"][:160], "problems": ["a second check did not reach the same single answer"]} for q, ok in zip(good, solved) if not ok]
            good = [q for q, ok in zip(good, solved) if ok]
        if len(good) >= want:
            levels = _judge(provider, "VARC", [{**q, "context": ctx} for q in good])
            kept = []
            for q, level in zip(good, levels):
                cid = q["concept_id"]
                q["concept_id"] = None  # a set may hold several questions of one type; only repeats are refused
                if len(kept) < want and admit(q, ctx, None, level, False):
                    c = concepts.BY_ID[cid]
                    q["meta"].update(concept_id=cid, concept=c.name, tested_skill=c.skill, pattern=c.skill, checked_by="second request")
                    q["validation"] = {"status": "independently_solved", "checks": [{"check": "a separate request gave the same answer"}]}
                    if fmt := varc_engine.sequence_format(q["topic_code"]):
                        q["meta"]["answer_format"] = fmt
                    kept.append(q)
            good = kept
        if len(good) < want:
            open_.append(gap)
            continue
        good.sort(key=lambda q: varc_engine.RC_ORDER.index(q["topic_code"]) if gap.size else 0)
        out.append({"title": (g.get("title") or "Reading passage") if gap.size else "", "context": ctx, "questions": good[:want],
                    "data": {"difficulty": gap.level, "word_count": len(varc_text.words(ctx)), "source": provider.name} if gap.size else {}})
    return out, open_


def generate(db: Session, user: User, req: GenRequest) -> PracticeSession:
    if req.subject not in taxonomy.SUBJECTS:
        raise GenerationError("Choose QA, DILR or VARC")
    if req.difficulty not in {"easy", "medium", "hard", "mixed"}:
        raise GenerationError("Invalid difficulty")
    if not 1 <= req.count <= 30:
        raise GenerationError("Question count must be between 1 and 30")
    topics = _topics_for(req, db, user)
    diff = _adaptive_difficulty(db, user, topics) if req.mode == "adaptive" and req.difficulty == "mixed" else req.difficulty
    provider = get_provider()
    offline = provider is None
    if req.subject != "VARC" and (req.rc_passages is not None or req.questions_per_passage is not None or req.area):
        raise GenerationError("Passages can only be chosen for VARC")
    if req.exact and offline and req.subject == "DILR" and topics != ["DILR.DI.TABLES"]:
        raise GenerationError(f"Practice sets on {_scope_label(req, topics)} need an AI model, which is not set up on this server. "
                              "You can still revise it yourself and mark the revision complete.", 503)
    if offline and req.subject == "DILR" and not any(t.startswith("DILR.DI.") for t in topics):
        raise GenerationError("Logical Reasoning sets need an AI model. Configure an LLM provider in backend/.env "
                              "or choose a Data Interpretation topic.", 503)
    if offline and req.subject == "DILR" and diff in {"medium", "hard"}:
        if req.mode != "adaptive":
            raise GenerationError("Without an AI model, Zenith's data sets are Easy level only. Choose Easy or Mixed, or configure an "
                                  "LLM provider in backend/.env for harder sets.", 422)
        diff = "easy"
    # Library sets are chosen, not written: they need neither the student's files nor the (slow to load) embedding model.
    library_only = req.subject == "VARC" and (offline or req.source == "library")
    retrieved = [] if library_only and not req.resource_ids else _retrieve(db, user, req, topics)
    perf = _performance_context(db, user, topics)
    allow_ctx = user.preference.allow_llm_resource_context
    history, recent_concepts = _history(db, user, topics)
    seed = random.randrange(1 << 30)
    rng = random.Random(seed)
    restrict = bool(req.topic_codes or req.chapter_code)

    from app.services.embeddings import embed, get_embedder

    index = dedupe.DedupeIndex(req.subject, "unused" if library_only else get_embedder().name)
    if history and not library_only:
        vecs = embed([dedupe.DedupeIndex.text_of(h, h["context"]) for h in history])
        for h, v in zip(history, vecs):
            index.add(index.entry(h, h["context"], v, "history"))

    rejected: list[dict] = []
    groups_out: list[dict] = []
    shortfall: dict | None = None
    slots: list[concepts.Slot] = []
    varc: dict | None = None

    def admit(q: dict, context: str, slot: concepts.Slot | None, judge_level: str | None, template: bool, repeat: bool = False) -> bool:
        requested = slot.difficulty if slot else (q.get("difficulty") if diff == "mixed" else diff)
        if slot:
            q["concept_id"] = slot.key  # one question per slot
        vec = embed([dedupe.DedupeIndex.text_of(q, context)])[0]
        entry = index.entry(q, context, vec, "session")
        # Template questions share wording with earlier sessions by design; across sessions they are compared on
        # exact text, and the planner rotates concepts the student saw recently to the back of the queue.
        dup, why = index.check(entry, strict_history=not template, exact_only=repeat)
        if slot:
            q["concept_id"], q["slot"] = slot.concept.id, slot.key
        if dup:
            rejected.append({"stem": q["stem"][:160], "problems": [why], "concept_id": q.get("concept_id")})
            return False
        ok, rep = difficulty.check(q, req.subject, requested, context, judge_level)
        if not ok:
            rejected.append({"stem": q["stem"][:160], "problems": [f"difficulty: {'; '.join(rep['reasons'])}"], "concept_id": q.get("concept_id")})
            return False
        q["difficulty"] = rep["final"] if rep["final"] in difficulty.LEVELS else requested
        c = concepts.BY_ID.get(q.get("concept_id") or "")
        q["stem"] = validation.clarify_sign(q["stem"])
        q["meta"] = {**({"kind": q["kind"]} if q.get("kind") else {}), "answer_format": validation.answer_format(q),
                     "subject": req.subject, "chapter": taxonomy.get(q["topic_code"]).chapter, "subtopic": taxonomy.get(q["topic_code"]).subtopic,
                     "concept_id": q.get("concept_id"), "concept": c.name if c else None, "tested_skill": c.skill if c else q.get("tested_skill"),
                     "pattern": c.skill if c else None, "template_id": q.get("concept_id") if template else None,
                     "difficulty": rep, "duplicate_check": "passed"}
        g = _grounding(slot, material) if slot else None
        if g:
            q["meta"]["grounding"] = g
            if g["chunk_id"] not in (q.get("source_chunk_ids") or []):
                q["source_chunk_ids"] = [g["chunk_id"], *(q.get("source_chunk_ids") or [])]
        index.add(entry)
        return True

    material = _material_concepts(retrieved, topics)
    if req.subject == "VARC":
        groups_out, generator, varc = _varc_set(db, user, req, topics, diff, provider, rng, admit, rejected, retrieved if allow_ctx else [],
                                                [h["stem"] for h in history[:10]])
        offline = generator == varc_engine.GENERATOR
    elif req.subject == "QA":
        preferred = set(material)
        if not (req.resource_ids or req.topic_codes or req.chapter_code) and req.mode == "custom":
            # Whole-subject practice stays broad: at most half the set follows the student's own material.
            ranked = sorted(material, key=lambda k: (recent_concepts.get(k, 0), -material[k]["score"]))
            preferred = set(ranked[: max(1, req.count // 2)])
        accepted: list[dict] = []
        if req.exact:
            among = dedupe.DedupeIndex(req.subject, index.embedder)
            for q in req.seeds:  # earlier mistakes: already validated when they were made, checked here for level and repetition
                level = difficulty.estimate(q, "QA")["level"] or q["difficulty"]
                cid = (q.get("meta") or {}).get("concept_id")
                if diff not in {"mixed", level} or not validation.validate_question(q, "QA", topics)[0]:
                    continue
                q = {**q, "concept_id": f"{cid}@{level}" if cid else None}
                entry = index.entry(q, "", embed([dedupe.DedupeIndex.text_of(q)])[0], "session")
                if among.check(entry)[0]:
                    continue
                among.add(entry)
                index.add(entry)
                q |= {"difficulty": level, "concept_id": cid, "slot": f"seed:{len(accepted)}", "stem": validation.clarify_sign(q["stem"]),
                      "meta": {**(q.get("meta") or {}), "from_mistake": True, "answer_format": validation.answer_format(q)}}
                accepted.append(q)
                if len(accepted) >= max(1, req.count // 2):
                    break
            missed = {q["concept_id"] for q in req.seeds if q.get("concept_id")} | {(q.get("meta") or {}).get("concept_id") for q in req.seeds}
            preferred |= missed - {None}
        try:
            if req.exact:
                slots = concepts.plan_exact(topics, diff, req.count - len(accepted), offline=offline, recent_concepts=recent_concepts, seed=seed,
                                            preferred=preferred, taken=[(q["concept_id"], q["difficulty"]) for q in accepted])
            else:
                slots = concepts.plan(topics, diff, req.count, offline=offline, recent_concepts=recent_concepts, seed=seed,
                                      scope_label=_scope_label(req, topics), preferred=preferred)
        except concepts.PlanError as e:
            raise GenerationError(_no_level(req, topics, diff, offline) if req.exact else str(e), 422) from e
        pending = list(slots)
        notes: dict[str, str] = {}
        generator = "template:concepts-v2" if offline else provider.name
        rounds = 0
        while pending and rounds < 4:
            rounds += 1
            if offline:
                candidates = []
                for s in pending:
                    try:
                        candidates.append((s, templates.mixed_format(concept_templates.generate(s.concept.id, s.difficulty, rng), rng)))
                    except concept_templates.Unsupported:
                        rejected.append({"stem": s.concept.name, "problems": ["no template at this level"], "concept_id": s.concept.id})
                judges = [None] * len(candidates)
            else:
                try:
                    raw = _llm_qa(provider, req, pending, retrieved, perf, allow_ctx, notes, [q["stem"] for q in accepted] + [h["stem"] for h in history[:10]],
                                  material)
                except LLMUnavailable as e:
                    raise GenerationError(str(e), 503) from e
                by_concept = {s.key: s for s in pending}
                candidates = []
                for q in raw:
                    s = by_concept.pop(q.get("concept_id", ""), None)
                    if s is None:
                        rejected.append({"stem": (q.get("stem") or "")[:160], "problems": ["did not match an assigned concept slot"]})
                        continue
                    candidates.append((s, q))
                judges = _judge(provider, "QA", [q for _, q in candidates])
            still = []
            for (s, q), jl in zip(candidates, judges):
                ok, problems, rep = _structural(q, "QA", topics, restrict)
                if ok and q["topic_code"] != s.concept.topic:
                    ok, problems = False, ["topic does not match the assigned concept"]
                if not ok:
                    rejected.append({"stem": (q.get("stem") or "")[:160], "problems": problems, "concept_id": s.concept.id})
                    notes[s.key] = "; ".join(problems)
                    still.append(s)
                    continue
                q["fingerprint"], q["validation"] = validation.fingerprint(q["stem"], ""), rep
                if admit(q, "", s, jl, offline, repeat=s.repeat and (offline or rounds >= 3)):
                    accepted.append(q)
                else:
                    notes[s.key] = rejected[-1]["problems"][0]
                    still.append(s)
            done_ids = {q["slot"] for q in accepted}
            pending = [s for s in pending if s.key not in done_ids]
        if req.exact and pending and offline:
            _top_up(accepted, slots, pending, topics, diff, rng, index, admit)
            pending = []
        if req.exact and len(accepted) != req.count:
            raise GenerationError(_too_few(req, topics, diff, len(accepted)), 422)
        if pending:
            shortfall = {"requested": req.count, "generated": len(accepted),
                         "missing": [{"concept": s.concept.name, "difficulty": s.difficulty, "reason": notes.get(s.key, "not produced")} for s in pending]}
        if not accepted:
            raise GenerationError("No questions passed validation. Please try again or choose different topics.", 502)
        if req.exact:
            rng.shuffle(accepted)
            accepted.sort(key=lambda q: difficulty.RANK[q["difficulty"]])  # warm up first
        else:
            order_ids = [s.key for s in slots]
            accepted.sort(key=lambda q: order_ids.index(q["slot"]))
        groups_out = [{"title": "", "context": "", "questions": accepted}]
    else:
        n_groups = max(1, round(req.count / 4))
        pool = concepts.for_topics(topics)
        if offline:
            pool = [c for c in pool if c.id == "DI.TAB.GROWTH"] or pool[:1]
        if req.exact and not offline and pool:
            n_groups = min(n_groups, len(pool))  # further rounds ask for what is still missing
        elif n_groups > len(pool) and not req.exact:
            if offline:
                raise GenerationError(f"Without an AI model Zenith has 1 Data Interpretation set structure, so it can make one "
                                      f"distinct set (4 questions). Choose 4 questions, or configure an AI model for more set types.", 422)
            raise GenerationError(f"{_scope_label(req, topics)} has {len(pool)} distinct set structures, so Zenith can make at most "
                                  f"{len(pool)} different sets ({len(pool) * 4} questions). Reduce the count or choose more topics.", 422)
        rng.shuffle(pool)
        pool.sort(key=lambda c: recent_concepts.get(c.id, 0))
        slots = [concepts.Slot(c, diff) for c in pool[:n_groups]]
        if req.exact and offline and diff != "easy":
            diff = "easy"  # reached for Mixed only: every offline table question measures as Easy
        generator = "template:dilr-table-v1" if offline else provider.name
        rounds = 0
        while rounds < (6 if req.exact else 3) and sum(len(g["questions"]) for g in groups_out) < req.count:
            rounds += 1
            need = req.count - sum(len(g["questions"]) for g in groups_out)
            if offline:
                raw_groups = templates.dilr_revision_sets(rng, req.count + 8) if req.exact else [templates.dilr_table_set(seed + rounds, diff)]
                for g in raw_groups:
                    for q in g["questions"]:
                        q["concept_id"] = slots[0].concept.id
            else:
                try:
                    raw_groups = _llm_groups(provider, req, topics, diff, need, retrieved, perf, allow_ctx, slots,
                                             [q["stem"] for g in groups_out for q in g["questions"]] + [h["stem"] for h in history[:10]])
                except LLMUnavailable as e:
                    raise GenerationError(str(e), 503) from e
            for g in raw_groups:
                ctx = g.get("context", "")
                valid = []
                for q in g.get("questions", []):
                    ok, problems, rep = _structural(q, req.subject, topics, restrict)
                    if not ok:
                        rejected.append({"stem": (q.get("stem") or "")[:160], "problems": problems})
                        continue
                    q["fingerprint"], q["validation"] = validation.fingerprint(q["stem"], ctx), rep
                    valid.append(q)
                judges = _judge(provider, req.subject, [{**q, "context": ctx} for q in valid]) if not offline else [None] * len(valid)
                # Inside a set, questions share the set's concept; they must still differ from each other in reasoning.
                kept = []
                for q, jl in zip(valid, judges):
                    cid = q.get("concept_id")
                    q["concept_id"] = None  # concept uniqueness applies per set, not per question
                    # Set questions carry their own level (CAT sets mix easy and hard questions); 'mixed' accepts the label.
                    if admit(q, ctx, None, jl, offline, repeat=req.exact and offline):
                        q["meta"]["concept_id"] = cid
                        c = concepts.BY_ID.get(cid or "")
                        q["meta"].update(concept=c.name if c else None, tested_skill=c.skill if c else None, pattern=c.skill if c else None)
                        kept.append(q)
                if ctx and len(kept) < 2 and not (req.exact and need - len(kept) <= 1):
                    rejected.append({"stem": g.get("title", "set"), "problems": ["set lost too many questions in validation"]})
                    continue
                if kept:
                    groups_out.append({"title": g.get("title", ""), "context": ctx, "questions": kept})
            if offline:
                break
        if req.exact:
            left = req.count
            for g in groups_out:
                g["questions"] = g["questions"][:left]
                left -= len(g["questions"])
            groups_out = [g for g in groups_out if g["questions"]]
            if left:
                raise GenerationError(_too_few(req, topics, diff, req.count - left), 422)
        total = sum(len(g["questions"]) for g in groups_out)
        if total == 0:
            raise GenerationError("No questions passed validation. Please try again or choose different topics.", 502)
        if total < req.count:
            shortfall = {"requested": req.count, "generated": total, "missing": [{"concept": "remaining questions", "difficulty": diff,
                                                                                     "reason": "not enough questions passed validation"}]}

    retrieval_used = [{k: v for k, v in c.items() if k != "text"} | {"excerpt": c["text"][:240]} for c in retrieved]
    title = req.title or f"{req.subject} · " + (taxonomy.get(topics[0]).chapter if len(topics) == 1 or len({taxonomy.get(t).chapter for t in topics}) == 1
                                               else ("Adaptive mix" if req.mode == "adaptive" else "Mixed topics"))
    accepted_n = sum(len(g["questions"]) for g in groups_out)
    revision = None
    if req.revision_id:
        from app.services.activity import lock_user

        lock_user(db, user.id)  # from here to the commit: two requests for one revision must not both save a set
        revision = db.get(RevisionTask, req.revision_id, populate_existing=True)
        if revision is None or revision.status == "completed":
            raise GenerationError("This revision is no longer open", 409)
        if revision.session_id != req.parent_session_id:
            raise AlreadyMade(revision.session_id)
    sess = PracticeSession(user_id=user.id, title=title[:200], subject=req.subject, topic_codes=topics, difficulty=diff,
                           mode=req.mode, requested_count=req.count, timer_seconds=(req.timer_minutes * 60) if req.timer_minutes else None,
                           status="ready", generator=generator, source_resource_ids=req.resource_ids,
                           retrieval={"chunks": retrieval_used, "used_in_prompt": bool(retrieved and allow_ctx and not offline)},
                           generation_report={"rejected": rejected[:60], "accepted": accepted_n, "shortfall": shortfall,
                                              "plan": varc.pop("plan") if varc else [s.as_dict() for s in slots],
                                              "difficulty_rubric": varc_engine.RUBRIC if varc else difficulty.RUBRIC,
                                              "rubric_version": 1, "independent_review": not offline,
                                              "grounding": varc.pop("grounding") if varc else _grounding_report(retrieved, material, groups_out, offline, allow_ctx, req, slots),
                                              **({"varc": varc} if varc else {}),
                                              **({"revision_id": req.revision_id, "composition": _composition(groups_out), "asked_difficulty": req.difficulty} if req.exact else {})},
                           parent_session_id=None if req.exact else req.parent_session_id)
    db.add(sess)
    db.flush()
    if revision:
        revision.session_id = sess.id
    chunk_index = {c["chunk_id"]: c for c in retrieved}
    order = 0
    for gi, g in enumerate(groups_out):
        group = None
        if g["context"]:
            group = PracticeGroup(session_id=sess.id, kind="dilr_set" if req.subject == "DILR" else "rc_passage", title=g["title"][:200] or "Set",
                                  context=g["context"], order=gi, data=g.get("data") or {})
            db.add(group)
            db.flush()
        for q in g["questions"]:
            # Only passages a question is actually based on are cited; nothing is attached just for sharing a topic.
            refs = [chunk_index[c] for c in dict.fromkeys(q.get("source_chunk_ids") or []) if c in chunk_index]
            db.add(PracticeQuestion(session_id=sess.id, group_id=group.id if group else None, order=order, subject=req.subject,
                                    topic_code=q["topic_code"], difficulty=q["difficulty"], qtype=q["qtype"], stem=q["stem"],
                                    options=q.get("options") or [], correct_answer=str(q["correct_answer"]).strip(),
                                    explanation=q["explanation"], formulas=q.get("formulas") or [],
                                    source_refs=q.get("source_refs") or [{"resource_id": r["resource_id"], "resource_name": r["resource_name"], "page_start": r["page_start"],
                                                  "page_end": r["page_end"], "chunk_id": r["chunk_id"]} for r in refs],
                                    validation=q["validation"], fingerprint=q["fingerprint"],
                                    meta={**q.get("meta", {}), "source_chunk_ids": q.get("source_chunk_ids") or []}))
            order += 1
    record(db, user.id, "practice_generated", f"Generated {order} {req.subject} questions · {sess.title}", f"gen:{sess.id}",
           subject=req.subject, topic_code=topics[0] if len(topics) == 1 else None, ref_type="practice_session", ref_id=sess.id,
           payload={"count": order, "generator": generator, "mode": req.mode, "difficulty": diff, "requested": req.count})
    db.commit()
    return sess
