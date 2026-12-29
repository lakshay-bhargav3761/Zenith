"""Offline, deterministic question generators (no LLM).

These are parametric CAT-style templates whose answers are computed — and then re-verified
with SymPy by the validator — so every generated question is mathematically correct. They are
used when no LLM provider is configured, and they are labelled "template" in the session so
users and evaluations can tell them apart from LLM-generated questions.
"""
from __future__ import annotations

import math
import random
import re
from fractions import Fraction

LETTERS = "ABCD"


def _mcq(rng: random.Random, correct, distractors, fmt=str):
    opts = [correct] + [d for d in dict.fromkeys(distractors) if d != correct][:3]
    k = 1
    while len(opts) < 4:
        cand = correct + k if isinstance(correct, (int, Fraction)) else round(correct * (1 + 0.07 * k), 2)
        if cand not in opts:
            opts.append(cand)
        k += 1
    rng.shuffle(opts)
    return [fmt(o) for o in opts], LETTERS[opts.index(correct)]


def _q(topic, difficulty, stem, answer_expr, explanation, formulas, rng, *, mcq_value=None, distractors=None, tita_value=None, fmt=str):
    if tita_value is not None:
        return {"topic_code": topic, "difficulty": difficulty, "qtype": "tita", "stem": stem, "options": [],
                "correct_answer": fmt(tita_value), "explanation": explanation, "formulas": formulas, "answer_expression": answer_expr}
    options, letter = _mcq(rng, mcq_value, distractors or [], fmt)
    return {"topic_code": topic, "difficulty": difficulty, "qtype": "mcq", "stem": stem, "options": options,
            "correct_answer": letter, "explanation": explanation, "formulas": formulas, "answer_expression": answer_expr}


MCQ_SHARE = 0.6  # of whole-number questions; CAT Quant is mostly multiple choice


def mixed_format(q: dict, rng: random.Random) -> dict:
    """Give some type-in questions four options. Wrong options are values met on the way to the answer (the usual
    slips), then nearby numbers of the same kind. The answer and its symbolic check are unchanged."""
    if q["qtype"] != "tita" or not re.fullmatch(r"\d+", q["correct_answer"]) or "(Enter" in q["stem"] or rng.random() >= MCQ_SHARE:
        return q
    ans = int(q["correct_answer"])
    if ans < 4:
        return q
    seen = [int(x) for x in re.findall(r"(?<![\d./])\d+(?![\d./%]|\s*[/%])", re.sub(r"Step \d+:", "", q["explanation"]))]
    slips = list(dict.fromkeys(v for v in seen if v != ans and ans * 0.4 <= v <= ans * 2.5))
    rng.shuffle(slips)
    unit = next(u for u in (1000, 100, 50, 10, 5, 2, 1) if ans % u == 0 and ans >= 4 * u)
    near = [ans + k * unit for k in (-3, -2, -1, 1, 2, 3) if ans + k * unit > 0]
    rng.shuffle(near)
    wrong = list(dict.fromkeys(slips[:2] + near))[:3]
    options = [str(v) for v in [ans, *wrong]]
    rng.shuffle(options)
    return {**q, "qtype": "mcq", "options": options, "correct_answer": "ABCD"[options.index(str(ans))]}


def t_percent(rng, d):
    a, b = rng.choice([10, 20, 25, 30, 40, 50]), rng.choice([10, 20, 25, 40])
    if d == "easy":
        x = rng.randint(4, 40) * 50
        ans = x * (100 + a) // 100
        return _q("QA.ARITH.PERCENT", d, f"A number {x} is increased by {a}%. What is the new value?", f"{x}*(1+{a}/100)",
                  f"New value = {x} × (1 + {a}/100) = {ans}.", ["New = Old × (1 + r/100)"], rng, tita_value=ans)
    net = Fraction(100 + a, 100) * Fraction(100 - b, 100)
    change = (net - 1) * 100
    if change.denominator != 1:
        return t_percent(rng, d)
    c = int(change)
    word = "increase" if c > 0 else "decrease"
    return _q("QA.ARITH.PERCENT", d,
              f"The price of an item is first increased by {a}% and then decreased by {b}%. What is the net percentage change in its price? "
              f"(Enter a positive number for an increase or a negative number for a decrease.)", f"((1+{a}/100)*(1-{b}/100)-1)*100",
              f"Net factor = (1 + {a}/100)(1 − {b}/100) = {float(net):.4g}, a net {word} of {abs(c)}%. "
              f"Shortcut: a + b' + ab'/100 with b' = −{b}: {a} − {b} − {a*b}/100 = {c}.",
              ["Successive change: a + b + ab/100"], rng, tita_value=c)


def t_pld(rng, d):
    cp = rng.randint(4, 30) * 100
    mark = rng.choice([20, 25, 40, 50, 60])
    disc = rng.choice([10, 12, 15, 20, 25])
    sp_ = Fraction(cp) * Fraction(100 + mark, 100) * Fraction(100 - disc, 100)
    profit_pct = (sp_ - cp) / cp * 100
    if profit_pct.denominator != 1:
        return t_pld(rng, d)
    p = int(profit_pct)
    return _q("QA.ARITH.PLD", d,
              f"A shopkeeper marks an article costing ₹{cp} at {mark}% above cost price and then allows a discount of {disc}%. "
              f"What is the profit percentage?", f"((1+{mark}/100)*(1-{disc}/100)-1)*100",
              f"SP = {cp} × {100+mark}/100 × {100-disc}/100 = ₹{float(sp_):g}. Profit% = (SP − CP)/CP × 100 = {p}%.",
              ["SP = MP × (1 − d/100)", "Profit% = (SP − CP)/CP × 100"], rng, mcq_value=p,
              distractors=[mark - disc, p + 5, p - 4, mark], fmt=lambda v: f"{v}%")


def t_interest(rng, d):
    p = rng.choice([5000, 8000, 10000, 12500, 16000, 20000])
    r = rng.choice([5, 10, 20])
    n = 2 if d != "hard" else 3
    ci = Fraction(p) * (Fraction(100 + r, 100) ** n) - p
    si = Fraction(p * r * n, 100)
    diff = ci - si
    if diff.denominator != 1:
        return t_interest(rng, d)
    return _q("QA.ARITH.INTEREST", d,
              f"What is the difference (in ₹) between the compound interest (compounded annually) and the simple interest on ₹{p} at {r}% per annum for {n} years?",
              f"{p}*(1+{r}/100)**{n} - {p} - {p}*{r}*{n}/100",
              f"CI = {p}[(1 + {r}/100)^{n} − 1] = ₹{float(ci):g}; SI = {p}×{r}×{n}/100 = ₹{float(si):g}. Difference = ₹{int(diff)}.",
              ["CI = P[(1 + r/100)^n − 1]", "SI = PRT/100"], rng, tita_value=int(diff))


def t_mixture(rng, d):
    a, b = rng.choice([(20, 50), (10, 40), (30, 60), (15, 45), (25, 70)])
    target = rng.randint(a + 5, b - 5)
    ratio = Fraction(b - target, target - a)
    return _q("QA.ARITH.MIXTURE", d,
              f"Solution X is {a}% acid and solution Y is {b}% acid. In what ratio must X and Y be mixed to get a {target}% acid solution?",
              f"({b}-{target})/({target}-{a})",
              f"By alligation, X : Y = ({b} − {target}) : ({target} − {a}) = {ratio.numerator} : {ratio.denominator}.",
              ["Alligation: (d − m) : (m − c)"], rng, mcq_value=ratio,
              distractors=[1 / ratio if ratio != 1 else Fraction(2, 1), ratio + 1, Fraction(ratio.numerator + 1, ratio.denominator)],
              fmt=lambda f: f"{f.numerator} : {f.denominator}")


def t_work(rng, d):
    a, b = rng.choice([(10, 15), (12, 24), (20, 30), (15, 10), (18, 9), (6, 12), (24, 40)])
    if d == "hard":
        c = rng.choice([30, 60, 40, 120])
        tot = Fraction(1, a) + Fraction(1, b) - Fraction(1, c)
        if tot <= 0 or (1 / tot).denominator != 1:
            return t_work(rng, "medium")
        ans = int(1 / tot)
        return _q("QA.ARITH.WORK", d,
                  f"Pipes A and B can fill a tank in {a} and {b} hours respectively, while pipe C can empty the full tank in {c} hours. "
                  f"If all three are opened together, in how many hours will the empty tank be filled?",
                  f"1/(1/{a}+1/{b}-1/{c})", f"Net rate = 1/{a} + 1/{b} − 1/{c} = {tot}; time = 1/rate = {ans} hours.",
                  ["Time = 1 / (sum of rates)"], rng, tita_value=ans)
    t = Fraction(a * b, a + b)
    return _q("QA.ARITH.WORK", d, f"A can finish a job in {a} days and B in {b} days. Working together, how many days will they take?",
              f"{a}*{b}/({a}+{b})", f"Combined rate = 1/{a} + 1/{b}; time = ab/(a + b) = {a*b}/{a+b} = {float(t):g} days.",
              ["T = ab/(a + b)"], rng, mcq_value=t,
              distractors=[Fraction(a + b, 2), Fraction(a * b, a + b + 2), Fraction(min(a, b), 2)],
              fmt=lambda f: f"{float(f):g}" if f.denominator in (1, 2, 4, 5) else f"{f.numerator}/{f.denominator}")


def t_tsd(rng, d):
    u, v = rng.choice([(40, 60), (30, 45), (60, 90), (20, 30), (36, 54), (48, 72), (45, 75), (50, 80)])
    avg = Fraction(2 * u * v, u + v)
    if d == "easy" or avg.denominator != 1:
        dist = rng.choice([120, 180, 240, 360])
        t = Fraction(dist, u)
        return _q("QA.ARITH.TSD", "easy", f"A car covers {dist} km at {u} km/h. How long does the journey take (in hours)?",
                  f"{dist}/{u}", f"Time = distance/speed = {dist}/{u} = {float(t):g} hours.", ["T = D/S"], rng,
                  mcq_value=t, distractors=[t + 1, t * 2, Fraction(dist, v)], fmt=lambda f: f"{float(f):g}")
    return _q("QA.ARITH.TSD", d,
              f"A person travels from P to Q at {u} km/h and returns from Q to P at {v} km/h. What is the average speed for the whole trip (in km/h)?",
              f"2*{u}*{v}/({u}+{v})", f"Equal distances, so average speed = 2uv/(u + v) = 2×{u}×{v}/{u+v} = {int(avg)} km/h (not the simple mean {(u+v)/2:g}).",
              ["Average speed (equal distances) = 2uv/(u + v)"], rng, tita_value=int(avg))


def t_average(rng, d):
    n = rng.randint(8, 25)
    avg = rng.randint(20, 60)
    new = rng.randint(avg + 10, avg + 40)
    new_avg = Fraction(n * avg + new, n + 1)
    if new_avg.denominator != 1:
        return t_average(rng, d)
    return _q("QA.ARITH.AVERAGE", d,
              f"The average age of {n} students is {avg} years. When the teacher's age is included, the average rises by {int(new_avg) - avg} year(s). What is the teacher's age?",
              f"{n+1}*{int(new_avg)} - {n}*{avg}",
              f"Total after = {n+1} × {int(new_avg)}; total before = {n} × {avg}. Teacher = {(n+1)*int(new_avg)} − {n*avg} = {new}.",
              ["Sum = average × count"], rng, tita_value=new)


def t_ratio(rng, d):
    a, b = rng.choice([(3, 5), (2, 3), (4, 7), (5, 8)])
    k = rng.randint(3, 12)
    add = rng.randint(2, 10)
    x, y = a * k, b * k
    r = Fraction(x + add, y + add)
    return _q("QA.ARITH.RATIO", d,
              f"Two numbers are in the ratio {a} : {b} and their sum is {x + y}. If {add} is added to each, what is the new ratio?",
              f"({x}+{add})/({y}+{add})", f"Numbers are {a}k and {b}k with {a+b}k = {x+y}, so k = {k}: {x} and {y}. New ratio = {x+add} : {y+add} = {r.numerator} : {r.denominator}.",
              ["Write the numbers as ak and bk"], rng, mcq_value=r,
              distractors=[Fraction(a, b), Fraction(a + add, b + add), Fraction(x + add, y)], fmt=lambda f: f"{f.numerator} : {f.denominator}")


def t_quad(rng, d):
    r1, r2 = rng.randint(-9, 9), rng.randint(-9, 9)
    while r1 == r2 or 0 in (r1, r2):
        r1, r2 = rng.randint(-9, 9), rng.randint(-9, 9)
    s, p = r1 + r2, r1 * r2
    b, c = -s, p
    ans = r1 ** 2 + r2 ** 2
    eq = f"x² {'+' if b >= 0 else '−'} {abs(b)}x {'+' if c >= 0 else '−'} {abs(c)} = 0"
    return _q("QA.ALG.QUAD", d, f"If α and β are the roots of {eq}, find α² + β².", f"({s})**2 - 2*({p})",
              f"α + β = {s}, αβ = {p}. α² + β² = (α + β)² − 2αβ = {s**2} − {2*p} = {ans}.",
              ["α + β = −b/a, αβ = c/a", "α² + β² = (α + β)² − 2αβ"], rng, tita_value=ans)


def t_log(rng, d):
    base = rng.choice([2, 3, 5])
    m, n = rng.randint(2, 5), rng.randint(1, 4)
    val = m + n
    return _q("QA.ALG.LOG", d, f"Evaluate log_{base}({base**m}) + log_{base}({base**n}).",
              f"log({base**m},{base}) + log({base**n},{base})",
              f"log_{base}({base**m}) = {m} and log_{base}({base**n}) = {n}, so the sum is {val} (equivalently log_{base}({base**(m+n)})).",
              ["log_b(xy) = log_b x + log_b y"], rng, mcq_value=val, distractors=[m * n, val + 1, val - 1])


def t_prog(rng, d):
    a, dd, n = rng.randint(2, 15), rng.randint(2, 9), rng.randint(10, 30)
    s = n * (2 * a + (n - 1) * dd) // 2
    return _q("QA.ALG.PROG", d, f"Find the sum of the first {n} terms of the arithmetic progression {a}, {a+dd}, {a+2*dd}, …",
              f"{n}*(2*{a}+({n}-1)*{dd})/2", f"S = n/2 [2a + (n − 1)d] = {n}/2 × [{2*a} + {(n-1)*dd}] = {s}.",
              ["Sₙ = n/2 [2a + (n − 1)d]"], rng, tita_value=s)


def t_remainder(rng, d):
    b = rng.choice([7, 9, 11, 13])
    base = rng.randint(2, 9)
    e = rng.randint(20, 120)
    r = pow(base, e, b)
    return _q("QA.NUM.DIVIS", d, f"What is the remainder when {base}^{e} is divided by {b}?", f"Mod({base}**{e},{b})",
              f"Use the cyclicity of {base}^k mod {b} (period divides {b-1} by Fermat's little theorem): {e} mod {b-1} = {e % (b-1)}, "
              f"so {base}^{e} ≡ {base}^{e % (b-1)} ≡ {r} (mod {b}).", ["Fermat: a^(p−1) ≡ 1 (mod p)"], rng, tita_value=r)


def t_hcf(rng, d):
    g = rng.randint(4, 18)
    a, b = g * rng.choice([3, 5, 7]), g * rng.choice([4, 8, 11])
    l = a * b // math.gcd(a, b)
    return _q("QA.NUM.HCFLCM", d, f"Find the LCM of {a} and {b}.", f"lcm({a},{b})",
              f"HCF({a}, {b}) = {math.gcd(a, b)}, so LCM = {a}×{b}/{math.gcd(a, b)} = {l}.", ["HCF × LCM = product of the two numbers"],
              rng, mcq_value=l, distractors=[a * b, l // 2 if l % 2 == 0 else l + g, l + g])


def t_factors(rng, d):
    p = [(2, rng.randint(1, 5)), (3, rng.randint(1, 3)), (5, rng.randint(0, 2)), (7, rng.randint(0, 1))]
    n = 1
    for base, e in p:
        n *= base ** e
    cnt = 1
    for _, e in p:
        cnt *= e + 1
    fact = " × ".join(f"{b}^{e}" for b, e in p if e)
    return _q("QA.NUM.FACTORS", d, f"How many positive divisors does {n} have?",
              " * ".join(f"({e}+1)" for _, e in p if e) or "1",
              f"{n} = {fact}. Number of divisors = product of (exponent + 1) = {cnt}.", ["d(n) = Π (eᵢ + 1)"], rng, tita_value=cnt)


def t_pnc(rng, d):
    n, r = rng.randint(6, 12), rng.randint(2, 4)
    ans = math.comb(n, r)
    return _q("QA.MODERN.PNC", d, f"In how many ways can a committee of {r} be chosen from {n} people?", f"binomial({n},{r})",
              f"Order does not matter, so ⁿCᵣ = {n}C{r} = {ans}.", ["ⁿCᵣ = n! / (r!(n − r)!)"], rng,
              mcq_value=ans, distractors=[math.perm(n, r), ans + n, math.comb(n, r - 1)])


def t_prob(rng, d):
    target = rng.randint(4, 10)
    ways = sum(1 for i in range(1, 7) for j in range(1, 7) if i + j == target)
    pr = Fraction(ways, 36)
    return _q("QA.MODERN.PROB", d, f"Two fair dice are thrown. What is the probability that the sum is {target}?", f"{ways}/36",
              f"Favourable outcomes: {ways} of 36, so P = {pr.numerator}/{pr.denominator}.", ["P = favourable / total"], rng,
              mcq_value=pr, distractors=[Fraction(ways + 1, 36), Fraction(1, 6), Fraction(ways, 30)],
              fmt=lambda f: f"{f.numerator}/{f.denominator}")


def t_triangle(rng, d):
    a, b, c = rng.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17), (7, 24, 25), (6, 8, 10), (9, 12, 15)])
    area = a * b // 2
    inr = Fraction(a + b - c, 2)
    if d == "easy":
        return _q("QA.GEOM.TRI", d, f"A right triangle has legs {a} cm and {b} cm. What is its area (in cm²)?", f"{a}*{b}/2",
                  f"Area = ½ × {a} × {b} = {area} cm².", ["Area = ½ × base × height"], rng, tita_value=area)
    return _q("QA.GEOM.TRI", d, f"Find the inradius (in cm) of a right triangle with sides {a} cm, {b} cm and {c} cm.",
              f"({a}+{b}-{c})/2", f"For a right triangle r = (a + b − c)/2 = ({a} + {b} − {c})/2 = {float(inr):g} cm "
              f"(check: r = Area/s = {area}/{(a+b+c)//2 if (a+b+c)%2==0 else (a+b+c)/2}).", ["r = (a + b − c)/2 for a right triangle", "r = Area/s"],
              rng, mcq_value=inr, distractors=[inr + 1, Fraction(c, 2), inr + Fraction(1, 2)], fmt=lambda f: f"{float(f):g}")


def t_mens(rng, d):
    r, h = rng.choice([3, 6, 7, 9]), rng.choice([4, 8, 10, 12])
    vol = Fraction(1, 3) * r * r * h
    return _q("QA.GEOM.MENS", d, f"A cone has base radius {r} cm and height {h} cm. Its volume is kπ cm². Find k.", f"{r}**2*{h}/3",
              f"V = (1/3)πr²h = (1/3)π × {r*r} × {h} = {float(vol):g}π, so k = {float(vol):g}.", ["V(cone) = (1/3)πr²h"], rng,
              tita_value=int(vol) if vol.denominator == 1 else float(vol), fmt=lambda v: f"{v:g}" if isinstance(v, float) else str(v))


def t_coord(rng, d):
    x1, y1, x2, y2 = rng.randint(-6, 6), rng.randint(-6, 6), rng.randint(-6, 6), rng.randint(-6, 6)
    while (x1, y1) == (x2, y2):
        x2 += 3
    dsq = (x1 - x2) ** 2 + (y1 - y2) ** 2
    return _q("QA.GEOM.COORD", d, f"What is the square of the distance between ({x1}, {y1}) and ({x2}, {y2})?",
              f"({x1}-({x2}))**2+({y1}-({y2}))**2", f"d² = ({x2}−({x1}))² + ({y2}−({y1}))² = {(x2-x1)**2} + {(y2-y1)**2} = {dsq}.",
              ["d² = (x₂ − x₁)² + (y₂ − y₁)²"], rng, tita_value=dsq)


def t_sets(rng, d):
    total = rng.randint(60, 150)
    a, b = rng.randint(20, 60), rng.randint(20, 60)
    both = rng.randint(5, min(a, b) - 2)
    neither = total - (a + b - both)
    if neither < 0:
        return t_sets(rng, d)
    return _q("QA.MODERN.SETS", d, f"In a group of {total} students, {a} study Economics, {b} study History and {both} study both. How many study neither?",
              f"{total}-({a}+{b}-{both})", f"|E ∪ H| = {a} + {b} − {both} = {a+b-both}; neither = {total} − {a+b-both} = {neither}.",
              ["|A ∪ B| = |A| + |B| − |A ∩ B|"], rng, tita_value=neither)


QA_TEMPLATES = {
    "QA.ARITH.PERCENT": t_percent, "QA.ARITH.PLD": t_pld, "QA.ARITH.INTEREST": t_interest, "QA.ARITH.MIXTURE": t_mixture,
    "QA.ARITH.WORK": t_work, "QA.ARITH.TSD": t_tsd, "QA.ARITH.AVERAGE": t_average, "QA.ARITH.RATIO": t_ratio,
    "QA.ALG.QUAD": t_quad, "QA.ALG.LOG": t_log, "QA.ALG.PROG": t_prog, "QA.NUM.DIVIS": t_remainder, "QA.NUM.HCFLCM": t_hcf,
    "QA.NUM.FACTORS": t_factors, "QA.MODERN.PNC": t_pnc, "QA.MODERN.PROB": t_prob, "QA.MODERN.SETS": t_sets,
    "QA.GEOM.TRI": t_triangle, "QA.GEOM.MENS": t_mens, "QA.GEOM.COORD": t_coord,
}


def qa_questions(topics: list[str], difficulty: str, count: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    usable = [t for t in topics if t in QA_TEMPLATES] or list(QA_TEMPLATES)
    out, seen = [], set()
    offset = rng.randrange(len(usable))
    for i in range(count * 8):
        if len(out) >= count:
            break
        topic = usable[(i + offset) % len(usable)]
        d = difficulty if difficulty != "mixed" else rng.choice(["easy", "medium", "hard"])
        q = QA_TEMPLATES[topic](rng, d)
        if q["stem"] in seen:
            continue  # small parameter spaces can repeat; skip exact repeats
        seen.add(q["stem"])
        q["difficulty"] = q.get("difficulty") or d
        out.append(q)
    return out


def dilr_table_set(seed: int, difficulty: str) -> dict:
    """A computed Data Interpretation (table) set; every answer is derived from the generated data."""
    rng = random.Random(seed)
    names = rng.sample(["Aster", "Birch", "Cedar", "Dahlia", "Elm", "Fern", "Grove", "Hazel"], 5)
    quarters = ["Q1", "Q2", "Q3", "Q4"]
    data = {n: [rng.randint(8, 40) * 5 for _ in quarters] for n in names}
    # Make Q1→Q4 growth of one company an exact integer percentage.
    pick = rng.choice(names)
    base = rng.choice([40, 50, 80, 100, 120, 160, 200])
    growth = rng.choice([g for g in (10, 15, 20, 25, 30, 40, 50) if base * g % 100 == 0])
    data[pick][0], data[pick][3] = base, base * (100 + growth) // 100
    totals = {n: sum(v) for n, v in data.items()}
    if len(set(totals.values())) < len(totals):
        return dilr_table_set(seed + 1, difficulty)
    table = "| Company | " + " | ".join(quarters) + " |\n|---|" + "---|" * 4 + "\n" + "\n".join(
        f"| {n} | " + " | ".join(str(x) for x in v) + " |" for n, v in data.items())
    context = f"The table below shows the quarterly sales (in ₹ lakh) of five companies in a year.\n\n{table}"
    best = max(totals, key=totals.get)
    rng_names = names[:]
    rng.shuffle(rng_names)
    opts = [best] + [n for n in rng_names if n != best][:3]
    rng.shuffle(opts)
    q3_gt_q2 = sum(1 for v in data.values() if v[2] > v[1])
    qavg_q4 = Fraction(sum(v[3] for v in data.values()), 5)
    worst = min(totals, key=totals.get)
    diff = totals[best] - totals[worst]
    d = "easy"  # reading one table: every question here measures as Easy under the rubric
    qs = [
        {"topic_code": "DILR.DI.TABLES", "difficulty": "easy", "qtype": "mcq",
         "stem": "Which company had the highest total sales for the year?", "options": opts, "correct_answer": "ABCD"[opts.index(best)],
         "explanation": "Annual totals: " + ", ".join(f"{n} {t}" for n, t in totals.items()) + f". The highest is {best}.",
         "formulas": [], "answer_expression": ""},
        {"topic_code": "DILR.DI.TABLES", "difficulty": d, "qtype": "tita",
         "stem": f"By what percentage did {pick}'s sales grow from Q1 to Q4?", "options": [], "correct_answer": str(growth),
         "explanation": f"Growth = ({data[pick][3]} − {data[pick][0]})/{data[pick][0]} × 100 = {growth}%.",
         "formulas": ["% growth = (new − old)/old × 100"], "answer_expression": f"({data[pick][3]}-{data[pick][0]})/{data[pick][0]}*100"},
        {"topic_code": "DILR.DI.TABLES", "difficulty": d, "qtype": "tita",
         "stem": "For how many companies were Q3 sales strictly greater than Q2 sales?", "options": [], "correct_answer": str(q3_gt_q2),
         "explanation": "Compare Q3 with Q2 row by row: " + ", ".join(f"{n} ({v[1]}→{v[2]})" for n, v in data.items()) + f". Count = {q3_gt_q2}.",
         "formulas": [], "answer_expression": ""},
        {"topic_code": "DILR.DI.TABLES", "difficulty": d, "qtype": "tita",
         "stem": "What is the difference (in ₹ lakh) between the highest and the lowest annual sales among the five companies?",
         "options": [], "correct_answer": str(diff),
         "explanation": f"Highest total = {best} ({totals[best]}), lowest = {worst} ({totals[worst]}). Difference = {diff}.",
         "formulas": [], "answer_expression": f"{totals[best]}-{totals[worst]}"},
    ]
    for k, q in zip(("top", "growth", "q3q2", "gap"), qs):
        q["kind"] = k

    def extra(kind, stem, answer, explanation, expr):
        return {"topic_code": "DILR.DI.TABLES", "difficulty": "easy", "qtype": "tita", "stem": stem, "options": [], "correct_answer": str(answer),
                "explanation": explanation, "formulas": [], "answer_expression": expr, "kind": kind}

    by_q = [sum(v[i] for v in data.values()) for i in range(4)]
    a, b = names[0], names[1]
    two = data[a][1] + data[a][2] + data[b][1] + data[b][2]
    big = sum(x >= 100 for v in data.values() for x in v)
    fell = [n for n, v in data.items() if v[3] < v[0]]
    more = [
        extra("avg_q4", "What is the average Q4 sales (in ₹ lakh) of the five companies?", int(qavg_q4),
              f"Q4 total = {' + '.join(str(v[3]) for v in data.values())} = {by_q[3]}. Average = {by_q[3]}/5 = {int(qavg_q4)}.", f"{by_q[3]}/5"),
        extra("change", "By how much (in ₹ lakh) did the combined sales of the five companies change from Q1 to Q4? "
              "(Enter a positive number for an increase or a negative number for a decrease.)", by_q[3] - by_q[0],
              f"Q1 total = {by_q[0]} and Q4 total = {by_q[3]}. Change = {by_q[3]} − {by_q[0]} = {by_q[3] - by_q[0]}.", f"{by_q[3]}-{by_q[0]}"),
        extra("two", f"What were the combined sales (in ₹ lakh) of {a} and {b} over Q2 and Q3 together?", two,
              f"{a}: {data[a][1]} + {data[a][2]}. {b}: {data[b][1]} + {data[b][2]}. Total = {two}.", f"{data[a][1]}+{data[a][2]}+{data[b][1]}+{data[b][2]}"),
        extra("count100", "How many of the 20 quarterly sales figures in the table are ₹100 lakh or more?", big,
              "Go through the rows and count the figures of 100 or more: " + ", ".join(f"{n} has {sum(x >= 100 for x in v)}" for n, v in data.items()) + f". The count is {big}.", ""),
        extra("fell", "How many companies had lower sales in Q4 than in Q1?", len(fell),
              "Compare Q4 with Q1 row by row: " + ", ".join(f"{n} ({v[0]}→{v[3]})" for n, v in data.items()) + f". The count is {len(fell)}.", ""),
    ]
    return {"title": "Quarterly sales of five companies", "context": context, "questions": qs, "more": more}


def dilr_revision_sets(rng: random.Random, count: int) -> list[dict]:
    """Exactly `count` questions on as many different tables as needed (up to four each). Question kinds rotate, so no two
    neighbouring tables ask the same things."""
    sets, order = [], []
    while count > 0:
        s = dilr_table_set(rng.randrange(1 << 30), "easy")
        pool = {q["kind"]: q for q in s["questions"] + s.pop("more")}
        if len(order) < 4:
            order += rng.sample([k for k in pool if k not in order], len(pool) - len(order))
        n = min(4, count)
        s["questions"], order = [pool[k] for k in order[:n]], order[n:]
        sets.append(s)
        count -= n
    return sets
