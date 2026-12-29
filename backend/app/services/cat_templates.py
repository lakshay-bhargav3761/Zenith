"""Medium and Hard offline QA templates across the CAT syllabus (extends concept_templates).

Each function is one problem pattern. Parameters are drawn so the answer is exact. Wherever the answer is a count,
it is found by enumeration while `expr` holds the closed-form reasoning, so SymPy compares two independent routes.
"""
from __future__ import annotations

import math
import random
from fractions import Fraction as F
from itertools import product

from app.services.templates import _q


class _Retry(Exception):
    """These parameters do not give an exact answer; draw again."""


def _need(ok: bool) -> None:
    if not ok:
        raise _Retry


def _whole(v) -> int:
    v = F(v)
    _need(v.denominator == 1)
    return int(v)


def _steps(*lines: str) -> str:
    return "\n".join(f"Step {i}: {s}" for i, s in enumerate(lines, 1))


def _t(topic: str, fn):
    """Wrap fn(rng) -> (stem, expression, value, steps, formula[, mcq]) into the (rng, level) template interface."""
    def run(rng: random.Random, level: str) -> dict:
        for _ in range(4000):
            try:
                stem, expr, val, st, formula, *mcq = fn(rng)
            except _Retry:
                continue
            kw = {"mcq_value": val, **mcq[0]} if mcq else {"tita_value": _whole(val)}
            return _q("QA." + topic, level, stem, expr, _steps(*st), [formula], rng, **kw)
        raise RuntimeError("no exact parameters found")
    return run


# ---------------------------------------------------------------- arithmetic

def disc_two(r):
    m, a, b, g = r.randint(4, 40) * 250, r.choice([10, 20, 25, 30]), r.choice([5, 10, 20]), r.choice([20, 25, 44, 8, 50])
    _need(a != b)
    sp = _whole(F(m * (100 - a) * (100 - b), 10000))
    cp = _whole(F(sp * 100, 100 + g))
    return (f"A jacket marked at ₹{m} is sold after two successive discounts of {a}% and {b}%. The shopkeeper still makes a profit of {g}%. "
            f"What did the jacket cost the shopkeeper (in ₹)?", f"{m}*(1-{a}/100)*(1-{b}/100)/(1+{g}/100)", cp,
            [f"After the first discount the price is {m} × {100 - a}/100 = {F(m * (100 - a), 100)}.",
             f"After the second discount the selling price is × {100 - b}/100 = {sp}.", f"Cost = {sp} × 100/{100 + g} = {cp}."],
            "SP = MP(1 − d₁)(1 − d₂); CP = SP ÷ (1 + profit)")


def partner_share(r):
    x, y, m = r.randint(4, 20) * 5000, r.randint(4, 20) * 5000, r.choice([2, 3, 4, 6, 8])
    a, b = x * 12, y * (12 - m)
    _need(x != y)
    p = r.randint(2, 30) * 1000 * F(a + b, math.gcd(a, b)) / 100
    p, s = _whole(p), _whole(p * F(b, a + b))
    _need(p < 500000)
    return (f"Asha starts a business with ₹{x}. Bilal joins {m} months later with ₹{y}. At the end of the first year the profit is ₹{p}, "
            f"shared according to capital and time. What is Bilal's share (in ₹)?", f"{p}*{y}*{12 - m}/({x}*12+{y}*{12 - m})", s,
            [f"Asha's capital-months: {x} × 12 = {a}.", f"Bilal's capital-months: {y} × {12 - m} = {b}.",
             f"Bilal's share = {p} × {b}/({a} + {b}) = {s}."], "Profit share ∝ capital × time")


def partner_join(r):
    x, y, w, j = r.randint(4, 16) * 3000, r.randint(4, 20) * 3000, r.choice([F(1, 3), F(1, 2), F(1, 4)]), r.randint(2, 9)
    cm = _whole(x * 6 + x * (1 - w) * 6)
    ratio = F(cm, y * (12 - j))
    _need(ratio.numerator < 12 and ratio.denominator < 12 and ratio != 1)
    return (f"Asha invests ₹{x} for a year but withdraws {({F(1, 3): 'one-third', F(1, 2): 'half', F(1, 4): 'one-fourth'})[w]} of it after 6 months. Bilal joins "
            f"x months after the start with ₹{y} and stays till the end of the year. The year's profit is divided between Asha and Bilal in the "
            f"ratio {ratio.numerator} : {ratio.denominator}. Find x.",
            f"12-({x}*6+{x}*(1-{w})*6)*{ratio.denominator}/({ratio.numerator}*{y})", j,
            [f"Asha's capital for the last 6 months is {_whole(x * (1 - w))}.", f"Asha's capital-months: {x} × 6 + {_whole(x * (1 - w))} × 6 = {cm}.",
             f"Bilal's capital-months: {y}(12 − x).", f"{cm} : {y}(12 − x) = {ratio.numerator} : {ratio.denominator}, so 12 − x = {12 - j}.", f"x = {j}."],
            "Profit share ∝ Σ capital × time")


def si_rate(r):
    p, rate, t1 = r.randint(4, 60) * 200, r.choice([4, 5, 6, 8, 10, 12, 15]), r.choice([2, 3, 4])
    t2 = t1 + r.choice([2, 3, 5])
    a1, a2 = _whole(p + F(p * rate * t1, 100)), _whole(p + F(p * rate * t2, 100))
    yearly = F(a2 - a1, t2 - t1)
    return (f"A sum lent at simple interest amounts to ₹{a1} in {t1} years and to ₹{a2} in {t2} years. What is the annual rate of interest (in %)?",
            f"100*(({a2}-{a1})/({t2}-{t1}))/({a1}-{t1}*({a2}-{a1})/({t2}-{t1}))", rate,
            [f"Interest for {t2 - t1} years = {a2} − {a1} = {a2 - a1}, so {yearly} a year.", f"Principal = {a1} − {t1} × {yearly} = {p}.",
             f"Rate = {yearly}/{p} × 100 = {rate}%."], "Simple interest is the same every year")


def ci_times(r):
    b, m, y, n = r.choice([2, 3]), r.randint(2, 4), r.choice([4, 6, 8, 9, 10, 12, 15]), r.randint(2, 7)
    _need(n != m and n % m)
    ans = _whole(F(y * n, m))
    return (f"A sum of money at compound interest becomes {b ** m} times itself in {y} years. In how many years will it become {b ** n} times itself?",
            f"{y}*log({b ** n})/log({b ** m})", ans,
            [f"Let the yearly growth factor be g. Then g^{y} = {b ** m} = {b}^{m}, so g = {b}^({F(m, y)}).", f"We need g^n = {b ** n} = {b}^{n}.",
             f"n × {F(m, y)} = {n}, so n = {ans}."], "Compound growth multiplies by the same factor each year")


def instalments(r):
    rate = r.choice([5, 10, 20, 25])
    k = F(100 + rate, 100)
    x = r.randint(1, 12) * {5: 441, 10: 121, 20: 36, 25: 25}[rate] * 10
    loan = _whole(x / k + x / k ** 2)
    return (f"A loan is repaid in two equal annual instalments of ₹{x} each, the first one year after borrowing. Interest is {rate}% a year, "
            f"compounded annually. How much was borrowed (in ₹)?", f"{x}/(1+{rate}/100)+{x}/(1+{rate}/100)**2", loan,
            [f"Present value of the first instalment = {x} ÷ {k} = {x / k}.", f"Present value of the second = {x} ÷ ({k})² = {x / k ** 2}.",
             f"Loan = {x / k} + {x / k ** 2} = {loan}."], "Loan = sum of present values of the instalments")


def ci_si_diff(r):
    p, rate = r.randint(4, 80) * 500, r.choice([4, 5, 6, 8, 10, 12, 20])
    s, c = _whole(F(2 * p * rate, 100)), _whole(F(2 * p * rate, 100) + F(p * rate * rate, 10000))
    return (f"On a certain sum, the simple interest for 2 years is ₹{s} and the compound interest for the same 2 years, at the same annual rate, is ₹{c}. "
            f"What was the sum (in ₹)?", f"({s}/2)/(({c}-{s})/({s}/2))", p,
            [f"Simple interest for one year = {s}/2 = {s // 2 if s % 2 == 0 else F(s, 2)}.", f"The extra {c - s} in compound interest is interest on the first year's interest.",
             f"Rate = {c - s} ÷ {F(s, 2)} × 100 = {rate}%.", f"Sum = {F(s, 2)} × 100/{rate} = {p}."], "CI − SI (2 years) = interest on the first year's interest")


def ratio_chain(r):
    a, b, c, d = (r.randint(2, 9) for _ in range(4))
    _need(math.gcd(a, b) == 1 and math.gcd(c, d) == 1 and b != c)
    l = math.lcm(b, c)
    x, z = a * l // b, d * l // c
    k = r.randint(3, 40)
    return (f"₹{(x + l + z) * k} is divided among A, B and C so that A : B = {a} : {b} and B : C = {c} : {d}. How much does C receive (in ₹)?",
            f"{(x + l + z) * k}*({d}/{c})/({a}/{b}+1+{d}/{c})", z * k,
            [f"Make B's share common: LCM of {b} and {c} is {l}.", f"A : B : C = {x} : {l} : {z}, a total of {x + l + z} parts.",
             f"C = {(x + l + z) * k} × {z}/{x + l + z} = {z * k}."], "Scale both ratios so the shared term is equal")


def ratio_savings(r):
    a, b, c, d = (r.randint(2, 9) for _ in range(4))
    _need(math.gcd(a, b) == 1 and math.gcd(c, d) == 1 and a * d != b * c)
    x, y = r.randint(4, 15) * 1000, r.randint(3, 12) * 1000
    s1, s2 = a * x - c * y, b * x - d * y
    _need(s1 > 0 and s2 > 0 and s1 != s2)
    return (f"The monthly incomes of Priya and Rohan are in the ratio {a} : {b} and their expenses are in the ratio {c} : {d}. Priya saves ₹{s1} and "
            f"Rohan saves ₹{s2} a month. What is Priya's monthly income (in ₹)?", f"{a}*({s1}*{d}-{s2}*{c})/({a}*{d}-{b}*{c})", a * x,
            [f"Let incomes be {a}x, {b}x and expenses {c}y, {d}y: {a}x − {c}y = {s1} and {b}x − {d}y = {s2}.",
             f"Eliminate y: ({a}×{d} − {b}×{c})x = {s1}×{d} − {s2}×{c}, so x = {x}.", f"Priya's income = {a} × {x} = {a * x}."], "Income − expenditure = savings")


def diamond(r):
    a, b, c, k = r.randint(1, 5), r.randint(1, 5), r.randint(1, 6), r.randint(2, 30) * 100
    _need(math.gcd(math.gcd(a, b), c) == 1 and len({a, b, c}) > 1)
    t, q = (a + b + c) ** 2, a * a + b * b + c * c
    return (f"The price of a gemstone varies as the square of its weight. A stone breaks into three pieces whose weights are in the ratio {a} : {b} : {c}, "
            f"and the pieces together are worth ₹{(t - q) * k} less than the original stone. What was the price of the original stone (in ₹)?",
            f"{(t - q) * k}*({a}+{b}+{c})**2/(({a}+{b}+{c})**2-{a}**2-{b}**2-{c}**2)", t * k,
            [f"Take the weights as {a}w, {b}w, {c}w, so the whole stone weighs {a + b + c}w.", f"Original price = {t}kw².",
             f"Price of the pieces = ({a * a} + {b * b} + {c * c})kw² = {q}kw².", f"The loss is {t - q}kw² = {(t - q) * k}, so kw² = {k}.",
             f"Original price = {t} × {k} = {t * k}."], "Price = k × weight²")


def joint_variation(r):
    x1, z1, x2, z2, k = r.randint(2, 12), r.randint(2, 6), r.randint(2, 15), r.randint(2, 8), r.randint(2, 9)
    _need(z1 != z2 and x1 != x2)
    y1, y2 = _whole(F(k * x1 * 12, z1)), _whole(F(k * x2 * 12, z2))
    return (f"y varies directly as x and inversely as the square root of z. When x = {x1} and z = {z1 * z1}, y = {y1}. What is y when x = {x2} and z = {z2 * z2}?",
            f"{y1}*sqrt({z1 * z1})/{x1}*{x2}/sqrt({z2 * z2})", y2,
            [f"Write y = kx/√z.", f"From the first set, k = {y1} × {z1}/{x1} = {12 * k}.", f"Then y = {12 * k} × {x2}/{z2} = {y2}."], "y = kx/√z")


def replacement(r):
    v, x, n = r.randint(2, 20) * 10, r.randint(1, 8) * 5, r.choice([2, 3])
    _need(x * 2 <= v)
    left = _whole(v * F(v - x, v) ** n)
    return (f"A vessel holds {v} litres of pure milk. {x} litres are drawn out and replaced with water, and this is done {n} times in all. "
            f"How many litres of milk are left in the vessel?", f"{v}*(1-{x}/{v})**{n}", left,
            [f"Each time, the fraction of milk kept is 1 − {x}/{v} = {F(v - x, v)}.", f"After {n} rounds the fraction is ({F(v - x, v)})^{n} = {F(v - x, v) ** n}.",
             f"Milk left = {v} × {F(v - x, v) ** n} = {left}."], "Left = V(1 − x/V)ⁿ")


def replacement_reverse(r):
    p, q = r.randint(2, 8), r.randint(3, 9)
    _need(p < q and math.gcd(p, q) == 1)
    u = r.randint(1, 9)
    x, v = (q - p) * u, q * u
    return (f"From a full cask of wine, {x} litres are drawn out and replaced with water. Then {x} litres of the mixture are drawn out and again replaced with water. "
            f"The ratio of wine to water is now {p * p} : {q * q - p * p}. What was the original quantity of wine in the cask, in litres?", f"{x}/(1-sqrt({p * p}/{q * q}))", v,
            [f"Wine is now {p * p}/({p * p} + {q * q - p * p}) = {p * p}/{q * q} of the cask.", f"If the cask holds V litres, (1 − {x}/V)² = {p * p}/{q * q}.",
             f"So 1 − {x}/V = {p}/{q}.", f"{x}/V = {F(q - p, q)}, so V = {v}."], "Fraction left after n rounds = (1 − x/V)ⁿ")


def mix_three(r):
    a, b, c = r.sample([10, 15, 20, 25, 30, 40, 50, 60, 70, 80], 3)
    x, y, z = (r.randint(1, 12) * 5 for _ in range(3))
    t = F(a * x + b * y + c * z, x + y + z)
    _need(t.denominator == 1 and t not in (a, b, c))
    return (f"{x} litres of a {a}% acid solution are mixed with {y} litres of a {b}% solution. How many litres of a {c}% solution must be added so that the "
            f"final mixture is {t}% acid?", f"({a}*{x}+{b}*{y}-{t}*({x}+{y}))/({t}-{c})", z,
            [f"Acid in the first two solutions = {F(a * x, 100)} + {F(b * y, 100)} = {F(a * x + b * y, 100)} litres in {x + y} litres.",
             f"With v litres added: {F(a * x + b * y, 100)} + {F(c, 100)}v = {F(t, 100)}({x + y} + v).", f"Solving, v = {z}."], "Balance the pure component")


def alligation_ratio(r):
    a, b, c, d, m, n = (r.randint(1, 9) for _ in range(6))
    p, q = F(a, a + b), F(c, c + d)
    _need(p != q and m != n and math.gcd(m, n) == 1 and math.gcd(a, b) == 1 and math.gcd(c, d) == 1)
    y = r.randint(2, 12) * n
    x = F(y * m, n)
    w = (p * x + q * y) / (x + y)
    _need(w.denominator <= 20 and w != F(1, 2))
    return (f"Two alloys contain copper and zinc in the ratios {a} : {b} and {c} : {d}. How many kilograms of the first alloy must be melted with {y} kg of the "
            f"second to get an alloy with copper and zinc in the ratio {w.numerator} : {w.denominator - w.numerator}?",
            f"{y}*({w}-{q})/({p}-{w})", x,
            [f"Copper fractions: {p} in the first, {q} in the second and {w} in the mixture.", f"By alligation, first : second = |{w} − {q}| : |{p} − {w}| = {m} : {n}.",
             f"First alloy = {y} × {m}/{n} = {_whole(x)} kg."], "Alligation: quantities are inversely proportional to the deviations")


def avg_groups(r):
    b, g, a1, a2 = r.randint(2, 12) * 5, r.randint(2, 12) * 5, r.randint(55, 80), r.randint(50, 85)
    o = F(b * a1 + g * a2, b + g)
    _need(o.denominator == 1 and o not in (a1, a2))
    return (f"In a class, the average score of the {b} boys is {a1} and the average score of the girls is {a2}. The average of the whole class is {o}. "
            f"How many girls are in the class?", f"{b}*({a1}-{o})/({o}-{a2})", g,
            [f"The boys' total deviation from {o} is {b} × ({a1} − {o}) = {b * (a1 - o)}.", f"Each girl deviates by {a2} − {o} = {a2 - o}.",
             f"The deviations cancel, so girls = {abs(b * (a1 - o))}/{abs(a2 - o)} = {g}."], "Σ deviations from the overall mean = 0")


def avg_consecutive(r):
    n, m = r.choice([7, 9, 11, 15]), r.choice([4, 6, 8, 10])
    first = r.randint(5, 60) * 2 + 1
    a = first + n - 1
    val = sum(first + 2 * i for i in range(n + m)) // (n + m)
    return (f"The average of {n} consecutive odd numbers is {a}. If the next {m} odd numbers are also included, what is the average of all {n + m} numbers?",
            f"{a}+{m}", val,
            [f"The average of evenly spaced numbers is their middle value, so the first number is {a} − {n - 1} = {first}.",
             f"With {n + m} numbers the last one is {first} + 2 × {n + m - 1} = {first + 2 * (n + m - 1)}.", f"New average = ({first} + {first + 2 * (n + m - 1)})/2 = {val}."],
            "Average of an AP = (first + last)/2")


def avg_highest(r):
    n, a, d, b = r.choice([20, 25, 30, 40, 42, 50]), r.randint(35, 60), r.randint(50, 170), r.randint(30, 58)
    s = n * a - (n - 2) * b
    _need(b < a and (s + d) % 2 == 0 and s > d and (s + d) // 2 < 260)
    h = (s + d) // 2
    return (f"A batter's average over {n} innings is {a} runs. The highest score exceeds the lowest by {d} runs. If these two innings are left out, the average of "
            f"the remaining innings is {b} runs. What is the batter's highest score?", f"({n}*{a}-({n}-2)*{b}+{d})/2", h,
            [f"Total runs = {n} × {a} = {n * a}.", f"Runs in the other {n - 2} innings = {n - 2} × {b} = {(n - 2) * b}.",
             f"Highest + lowest = {n * a} − {(n - 2) * b} = {s}.", f"Highest − lowest = {d}, so highest = ({s} + {d})/2 = {h}."], "Total = average × number")


def work_leaves(r):
    a, b, d = r.randint(6, 40), r.randint(6, 40), r.randint(2, 8)
    _need(a != b)
    left = 1 - d * (F(1, a) + F(1, b))
    _need(left > 0)
    rest = _whole(left * b)
    return (f"Meera can finish a job in {a} days and Nitin in {b} days. They work together for {d} days, and then Meera leaves. In how many more days will Nitin finish the job?",
            f"(1-{d}*(1/{a}+1/{b}))*{b}", rest,
            [f"Together they do 1/{a} + 1/{b} = {F(1, a) + F(1, b)} of the job a day.", f"In {d} days they do {1 - left}, leaving {left}.",
             f"Nitin needs {left} × {b} = {rest} days."], "Work = rate × time")


def work_three(r):
    a, b, c, p, q = r.randint(8, 40), r.randint(8, 40), r.randint(8, 40), r.randint(2, 5), r.randint(1, 4)
    _need(len({a, b, c}) == 3)
    t = (1 - F(p, a) + F(q, b)) / (F(1, b) + F(1, c))
    _need(t.denominator == 1 and t > p + q)
    return (f"P, Q and R can each finish a job alone in {a}, {b} and {c} days. They start together, but P leaves after {p} days and Q leaves {q} "
            f"day{'s' if q > 1 else ''} before the job is finished. How many days does the job take in all?", f"(1-{p}/{a}+{q}/{b})/(1/{b}+1/{c})", t,
            [f"Let the job take t days. P works {p} days, Q works t − {q} days and R works t days.", f"{p}/{a} + (t − {q})/{b} + t/{c} = 1.",
             f"t(1/{b} + 1/{c}) = 1 − {p}/{a} + {q}/{b} = {1 - F(p, a) + F(q, b)}.", f"t = {t}."], "Sum of each person's (days × rate) = 1")


def work_wages(r):
    a, b, t = r.randint(6, 30), r.randint(6, 30), r.randint(2, 8)
    c = 1 - F(t, a) - F(t, b)
    _need(a != b and 0 < c < F(1, 2))
    w = r.randint(2, 20) * 60
    share = _whole(w * c)
    return (f"Two workers can do a job alone in {a} days and {b} days. With the help of an apprentice they finish it in {t} days and are paid ₹{w} in all. "
            f"If pay is shared according to work done, how much does the apprentice get (in ₹)?", f"{w}*(1-{t}/{a}-{t}/{b})", share,
            [f"In {t} days the two workers do {F(t, a)} and {F(t, b)} of the job.", f"The apprentice does 1 − {F(t, a)} − {F(t, b)} = {c}.", f"Share = {w} × {c} = {share}."],
            "Wages ∝ work done")


def work_pairs(r):
    x, y, z = r.randint(6, 60), r.randint(6, 60), r.randint(6, 60)
    ra = (F(1, x) + F(1, z) - F(1, y)) / 2
    rb, rc = F(1, x) - ra, F(1, z) - ra
    _need(min(ra, rb, rc) > 0 and len({x, y, z}) == 3 and ra.numerator == 1 and ra.denominator < 200)
    return (f"A and B together finish a job in {x} days, B and C in {y} days, and C and A in {z} days. In how many days can A finish it alone?",
            f"2/(1/{x}+1/{z}-1/{y})", ra.denominator,
            [f"Add the three rates: 2(A + B + C) = {F(1, x) + F(1, y) + F(1, z)}, so A + B + C = {(F(1, x) + F(1, y) + F(1, z)) / 2}.",
             f"A's rate = (A + B + C) − (B + C) = {(F(1, x) + F(1, y) + F(1, z)) / 2} − 1/{y} = {ra}.", f"A alone takes {ra.denominator} days."], "Add pair rates, then subtract")


def pipes(r):
    a, b = r.randint(4, 40), r.randint(6, 60)
    _need(b > a)
    v = _whole(F(a * b, b - a))
    return (f"An inlet fills an empty tank in {a} hours, while a leak at the bottom would empty the full tank in {b} hours. With the inlet open and the leak running, how many hours will the tank take to fill?",
            f"1/(1/{a}-1/{b})", v, [f"Net filling rate = 1/{a} − 1/{b} = {F(1, v)} of the tank an hour.", f"Time to fill = {v} hours."], "Net rate = filling rate − emptying rate")


def train_platform(r):
    v, t1, t2 = r.choice([10, 12, 15, 20, 25, 30]), r.randint(6, 20), r.randint(18, 50)
    _need(t2 > t1 + 5)
    p = v * (t2 - t1)
    return (f"A train passes a signal post in {t1} seconds and a platform {p} metres long in {t2} seconds. How long is the train (in metres)?",
            f"{p}/({t2}-{t1})*{t1}", v * t1,
            [f"In {t1} s the train covers its own length; in {t2} s it covers its length plus {p} m.", f"So it covers {p} m in {t2} − {t1} = {t2 - t1} s, a speed of {v} m/s.",
             f"Length = {v} × {t1} = {v * t1} m."], "Distance covered = train length + platform length")


def trains_two(r):
    f_, s = r.randint(12, 30), r.randint(5, 25)
    _need(f_ > s)
    l1, l2 = r.randint(8, 30) * 10, r.randint(8, 30) * 10
    t1, t2 = _whole(F(l1 + l2, f_ + s)), _whole(F(l1 + l2, f_ - s))
    _need(t2 <= 200 and l1 != l2 and f_ * 18 % 5 == 0)
    return (f"Two trains {l1} m and {l2} m long run on parallel tracks at constant speeds. They pass each other completely in {t1} seconds when moving in opposite "
            f"directions and in {t2} seconds when moving in the same direction. What is the speed of the faster train in km/h?",
            f"(({l1}+{l2})/{t1}+({l1}+{l2})/{t2})/2*18/5", f_ * 18 // 5,
            [f"Either way the distance covered is {l1} + {l2} = {l1 + l2} m.", f"Sum of speeds = {l1 + l2}/{t1} = {f_ + s} m/s.",
             f"Difference of speeds = {l1 + l2}/{t2} = {f_ - s} m/s.", f"Faster speed = ({f_ + s} + {f_ - s})/2 = {f_} m/s = {f_ * 18 // 5} km/h."],
            "Relative speed: add when opposite, subtract when the same direction")


def boat_two(r):
    b, s, t1, t2 = r.randint(6, 20), r.randint(1, 6), r.randint(2, 6), r.randint(2, 6)
    _need(b > s + 2 and t1 != t2)
    d1, d2 = (b + s) * t1, (b - s) * t2
    return (f"A boat covers {d1} km downstream in {t1} hours and {d2} km upstream in {t2} hours. What is the speed of the stream in km/h?",
            f"({d1}/{t1}-{d2}/{t2})/2", s,
            [f"Downstream speed = {d1}/{t1} = {b + s} km/h.", f"Upstream speed = {d2}/{t2} = {b - s} km/h.", f"Stream = ({b + s} − {b - s})/2 = {s} km/h."],
            "Stream speed = (downstream − upstream)/2")


def boat_quad(r):
    b, s = r.randint(5, 25), r.randint(1, 10)
    _need(b > s + 1)
    d = r.randint(1, 12) * math.lcm(b + s, b - s) // r.choice([1, 2])
    t = F(d, b + s) + F(d, b - s)
    _need(t.denominator == 1 and 3 <= t <= 15 and d <= 200)
    return (f"A boat whose speed in still water is {b} km/h goes {d} km downstream and then returns to the starting point, taking {t} hours in all. "
            f"If the stream flows at x km/h, find x.", f"sqrt({b}**2-2*{b}*{d}/{t})", s,
            [f"Downstream speed is {b} + x and upstream speed is {b} − x.", f"{d}/({b} + x) + {d}/({b} − x) = {t}.",
             f"Combine: {2 * b * d}/({b * b} − x²) = {t}, so {b * b} − x² = {F(2 * b * d) / t}.", f"x² = {s * s}, so x = {s}."], "Time = distance ÷ effective speed")


def races(r):
    n, a, b = r.choice([400, 500, 800, 1000]), r.randint(2, 20) * 5, r.randint(2, 20) * 5
    _need(a != b)
    c = _whole(F((n - a) * (n - b), n))
    return (f"In a {n} m race, A beats B by {a} m. In another {n} m race, B beats C by {b} m. If all three run at their usual speeds, by how many metres will A beat C in a {n} m race?",
            f"{n}-({n}-{a})*({n}-{b})/{n}", n - c,
            [f"When A runs {n} m, B runs {n - a} m.", f"When B runs {n} m, C runs {n - b} m, so when B runs {n - a} m, C runs {n - a} × {n - b}/{n} = {c} m.",
             f"A beats C by {n} − {c} = {n - c} m."], "Distances in the same time are in the ratio of speeds")


def late_early(r):
    v1, v2, l, e = r.choice([20, 24, 30, 40]), r.choice([30, 36, 45, 48, 50, 60]), r.choice([5, 10, 12, 15]), r.choice([3, 5, 8, 10])
    _need(v2 > v1)
    d = F(l + e, 60) / (F(1, v1) - F(1, v2))
    d = _whole(d)
    return (f"If Kabir drives to work at {v1} km/h he reaches {l} minutes late, but if he drives at {v2} km/h he reaches {e} minutes early. How far is his workplace (in km)?",
            f"(({l}+{e})/60)/(1/{v1}-1/{v2})", d,
            [f"The two journeys differ by {l} + {e} = {l + e} minutes = {F(l + e, 60)} hour.", f"If the distance is d, d/{v1} − d/{v2} = {F(l + e, 60)}.",
             f"d × {F(1, v1) - F(1, v2)} = {F(l + e, 60)}, so d = {d} km."], "Equate the difference in times")


def avg_speed_thirds(r):
    a, b, c = r.sample([12, 15, 20, 24, 30, 36, 40, 45, 60, 72, 90], 3)
    v = _whole(3 / (F(1, a) + F(1, b) + F(1, c)))
    return (f"A cyclist covers the first third of a route at {a} km/h, the next third at {b} km/h and the last third at {c} km/h. What is the average speed for the whole route in km/h?",
            f"3/(1/{a}+1/{b}+1/{c})", v,
            ["Let each third be d km, so the route is 3d km.", f"Total time = d(1/{a} + 1/{b} + 1/{c}) = {F(1, a) + F(1, b) + F(1, c)}d hours.", f"Average speed = 3d ÷ {F(1, a) + F(1, b) + F(1, c)}d = {v} km/h."],
            "Average speed = total distance ÷ total time")


# ---------------------------------------------------------------- algebra

def ages(r):
    s, k, j, m, n = r.randint(8, 24), r.randint(2, 7), r.randint(3, 15), r.randint(3, 7), r.randint(2, 4)
    f_ = m * (s - k) + k
    _need(m > n and s > k + 1 and f_ + j == n * (s + j) and 25 < f_ < 80)
    return (f"{k} years ago a father was {m} times as old as his son. In {j} years he will be {n} times as old as his son. How old is the father now?",
            f"{m}*(({n}*({j}+{k})-({j}+{k}))/({m}-{n}))+{k}", f_,
            [f"Let the son's age {k} years ago be y, so the father was {m}y.", f"In {j} years: {m}y + {j + k} = {n}(y + {j + k}), so y = {s - k}.",
             f"Father's present age = {m} × {s - k} + {k} = {f_}."], "Shift both ages by the same number of years")


def three_items(r):
    p, q, e = r.randint(12, 60), r.randint(3, 15), r.randint(3, 25)
    a, b = r.randint(2, 4), r.randint(4, 8)
    c1, c2 = a * p + b * q + e, (2 * a - 1) * p + (2 * b - 1) * q + e
    _need(p != q)
    # 2*(first) - second = p + q + e
    return (f"{a} notebooks, {b} pencils and 1 marker cost ₹{c1} in all, while {2 * a - 1} notebooks, {2 * b - 1} pencils and 1 marker cost ₹{c2}. "
            f"What is the total cost (in ₹) of 1 notebook, 1 pencil and 1 marker?", f"2*{c1}-{c2}", p + q + e,
            [f"Let the prices be n, p and m: {a}n + {b}p + m = {c1} and {2 * a - 1}n + {2 * b - 1}p + m = {c2}.",
             "There are three unknowns and only two equations, so look for a combination that leaves n + p + m.",
             f"Doubling the first equation gives {2 * a}n + {2 * b}p + 2m = {2 * c1}.", f"Subtracting the second leaves n + p + m = {2 * c1} − {c2} = {p + q + e}."],
            "Combine equations to reach the required expression directly")


def no_solution(r):
    a, b, m, c = r.randint(2, 9), r.randint(2, 9), r.randint(2, 6), r.randint(3, 20)
    d = r.randint(3, 60)
    _need(d != m * c and math.gcd(a, b) == 1)
    return (f"For what value of k do the equations {a}x + {b}y = {c} and {a * m}x + (k − 1)y = {d} have no solution?", f"{b}*{a * m}/{a}+1", b * m + 1,
            [f"There is no solution when the lines are parallel but different: {a}/{a * m} = {b}/(k − 1) ≠ {c}/{d}.", f"So k − 1 = {b} × {m} = {b * m}, and k = {b * m + 1}.",
             f"Check: {c}/{d} ≠ 1/{m}, so the lines are indeed distinct."], "Parallel lines: a₁/a₂ = b₁/b₂ ≠ c₁/c₂")


def cubes_of_roots(r):
    p, q = r.randint(3, 12), r.randint(1, 15)
    _need(p * p > 4 * q)
    return (f"If α and β are the roots of x² − {p}x + {q} = 0, what is the value of α³ + β³?", f"{p}**3-3*{q}*{p}", p ** 3 - 3 * p * q,
            [f"α + β = {p} and αβ = {q}.", "α³ + β³ = (α + β)³ − 3αβ(α + β).", f"= {p ** 3} − 3 × {q} × {p} = {p ** 3 - 3 * p * q}."], "α³ + β³ = (α + β)³ − 3αβ(α + β)")


def no_real_roots(r):
    c = r.randint(2, 40)
    n = sum(k * k < 4 * c for k in range(-60, 61))
    return (f"For how many integer values of k does the equation x² + kx + {c} = 0 have no real roots?", f"2*(ceiling(sqrt(4*{c}))-1)+1", n,
            [f"There are no real roots when the discriminant is negative: k² − {4 * c} < 0.", f"So |k| < √{4 * c}, and the largest possible |k| is {(n - 1) // 2}.",
             f"k runs from −{(n - 1) // 2} to {(n - 1) // 2}, which gives {n} values."], "No real roots when b² − 4ac < 0")


def revenue(r):
    p, n, k = r.randint(4, 30) * 10, r.randint(4, 40) * 10, r.randint(1, 5)
    x = F(n - k * p, 2 * k)
    _need(x.denominator == 1 and x > 0)
    best = max((p + i) * (n - k * i) for i in range(0, n // k + 1))
    return (f"A theatre sells {n} tickets a day at ₹{p} each. For every ₹1 increase in price, {k} fewer ticket{'s are' if k > 1 else ' is'} sold. What is the maximum possible daily revenue (in ₹)?",
            f"({n}+{k}*{p})**2/(4*{k})", best,
            [f"If the price rises by ₹x, revenue = ({p} + x)({n} − {k}x).", f"This quadratic is largest midway between its zeros x = −{p} and x = {F(n, k)}, at x = {x}.",
             f"Maximum revenue = {p + x} × {n - k * x} = {best}."], "A quadratic peaks midway between its roots")


def modulus_count(r):
    a, b, c = r.randint(1, 12), r.randint(-12, 0), r.randint(8, 40)
    _need(c > a - b)
    n = sum(abs(x - a) + abs(x - b) <= c for x in range(-200, 201))
    bt = f"|x + {-b}|" if b else "|x|"
    return (f"On the number line, the distance of an integer x from {a} plus its distance from {b} is at most {c}; that is, |x − {a}| + {bt} ≤ {c}. How many such integers are there?", f"floor(({c}+{a}+({b}))/2)-ceiling((({a})+({b})-{c})/2)+1", n,
            [f"Between {b} and {a} the sum is constant at {a - b}, which is at most {c}, so all those integers work.",
             f"To the right, 2x − ({a + b}) ≤ {c} gives x ≤ {F(c + a + b, 2)}; to the left, ({a + b}) − 2x ≤ {c} gives x ≥ {F(a + b - c, 2)}.", f"Counting the integers in this range gives {n}."],
            "|x − a| + |x − b| is the total distance from a and b")


def sign_count(r):
    a, c, b = sorted(r.sample(range(2, 25), 3))
    hi = b + r.randint(3, 15)
    n = sum(F((x - a) * (x - b), x - c) <= 0 for x in range(1, hi + 1) if x != c)
    return (f"How many integers x with 1 ≤ x ≤ {hi} satisfy (x − {a})(x − {b})/(x − {c}) ≤ 0?", f"{a}+({b}-{c})", n,
            [f"The sign can change only at x = {a}, {c} and {b}, and x = {c} is not allowed.", f"The expression is negative or zero for x ≤ {a} and for {c} < x ≤ {b}.",
             f"That gives {a} integers from 1 to {a} and {b - c} from {c + 1} to {b}: {n} in all."], "Test the sign in each interval between critical points")


def compose(r):
    a, b, c, k = r.randint(2, 7), r.randint(1, 15), r.randint(1, 12), r.randint(3, 12)
    v = a * (k * k - c) + b
    return (f"Let f(x) = {a}x + {b} and g(x) = x² − {c}. If f(g(k)) = {v} and k is positive, find k.", f"sqrt(({v}-{b})/{a}+{c})", k,
            [f"f(g(k)) = {a}(k² − {c}) + {b} = {v}.", f"So k² − {c} = ({v} − {b})/{a} = {k * k - c}.", f"k² = {k * k}, and k = {k} because k is positive."], "f(g(x)): substitute g(x) into f")


def telescoping(r):
    a, b, n = r.randint(2, 6), r.randint(1, 12), r.randint(10, 30)
    v = b
    for x in range(1, n):
        v += a * x
    return (f"A function satisfies f(x + 1) = f(x) + {a}x for every positive integer x, and f(1) = {b}. What is f({n})?", f"{b}+{a}*{n}*({n}-1)/2", v,
            [f"Write the relation for x = 1, 2, …, {n - 1} and add: every middle term cancels.", f"f({n}) − f(1) = {a}(1 + 2 + … + {n - 1}) = {a} × {n * (n - 1) // 2}.",
             f"f({n}) = {b} + {a * n * (n - 1) // 2} = {v}."], "Telescoping sum")


def functional(r):
    k, x = r.choice([2, 3, 4]), r.randint(2, 9)
    m = r.randint(1, 12) * (k * k - 1)
    _need(len({1, k, m, x}) == 4)
    v = _whole(F(m, k * k - 1) * (F(k, x) - x))
    return (f"For every non-zero real number x, a function f satisfies f(x) + {k}f(1/x) = {m}x. What is the value of f({x})?", f"({k}*{m}/{x}-{m}*{x})/({k}**2-1)", v,
            [f"Put x = {x}: f({x}) + {k}f(1/{x}) = {m * x}.", f"Put x = 1/{x}: f(1/{x}) + {k}f({x}) = {F(m, x)}.", f"Multiply the second equation by {k} and subtract the first: {k * k - 1}f({x}) = {F(k * m, x)} − {m * x}.",
             f"f({x}) = {v}."], "Replace x by 1/x to get a second equation")


def log_eq(r):
    b, c, x = r.choice([2, 3, 4, 5, 6]), r.choice([1, 2, 3]), r.randint(3, 40)
    _need(b ** c % x == 0 and x > b ** c // x)
    a = x - b ** c // x
    lg = "log" + "₀₁₂₃₄₅₆₇₈₉"[b]
    return (f"If {lg} x + {lg} (x − {a}) = {c}, what is the value of x?", f"({a}+sqrt({a}**2+4*{b}**{c}))/2", x,
            [f"Combine the logs: x(x − {a}) = {b}^{c} = {b ** c}.", f"x² − {a}x − {b ** c} = 0, so x = {x} or x = {-(b ** c) // x}.",
             f"Both logs need x > {a}, so x = {x}."], "log m + log n = log mn, with m, n > 0")


def gp_infinite(r):
    q = r.choice([2, 3, 4, 5])
    s = r.randint(1, 15) * q * q
    t, a = _whole(s * (1 - F(1, q * q))), _whole(s * (1 - F(1, q)))
    return (f"An infinite geometric series with only positive terms converges to {s}, while its first two terms alone add up to {t}. Find the first term.",
            f"{s}*(1-sqrt(1-{t}/{s}))", a,
            [f"a/(1 − r) = {s} and a(1 + r) = {t}.", f"Multiply out: {s}(1 − r)(1 + r) = {t}, so r² = 1 − {t}/{s} = {F(1, q * q)} and r = 1/{q}.", f"a = {s} × (1 − 1/{q}) = {a}."], "S∞ = a/(1 − r)")


def common_terms(r):
    a, d, b, e = r.randint(1, 9), r.randint(3, 9), r.randint(1, 9), r.randint(3, 9)
    n = r.randint(3, 8) * 50
    _need(math.gcd(d, e) == 1 and d != e and a != b)
    com = sorted(set(range(a, n + 1, d)) & set(range(b, n + 1, e)))
    _need(len(com) > 2 and com[0] > max(a, b))
    return (f"The sequences {a}, {a + d}, {a + 2 * d}, … and {b}, {b + e}, {b + 2 * e}, … are arithmetic progressions. How many numbers up to {n} appear in both?",
            f"floor(({n}-{com[0]})/({d}*{e}))+1", len(com),
            [f"The first number common to both is {com[0]}.", f"Common terms then repeat every LCM({d}, {e}) = {d * e}.", f"Count = ⌊({n} − {com[0]})/{d * e}⌋ + 1 = {len(com)}."],
            "Common terms of two APs form an AP with difference LCM(d₁, d₂)")


def ap_two_sums(r):
    a, d, m, n, k = r.randint(1, 15), r.randint(2, 7), r.choice([5, 6, 8]), r.choice([10, 12, 15]), r.randint(18, 30)
    s = lambda x: x * (2 * a + (x - 1) * d) // 2  # noqa: E731
    return (f"In an arithmetic progression, the first {m} terms add up to {s(m)} and the first {n} terms add up to {s(n)}. Find the term in position {k}.",
            f"{s(m)}/{m}+(({s(n)}/{n}-{s(m)}/{m})*2/({n}-{m}))*({k}-1-({m}-1)/2)", a + (k - 1) * d,
            [f"Average of the first {m} terms: a + {F(m - 1, 2)}d = {F(s(m), m)}; of the first {n}: a + {F(n - 1, 2)}d = {F(s(n), n)}.", f"Subtract: {F(n - m, 2)}d = {F(s(n), n) - F(s(m), m)}, so d = {d} and a = {a}.",
             f"Term {k} = {a} + {k - 1} × {d} = {a + (k - 1) * d}."], "Sₙ/n = a + (n − 1)d/2")


def exp_factor(r):
    b, a, x, j = r.choice([2, 3, 5]), r.randint(2, 4), r.randint(2, 6), r.randint(1, 2)
    v = b ** (x + a) - b ** (x + j)
    _need(a > j and v < 50000)
    return (f"If {b}^(x + {a}) − {b}^(x + {j}) = {v}, find x.", f"log({v}/({b}**{a}-{b}**{j}))/log({b})", x,
            [f"Take {b}^x common: {b}^x({b ** a} − {b ** j}) = {v}.", f"{b}^x = {v}/{b ** a - b ** j} = {b ** x}.", f"{b ** x} = {b}^{x}, so x = {x}."], "aᵐ⁺ⁿ = aᵐ·aⁿ")


def surd_square(r):
    k = r.randint(2, 15)
    m = k * k - 1
    return (f"Given the surd p = {k} + √{m}, evaluate the expression p² + 1/p².", f"({k}+sqrt({m}))**2+1/({k}+sqrt({m}))**2", 4 * k * k - 2,
            [f"Rationalise: 1/p = ({k} − √{m})/({k * k} − {m}) = {k} − √{m}.", f"p + 1/p = {2 * k}.", f"p² + 1/p² = {2 * k}² − 2 = {4 * k * k - 2}."], "x² + 1/x² = (x + 1/x)² − 2")


# ---------------------------------------------------------------- geometry

def bisector_angle(r):
    a, d = r.randint(10, 50) * 2, r.randint(2, 20) * 2
    b = F(180 - a + d, 2)
    _need(b.denominator == 1 and b - d > 5)
    return (f"In triangle ABC, angle A is {a}° and angle B is {d}° more than angle C. The bisectors of angles B and C meet at I. What is angle BIC + angle B, in degrees?",
            f"90+{a}/2+(180-{a}+{d})/2", 90 + a // 2 + b,
            [f"B + C = 180 − {a} = {180 - a} and B − C = {d}, so B = {b}°.", f"Angle BIC = 180 − (B + C)/2 = 180 − {F(180 - a, 2)} = {90 + a // 2}°.", f"The sum is {90 + a // 2} + {b} = {90 + a // 2 + b}°."],
            "Angle between the bisectors of B and C = 90° + A/2")


def similar_area(r):
    m, n = r.randint(1, 6), r.randint(1, 6)
    _need(math.gcd(m, n) == 1)
    k = r.randint(2, 15)
    trap = ((m + n) ** 2 - m * m) * k
    return (f"In triangle ABC, D lies on AB with AD : DB = {m} : {n}. The line through D parallel to BC meets AC at E. If the area of trapezium DBCE is {trap} cm², what is the area of triangle ABC in cm²?",
            f"{trap}/(1-({m}/({m}+{n}))**2)", (m + n) ** 2 * k,
            [f"Triangles ADE and ABC are similar with AD/AB = {m}/{m + n}.", f"Area ADE = {m * m}/{(m + n) ** 2} of ABC, so the trapezium is {F((m + n) ** 2 - m * m, (m + n) ** 2)} of ABC.",
             f"Area ABC = {trap} ÷ {F((m + n) ** 2 - m * m, (m + n) ** 2)} = {(m + n) ** 2 * k} cm²."], "Areas of similar triangles are in the ratio of squared sides")


def circumradius(r):
    a, b, c = r.choice([(13, 14, 15), (5, 5, 6), (5, 5, 8), (10, 13, 13), (17, 17, 16), (7, 15, 20), (9, 10, 17), (13, 20, 21), (25, 25, 14), (25, 25, 48)])
    k = r.randint(1, 4)
    a, b, c = a * k, b * k, c * k
    s = F(a + b + c, 2)
    area = _whole(math.isqrt(int(s * (s - a) * (s - b) * (s - c))))
    v = F(a * b * c, 4 * area)
    return (f"The sides of a triangle are {a} cm, {b} cm and {c} cm. What is the radius of its circumscribed circle, in cm?",
            f"{a}*{b}*{c}/(4*sqrt({s}*({s}-{a})*({s}-{b})*({s}-{c})))", v,
            [f"Semi-perimeter s = {s}.", f"Area = √({s} × {s - a} × {s - b} × {s - c}) = {area} cm².", f"R = abc/(4 × area) = {a * b * c}/{4 * area} = {v} cm."], "R = abc/(4Δ)",
            {"distractors": [F(area) / s, v + 1, v * 2], "fmt": lambda x: f"{float(x):.2f}".rstrip("0").rstrip(".")})


TRIPLES = [(3, 4, 5), (5, 12, 13), (8, 15, 17), (7, 24, 25), (20, 21, 29), (4, 3, 5), (12, 5, 13), (15, 8, 17), (24, 7, 25)]


def _chords(r):
    """Radius R with two half-chords p, q at distances x, y from the centre."""
    a, b = r.choice(TRIPLES), r.choice(TRIPLES)
    R = math.lcm(a[2], b[2]) * r.choice([1, 2, 3])
    _need(R <= 200)
    p, x, q, y = a[0] * R // a[2], a[1] * R // a[2], b[0] * R // b[2], b[1] * R // b[2]
    _need(p > q)
    return R, p, x, q, y


def chord_gap(r):
    R, p, x, q, y = _chords(r)
    return (f"Two parallel chords of a circle of radius {R} cm are {2 * p} cm and {2 * q} cm long and lie on opposite sides of the centre. What is the distance between them in cm?",
            f"sqrt({R}**2-{p}**2)+sqrt({R}**2-{q}**2)", x + y,
            [f"A perpendicular from the centre bisects each chord, giving half-chords {p} cm and {q} cm.", f"Distances from the centre: √({R}² − {p}²) = {x} and √({R}² − {q}²) = {y}.",
             f"The chords are on opposite sides, so the distance is {x} + {y} = {x + y} cm."], "Distance² = radius² − (half-chord)²")


def chord_radius(r):
    R, p, x, q, y = _chords(r)
    d = y - x
    _need(d > 0 and x > 0)
    return (f"Two parallel chords of a circle, on the same side of its centre, are {2 * p} cm and {2 * q} cm long. The distance between them is {d} cm. What is the radius of the circle in cm?",
            f"sqrt((({p}**2-{q}**2-{d}**2)/(2*{d}))**2+{p}**2)", R,
            [f"The half-chords are {p} cm and {q} cm. The longer chord is nearer the centre; let it be x cm away.", f"The other chord is x + {d} cm away, and both ends lie on the circle: x² + {p}² = (x + {d})² + {q}².",
             f"The x² terms cancel: {p * p - q * q - d * d} = {2 * d}x, so x = {x}.", f"Then the radius satisfies R² = {x}² + {p}² = {R * R}.", f"R = {R} cm."], "Equate the two expressions for R²")


def cyclic_quad(r):
    t = r.randint(95, 165)
    return (f"ABCD is a quadrilateral inscribed in a circle, with AB as a diameter. If angle ADC is {t}°, what is angle BAC in degrees?", f"90-(180-{t})", t - 90,
            [f"Opposite angles of a cyclic quadrilateral add up to 180°, so angle ABC = 180 − {t} = {180 - t}°.", "AB is a diameter, so angle ACB = 90°.", f"In triangle ABC, angle BAC = 90 − {180 - t} = {t - 90}°."],
            "Opposite angles of a cyclic quadrilateral are supplementary")


def polygon_diagonals(r):
    n = r.choice([5, 6, 8, 9, 10, 12, 15, 18, 20, 24])
    ext = _whole(F(360, n))
    return (f"In a regular polygon, each interior angle is {180 - 2 * ext}° more than the exterior angle. How many diagonals does the polygon have?",
            f"(360/((180-{180 - 2 * ext})/2))*(360/((180-{180 - 2 * ext})/2)-3)/2", n * (n - 3) // 2,
            [f"Interior + exterior = 180° and interior − exterior = {180 - 2 * ext}°, so the exterior angle is {ext}°.", f"Number of sides = 360/{ext} = {n}.", f"Diagonals = {n} × {n - 3}/2 = {n * (n - 3) // 2}."],
            "Diagonals = n(n − 3)/2")


def rhombus(r):
    a, b, c = r.choice(TRIPLES)
    k = r.randint(1, 5)
    return (f"The perimeter of a rhombus is {4 * c * k} cm and one of its diagonals is {2 * a * k} cm long. What is its area in cm²?", f"2*{a * k}*sqrt({c * k}**2-{a * k}**2)", 2 * a * b * k * k,
            [f"Each side is {4 * c * k}/4 = {c * k} cm.", f"The diagonals bisect each other at right angles, so half the other diagonal = √({c * k}² − {a * k}²) = {b * k} cm.",
             f"Area = ½ × {2 * a * k} × {2 * b * k} = {2 * a * b * k * k} cm²."], "Area of a rhombus = ½ d₁d₂")


def perpendicular_line(r):
    a, b, p, q = r.randint(2, 7), r.randint(2, 7), r.randint(1, 9), r.randint(1, 12)
    _need(math.gcd(a, b) == 1)
    x = _whole(p - F(q * a, b))
    c = r.randint(1, 20)
    return (f"A line passes through the point ({p}, {q}) and is perpendicular to the line {a}x + {b}y = {c}. At what value of x does it cross the x-axis?", f"{p}-{q}*{a}/{b}", x,
            [f"The slope of {a}x + {b}y = {c} is −{a}/{b}, so the perpendicular has slope {b}/{a}.", f"Its equation is y − {q} = ({b}/{a})(x − {p}).", f"At y = 0, x = {p} − {q} × {a}/{b} = {x}."],
            "Perpendicular slopes multiply to −1")


def recast_cube(r):
    e = r.choice([6, 8, 10, 12, 18, 20, 24])
    divs = [d for d in range(2, 80) if e ** 3 % d == 0]
    a, b = r.choice(divs), r.choice(divs)
    c = _whole(F(e ** 3, a * b))
    _need(3 < c < 100 and len({a, b, c}) == 3 and max(a, b, c) <= 72)
    return (f"A metal cuboid measuring {a} cm × {b} cm × {c} cm is melted and recast into a single cube without any loss. What is the total surface area of the cube in cm²?",
            f"6*({a}*{b}*{c})**(2/3)", 6 * e * e,
            [f"Volume = {a} × {b} × {c} = {e ** 3} cm³.", f"The cube has the same volume, so its edge is ∛{e ** 3} = {e} cm.", f"Surface area = 6 × {e}² = {6 * e * e} cm²."], "Volume is conserved in recasting")


def cut_cone(r):
    m, n = r.randint(1, 5), r.randint(2, 6)
    _need(m < n and math.gcd(m, n) == 1)
    k = r.randint(1, 12)
    f_ = (n ** 3 - m ** 3) * k
    return (f"A solid cone is cut by a plane parallel to its base. The small cone removed from the top has {m}/{n} of the height of the original cone, and the remaining frustum has a volume of {f_} cm³. "
            f"What is the volume of the original cone in cm³?", f"{f_}/(1-({m}/{n})**3)", n ** 3 * k,
            [f"The small cone is similar to the original with ratio {m}/{n}, so its volume is {F(m, n) ** 3} of the original.", f"The frustum is 1 − {F(m, n) ** 3} = {1 - F(m, n) ** 3} of the original.",
             f"Original volume = {f_} ÷ {1 - F(m, n) ** 3} = {n ** 3 * k} cm³."], "Volumes of similar solids are in the ratio of cubed lengths")


def elevation(r):
    d = r.randint(5, 80) * 2
    return (f"From a point on level ground the angle of elevation of the top of a tower is 30°. After walking {d} m straight towards the tower, the angle becomes 60°. How far was the first point from the foot of the tower, in metres?",
            f"{d}*tan(pi/3)/(tan(pi/3)-tan(pi/6))", d * 3 // 2,
            [f"Let the height be h and the first distance x: h = x/√3.", f"From the second point, h = √3(x − {d}).", f"x/√3 = √3(x − {d}), so x = 3(x − {d}) and x = {d * 3 // 2} m."], "tan θ = height ÷ distance")


# ---------------------------------------------------------------- number systems

def digits_72(r):
    a, b, c, d = r.randint(1, 9), r.randint(0, 9), r.randint(0, 9), r.randint(0, 9)
    sols = [(x, y) for x, y in product(range(10), repeat=2) if (a * 10 ** 5 + x * 10 ** 4 + b * 1000 + c * 100 + d * 10 + y) % 72 == 0]
    _need(len(sols) == 1)
    x, y = sols[0]
    rest = a + b + c + d + y
    return (f"The six-digit number {a}x{b}{c}{d}y is divisible by 72, where x and y are digits. What is the value of x + y?", f"Mod(-({c}*100+{d}*10),8)+Mod(-({a}+{b}+{c}+{d}+Mod(-({c}*100+{d}*10),8)),9)", x + y,
            [f"Divisibility by 8 depends on the last three digits {c}{d}y, which gives y = {y}.", f"Divisibility by 9 needs {a} + x + {b} + {c} + {d} + {y} = {rest} + x to be a multiple of 9, so x = {x}.", f"x + y = {x + y}."],
            "72 = 8 × 9, with 8 and 9 coprime")


def same_shortfall(r):
    a, b, c = r.sample([6, 8, 9, 10, 12, 15, 16, 18, 20, 24], 3)
    k = r.randint(1, 5)
    l = math.lcm(a, b, c)
    _need(l <= 360 and max(a, b, c) < l)
    big = max(n for n in range(100, 1000) if n % a == a - k and n % b == b - k and n % c == c - k)
    return (f"What is the greatest three-digit number that leaves remainders {a - k}, {b - k} and {c - k} when divided by {a}, {b} and {c} respectively?", f"floor((999+{k})/{l})*{l}-{k}", big,
            [f"Each remainder is {k} less than its divisor, so the number plus {k} is divisible by {a}, {b} and {c}.", f"LCM({a}, {b}, {c}) = {l}, so the number is {l}m − {k}.", f"The largest three-digit value is {big + k} − {k} = {big}."],
            "Equal shortfall: N = LCM × m − k")


def bells(r):
    a, b, c = r.sample([6, 8, 9, 10, 12, 15, 18, 20, 24, 30], 3)
    l, t = math.lcm(a, b, c), r.choice([20, 30, 45, 60])
    _need(60 <= l <= 600)
    n = sum(s % a == 0 and s % b == 0 and s % c == 0 for s in range(0, t * 60 + 1))
    return (f"Three bells ring at intervals of {a}, {b} and {c} seconds. They ring together at 9:00 a.m. Including that moment, how many times will they ring together in the next {t} minutes?", f"floor({t}*60/{l})+1", n,
            [f"They ring together every LCM({a}, {b}, {c}) = {l} seconds.", f"{t} minutes = {t * 60} seconds, which contains {n - 1} full intervals of {l} seconds.", f"Adding the first ring gives {n}."], "Events coincide every LCM of their intervals")


def hcf_pairs(r):
    h, s = r.randint(4, 25), r.choice([8, 9, 10, 12, 14, 15, 16, 18, 20])
    n = sum(math.gcd(x, h * s - x) == h for x in range(1, h * s // 2 + 1))
    phi = sum(math.gcd(i, s) == 1 for i in range(1, s))
    return (f"The sum of two positive integers is {h * s} and their HCF is {h}. How many such pairs of numbers are there? (The order within a pair does not matter.)", f"{phi}/2", n,
            [f"Write the numbers as {h}a and {h}b with a and b coprime.", f"Then a + b = {s}.", f"The numbers below {s} that are coprime to {s} number {phi}, and they pair up as a and {s} − a, giving {n} pairs."], "Numbers with HCF h are ha and hb with a, b coprime")


def _legendre(n, p):
    e = 0
    while n:
        n //= p
        e += n
    return e


def factorial_power(r):
    m, a, b = r.choice([(12, 2, 1), (24, 3, 1), (18, 1, 2), (72, 3, 2), (48, 4, 1)])
    n = r.randint(20, 80)
    e2, e3 = _legendre(n, 2), _legendre(n, 3)
    v, f_ = 0, math.factorial(n)
    while f_ % m == 0:
        f_, v = f_ // m, v + 1
    return (f"What is the largest integer n for which {m}ⁿ divides {n}! exactly?", f"Min(floor({e2}/{a}),floor({e3}/{b}))", v,
            [f"{m} = 2^{a} × 3^{b}." if b > 1 or a > 1 else f"{m} = 2 × 3.", f"By Legendre's formula, {n}! contains 2^{e2} and 3^{e3}.", f"n is the smaller of ⌊{e2}/{a}⌋ and ⌊{e3}/{b}⌋, which is {v}."],
            "Power of p in n! = ⌊n/p⌋ + ⌊n/p²⌋ + …")


def square_factors(r):
    a, b, c = r.randint(3, 8), r.randint(2, 6), r.randint(1, 4)
    v = sum(1 for i, j, k in product(range(a + 1), range(b + 1), range(c + 1)) if i % 2 == j % 2 == k % 2 == 0)
    return (f"How many factors of 2^{a} × 3^{b} × 5^{c} are perfect squares?", f"(floor({a}/2)+1)*(floor({b}/2)+1)*(floor({c}/2)+1)", v,
            ["In a perfect square every prime has an even power.", f"The power of 2 can be chosen in {a // 2 + 1} ways, of 3 in {b // 2 + 1} ways and of 5 in {c // 2 + 1} ways.",
             f"Total = {a // 2 + 1} × {b // 2 + 1} × {c // 2 + 1} = {v}."], "Count the even exponents available for each prime")


def unit_digit(r):
    a, b = r.choice([2, 3, 7, 8, 12, 13, 17, 18, 23, 27]), r.choice([2, 3, 7, 8, 14, 19, 22, 28, 33, 37])
    m, n = r.randint(21, 199), r.randint(21, 199)
    _need(a % 10 != b % 10 and m != n)
    u, v = pow(a, m, 10), pow(b, n, 10)
    return (f"What is the units digit of {a}^{m} + {b}^{n}?", f"Mod({pow(a % 10, m % 4 or 4)}+{pow(b % 10, n % 4 or 4)},10)", (u + v) % 10,
            [f"Units digits of powers repeat in cycles whose length divides 4. {m} leaves remainder {m % 4} on division by 4, so {a}^{m} ends in {u}.", f"{n} leaves remainder {n % 4}, so {b}^{n} ends in {v}.",
             f"{u} + {v} = {u + v}, so the units digit is {(u + v) % 10}."], "Units digits repeat with a cycle of at most 4")


def find_base(r):
    b = r.randint(5, 12)
    x, y, z = r.randint(1, 4), r.randint(0, 4), r.randint(0, 4)
    n = x * b * b + y * b + z
    return (f"In base b, the number written as {x}{y}{z} equals {n} in the decimal system. Find b.", f"(-{y}+sqrt({y}**2+4*{x}*({n}-{z})))/(2*{x})", b,
            [f"By place value, {x}b² + {y}b + {z} = {n}.", f"So {x}b² + {y}b − {n - z} = 0.", f"The only positive root is b = {b}."], "(xyz)_b = xb² + yb + z")


def diff_squares(r):
    n = r.choice([45, 48, 60, 63, 72, 75, 96, 99, 105, 120, 135, 144, 165, 180, 192, 195, 240, 315])
    v = sum(1 for y in range(1, n) if math.isqrt(n + y * y) ** 2 == n + y * y)
    pairs = [(d, n // d) for d in range(1, math.isqrt(n) + 1) if n % d == 0 and d != n // d and (d + n // d) % 2 == 0]
    return (f"How many pairs of positive integers (x, y) satisfy x² − y² = {n}?", f"{len(pairs)}", v,
            [f"(x − y)(x + y) = {n}, and x − y and x + y are either both odd or both even.", "The factor pairs with equal parity are " + ", ".join(f"{a} × {b}" for a, b in pairs) + ".", f"Each gives one solution, so there are {v}."],
            "x² − y² = (x − y)(x + y), factors of the same parity")


# ---------------------------------------------------------------- modern mathematics

WORDS = {"ORANGE": 3, "MACHINE": 4, "TRIANGLE": 3, "DAUGHTER": 3, "COMPUTER": 3, "EQUATION": 5, "PENCIL": 2, "SOLVE": 2, "FAMILY": 2, "VOWELS": 2, "CAPTION": 3}


def vowels_together(r):
    w, v = r.choice(list(WORDS.items()))
    n = len(w)
    ans = math.factorial(n) - math.factorial(n - v + 1) * math.factorial(v)
    return (f"In how many ways can the letters of the word {w} be arranged so that all the vowels are not together?", f"factorial({n})-factorial({n - v + 1})*factorial({v})", ans,
            [f"All {n} letters are different, so there are {n}! = {math.factorial(n)} arrangements.", f"Treat the {v} vowels as one block: {n - v + 1}! × {v}! = {math.factorial(n - v + 1) * math.factorial(v)} arrangements keep them together.", f"Required = {ans}."],
            "Not together = total − together")


def distribute(r):
    k, m, n = r.randint(3, 5), r.randint(1, 3), r.randint(10, 22)
    _need(n - k * m >= 3)
    v = math.comb(n - k * m + k - 1, k - 1)
    return (f"In how many ways can {n} identical chocolates be given to {k} children so that every child gets at least {m}?", f"binomial({n}-{k}*{m}+{k}-1,{k}-1)", v,
            [f"Give each child {m} first; {n} − {k * m} = {n - k * m} chocolates remain.", f"The rest can be distributed freely among {k} children.", f"Number of ways = C({n - k * m} + {k - 1}, {k - 1}) = {v}."], "Non-negative solutions of x₁ + … + x_k = n: C(n + k − 1, k − 1)")


def distribute_capped(r):
    m, cap = r.randint(1, 2), r.randint(5, 8)
    n = r.randint(3 * m + 3, 3 * cap - 2)
    v = sum(a + b + c == n for a, b, c in product(range(m, cap + 1), repeat=3))
    w, over = n - 3 * m, cap - m + 1
    _need(over <= w < 2 * over)
    return (f"{n} identical pens are to be distributed among 3 students so that each student gets at least {m} and at most {cap}. In how many ways can this be done?",
            f"binomial({w}+2,2)-3*binomial({w}-{over}+2,2)", v,
            [f"Give each student {m}; {w} pens remain, and each student can take at most {cap - m} more.", f"Without the upper limit there are C({w} + 2, 2) = {math.comb(w + 2, 2)} ways.",
             f"If one chosen student takes {over} or more, {w - over} pens are left: C({w - over} + 2, 2) = {math.comb(w - over + 2, 2)} ways, for each of 3 students.", f"Two students cannot both exceed the limit, because 2 × {over} > {w}.",
             f"Required = {math.comb(w + 2, 2)} − 3 × {math.comb(w - over + 2, 2)} = {v}."], "Subtract the cases that break the upper limit")


def committee(r):
    m, w, k = r.randint(4, 8), r.randint(3, 6), r.randint(4, 5)
    v = sum(math.comb(w, i) * math.comb(m, k - i) for i in range(2, k + 1))
    return (f"A committee of {k} is to be chosen from {m} men and {w} women so that it includes at least 2 women. In how many ways can this be done?",
            f"binomial({m + w},{k})-binomial({m},{k})-{w}*binomial({m},{k - 1})", v,
            [f"Without the condition there are C({m + w}, {k}) = {math.comb(m + w, k)} committees.", f"With no woman: C({m}, {k}) = {math.comb(m, k)}; with exactly one: {w} × C({m}, {k - 1}) = {w * math.comb(m, k - 1)}.",
             f"Required = {math.comb(m + w, k)} − {math.comb(m, k)} − {w * math.comb(m, k - 1)} = {v}."], "At least 2 = total − (0 or 1)")


def _frac(v) -> str:
    v = F(v)
    return f"{v.numerator}/{v.denominator}"


def bags(r):
    a, b, c, d = (r.randint(2, 8) for _ in range(4))
    p, q = F(a, a + b), F(c, c + d)
    _need(p != q)
    v = p / (p + q)
    opts = [x for x in dict.fromkeys([p, 1 - v, F(a, a + c), F(1, 2), p / 2, q]) if abs(x - v) > F(1, 25)]
    _need(len(opts) >= 3)
    return (f"Bag 1 has {a} red and {b} blue balls, and Bag 2 has {c} red and {d} blue balls. One of the bags is chosen at random and a ball is drawn from it. If the ball is red, what is the probability that it came from Bag 1?",
            f"({a}/({a}+{b}))/({a}/({a}+{b})+{c}/({c}+{d}))", v,
            [f"P(red and Bag 1) = ½ × {p}.", f"P(red and Bag 2) = ½ × {q}.", f"P(Bag 1 | red) = {p} ÷ ({p} + {q}) = {v}."], "P(A | B) = P(A and B) ÷ P(B)", {"distractors": opts[:3], "fmt": _frac})


def two_colours(r):
    a, b, c = r.randint(2, 7), r.randint(2, 7), r.randint(2, 7)
    n = a + b + c
    v = F(a * b + b * c + c * a, math.comb(n, 2))
    opts = [x for x in dict.fromkeys([1 - v, F(2 * (a * b + b * c + c * a), n * n), v / 2, F(a * b, math.comb(n, 2)), F(1, 3)]) if abs(x - v) > F(1, 25) and 0 < x < 1]
    _need(len(opts) >= 3)
    return (f"A box contains {a} red, {b} green and {c} white balls. Two balls are drawn one after the other without replacement. What is the probability that they have different colours?",
            f"1-(binomial({a},2)+binomial({b},2)+binomial({c},2))/binomial({n},2)", v,
            [f"Two balls can be chosen in C({n}, 2) = {math.comb(n, 2)} ways.", f"Both have the same colour in C({a}, 2) + C({b}, 2) + C({c}, 2) = {math.comb(a, 2) + math.comb(b, 2) + math.comb(c, 2)} ways.",
             f"P(different) = 1 − {F(math.comb(a, 2) + math.comb(b, 2) + math.comb(c, 2), math.comb(n, 2))} = {v}."], "P(different) = 1 − P(same)", {"distractors": opts[:3], "fmt": _frac})


def overlap_min(r):
    a, b, c = (r.randint(68, 95) for _ in range(3))
    _need(a + b + c > 202 and len({a, b, c}) == 3)
    return (f"In a survey, {a}% of the people read newspaper P, {b}% read Q and {c}% read R. What is the least possible percentage of people who read all three?", f"100-((100-{a})+(100-{b})+(100-{c}))", a + b + c - 200,
            [f"The percentages who do not read P, Q and R are {100 - a}, {100 - b} and {100 - c}.", f"At most {100 - a} + {100 - b} + {100 - c} = {300 - a - b - c}% miss at least one paper, when these groups do not overlap.",
             f"So at least 100 − {300 - a - b - c} = {a + b + c - 200}% read all three."], "Minimise the overlap by keeping the complements apart")


def three_sets(r):
    one, two, three, none = r.randint(20, 90), r.randint(10, 50), r.randint(4, 25), r.randint(5, 30)
    s = one + 2 * two + 3 * three
    a = r.randint(s // 4, s // 2 - 5)
    b = r.randint((s - a) // 3, 2 * (s - a) // 3)
    c = s - a - b
    n = one + two + three + none
    _need(max(a, b, c) <= one + two + three and min(a, b, c) > three + two // 2)
    return (f"Of {n} students, {a} play cricket, {b} play football and {c} play hockey. {two} students play exactly two of these games and {none} play none. How many play all three?",
            f"({a}+{b}+{c}-({n}-{none})-{two})/2", three,
            [f"Students who play at least one game: {n} − {none} = {n - none}.", f"Let x, {two} and z be the numbers playing exactly one, two and three games: x + z = {n - none - two}.",
             f"Counting games: x + 2 × {two} + 3z = {a} + {b} + {c} = {s}, so x + 3z = {s - 2 * two}.", f"Subtract: 2z = {2 * three}, so z = {three}."], "Sum of the sets = n₁ + 2n₂ + 3n₃")


# concept_id -> {level: template}
TEMPLATES: dict[str, dict[str, object]] = {}


def _add(topic: str, concept: str, **levels) -> None:
    TEMPLATES[concept] = {lvl: _t(topic, fn) for lvl, fn in levels.items()}


_add("ARITH.PLD", "PLD.SUCCESSIVEDISC", medium=disc_two)
_add("ARITH.PLD", "PLD.PARTNERSHIP", medium=partner_share, hard=partner_join)
_add("ARITH.INTEREST", "INT.SIBASIC", medium=si_rate)
_add("ARITH.INTEREST", "INT.DOUBLING", medium=ci_times)
_add("ARITH.INTEREST", "INT.INSTALMENTS", medium=instalments)
_add("ARITH.INTEREST", "INT.CISI", hard=ci_si_diff)
_add("ARITH.RATIO", "RATIO.COMBINE", medium=ratio_chain)
_add("ARITH.RATIO", "RATIO.PARTITION", medium=ratio_savings)
_add("ARITH.RATIO", "RATIO.VARIATION", medium=joint_variation, hard=diamond)
_add("ARITH.MIXTURE", "MIX.REPLACEMENT", medium=replacement, hard=replacement_reverse)
_add("ARITH.MIXTURE", "MIX.THREE", medium=mix_three)
_add("ARITH.MIXTURE", "MIX.ALLIGATION", medium=alligation_ratio)
_add("ARITH.AVERAGE", "AVG.WEIGHTED", medium=avg_groups)
_add("ARITH.AVERAGE", "AVG.CONSECUTIVE", medium=avg_consecutive)
_add("ARITH.AVERAGE", "AVG.REPLACE", hard=avg_highest)
_add("ARITH.WORK", "WORK.PIPES", easy=pipes)
_add("ARITH.WORK", "WORK.LEAVING", medium=work_leaves, hard=work_three)
_add("ARITH.WORK", "WORK.WAGES", medium=work_wages)
_add("ARITH.WORK", "WORK.TOGETHER", medium=work_pairs)
_add("ARITH.TSD", "TSD.RELATIVE", medium=train_platform, hard=trains_two)
_add("ARITH.TSD", "TSD.BOATS", medium=boat_two, hard=boat_quad)
_add("ARITH.TSD", "TSD.RACES", medium=races)
_add("ARITH.TSD", "TSD.BASIC", medium=late_early)
_add("ARITH.TSD", "TSD.AVGSPEED", medium=avg_speed_thirds)
_add("ALG.LINEAR", "LIN.WORD", medium=ages, hard=three_items)
_add("ALG.LINEAR", "LIN.TWOVAR", medium=no_solution)
_add("ALG.QUAD", "QUAD.ROOTS", medium=cubes_of_roots)
_add("ALG.QUAD", "QUAD.NATURE", medium=no_real_roots)
_add("ALG.QUAD", "QUAD.MAXMIN", medium=revenue)
_add("ALG.INEQ", "INEQ.MODULUS", medium=modulus_count)
_add("ALG.INEQ", "INEQ.RANGE", medium=sign_count)
_add("ALG.FUNC", "FUNC.COMPOSE", medium=compose)
_add("ALG.FUNC", "FUNC.PROPERTY", medium=telescoping, hard=functional)
_add("ALG.LOG", "LOG.EQUATION", medium=log_eq)
_add("ALG.PROG", "PROG.GP", medium=gp_infinite)
_add("ALG.PROG", "PROG.MIXED", medium=common_terms)
_add("ALG.PROG", "PROG.APSUM", medium=ap_two_sums)
_add("ALG.INDICES", "IND.LAWS", medium=exp_factor)
_add("ALG.INDICES", "IND.SURDS", medium=surd_square)
_add("GEOM.LINES", "LINES.ANGLES", medium=bisector_angle)
_add("GEOM.TRI", "TRI.SIMILAR", medium=similar_area)
_add("GEOM.TRI", "TRI.INRADIUS", medium=circumradius)
_add("GEOM.CIRCLE", "CIRC.CHORDS", medium=chord_gap, hard=chord_radius)
_add("GEOM.CIRCLE", "CIRC.ANGLES", medium=cyclic_quad)
_add("GEOM.POLY", "POLY.ANGLES", medium=polygon_diagonals)
_add("GEOM.POLY", "POLY.QUAD", medium=rhombus)
_add("GEOM.COORD", "COORD.LINES", medium=perpendicular_line)
_add("GEOM.MENS", "MENS.SURFACE", medium=recast_cube)
_add("GEOM.MENS", "MENS.CONE", medium=cut_cone)
_add("GEOM.TRIG", "TRIG.HEIGHTS", medium=elevation)
_add("NUM.DIVIS", "DIVIS.RULES", medium=digits_72)
_add("NUM.DIVIS", "DIVIS.CRT", medium=same_shortfall)
_add("NUM.HCFLCM", "HCF.WORD", medium=bells)
_add("NUM.HCFLCM", "HCF.LCM", medium=hcf_pairs)
_add("NUM.FACTORS", "FACT.TRAILING", medium=factorial_power)
_add("NUM.FACTORS", "FACT.COUNT", medium=square_factors)
_add("NUM.DIGITS", "DIG.UNIT", medium=unit_digit)
_add("NUM.BASES", "BASE.CONVERT", medium=find_base)
_add("NUM.PROPS", "PROP.PARITY", medium=diff_squares)
_add("MODERN.PNC", "PNC.ARRANGE", medium=vowels_together)
_add("MODERN.PNC", "PNC.DISTRIBUTE", medium=distribute, hard=distribute_capped)
_add("MODERN.PNC", "PNC.COMMITTEE", medium=committee)
_add("MODERN.PROB", "PROB.CONDITIONAL", medium=bags)
_add("MODERN.PROB", "PROB.CARDS", medium=two_colours)
_add("MODERN.SETS", "SETS.THREE", medium=overlap_min, hard=three_sets)
