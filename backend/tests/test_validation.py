import numpy as np

from app.services import templates, validation


def test_every_template_passes_sympy_validation():
    for code, fn in templates.QA_TEMPLATES.items():
        for seed in range(25):
            import random

            q = fn(random.Random(seed), ["easy", "medium", "hard"][seed % 3])
            ok, problems, rep = validation.validate_question(q, "QA")
            assert ok, (code, seed, problems, q)
            if q["answer_expression"]:
                assert rep["status"] in {"verified", "structurally_valid"}, (code, rep)


def test_dilr_table_set_is_consistent():
    for seed in range(20):
        s = templates.dilr_table_set(seed, "medium")
        assert "|" in s["context"] and len(s["questions"]) == 4
        for q in s["questions"]:
            ok, problems, _ = validation.validate_question(q, "DILR")
            assert ok, problems


def test_wrong_answer_is_rejected():
    q = {"topic_code": "QA.ARITH.PERCENT", "difficulty": "easy", "qtype": "tita", "stem": "What is 20% of 250 rupees exactly?",
         "options": [], "correct_answer": "40", "explanation": "20/100 x 250 = 50 so the answer is fifty.", "formulas": [],
         "answer_expression": "20/100*250"}
    ok, problems, rep = validation.validate_question(q, "QA")
    assert not ok and any("SymPy" in p for p in problems)
    q["correct_answer"] = "50"
    assert validation.validate_question(q, "QA")[0]


def test_structural_rules():
    base = {"topic_code": "QA.ALG.QUAD", "difficulty": "medium", "qtype": "mcq", "stem": "Find the sum of roots of x^2 - 5x + 6 = 0.",
            "options": ["5", "5", "6", "-5"], "correct_answer": "A", "explanation": "Sum of roots = -b/a = 5 for this equation.",
            "formulas": [], "answer_expression": "5"}
    assert not validation.validate_question(base, "QA")[0]  # duplicate options
    base["options"] = ["5", "6", "-5", "1"]
    assert validation.validate_question(base, "QA")[0]
    assert not validation.validate_question(base, "VARC")[0]  # topic outside the selected subject
    base["options"] = ["5", "5.0", "6", "1"]
    assert not validation.validate_question(base, "QA")[0]  # two options equal the computed answer


def test_safe_eval_refuses_code():
    assert validation.safe_eval("__import__('os').system('x')") is None
    assert validation.safe_eval("open('f')") is None
    assert float(validation.safe_eval("binomial(10,3)")) == 120
    assert float(validation.safe_eval("Mod(3**100, 7)")) == pow(3, 100, 7)


def test_answers_match():
    assert validation.answers_match("b", "B", "mcq")
    assert validation.answers_match("12.50", "12.5", "tita")
    assert validation.answers_match("1,200", "1200", "tita")
    assert not validation.answers_match("", "5", "tita")


def test_semantic_duplicates():
    a = np.array([[1, 0, 0], [0.999, 0.04, 0], [0, 1, 0]], dtype=np.float32)
    a /= np.linalg.norm(a, axis=1, keepdims=True)
    assert validation.semantic_duplicates(a, None) == [False, True, False]


def test_source_text_has_no_mojibake():
    """Guards against double-encoded UTF-8 (e.g. 'âˆ’' instead of '−') in user-facing strings."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1] / "app"
    bad = []
    for p in root.rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if any(m in text for m in ("â€", "âˆ", "â‚", "Ã", "Â", "Ï€")) or text.startswith("﻿"):
            bad.append(p.name)
    assert not bad, f"Encoding damage in: {bad}"


def test_rupee_answers_parse():
    from app.services.validation import parse_number

    assert parse_number("₹1,250") == 1250


def test_day_boundaries_use_app_timezone():
    from datetime import date, datetime

    from app.db import local_date, local_day_start_utc

    # 18:45 UTC on 16 Dec is already 17 Dec in India (UTC+5:30).
    assert local_date(datetime(2026, 12, 16, 18, 45)) == date(2026, 12, 17)
    assert local_day_start_utc(date(2026, 12, 17)) == datetime(2026, 12, 16, 18, 30)
