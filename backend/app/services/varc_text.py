"""Reading and checking VARC source files: the file format, the quality checks and the difficulty measure.

Everything here works on plain dictionaries, without a database or an AI model. varc_bank.py stores what passes.

File format (app/data/varc/*.txt). An entry starts with "@"; the correct answer is always written first and is shuffled only when
a session is made.

    @passage slug | area | level | Title      paragraphs follow, separated by line breaks
    ? MAINIDEA                                a question on it: type, then the question, then
    = correct option
    - wrong option ~ why it is wrong          (three of these)
    > words quoted exactly from the passage that settle the answer
    ! explanation

    @jumble slug | area | level     "1 sentence" x 4 in the right order, "^ a | b | c" = the words that link sentences 2, 3 and 4 back
    @odd slug | area | level        "1 sentence" x 4 that belong together, "x sentence ~ why it does not belong"
    @place slug | area | level      "1 sentence" and one "* removed sentence" in the right order, "^ words" that fix its position
    @complete slug | area | level   a paragraph without its last sentence, then "=" and three "-" options
    @summary slug | area | level    a paragraph, then "=" and three "-" options
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter

LEVELS = ("easy", "medium", "hard")
AREAS = {"economics": "Economics & business", "philosophy": "Philosophy", "psychology": "Psychology", "sociology": "Sociology",
         "science": "Science & technology", "history": "History & culture", "environment": "Environment & ecology",
         "politics": "Politics & international relations", "literature": "Literature & humanities"}
RC_TYPES = {k: f"VARC.RC.{k}" for k in ("MAINIDEA", "INFER", "DETAIL", "TONE", "ARGUE")}
VA_TYPES = {"jumble": "VARC.VA.PARAJUMBLE", "summary": "VARC.VA.SUMMARY", "odd": "VARC.VA.ODDOUT", "place": "VARC.VA.PLACEMENT",
            "complete": "VARC.VA.COMPLETION"}
CONCEPTS = {"VARC.RC.MAINIDEA": "RC.MAIN", "VARC.RC.INFER": "RC.INFER", "VARC.RC.DETAIL": "RC.DETAIL", "VARC.RC.TONE": "RC.TONE",
            "VARC.RC.ARGUE": "RC.ARGUE", "VARC.VA.PARAJUMBLE": "VA.JUMBLE", "VARC.VA.SUMMARY": "VA.SUMMARY", "VARC.VA.ODDOUT": "VA.ODDOUT",
            "VARC.VA.PLACEMENT": "VA.PLACEMENT", "VARC.VA.COMPLETION": "VA.COMPLETION"}
LETTERS = "ABCD"


class FormatError(ValueError):
    pass


# --- reading ----------------------------------------------------------------------------------------------------------
def _head(line: str, n: int) -> list[str]:
    parts = [p.strip() for p in line.split(None, 1)[1].split("|")] if " " in line else []
    if len(parts) != n:
        raise FormatError(f"expected {n} fields: {line[:80]}")
    return parts


def _wrong(line: str) -> dict:
    text, _, why = line.partition(" ~ ")
    return {"text": text.strip(), "why": why.strip()}


def parse(raw: str) -> tuple[list[dict], list[dict]]:
    """(passages with their questions, verbal-ability items)."""
    passages, items = [], []
    for block in re.split(r"(?m)^(?=@)", raw.replace("\r\n", "\n")):
        if not block.startswith("@"):
            if block.strip():
                raise FormatError(f"text before the first entry: {block.strip()[:60]}")
            continue
        lines = [ln.rstrip() for ln in block.split("\n")]
        kind = lines[0][1:].split(None, 1)[0]
        if kind == "passage":
            slug, area, level, title = _head(lines[0], 4)
            p = {"slug": slug, "area": area, "level": level, "title": title, "text": "", "questions": []}
            body: list[str] = []
            q: dict | None = None
            for ln in lines[1:]:
                if ln.startswith("? "):
                    q = {"type": ln[2:].strip(), "stem": "", "correct": "", "wrong": [], "evidence": [], "explanation": ""}
                    p["questions"].append(q)
                elif q is None:
                    if ln.strip():
                        body.append(ln.strip())
                elif ln.strip():
                    _option_line(q, ln)
            p["text"] = "\n\n".join(body)
            passages.append(p)
        elif kind in VA_TYPES:
            slug, area, level = _head(lines[0], 3)
            it = {"slug": slug, "area": area, "level": level, "kind": kind, "explanation": ""}
            if kind in ("complete", "summary"):
                it |= {"stem": "", "correct": "", "wrong": []}
                for ln in lines[1:]:
                    if ln.strip():
                        _option_line(it, ln)
                it["text"] = it.pop("stem")
            else:
                it |= {"sentences": [], "cues": []}
                for ln in lines[1:]:
                    mark, _, rest = ln.partition(" ")
                    if not ln.strip():
                        continue
                    if mark.isdigit():
                        it["sentences"].append(rest.strip())
                    elif mark == "*":
                        it["missing"], it["gap"] = rest.strip(), len(it["sentences"])
                    elif mark == "x":
                        it["odd"] = _wrong(rest)
                    elif mark == "^":
                        it["cues"] = [c.strip() for c in rest.split(" | ")]
                    elif mark == "!":
                        it["explanation"] = rest.strip()
                    else:
                        raise FormatError(f"{slug}: unexpected line: {ln[:60]}")
            items.append(it)
        else:
            raise FormatError(f"unknown entry type: @{kind}")
    return passages, items


def _option_line(q: dict, ln: str) -> None:
    mark, rest = ln[0], ln[2:].strip()
    if ln[1:2] == " " and mark in "=->!":
        if mark == "=":
            q["correct"] = rest
        elif mark == "-":
            q["wrong"].append(_wrong(rest))
        elif mark == ">":
            q.setdefault("evidence", []).append(rest)
        else:
            q["explanation"] = rest
    else:
        q["stem"] = (q["stem"] + " " + ln.strip()).strip()


# --- difficulty -------------------------------------------------------------------------------------------------------
_WORD = re.compile(r"[A-Za-z]+(?:['’][a-z]+)?")
_SENT = re.compile(r"(?<=[.!?])[\"'”’)]*\s+")


def words(text: str) -> list[str]:
    return _WORD.findall(text)


def _syllables(w: str) -> int:
    w = re.sub(r"[^a-z]", "", w.lower())
    n = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("e") and not w.endswith(("le", "ee")) and n > 1:
        n -= 1
    if w.endswith("ed") and not w.endswith(("ted", "ded")) and n > 1:
        n -= 1
    return max(n, 1)


def reading(text: str) -> dict:
    ws = words(text)
    sents = [s for s in _SENT.split(text.strip()) if words(s)]
    n, per = max(len(ws), 1), len(ws) / max(len(sents), 1)
    syl = sum(_syllables(w) for w in ws) / n
    return {"words": len(ws), "sentence_length": round(per, 1), "long_words": round(sum(len(w) >= 8 for w in ws) / n, 3),
            "grade": round(0.39 * per + 11.8 * syl - 15.59, 1)}


STOP = set("""a an the and or but if so as of in on at to for from by with without into than that this these those it its is are was were be been
being do does did not no nor they them their there he him his she her we us our you your i me my one ones who whom whose which what when where why how
can could may might must should would will shall have has had more most less least very also only just even such some any all each every other another own
about over under between because while then once still yet up out off own same few many much""".split())


def content(text: str) -> set[str]:
    out = set()
    for w in words(text.lower()):
        if w in STOP or len(w) < 3:
            continue
        w = re.sub(r"(?:'s|ing|ed|es|s|ly)$", "", w) if len(w) > 3 else w
        out.add(re.sub(r"[ey]$", "", w)[:6])
    return out


# How the level is checked. The writer sets the level by the reasoning a text needs; the measure below has to agree with it.
# score = reading grade + half the average sentence length (+ length in hundreds of words for passages). A passage falls in one
# band only. Short verbal texts are too brief for three sharp bands, so their ranges overlap: the measure rules out an "easy" text
# that reads like a hard one and the reverse, and the choice between neighbours stays editorial.
PASSAGE_BANDS = {"easy": (0, 17), "medium": (17, 21.6), "hard": (21.6, 99)}
VERBAL_BANDS = {"easy": (0, 14.6), "medium": (10, 20.8), "hard": (13.5, 99)}
PASSAGE_WORDS = {"easy": (200, 300), "medium": (270, 380), "hard": (350, 520)}


def score(text: str, passage: bool) -> float:
    r = reading(text)
    return round(r["grade"] + r["sentence_length"] / 2 + (r["words"] / 100 if passage else 0), 1)


def full_text(it: dict) -> str:
    """Everything the student reads before the options."""
    if it.get("text"):
        return it["text"]
    sents = list(it["sentences"])
    if it["kind"] == "place":
        sents.insert(it["gap"], it["missing"])
    elif it["kind"] == "odd":
        sents.append(it["odd"]["text"])
    return " ".join(sents)


def overlap(a: str, b: str) -> float:
    x, y = content(a), content(b)
    return len(x & y) / len(x) if x else 0.0


def closeness(q: dict) -> float:
    """How alike the four options are, 0 to 1: options that share most of their words are harder to tell apart."""
    sets = [content(o) for o in [q["correct"], *(w["text"] for w in q["wrong"])]]
    pairs = [len(a & b) / max(len(a | b), 1) for i, a in enumerate(sets) for b in sets[i + 1:]]
    return round(sum(pairs) / len(pairs), 2) if pairs else 0.0


# --- checks -----------------------------------------------------------------------------------------------------------
def _plain(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")).strip()


def quoted(part: str, whole: str) -> bool:
    return bool(part) and _plain(part) in _plain(whole)


_BACK = re.compile(r"^(?!those who|it is )(?:this|that|these|those|such|however|therefore|thus|yet|but|he|she|they|it|his|her|their|in this way|as a result)\b", re.I)


def _options(q: dict, where: str) -> list[str]:
    out = []
    opts = [q["correct"], *(w["text"] for w in q["wrong"])]
    if len(opts) != 4 or not all(opts):
        return [f"{where}: needs one correct and three wrong options"]
    if len({_plain(o).lower().rstrip(".") for o in opts}) != 4:
        out.append(f"{where}: two options are the same")
    if any(len(w["why"]) < 15 for w in q["wrong"]):
        out.append(f"{where}: every wrong option needs the reason why it is wrong")
    if len({o.rstrip()[-1] in ".?!" for o in opts}) != 1:
        out.append(f"{where}: options are punctuated differently, which gives the answer away")
    n, others = len(q["correct"]), [len(w["text"]) for w in q["wrong"]]
    if n > 1.6 * sum(others) / 3 or n < sum(others) / 3 / 1.8:
        out.append(f"{where}: the correct option stands out by its length")
    return out


def _explained(q: dict, where: str, source: str) -> list[str]:
    ex = q.get("explanation") or ""
    if len(ex) < 60:
        return [f"{where}: the explanation is missing or too short"]
    if len(content(ex) & content(source)) < 2:
        return [f"{where}: the explanation does not refer to the text"]
    return []


def _level(it: dict, text: str, passage: bool) -> list[str]:
    if it["level"] not in LEVELS:
        return [f"unknown level {it['level']}"]
    lo, hi = (PASSAGE_BANDS if passage else VERBAL_BANDS)[it["level"]]
    s = score(text, passage)
    return [] if lo <= s < hi else [f"labelled {it['level']}, but its reading score is {s} (expected {lo} to {hi})"]


def check_passage(p: dict) -> list[str]:
    out = [] if p["area"] in AREAS else [f"unknown subject area {p['area']}"]
    text = p["text"]
    if not re.search(r"[.!?][\"'”’)]*$", text) or text.count("\n\n") < 2:
        out.append("the passage is incomplete: it needs at least three paragraphs and a finished last sentence")
    out += _level(p, text, True)
    if p["level"] in LEVELS:
        lo, hi = PASSAGE_WORDS[p["level"]]
        if not lo <= len(words(text)) <= hi:
            out.append(f"{len(words(text))} words; {p['level']} passages have {lo} to {hi}")
    if len(p["questions"]) < 3:
        out.append("a passage needs at least 3 questions")
    if len({q["type"] for q in p["questions"]}) != len(p["questions"]) and len(p["questions"]) <= len(RC_TYPES):
        out.append("two questions test the same thing")
    for i, q in enumerate(p["questions"], 1):
        w = f"question {i}"
        if q["type"] not in RC_TYPES:
            out.append(f"{w}: unknown type {q['type']}")
        if len(q["stem"]) < 15:
            out.append(f"{w}: the question is missing")
        out += _options(q, w)
        if not q["evidence"]:
            out.append(f"{w}: no supporting words from the passage")
        out += [f"{w}: these supporting words are not in the passage: {e[:60]}" for e in q["evidence"] if not quoted(e, text)]
        out += _explained(q, w, text + " " + q["correct"])
        # Words an option quotes from the passage must really be there: a wrong quotation would mislead the student.
        for part in [q["explanation"], *(x["why"] for x in q["wrong"])]:
            for m in re.findall(r'"([^"]{12,})"', _plain(part)):
                m = m.rstrip(".,")
                if not quoted(m, text) and not quoted(m[0].lower() + m[1:], text) and not quoted(m[0].upper() + m[1:], text):
                    out.append(f"{w}: quoted words are not in the passage: {m[:60]}")
    return out


def check_item(it: dict) -> list[str]:
    out = [] if it["area"] in AREAS else [f"unknown subject area {it['area']}"]
    kind, text = it["kind"], full_text(it) if it.get("text") or it.get("sentences") else ""
    if not text:
        return [*out, "no text"]
    sents = it.get("sentences") or []
    if any(not re.search(r"[.!?][\"'”’)]*$", s) for s in sents):
        out.append("a sentence is unfinished")
    if kind == "jumble":
        if len(sents) != 4:
            out.append("a para jumble needs 4 sentences")
        elif len(it["cues"]) != 3:
            out.append("sentences 2, 3 and 4 each need the words that link them back")
        else:
            out += [f"linking words not in sentence {i + 2}: {c}" for i, c in enumerate(it["cues"]) if not quoted(c, sents[i + 1])]
            if _BACK.match(sents[0]):
                out.append("the first sentence refers back to something, so the order is not settled")
    elif kind == "odd":
        if len(sents) != 4 or not it.get("odd"):
            out.append("odd sentence out needs 4 sentences that belong together and 1 that does not")
        else:
            if len(it["odd"]["why"]) < 25:
                out.append("the reason why the odd sentence does not belong is missing")
            if not content(it["odd"]["text"]) & content(" ".join(sents)):
                out.append("the odd sentence shares no word with the others, so it is not a real choice")
    elif kind == "place":
        if len(sents) != 4 or "missing" not in it:
            out.append("sentence placement needs 4 sentences and the one that was removed")
        else:
            if not 1 <= it["gap"] <= 4:
                out.append("the removed sentence cannot be the first one")
            if not it["cues"] or any(not quoted(c, it["missing"]) for c in it["cues"]):
                out.append("the words that fix its position are not in the removed sentence")
    else:
        out += _options(it, "options")
    out += _explained(it, "answer", f"{text} {it.get('correct', '')}")
    out += _level(it, text, False)
    return out


def shingles(text: str) -> set[str]:
    from app.services.dedupe import _shingles, skeleton

    return _shingles(skeleton(text))


def repeats(entries: list[tuple[str, str]], limit: float = 0.30) -> list[str]:
    """Entries whose text is a copy or near-copy of another one. entries: (slug, text)."""
    from app.services.dedupe import jaccard

    seen: list[tuple[str, set[str]]] = []
    out = []
    for slug, text in entries:
        s = shingles(text)
        out += [f"{slug}: nearly the same text as {other}" for other, o in seen if jaccard(s, o) >= limit]
        seen.append((slug, s))
    return out


def content_hash(d: dict) -> str:
    import json

    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check_all(passages: list[dict], items: list[dict]) -> dict[str, list[str]]:
    """Problems by slug; empty means everything passed."""
    out: dict[str, list[str]] = {}
    for d, fn in [(p, check_passage) for p in passages] + [(i, check_item) for i in items]:
        if bad := fn(d):
            out[d["slug"]] = bad
    for slug, n in Counter(d["slug"] for d in [*passages, *items]).items():
        if n > 1:
            out.setdefault(slug, []).append("this name is used twice")
    for line in repeats([(p["slug"], p["text"]) for p in passages] + [(i["slug"], full_text(i)) for i in items if i.get("text") or i.get("sentences")]):
        slug, _, why = line.partition(": ")
        out.setdefault(slug, []).append(why)
    return out
