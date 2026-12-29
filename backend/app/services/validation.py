"""Question validation: structure, answer consistency, SymPy verification and duplicate detection."""
from __future__ import annotations

import hashlib
import re

import numpy as np
import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor, implicit_multiplication_application, parse_expr, standard_transformations,
)

from app.services import taxonomy

SAFE_EXPR = re.compile(r"^[0-9a-zA-Z_+\-*/^().,%\s]{1,300}$")
ALLOWED_NAMES = {"sqrt", "log", "ln", "exp", "pi", "E", "factorial", "binomial", "Rational", "floor", "ceiling",
                 "Abs", "sin", "cos", "tan", "gcd", "lcm", "Min", "Max", "nCr", "nPr", "Mod"}
TRANSFORMS = standard_transformations + (convert_xor, implicit_multiplication_application)
LOCALS = {"nCr": sp.binomial, "nPr": lambda n, r: sp.factorial(n) / sp.factorial(n - r), "ln": sp.log,
          "gcd": sp.gcd, "lcm": sp.lcm}


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text.lower())).strip()


def fingerprint(stem: str, context: str = "") -> str:
    return hashlib.sha256(normalize(context[:400] + " " + stem).encode()).hexdigest()


def safe_eval(expr: str) -> sp.Expr | None:
    """Evaluate an arithmetic expression with SymPy, refusing anything outside a strict whitelist."""
    if not expr or not SAFE_EXPR.match(expr):
        return None
    names = set(re.findall(r"[A-Za-z_]+", expr))
    if names - ALLOWED_NAMES:
        return None
    try:
        val = parse_expr(expr.replace("%", "/100"), local_dict=LOCALS, transformations=TRANSFORMS, evaluate=True)
        return sp.nsimplify(val) if val.is_number else None
    except Exception:
        return None


# Characters that mean "minus", "divide", "times" or "space" but are not the ones on a keyboard. Phones, office programs and
# copied text produce them; dropping an unknown minus would silently turn -10 into 10.
_CHARS = str.maketrans({
    **dict.fromkeys("\u2212\u2010\u2011\u2012\u2013\u2014\u2015\ufe58\ufe63\uff0d", "-"), "\uff0b": "+", "\ufe62": "+",
    **dict.fromkeys("\u2044\u2215\u00f7\uff0f", "/"), **dict.fromkeys("\u00d7\u22c5\u00b7", "*"), "\uff0e": ".", "\uff0c": ",",
    **dict.fromkeys("\u00a0\u2007\u2009\u202f\u2002\u2003\t\n\r", " "), **dict.fromkeys("\u200b\u200c\u200d\u2060\ufeff\u200e\u200f", None),
    **{chr(0xFF10 + i): str(i) for i in range(10)},
    "\u00bd": " 1/2", "\u00bc": " 1/4", "\u00be": " 3/4", "\u2153": " 1/3", "\u2154": " 2/3", "\u00b2": "^2", "\u00b3": "^3", "\u221a": "sqrt",
})
_NUM = r"(?:\d+(?:\.\d*)?|\.\d+)"
_GROUPED = re.compile(r"\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)|\d{1,3}(?: \d{3})+(?![\d/ ])")  # 1,200 / 1,20,000 / 1 200


def clean_number_text(s: str) -> str:
    """One spelling for the same number. The sign is always kept."""
    s = str(s).translate(_CHARS).strip()
    s = re.sub(r"₹|\b(?:Rs|INR)\b\.?", "", s, flags=re.I)
    s = re.sub(r"\s*%\s*$", "", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_exact(s: str) -> sp.Expr | None:
    """The exact value of a typed answer: integer, decimal, fraction, mixed number or simple arithmetic. None if it is not a number."""
    s = clean_number_text(s)
    if not s or len(s) > 80:
        return None
    s = _GROUPED.sub(lambda m: re.sub(r"[, ]", "", m.group()), s)
    if "," in s:
        return None  # "12,5" could mean 12.5 or 125; never guess
    if m := re.fullmatch(rf"([+-]?) ?({_NUM})", s):
        v = sp.Rational(m.group(2) if not m.group(2).endswith(".") else m.group(2)[:-1])
        return -v if m.group(1) == "-" else v
    if m := re.fullmatch(rf"([+-]?) ?({_NUM}) ?/ ?([+-]?)({_NUM})", s):
        top, bottom = (sp.Rational(x.rstrip(".")) for x in (m.group(2), m.group(4)))
        if bottom == 0:
            return None
        return top / bottom * (-1 if (m.group(1) == "-") != (m.group(3) == "-") else 1)
    if m := re.fullmatch(r"([+-]?) ?(\d+) (\d+) ?/ ?(\d+)", s):  # mixed number: -2 1/2 means -(2 + 1/2)
        if int(m.group(4)) == 0:
            return None
        v = int(m.group(2)) + sp.Rational(int(m.group(3)), int(m.group(4)))
        return -v if m.group(1) == "-" else v
    if re.search(r"[\d.)] +[\d.(]", s):
        return None  # "1 5" is a slip, not 1 x 5
    # Arithmetic such as 3*4+2, 2^5 or sqrt(16). Large powers and factorials are refused so an answer can't stall the server.
    if re.search(r"\d{16}|(?:\^|\*\*) ?[+-]?(?!\d{1,2}(?!\d))", s) or len(re.findall(r"\^|\*\*", s)) > 2 or set(re.findall(r"[A-Za-z_]+", s)) - {"sqrt", "pi"}:
        return None
    if re.search(r"(?:\^|\*\*) ?\d+ ?(?:\^|\*\*)", s):
        return None
    v = safe_eval(s)
    return v if v is not None and v.is_finite and v.is_real else None


def parse_number(s: str) -> float | None:
    v = parse_exact(s)
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _decimals(s: str) -> int | None:
    m = re.fullmatch(r"[+-]? ?\d*\.(\d+)", clean_number_text(s).replace(",", ""))
    return len(m.group(1)) if m else None


def answers_match(given: str | None, correct: str, qtype: str) -> bool:
    """Compare by value, never by spelling. The sign is part of the answer.

    Whole-number answers must be exact. A decimal key is accepted within its own rounding (33.33 accepts 100/3), and a
    recurring key such as 7/3 accepts a decimal that is correctly rounded to two or more places (2.33)."""
    if given is None or str(given).strip() == "":
        return False
    if qtype == "mcq":
        return str(given).strip().upper() == str(correct).strip().upper()
    b = parse_exact(str(correct))
    if b is None:  # a key that is not a number is compared as text, with its signs
        def plain(t: str) -> str:
            return re.sub(r"\s+", " ", str(t).translate(_CHARS)).strip().casefold()
        return plain(given) == plain(correct)
    a = parse_exact(str(given))
    if a is None:
        return False
    if a == b:
        return True
    x, y = float(a), float(b)
    if y != 0 and (x > 0) != (y > 0):
        return False
    gap = abs(x - y)
    if gap <= 1e-9 * max(1.0, abs(y)):
        return True
    if b.is_integer:
        return False
    key_places, given_places = _decimals(str(correct)), _decimals(str(given))
    if key_places and key_places >= 2:
        return gap <= 0.5 * 10 ** -key_places + 1e-12
    return key_places is None and given_places is not None and given_places >= 2 and gap <= 0.5 * 10 ** -given_places + 1e-12


SIGNED = re.compile(r"\(Enter\b[^)]*\bnegative\b[^)]*\)")


def clarify_sign(stem: str) -> str:
    """Older questions only said how to enter a decrease, which reads as if the answer had to be one. Say both."""
    return (stem.replace("(Enter a negative number for a decrease.)", "(Enter a positive number for an increase or a negative number for a decrease.)")
            .replace("(Enter a negative number for a reduction.)", "(Enter a positive number for an increase or a negative number for a reduction.)")
            .replace("(Enter a negative number for a fall.)", "(Enter a positive number for a rise or a negative number for a fall.)"))


def answer_format(q: dict) -> dict:
    """What kind of answer a question expects. Worked out from the question text only, so it never gives the answer away."""
    if q.get("qtype") == "mcq":
        return {"type": "option", "hint": "Choose one option."}
    if SIGNED.search(q.get("stem") or ""):
        return {"type": "signed_number", "hint": "The sign counts: a minus for a decrease, none for an increase."}
    return {"type": "number", "hint": "A whole number, a decimal or a fraction such as 7/2."}


def clean_sequence(answer: str, length: int) -> str:
    """"3-1-4-2", "3, 1, 4, 2" and "3142" are the same order of sentences. Anything that is not such an order is left as typed."""
    digits = re.sub(r"[^0-9]", "", str(answer).translate(_CHARS))
    return digits if len(digits) == length and not re.search(r"[^0-9\s,.;>\-]", str(answer).translate(_CHARS)) else str(answer).strip()


def sign_slip(given: str | None, correct: str, qtype: str) -> bool:
    """Right size, wrong sign: worth telling the student apart from a calculation mistake."""
    if qtype != "tita" or not given:
        return False
    a, b = parse_exact(str(given)), parse_exact(str(correct))
    return a is not None and b is not None and b != 0 and a == -b


def validate_question(q: dict, subject: str, allowed_topics: list[str] | None = None) -> tuple[bool, list[str], dict]:
    """Return (ok, problems, validation_report). q uses the generator schema; correct_answer for MCQ is a letter."""
    problems: list[str] = []
    report: dict = {"checks": []}
    stem = (q.get("stem") or "").strip()
    if len(stem) < 15:
        problems.append("stem too short")
    if not taxonomy.is_valid(q.get("topic_code")) or taxonomy.get(q["topic_code"]).subject != subject:
        problems.append("topic outside the selected CAT subject")
    elif allowed_topics and q["topic_code"] not in allowed_topics:
        problems.append("topic not requested")
    if q.get("difficulty") not in {"easy", "medium", "hard"}:
        problems.append("invalid difficulty")
    qtype = q.get("qtype")
    if qtype == "mcq":
        opts = [str(o).strip() for o in q.get("options") or []]
        if len(opts) != 4 or len({re.sub(r"\s+", "", o.lower()) for o in opts}) != 4 or any(not o for o in opts):
            problems.append("MCQ needs 4 distinct non-empty options")
        if str(q.get("correct_answer", "")).upper() not in {"A", "B", "C", "D"}:
            problems.append("MCQ answer must be one of the options")
    elif qtype == "tita":
        if q.get("options"):
            problems.append("TITA question must not have options")
        if parse_number(str(q.get("correct_answer", ""))) is None:
            problems.append("TITA answer must be numeric")
        elif not answers_match(str(q["correct_answer"]), str(q["correct_answer"]), "tita"):
            problems.append("the answer key does not accept its own answer")
    else:
        problems.append("invalid question type")
    if len((q.get("explanation") or "").strip()) < 20:
        problems.append("missing explanation")

    # SymPy verification of the stated answer, when the generator supplied a computable expression.
    expr = (q.get("answer_expression") or "").strip()
    if expr:
        val = safe_eval(expr)
        if val is None:
            report["checks"].append({"sympy": "unparseable", "expression": expr})
            if subject == "QA":
                problems.append("answer expression could not be verified")
        else:
            target = None
            if qtype == "tita":
                target = parse_number(str(q.get("correct_answer")))
            elif qtype == "mcq" and q.get("options"):
                idx = "ABCD".find(str(q.get("correct_answer", "")).upper())
                target = parse_number(str(q["options"][idx])) if 0 <= idx < len(q["options"]) else None
            fval = float(val)
            ok = target is not None and abs(fval - target) <= max(0.011, abs(target) * 1e-4)
            report["checks"].append({"sympy": "verified" if ok else ("mismatch" if target is not None else "not_comparable"),
                                     "expression": expr, "value": round(fval, 6)})
            if target is not None and not ok:
                problems.append(f"SymPy check failed: expression evaluates to {fval:.4g}, stated answer {target:.4g}")
            if qtype == "mcq":
                nums = [parse_number(o) for o in q.get("options") or []]
                hits = [n for n in nums if n is not None and abs(n - fval) <= max(0.011, abs(fval) * 1e-4)]
                if len(hits) > 1:
                    problems.append("more than one option matches the computed answer (ambiguous)")
    elif subject == "QA":
        report["checks"].append({"sympy": "not_provided"})
    report["status"] = "rejected" if problems else ("verified" if any(c.get("sympy") == "verified" for c in report["checks"]) else "structurally_valid")
    return not problems, problems, report


def semantic_duplicates(new_vecs: np.ndarray, existing_vecs: np.ndarray | None, threshold: float = 0.93) -> list[bool]:
    """Flag each new vector that is near-identical to an existing one or to an earlier new one."""
    flags = []
    pool = existing_vecs if existing_vecs is not None and len(existing_vecs) else np.zeros((0, new_vecs.shape[1]), dtype=np.float32)
    for v in new_vecs:
        sims = pool @ v if len(pool) else np.array([])
        dup = bool(len(sims) and float(sims.max()) >= threshold)
        flags.append(dup)
        if not dup:
            pool = np.vstack([pool, v[None, :]])
    return flags
