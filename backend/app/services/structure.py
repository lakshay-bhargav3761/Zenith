"""Turns extracted page text into study content: headings, questions with their options, formulas, worked
examples and paragraphs, and detects which CAT concepts the material covers.

Used for every resource type (digital PDF, scanned PDF, photos, Word, text), so content read from an image is
structured, chunked and classified exactly like content from a PDF.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from app.services import concepts, taxonomy

QUESTION_START = re.compile(r"^\s*(?:Q(?:uestion)?\.?\s*|Ex(?:ample)?\.?\s*|Illustration\s*)?(\d{1,3})\s*[.):]\s*(?=\S)", re.I)
OPTION = re.compile(r"(?:^|\s)\(?([a-dA-D1-4])\)\s*\S|(?:^|\s)([A-D])\.\s+\S")
OPTION_LINE = re.compile(r"^\s*\(?[a-dA-D1-4]\)\s*\S|^\s*[A-D]\.\s+\S")
FORMULA = re.compile(r"(?:[=≤≥<>]|\^|√|∑|π|\d\s*/\s*\d|\b(?:sin|cos|tan|log)\b)")
HEADING = re.compile(r"^(chapter|unit|section|exercise|lesson|topic|concept|solved examples?|practice (?:set|questions))\b", re.I)
WORKED = re.compile(r"^\s*(sol(?:ution)?|explanation|ans(?:wer)?)\s*[.:)-]", re.I)


@dataclass
class Block:
    kind: str  # heading | question | formula | worked | paragraph
    text: str
    number: int | None = None
    options: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = {"kind": self.kind, "text": self.text}
        if self.number is not None:
            d["number"] = self.number
        if self.options:
            d["options"] = self.options
        return d


def _is_heading(line: str) -> bool:
    s = line.strip()
    if HEADING.match(s):
        return True
    if not 3 <= len(s) <= 60 or s.endswith((".", "?", ",", ";")) or FORMULA.search(s) or QUESTION_START.match(s):
        return False
    words = s.split()
    if len(words) > 7 or not s[0].isupper() or any(ch.isdigit() for ch in s):
        return False
    if s.isupper() or len(words) <= 4:
        return True  # short capitalised line with no sentence punctuation: "Ratio and proportion", "Time and Work"
    small = {"and", "of", "the", "in", "to", "for", "with", "on", "a", "an", "&"}
    content = [w for w in words if w.lower() not in small]
    return sum(w[:1].isupper() for w in content) >= max(1, len(content) - 1)


def _split_options(text: str) -> list[str]:
    """'(a) 20% (b) 25% (c) 15%' -> ['20%', '25%', '15%']"""
    parts = re.split(r"\s*\(?\b[a-dA-D]\)\s*|\s*\([1-4]\)\s*", " " + text)
    return [p.strip() for p in parts[1:] if p.strip()] if len(parts) > 2 else []


def segment(text: str) -> list[Block]:
    """Split page text into blocks. A question keeps its stem, options and any worked solution together."""
    blocks: list[Block] = []
    cur: Block | None = None

    def close():
        nonlocal cur
        if cur and cur.text.strip():
            cur.text = cur.text.strip()
            blocks.append(cur)
        cur = None

    after_blank = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            if cur and cur.kind not in {"question", "worked"}:
                close()
            after_blank = True
            continue
        was_blank, after_blank = after_blank, False
        m = QUESTION_START.match(line)
        if m:
            close()
            cur = Block("question", line, number=int(m.group(1)))
            continue
        if cur and cur.kind in {"question", "worked"}:
            if OPTION_LINE.match(line) and cur.kind == "question":
                cur.options += _split_options(line) or [line]
                cur.text += "\n" + line
                continue
            if WORKED.match(line):
                cur.kind = "worked" if cur.kind != "question" else cur.kind
                cur.text += "\n" + line
                continue
            # Inside a question only unmistakable headings end it; "Find the ratio" is part of the question.
            if HEADING.match(line) or (line.isupper() and len(line) > 3 and not OPTION_LINE.match(line)) or (was_blank and _is_heading(line)):
                close()
                blocks.append(Block("heading", line))
                continue
            cur.text += "\n" + line
            continue
        if _is_heading(line):
            close()
            blocks.append(Block("heading", line))
            continue
        kind = "formula" if FORMULA.search(line) and len(line) <= 90 and sum(c.isalpha() for c in line) < 0.6 * len(line) else "paragraph"
        if WORKED.match(line):
            kind = "worked"
        if cur is None or cur.kind != kind:
            close()
            cur = Block(kind, line)
        else:
            cur.text += "\n" + line
    close()
    for b in blocks:
        if b.kind == "question" and not b.options:
            opts = _split_options(b.text)
            if len(opts) >= 3:
                b.options = opts
    return blocks


def summary(blocks: list[Block]) -> dict:
    c = Counter(b.kind for b in blocks)
    return {"questions": c["question"], "with_options": sum(1 for b in blocks if b.kind == "question" and b.options),
            "formulas": c["formula"], "headings": [b.text for b in blocks if b.kind == "heading"][:20], "worked": c["worked"]}


# ------------------------------------------------------------------ concept detection

# Phrases that signal a concept in study material. Matching is on lower-cased text; several weak cues or one strong
# cue are needed, and the concept must agree with the passage's syllabus topic when that topic is known.
CUES: dict[str, list[str]] = {
    "PCT.CHANGE": [r"percent(age)? (increase|decrease|change)", r"increased by \d+ ?%", r"decreased by \d+ ?%"],
    "PCT.SUCCESSIVE": [r"successive", r"then (decreases|falls|increases|rises|reduced) by \d+ ?%", r"a ?\+ ?b ?\+ ?ab ?/ ?100"],
    "PCT.REVERSE": [r"original (price|value|number|salary)", r"after (an? )?(increase|decrease|discount) of \d+ ?%.{0,40}(was|is|becomes)"],
    "PCT.GROWTH": [r"population", r"depreciat", r"per annum.{0,30}(grows|increases|decreases)"],
    "PCT.EXPENDITURE": [r"consumption", r"expenditure (remains|unchanged|same)"],
    "PCT.COMPARISON": [r"\d+ ?% (more|less) than", r"what percent(age)? (more|less)"],
    "PCT.ELECTION": [r"vote", r"election", r"candidate", r"invalid"],
    "PCT.MARKS": [r"pass(ing)? marks?", r"maximum marks", r"fail(s|ed) by \d+ marks"],
    "PCT.SAVINGS": [r"saving", r"income.{0,40}expenditure"],
    "PCT.WEIGHTED": [r"dividend", r"\d+ ?%.{0,25}of (the )?(boys|girls|men|women|students).{0,60}\d+ ?% of"],
    "PCT.PARTWHOLE": [r"\d+ ?% of \w+ (is|equals) \d+ ?% of"],
    "PLD.BASIC": [r"cost price", r"selling price", r"profit (percent|%)", r"loss (percent|%)"],
    "PLD.MARKUP": [r"mark(ed)?[ -]?(up|price)", r"discount"],
    "PLD.FALSEWEIGHT": [r"dishonest", r"false weight", r"(adds|mix(es|ed)?) water", r"\bcheats?\b"],
    "PLD.TWOITEMS": [r"two (articles|items).{0,60}(same|equal) (selling )?price"],
    "PLD.SUCCESSIVEDISC": [r"successive discounts?"],
    "PLD.PARTNERSHIP": [r"partner", r"invests?.{0,60}(months|years)", r"rent(s|ed)? a (farm|field|pasture)", r"\bcows?\b.{0,40}months"],
    "INT.CISI": [r"compound interest.{0,80}simple interest|simple interest.{0,80}compound interest", r"difference between (the )?(ci|si|compound)"],
    "INT.SIBASIC": [r"simple interest", r"\bs\.?i\.?\b"],
    "INT.DOUBLING": [r"(double|triple|thrice|twice) (itself|in)"],
    "INT.INSTALMENTS": [r"instal?ments?"],
    "RATIO.ADD": [r"(added|subtracted|increment of \d+).{0,60}(ratio|fraction)|ratio.{0,60}(added|becomes|changes to)",
                  r"numerator.{0,30}denominator", r"ratio of (the |their )?(present )?ages", r"years (ago|hence).{0,40}ratio"],
    "RATIO.COMBINE": [r"\ba ?: ?b ?= ?\d+ ?: ?\d+.{0,30}\bb ?: ?c", r"compound ratio", r"\bleaps?\b.{0,80}(equal|ratio)"],
    "RATIO.VARIATION": [r"varies (directly|inversely|jointly)", r"(inversely|directly) (proportional|related)", r"proportional to", r"\bvariation\b"],
    "RATIO.PARTITION": [r"(divided|distributed|shared) (among|between).{0,80}(ratio|such that)", r"share of", r"in the ratio \d",
                        r"ratio (between|of) (them|the two numbers)"],
    "MIX.ALLIGATION": [r"alligation", r"mixture", r"\bmix(ed|es)?\b.{0,40}(price|per kg|litre)"],
    "MIX.REPLACEMENT": [r"(drawn|taken) out and replaced", r"replaced (with|by) water"],
    "MIX.THREE": [r"three (vessels|solutions|alloys)"],
    "AVG.REPLACE": [r"average.{0,60}(replaced|joins|leaves|new (member|student|player))"],
    "AVG.WEIGHTED": [r"average.{0,40}(of|for) (the )?(class|group|section)s?.{0,60}average", r"weighted average"],
    "AVG.CONSECUTIVE": [r"average of (\w+ )?consecutive"],
    "WORK.TOGETHER": [r"(can do|complete|finish)(es)? (a|the) (piece of )?(work|job)", r"(oxen|men|workers) can (plough|do|build|complete)"],
    "WORK.PIPES": [r"\bpipes?\b", r"cistern", r"\btank\b", r"\bleak\b"],
    "WORK.LEAVING": [r"(left|leaves|join(s|ed)?) (after|before)", r"did not (turn up|come)", r"informed that they"],
    "WORK.WAGES": [r"wages?", r"paid.{0,40}(work|job)"],
    "TSD.BASIC": [r"km/h|kmph|km per hour|m/s", r"speed"],
    "TSD.AVGSPEED": [r"average speed"],
    "TSD.RELATIVE": [r"\btrains?\b", r"relative speed", r"opposite direction"],
    "TSD.BOATS": [r"\bboat\b", r"(up|down)stream", r"current of the (river|stream)"],
    "TSD.RACES": [r"\brace\b", r"circular track", r"beats? \w+ by"],
    "LIN.TWOVAR": [r"\d*x ?[+-] ?\d*y ?= ?\d+"],
    "QUAD.ROOTS": [r"roots? of (the )?(quadratic|equation)", r"sum of (the )?roots", r"product of (the )?roots"],
    "QUAD.NATURE": [r"(real|imaginary|equal|distinct) roots", r"discriminant"],
    "QUAD.MAXMIN": [r"(maximum|minimum) value of.{0,30}x\s*\^?2|x²"],
    "INEQ.MODULUS": [r"\|x", r"modulus", r"absolute value"],
    "INEQ.RANGE": [r"inequalit", r"range of (values of )?x"],
    "FUNC.COMPOSE": [r"f\s*\(\s*g\s*\(", r"inverse (of the )?function", r"f\s*\(\s*f\s*\("],
    "LOG.RULES": [r"\blog\b", r"logarithm"],
    "PROG.APSUM": [r"arithmetic progression", r"\ba\.?p\.?\b", r"common difference"],
    "PROG.GP": [r"geometric progression", r"\bg\.?p\.?\b", r"common ratio"],
    "IND.LAWS": [r"\bindices\b", r"exponent", r"\d+\s*\^\s*\(?[a-z]"],
    "IND.SURDS": [r"\bsurds?\b", r"√\d+ ?[+-] ?√\d+"],
    "TRI.AREA": [r"area of (the |a )?triangle", r"heron"],
    "TRI.INRADIUS": [r"in-?radius|circum-?radius|incircle|circumcircle"],
    "TRI.SIMILAR": [r"similar triangles?"],
    "CIRC.CHORDS": [r"\bchord", r"tangent"],
    "POLY.ANGLES": [r"(interior|exterior) angle", r"regular polygon"],
    "COORD.DIST": [r"distance between (the )?points", r"\(\s*-?\d+\s*,\s*-?\d+\s*\)"],
    "COORD.LINES": [r"\bslope\b", r"equation of (the |a )?line"],
    "MENS.CONE": [r"\bcone\b|\bcylinder\b|\bsphere\b|hemisphere|\bcuboid\b"],
    "MENS.SURFACE": [r"surface area", r"melted|recast"],
    "TRIG.HEIGHTS": [r"angle of (elevation|depression)"],
    "DIVIS.FERMAT": [r"remainder when \d+\s*\^|remainder.{0,30}(power|\^)"],
    "DIVIS.RULES": [r"divisible by"],
    "DIVIS.CRT": [r"leaves (a )?remainders?"],
    "HCF.LCM": [r"\bhcf\b|\blcm\b|\bgcd\b|highest common factor|least common multiple"],
    "FACT.COUNT": [r"number of (factors|divisors)"],
    "FACT.TRAILING": [r"trailing zeros?", r"\d+\s*!"],
    "DIG.UNIT": [r"unit'?s? digit", r"last digit"],
    "BASE.CONVERT": [r"\bbase \d+\b", r"binary"],
    "PNC.COMMITTEE": [r"committee", r"\bselect(ed|ions?)?\b", r"\bc\(\s*\d+ ?, ?\d+\s*\)|\d+c\d+"],
    "PNC.ARRANGE": [r"arrange(d|ments?)", r"permutation"],
    "PNC.DISTRIBUTE": [r"identical (balls|objects|chocolates)", r"distribute"],
    "PROB.DICE": [r"\bdice\b|\bdie\b|\bcoins?\b"],
    "PROB.CONDITIONAL": [r"given that", r"conditional probability"],
    "PROB.CARDS": [r"\bcards?\b|without replacement"],
    "SETS.TWO": [r"venn", r"\bboth\b.{0,40}\bneither\b|\bneither\b.{0,40}\bboth\b"],
    "SETS.THREE": [r"all three", r"exactly two"],
    "DI.TAB.GROWTH": [r"(year[- ]on[- ]year|growth rate)"],
    "DI.CHART.BAR": [r"bar (chart|graph)"],
    "DI.CHART.LINE": [r"line (chart|graph)"],
    "DI.PIE.SHARE": [r"pie (chart|diagram)"],
}
_COMPILED = {k: [re.compile(p) for p in v] for k, v in CUES.items()}


def detect_concepts(text: str, topic_code: str | None = None) -> list[dict]:
    """Concepts covered by a passage, strongest first: [{id, name, topic, score, evidence}]."""
    low = text.lower()
    out = []
    for cid, pats in _COMPILED.items():
        c = concepts.BY_ID.get(cid)
        if not c:
            continue
        hits = [m.group(0) for p in pats for m in [p.search(low)] if m]
        if not hits:
            continue
        score = len(hits) + (1.0 if topic_code and (c.topic == topic_code or c.topic.startswith(topic_code)) else 0.0)
        if topic_code and not c.topic.startswith(topic_code.rsplit(".", 1)[0]) and len(hits) < 2:
            continue  # a single cue from another chapter is more likely noise than a second topic
        out.append({"id": cid, "name": c.name, "topic": c.topic, "score": score, "evidence": hits[0][:60]})
    return sorted(out, key=lambda x: -x["score"])


def classify_block(text: str) -> tuple[str | None, float, bool, list[dict]]:
    """Syllabus topic and concepts for one chunk.

    Keyword classification is the baseline. Concept cues are more specific, so when several distinct cues agree on a
    topic they decide it, e.g. "price rises by 20% then falls by 10%" + "55% of the votes" is QA Percentages even though
    the single keyword "votes" also appears in DILR reasoning puzzles.
    """
    code, conf, in_scope = taxonomy.classify_text(text)
    found = detect_concepts(text, None)
    support: dict[str, float] = {}
    for f in found:
        support[f["topic"]] = support.get(f["topic"], 0.0) + f["score"]
    if support:
        topic, strength = max(support.items(), key=lambda kv: kv[1])
        mine = support.get(code, 0.0) if code else 0.0
        if code is None or conf < 0.2 or (topic != code and strength >= 3 and strength > 2 * mine):
            code, conf, in_scope = topic, max(min(conf, 0.9), 0.3 + 0.1 * min(strength, 5)), True
    found = detect_concepts(text, code) if code else found
    return code, round(conf, 3), in_scope, [f for f in found if not code or f["topic"] == code or f["score"] >= 2][:5]
