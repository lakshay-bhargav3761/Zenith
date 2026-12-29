"""Concept-level offline question templates (no LLM).

Each template tests one CAT problem pattern ("concept") and has separate variants per difficulty level.
A variant at a higher level is not the same question with bigger numbers: it adds reasoning steps,
interacting conditions or a reverse/unknown-quantity formulation, as described in difficulty.py.

Every answer is computed exactly and re-verified with SymPy by validation.validate_question. Explanations
are written as numbered steps so the difficulty rubric can count reasoning steps.
"""
from __future__ import annotations

import random
from fractions import Fraction

from app.services import cat_templates, more_templates
from app.services.templates import (
    _q, t_average, t_coord, t_factors, t_hcf, t_interest, t_log, t_mens, t_mixture, t_pnc, t_prob, t_prog, t_quad, t_ratio,
    t_remainder, t_sets, t_triangle, t_tsd, t_work,
)


class Unsupported(Exception):
    """The concept has no variant at the requested level."""


def steps(*lines: str) -> str:
    return "\n".join(f"Step {i}: {s}" for i, s in enumerate(lines, 1))


def pct(v) -> str:
    v = Fraction(v)
    return f"{v.numerator}%" if v.denominator == 1 else f"{float(v):.2f}%"


def _choose(rng: random.Random, fn, tries: int = 60):
    """Draw parameters until fn returns a value (fn returns None for parameter sets with non-exact answers)."""
    for _ in range(tries):
        out = fn()
        if out is not None:
            return out
    raise RuntimeError("no exact parameters found")


# ---------------------------------------------------------------- percentages

T = "QA.ARITH.PERCENT"


def pct_change(rng, level):
    if level != "easy":
        raise Unsupported
    x, a = rng.randint(4, 40) * 100, rng.choice([10, 15, 20, 25, 30, 40])
    up = rng.random() < 0.5
    ans = x * (100 + a) // 100 if up else x * (100 - a) // 100
    word = "increased" if up else "decreased"
    return _q(T, level, f"A quantity of {x} units is {word} by {a}%. What is the new quantity?",
              f"{x}*(1{'+' if up else '-'}{a}/100)",
              steps(f"New value = old × (1 {'+' if up else '−'} {a}/100).", f"= {x} × {(100 + a) if up else (100 - a)}/100 = {ans}."),
              ["New = Old × (1 ± r/100)"], rng, tita_value=ans)


def pct_successive(rng, level):
    if level == "easy":
        def draw():
            a, b = rng.choice([10, 20, 25, 30, 40, 50]), rng.choice([10, 20, 25, 40])
            c = (Fraction(100 + a, 100) * Fraction(100 - b, 100) - 1) * 100
            return (a, b, int(c)) if c.denominator == 1 else None
        a, b, c = _choose(rng, draw)
        return _q(T, level, f"The price of an item is increased by {a}% and then decreased by {b}%. What is the net percentage change in "
                  f"its price? (Enter a positive number for an increase or a negative number for a decrease.)", f"((1+{a}/100)*(1-{b}/100)-1)*100",
                  steps(f"Net factor = (1 + {a}/100) × (1 − {b}/100).", f"Net change = {a} − {b} − {a}×{b}/100 = {c}%."),
                  ["Successive change: a + b + ab/100"], rng, tita_value=c)
    if level == "medium":
        # Unknown second change that produces a given net result.
        def draw():
            a = rng.choice([20, 25, 50, 60])
            c = rng.choice([-10, -4, 8, 5, -20])
            b = (1 - Fraction(100 + c, 100) / Fraction(100 + a, 100)) * 100
            return (a, c, b) if b.denominator == 1 and 0 < b < 60 else None
        a, c, b = _choose(rng, draw)
        net = f"a net {'loss' if c < 0 else 'gain'} of {abs(c)}%"
        return _q(T, level, f"A trader raises the price of a watch by {a}% and later offers a reduction of b% on the raised price. "
                  f"Overall this gives {net} on the original price. Find b.", f"(1-(1+({c})/100)/(1+{a}/100))*100",
                  steps(f"Let the original price be 100. After the rise it is {100 + a}.",
                        f"The final price is {100 + c}, so the reduction factor is {100 + c}/{100 + a}.",
                        f"b = (1 − {100 + c}/{100 + a}) × 100 = {b}."),
                  ["Final = Original × (1 + a/100)(1 − b/100)"], rng, tita_value=int(b))
    # hard: equal up/down change, solve the quadratic for the rate
    x = rng.choice([10, 20, 30, 40, 50])
    po = rng.choice([1000, 2500, 4000, 5000])
    pf = Fraction(po) * (1 - Fraction(x * x, 10000))
    if pf.denominator != 1:
        raise Unsupported
    return _q(T, level, f"A shop raises the price of a ₹{po} jacket by x% and, a month later, cuts the new price by x%. The jacket now costs "
              f"₹{int(pf)}. Find x.", f"100*sqrt(1-{int(pf)}/{po})",
              steps(f"After both changes the price is {po}(1 + x/100)(1 − x/100) = {po}(1 − x²/10000).",
                    f"So 1 − x²/10000 = {int(pf)}/{po}.", f"x²/10000 = {Fraction(po - int(pf), po)}, so x² = {x * x}.", f"x = {x}."),
              ["(1 + r)(1 − r) = 1 − r²"], rng, tita_value=x)


def pct_reverse(rng, level):
    if level == "easy":
        a = rng.choice([10, 20, 25, 50])
        orig = rng.randint(4, 40) * 20
        v = orig * (100 + a) // 100
        return _q(T, level, f"After a {a}% increase, the monthly rent of a flat is ₹{v}. What was the rent before the increase?",
                  f"{v}/(1+{a}/100)", steps(f"Rent before = {v} ÷ (1 + {a}/100) = {v} × 100/{100 + a} = {orig}."),
                  ["Original = New ÷ (1 + r/100)"], rng, tita_value=orig)
    if level == "medium":
        def draw():
            a, b = rng.choice([20, 25, 50]), rng.choice([10, 20, 40])
            orig = rng.randint(5, 60) * 100
            v = Fraction(orig) * Fraction(100 + a, 100) * Fraction(100 - b, 100)
            return (a, b, orig, int(v)) if v.denominator == 1 else None
        a, b, orig, v = _choose(rng, draw)
        return _q(T, level, f"The price of a phone was raised by {a}% before a festival and then reduced by {b}% after it. It now sells for "
                  f"₹{v}. What was the price before the festival?", f"{v}/((1+{a}/100)*(1-{b}/100))",
                  steps(f"Let the pre-festival price be P. After the rise it is P × {100 + a}/100.",
                        f"After the cut it is P × {100 + a}/100 × {100 - b}/100 = P × {Fraction(100 + a, 100) * Fraction(100 - b, 100)}.",
                        f"So P = {v} ÷ {Fraction(100 + a, 100) * Fraction(100 - b, 100)} = {orig}."),
                  ["Original = Final ÷ (product of change factors)"], rng, tita_value=orig)
    # hard: three nested "of the remainder" deductions, reverse to the whole
    def draw():
        a, b, c = rng.choice([20, 25, 30, 40]), rng.choice([20, 25, 50]), rng.choice([10, 20, 25, 40])
        income = rng.randint(3, 20) * 4000
        left = Fraction(income) * Fraction(100 - a, 100) * Fraction(100 - b, 100) * Fraction(100 - c, 100)
        return (a, b, c, income, int(left)) if left.denominator == 1 else None
    a, b, c, income, left = _choose(rng, draw)
    return _q(T, level, f"Riya spends {a}% of her monthly salary on rent, {b}% of what remains on food and {c}% of what is then left on "
              f"travel. She saves the remaining ₹{left}. What is her monthly salary?",
              f"{left}/((1-{a}/100)*(1-{b}/100)*(1-{c}/100))",
              steps(f"After rent, {100 - a}% of the salary remains.", f"After food, {100 - b}% of that remains.",
                    f"After travel, {100 - c}% of that remains: salary × {Fraction(100 - a, 100) * Fraction(100 - b, 100) * Fraction(100 - c, 100)} = {left}.",
                    f"Salary = {income}."),
              ["Each deduction applies to the current remainder"], rng, tita_value=income)


def pct_growth(rng, level):
    if level == "easy":
        p, r = rng.choice([10000, 20000, 25000, 40000, 50000]), rng.choice([10, 20])
        ans = p * (100 + r) ** 2 // 10000
        return _q(T, level, f"The population of a town is {p} and grows by {r}% every year. What will it be after 2 years?",
                  f"{p}*(1+{r}/100)**2", steps(f"After 2 years: {p} × (1 + {r}/100)² = {ans}."), ["P(n) = P(1 + r/100)ⁿ"], rng, tita_value=ans)
    if level == "medium":
        def draw():
            p = rng.choice([8000, 12500, 20000, 40000, 62500])
            r1, r2, r3 = rng.choice([10, 20, 25]), rng.choice([10, 20]), rng.choice([4, 5, 10, 20])
            v = Fraction(p) * Fraction(100 + r1, 100) * Fraction(100 - r2, 100) * Fraction(100 + r3, 100)
            return (p, r1, r2, r3, int(v)) if v.denominator == 1 else None
        p, r1, r2, r3, v = _choose(rng, draw)
        return _q(T, level, f"A village had {p} residents. In the first year the population rose by {r1}%, in the second year it fell by "
                  f"{r2}% because of migration, and in the third year it rose by {r3}%. What was the population at the end of the third year?",
                  f"{p}*(1+{r1}/100)*(1-{r2}/100)*(1+{r3}/100)",
                  steps(f"End of year 1: {p} × {100 + r1}/100.", f"End of year 2: × {100 - r2}/100.", f"End of year 3: × {100 + r3}/100 = {v}."),
                  ["Apply each year's rate to the previous year's value"], rng, tita_value=v)
    r, frac = rng.choice([(20, Fraction(2, 5)), (20, Fraction(1, 2)), (10, Fraction(1, 2)), (25, Fraction(1, 4)), (30, Fraction(1, 5))])
    n = 0
    v = Fraction(1)
    while v >= frac:
        v *= Fraction(100 - r, 100)
        n += 1
    return _q(T, level, f"A machine loses {r}% of its value every year (on the value at the start of that year). After how many complete years "
              f"will its value first fall below {int(frac * 100)}% of its purchase price?", f"{n}",
              steps(f"After n years the value is (1 − {r}/100)ⁿ = {Fraction(100 - r, 100)}ⁿ of the price.",
                    f"After {n - 1} years: {float(Fraction(100 - r, 100) ** (n - 1)):.4f}, still ≥ {float(frac):.2f}.",
                    f"After {n} years: {float(Fraction(100 - r, 100) ** n):.4f} < {float(frac):.2f}.", f"So the answer is {n} years."),
              ["Depreciation: V(n) = V(1 − r/100)ⁿ"], rng, tita_value=n)


def pct_expenditure(rng, level):
    if level == "easy":
        a = rng.choice([20, 25, 60, 100, 50])
        ans = Fraction(100 * a, 100 + a)
        return _q(T, level, f"The price of rice goes up by {a}%. By what percentage must a family cut its consumption to keep its spending on rice unchanged?",
                  f"100*{a}/(100+{a})", steps(f"Spending = price × quantity, so quantity must fall to 100/{100 + a} of its level.",
                                              f"Cut = {a}/{100 + a} × 100 = {pct(ans)}."),
                  ["Required cut = r/(100 + r) × 100"], rng, mcq_value=ans,
                  distractors=[Fraction(a), Fraction(a, 2), ans + 5], fmt=pct)
    if level != "medium":
        raise Unsupported
    def draw():
        a, e = rng.choice([20, 25, 50, 60]), rng.choice([5, 10, 12, 20])
        c = (Fraction(100 + e, 100) / Fraction(100 + a, 100) - 1) * 100
        return (a, e, c) if c.denominator == 1 else None
    a, e, c = _choose(rng, draw)
    return _q(T, level, f"The price of cooking gas rises by {a}%. A household is willing to raise its monthly gas budget by only {e}%. "
              f"By what percentage must its gas consumption change? (Enter a positive number for an increase or a negative number for a reduction.)",
              f"((1+{e}/100)/(1+{a}/100)-1)*100",
              steps("Expenditure = price × consumption, so consumption factor = expenditure factor ÷ price factor.",
                    f"Consumption factor = {100 + e}/100 ÷ {100 + a}/100 = {Fraction(100 + e, 100 + a)}.", f"Change = {c}%."),
              ["Consumption = Expenditure ÷ Price"], rng, tita_value=int(c))


def pct_comparison(rng, level):
    if level == "easy":
        a = rng.choice([25, 50, 100, 20, 60])
        ans = Fraction(100 * a, 100 + a)
        return _q(T, level, f"Arjun's salary is {a}% more than Bina's. By what percentage is Bina's salary less than Arjun's?",
                  f"100*{a}/(100+{a})", steps(f"Take Bina = 100, Arjun = {100 + a}.", f"Bina is less by {a}/{100 + a} × 100 = {pct(ans)}."),
                  ["Less by r/(100 + r) × 100"], rng, mcq_value=ans, distractors=[Fraction(a), ans + 4, Fraction(a, 2)], fmt=pct)
    if level == "medium":
        def draw():
            a, c = rng.choice([20, 25, 50, 60, 80]), rng.choice([10, 20, 25, 40])
            ans = (Fraction(100 + a, 100 - c) - 1) * 100
            return (a, c, ans) if ans.denominator == 1 else None
        a, c, ans = _choose(rng, draw)
        return _q(T, level, f"A's score is {a}% more than B's, and C's score is {c}% less than B's. By what percentage is A's score more than C's?",
                  f"((1+{a}/100)/(1-{c}/100)-1)*100",
                  steps(f"Take B = 100: A = {100 + a}, C = {100 - c}.", f"A/C = {100 + a}/{100 - c} = {Fraction(100 + a, 100 - c)}.",
                        f"A exceeds C by {ans}%."), ["Compare both to a common base"], rng, tita_value=int(ans))
    def draw():
        x, y, z = rng.choice([20, 30, 40, 50, 60]), rng.choice([10, 15, 20, 25, 30, 40]), rng.choice([10, 20, 25, 50])
        ratio = Fraction(y, x) * Fraction(100 + z, 100)  # A / C
        ans = (ratio - 1) * 100
        return (x, y, z, ans) if ans.denominator == 1 and ans != 0 else None
    x, y, z, ans = _choose(rng, draw)
    word = "more" if ans > 0 else "less"
    return _q(T, level, f"{x}% of A equals {y}% of B. B is z% more than C, and A is {abs(ans)}% {word} than C. Find z.",
              f"(({x}/{y})*(1+({ans})/100)-1)*100",
              steps(f"{x}A = {y}B, so B = {Fraction(x, y)}A.", f"A = {Fraction(100 + ans, 100)}C.",
                    f"So B = {Fraction(x, y)} × {Fraction(100 + ans, 100)}C = {Fraction(x, y) * Fraction(100 + ans, 100)}C.",
                    f"B is {z}% more than C, so z = {z}."),
              ["Chain the ratios to a common variable"], rng, tita_value=z)


def pct_election(rng, level):
    if level == "easy":
        raise Unsupported
    if level == "medium":
        p = rng.choice([52, 54, 55, 56, 58, 60, 62, 65])
        total = rng.randint(10, 90) * 500
        margin = total * (2 * p - 100) // 100
        if total * (2 * p - 100) % 100:
            raise Unsupported
        return _q(T, level, f"In an election between two candidates, the winner received {p}% of the votes and won by {margin} votes. "
                  f"How many votes were cast? (Every vote was valid.)", f"{margin}/((2*{p}-100)/100)",
                  steps(f"The loser received 100 − {p} = {100 - p}% of the votes.",
                        f"The margin is {p} − {100 - p} = {2 * p - 100}% of the votes, which equals {margin}.",
                        f"Total = {margin} ÷ {2 * p - 100}/100 = {total}."), ["Margin = (p − (100 − p))% of total"], rng, tita_value=total)
    def draw():
        turnout, invalid, p = rng.choice([75, 80, 90]), rng.choice([4, 5, 10, 20]), rng.choice([55, 60, 65])
        voters = rng.randint(4, 60) * 1000
        valid = Fraction(voters) * Fraction(turnout, 100) * Fraction(100 - invalid, 100)
        margin = valid * Fraction(2 * p - 100, 100)
        return (turnout, invalid, p, voters, int(margin)) if margin.denominator == 1 and valid.denominator == 1 else None
    turnout, invalid, p, voters, margin = _choose(rng, draw)
    return _q(T, level, f"In a two-candidate election, {turnout}% of the people on the voters' list voted and {invalid}% of the votes cast were "
              f"invalid. The winner received {p}% of the valid votes and won by {margin} votes. How many people were on the voters' list?",
              f"{margin}/(({turnout}/100)*(1-{invalid}/100)*((2*{p}-100)/100))",
              steps(f"Votes cast = {turnout}% of the list; valid votes = {100 - invalid}% of votes cast.",
                    f"Margin = ({p} − {100 - p})% = {2 * p - 100}% of valid votes.",
                    f"So list × {turnout}/100 × {100 - invalid}/100 × {2 * p - 100}/100 = {margin}.", f"List = {voters}."),
              ["Work back through each percentage base"], rng, tita_value=voters)


def pct_marks(rng, level):
    if level != "medium":
        raise Unsupported
    def draw():
        a, b = rng.choice([25, 30, 32, 35]), rng.choice([40, 42, 45, 50])
        mx = rng.choice([200, 250, 300, 400, 500, 600])
        pass_mark = rng.randint(int(mx * a / 100) + 5, int(mx * b / 100) - 5)
        m, n = Fraction(pass_mark) - Fraction(mx * a, 100), Fraction(mx * b, 100) - pass_mark
        return (a, b, mx, int(m), int(n)) if m.denominator == 1 and n.denominator == 1 and m > 0 and n > 0 else None
    a, b, mx, m, n = _choose(rng, draw)
    return _q(T, level, f"A student who scores {a}% of the maximum marks fails by {m} marks. Another student who scores {b}% gets {n} marks "
              f"more than the pass mark. What are the maximum marks?", f"({m}+{n})/(({b}-{a})/100)",
              steps(f"Pass mark = {a}% of max + {m} = {b}% of max − {n}.", f"So ({b} − {a})% of max = {m} + {n} = {m + n}.",
                    f"Max = {m + n} × 100/{b - a} = {mx}."), ["Equate the two expressions for the pass mark"], rng, tita_value=mx)


def pct_savings(rng, level):
    if level == "easy":
        raise Unsupported
    def draw():
        s, a, e = rng.choice([10, 20, 25, 30, 40]), rng.choice([10, 20, 25, 30]), rng.choice([5, 10, 12, 15, 20])
        new_s = Fraction(100 + a) - Fraction(100 - s) * Fraction(100 + e, 100)
        ch = (new_s / s - 1) * 100
        return (s, a, e, ch) if ch.denominator == 1 and new_s > 0 else None
    s, a, e, ch = _choose(rng, draw)
    if level == "medium":
        return _q(T, level, f"Meera saves {s}% of her income. Her income rises by {a}% and her expenditure by {e}%. By what percentage do her "
                  f"savings change? (Enter a positive number for a rise or a negative number for a fall.)", f"(((100+{a})-(100-{s})*(1+{e}/100))/{s}-1)*100",
                  steps(f"Take income = 100: expenditure = {100 - s}, savings = {s}.",
                        f"New income = {100 + a}, new expenditure = {100 - s} × {100 + e}/100 = {Fraction(100 - s) * Fraction(100 + e, 100)}.",
                        f"New savings = {Fraction(100 + a) - Fraction(100 - s) * Fraction(100 + e, 100)}.", f"Change = {ch}%."),
                  ["Savings = Income − Expenditure"], rng, tita_value=int(ch))
    # hard: unknown expenditure growth from a known savings change
    return _q(T, level, f"Meera saves {s}% of her income. Next year her income rises by {a}% and her savings change by {ch}%. "
              f"By what percentage did her expenditure rise?", f"(((100+{a})-{s}*(1+({ch})/100))/(100-{s})-1)*100",
              steps(f"Take income = 100: expenditure = {100 - s}, savings = {s}.", f"New income = {100 + a}; new savings = {s} × (1 + {ch}/100) = {Fraction(s) * Fraction(100 + ch, 100)}.",
                    f"New expenditure = {100 + a} − {Fraction(s) * Fraction(100 + ch, 100)} = {Fraction(100 + a) - Fraction(s) * Fraction(100 + ch, 100)}.",
                    f"Rise = {Fraction(100 + a) - Fraction(s) * Fraction(100 + ch, 100)}/{100 - s} − 1 = {e}%."),
              ["Savings = Income − Expenditure"], rng, tita_value=e)


def pct_weighted(rng, level):
    if level == "easy":
        raise Unsupported
    def draw():
        g, pg, pb = rng.choice([20, 25, 30, 40, 60]), rng.choice([40, 50, 60, 75, 80]), rng.choice([20, 30, 40, 50, 70])
        overall = Fraction(g * pg + (100 - g) * pb, 100)
        return (g, pg, pb, overall) if overall.denominator == 1 and pg != pb else None
    g, pg, pb, overall = _choose(rng, draw)
    if level == "medium":
        return _q(T, level, f"In a class, {g}% of the students are girls. {pg}% of the girls and {pb}% of the boys passed a test. "
                  f"What percentage of the class passed?", f"({g}*{pg}+(100-{g})*{pb})/100",
                  steps(f"Take 100 students: {g} girls and {100 - g} boys.", f"Girls passed = {Fraction(g * pg, 100)}; boys passed = {Fraction((100 - g) * pb, 100)}.",
                        f"Passed = {overall}%."), ["Weighted average of the two percentages"], rng, tita_value=int(overall))
    return _q(T, level, f"In a class, {pg}% of the girls and {pb}% of the boys passed a test, and {overall}% of the whole class passed. "
              f"What percentage of the class are girls?", f"({overall}-{pb})/({pg}-{pb})*100",
              steps("Let g% of the class be girls, so (100 − g)% are boys.",
                    f"Students passing: g × {pg}/100 + (100 − g) × {pb}/100 = {overall}.",
                    f"Rearranging: g ({pg} − {pb}) = 100 ({overall} − {pb}).", f"g = 100 × {overall - pb}/{pg - pb} = {g}%."),
              ["Alligation on the pass percentages"], rng, tita_value=g)


def pct_part_whole(rng, level):
    if level == "easy":
        x, y = rng.choice([(20, 30), (25, 40), (15, 45), (30, 50), (12, 20)])
        r = Fraction(y, x)
        return _q(T, level, f"If {x}% of A is equal to {y}% of B, what is the ratio A : B?", f"{y}/{x}",
                  steps(f"{x}A = {y}B, so A/B = {y}/{x} = {r}."), ["Cross-multiply the percentages"], rng, mcq_value=r,
                  distractors=[1 / r, r + 1, Fraction(x + y, y)], fmt=lambda f: f"{f.numerator} : {f.denominator}")
    if level != "medium":
        raise Unsupported
    def draw():
        x, y = rng.choice([(20, 30), (25, 40), (15, 45), (30, 50), (40, 60), (12, 20)])
        k = rng.randint(2, 30)
        a, b = y * k, x * k  # A/B = y/x
        return (x, y, a, b) if a != b else None
    x, y, a, b = _choose(rng, draw)
    diff = a - b
    return _q(T, level, f"{x}% of A is equal to {y}% of B, and A is {abs(diff)} {'more' if diff > 0 else 'less'} than B. Find A.",
              f"{a}", steps(f"{x}A = {y}B gives A : B = {y} : {x}.", f"So A = {y}k and B = {x}k, and A − B = {y - x}k = {diff}.",
                            f"k = {Fraction(diff, y - x)}, so A = {a}."), ["Write both quantities with one variable"], rng, tita_value=a)


# ---------------------------------------------------------------- profit, loss and discount

P = "QA.ARITH.PLD"


def pld_basic(rng, level):
    if level != "easy":
        raise Unsupported
    cp = rng.randint(4, 40) * 100
    g = rng.choice([10, 12, 20, 25, 30])
    sp = cp * (100 + g) // 100
    return _q(P, level, f"An article bought for ₹{cp} is sold at a profit of {g}%. What is its selling price?", f"{cp}*(1+{g}/100)",
              steps(f"SP = CP × (1 + {g}/100) = {sp}."), ["SP = CP × (1 + profit%/100)"], rng, tita_value=sp)


def pld_markup(rng, level):
    if level not in {"medium", "easy"}:
        raise Unsupported
    def draw():
        cp, mark, disc = rng.randint(4, 30) * 100, rng.choice([20, 25, 40, 50, 60]), rng.choice([10, 12, 15, 20, 25])
        p = (Fraction(100 + mark, 100) * Fraction(100 - disc, 100) - 1) * 100
        return (cp, mark, disc, p) if p.denominator == 1 else None
    cp, mark, disc, p = _choose(rng, draw)
    if level == "easy":
        return _q(P, level, f"A shopkeeper marks an article {mark}% above its cost price and gives a {disc}% discount. What is the profit percentage?",
                  f"((1+{mark}/100)*(1-{disc}/100)-1)*100",
                  steps(f"Profit factor = {100 + mark}/100 × {100 - disc}/100.", f"Profit = {p}%."), ["SP = MP(1 − d/100)"], rng,
                  mcq_value=p, distractors=[mark - disc, p + 5, p - 4], fmt=lambda v: f"{v}%")
    # medium: find the markup needed for a target profit after a discount
    def draw2():
        disc, target = rng.choice([10, 20, 25, 40]), rng.choice([8, 10, 12, 20, 26, 35])
        m = (Fraction(100 + target, 100) / Fraction(100 - disc, 100) - 1) * 100
        return (disc, target, m) if m.denominator == 1 else None
    disc, target, m = _choose(rng, draw2)
    return _q(P, level, f"A retailer wants a profit of {target}% even after allowing a {disc}% discount on the marked price. By what "
              f"percentage above the cost price should the goods be marked?", f"((1+{target}/100)/(1-{disc}/100)-1)*100",
              steps(f"SP = CP × {100 + target}/100 and SP = MP × {100 - disc}/100.",
                    f"MP/CP = {Fraction(100 + target, 100 - disc)}.", f"Mark-up = {m}%."),
              ["MP/CP = (1 + p/100)/(1 − d/100)"], rng, tita_value=int(m))


def pld_false_weight(rng, level):
    if level not in {"medium", "hard"}:
        raise Unsupported
    if level == "medium":
        w = rng.choice([800, 900, 960, 750, 875])
        g = Fraction(1000 - w, w) * 100
        return _q(P, level, f"A dishonest grocer sells rice at its cost price but uses a weight of {w} g in place of 1 kg. What is his profit percentage?",
                  f"(1000-{w})/{w}*100", steps(f"He hands over {w} g but charges the cost price of 1000 g.",
                                               f"So goods costing him {w} units of money fetch 1000 units: a gain of {1000 - w} on {w}.",
                                               f"Profit = (1000 − {w})/{w} × 100 = {pct(g)}."),
                  ["Gain% = (true − false)/false × 100"], rng, mcq_value=g, distractors=[Fraction(1000 - w, 10), g + 2, g - 3], fmt=pct)
    def draw():
        w, mark = rng.choice([800, 900, 750, 960]), rng.choice([10, 20, 25])
        g = (Fraction(1000, w) * Fraction(100 + mark, 100) - 1) * 100
        return (w, mark, g) if g.denominator == 1 else None
    w, mark, g = _choose(rng, draw)
    return _q(P, level, f"A trader sells sugar at {mark}% above cost price and also uses a {w} g weight in place of 1 kg. What is his overall profit percentage?",
              f"((1000/{w})*(1+{mark}/100)-1)*100",
              steps(f"Let sugar cost ₹1 per gram. One false 'kg' costs him ₹{w}.",
                    f"He charges for 1000 g at {mark}% above cost: ₹{Fraction(1000 * (100 + mark), 100)}.",
                    f"Revenue/cost = {Fraction(1000 * (100 + mark), 100)}/{w} = {Fraction(1000, w) * Fraction(100 + mark, 100)}.",
                    f"Profit = {g}%."),
              ["Combine the two gains multiplicatively"], rng, tita_value=int(g))


def pld_two_items(rng, level):
    if level != "medium":
        raise Unsupported
    def draw():
        sp, g = rng.choice([1200, 2400, 3600, 4800, 9600]), rng.choice([20, 25, 50])
        cp1, cp2 = Fraction(sp * 100, 100 + g), Fraction(sp * 100, 100 - g)
        net = (2 * sp / (cp1 + cp2) - 1) * 100
        return (sp, g, cp1, cp2, net) if cp1.denominator == 1 and cp2.denominator == 1 else None
    sp, g, cp1, cp2, net = _choose(rng, draw)
    return _q(P, level, f"Two phones were each sold for ₹{sp}. One was sold at a {g}% profit and the other at a {g}% loss. What is the overall "
              f"profit or loss percentage? (A negative number means a loss.)", f"(2*{sp}/({sp}/(1+{g}/100)+{sp}/(1-{g}/100))-1)*100",
              steps(f"CP of the first = {sp} × 100/{100 + g} = {cp1}.", f"CP of the second = {sp} × 100/{100 - g} = {cp2}.",
                    f"Total CP = {cp1 + cp2}, total SP = {2 * sp}.", f"Overall = {float(net):.2f}% (a loss of g²/100 = {Fraction(g * g, 100)}%)."),
              ["Equal SP, equal ±g%: loss = g²/100 %"], rng, mcq_value=net,
              distractors=[Fraction(0), -Fraction(g, 10), net - 2], fmt=lambda v: f"{float(v):.2f}%")


# ---------------------------------------------------------------- registry

def _legacy(fn, topic, fixed_level=None):
    def run(rng, level):
        q = fn(rng, fixed_level or level)
        q["topic_code"] = topic
        q["difficulty"] = level
        return q
    return run


TEMPLATES = {
    # concept_id: (function, levels it supports)
    "PCT.CHANGE": (pct_change, {"easy"}),
    "PCT.SUCCESSIVE": (pct_successive, {"easy", "medium", "hard"}),
    "PCT.REVERSE": (pct_reverse, {"easy", "medium", "hard"}),
    "PCT.GROWTH": (pct_growth, {"easy", "medium", "hard"}),
    "PCT.EXPENDITURE": (pct_expenditure, {"easy", "medium"}),
    "PCT.COMPARISON": (pct_comparison, {"easy", "medium", "hard"}),
    "PCT.ELECTION": (pct_election, {"medium", "hard"}),
    "PCT.MARKS": (pct_marks, {"medium"}),
    "PCT.SAVINGS": (pct_savings, {"medium", "hard"}),
    "PCT.WEIGHTED": (pct_weighted, {"medium", "hard"}),
    "PCT.PARTWHOLE": (pct_part_whole, {"easy", "medium"}),
    "PLD.BASIC": (pld_basic, {"easy"}),
    "PLD.MARKUP": (pld_markup, {"easy", "medium"}),
    "PLD.FALSEWEIGHT": (pld_false_weight, {"medium", "hard"}),
    "PLD.TWOITEMS": (pld_two_items, {"medium"}),
    # Older single-pattern templates, labelled at the level of reasoning they actually require.
    "INT.CISI": (_legacy(t_interest, "QA.ARITH.INTEREST", "medium"), {"medium"}),
    "RATIO.ADD": (_legacy(t_ratio, "QA.ARITH.RATIO"), {"easy"}),
    "MIX.ALLIGATION": (_legacy(t_mixture, "QA.ARITH.MIXTURE"), {"easy"}),
    "AVG.REPLACE": (_legacy(t_average, "QA.ARITH.AVERAGE"), {"medium"}),
    "WORK.TOGETHER": (_legacy(t_work, "QA.ARITH.WORK", "easy"), {"easy"}),
    "WORK.PIPES": (_legacy(t_work, "QA.ARITH.WORK", "hard"), {"easy"}),
    "TSD.BASIC": (_legacy(t_tsd, "QA.ARITH.TSD", "easy"), {"easy"}),
    "TSD.AVGSPEED": (_legacy(t_tsd, "QA.ARITH.TSD", "medium"), {"easy"}),
    "QUAD.ROOTS": (_legacy(t_quad, "QA.ALG.QUAD"), {"easy"}),
    "LOG.RULES": (_legacy(t_log, "QA.ALG.LOG"), {"easy"}),
    "PROG.APSUM": (_legacy(t_prog, "QA.ALG.PROG"), {"easy"}),
    "DIVIS.FERMAT": (_legacy(t_remainder, "QA.NUM.DIVIS"), {"easy"}),
    "HCF.LCM": (_legacy(t_hcf, "QA.NUM.HCFLCM"), {"easy"}),
    "FACT.COUNT": (_legacy(t_factors, "QA.NUM.FACTORS"), {"easy"}),
    "PNC.COMMITTEE": (_legacy(t_pnc, "QA.MODERN.PNC"), {"easy"}),
    "PROB.DICE": (_legacy(t_prob, "QA.MODERN.PROB"), {"easy"}),
    "SETS.TWO": (_legacy(t_sets, "QA.MODERN.SETS"), {"easy"}),
    "TRI.AREA": (_legacy(t_triangle, "QA.GEOM.TRI", "easy"), {"easy"}),
    "TRI.INRADIUS": (_legacy(t_triangle, "QA.GEOM.TRI", "medium"), {"easy"}),
    "MENS.CONE": (_legacy(t_mens, "QA.GEOM.MENS"), {"easy"}),
    "COORD.DIST": (_legacy(t_coord, "QA.GEOM.COORD"), {"easy"}),
}


def _by_level(concept_id: str, fns: dict) -> None:
    """Add the wider CAT templates: a new concept, or further levels of one that is already registered."""
    old_fn, old_levels = TEMPLATES.get(concept_id, (None, set()))
    TEMPLATES[concept_id] = (lambda rng, level: (fns.get(level) or old_fn)(rng, level), old_levels | set(fns))


for _cid, _fns in [*cat_templates.TEMPLATES.items(), *more_templates.TEMPLATES.items(), *more_templates.REPLACED.items()]:
    _by_level(_cid, _fns)


def generate(concept_id: str, level: str, rng: random.Random) -> dict:
    fn, levels = TEMPLATES[concept_id]
    if level not in levels:
        raise Unsupported
    for _ in range(20):
        try:
            q = fn(rng, level)
        except (Unsupported, RuntimeError):
            continue
        q["difficulty"] = level
        q["concept_id"] = concept_id
        return q
    raise Unsupported
