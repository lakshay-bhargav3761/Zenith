"""Further QA patterns for syllabus topics that had only a few, so a revision set can stay varied.

Same contract as cat_templates: fn(rng) -> (stem, expression, value, steps, formula[, mcq]). The value is worked out directly
(often by counting) and the expression by formula, so SymPy compares two independent routes.
"""
from __future__ import annotations

import math
from fractions import Fraction as F

from app.services.cat_templates import _need, _t, _whole


# ---------------------------------------------------------------- averages, linear equations

def avg_removed(r):
    n, a, b = r.randint(6, 20), r.randint(20, 60), r.randint(1, 4)
    x = n * a - (n - 1) * (a - b)
    return (f"The average weight of {n} parcels is {a} kg. When one parcel is taken away, the average of the others is {a - b} kg. What does the removed parcel weigh (in kg)?",
            f"{n}*{a}-{n - 1}*{a - b}", x, [f"Total before = {n} × {a} = {n * a}.", f"Removed parcel = {n * a} − {n - 1} × {a - b} = {x} kg."], "Total = average × number")


def avg_wrong_entry(r):
    n, a, wrong, right = r.choice([10, 20, 25, 40, 50]), r.randint(30, 70), r.randint(20, 95), r.randint(20, 95)
    _need(wrong != right)
    v = _whole(a + F(right - wrong, n))
    return (f"The average of {n} test scores was worked out as {a}. Later it was found that a score of {right} had been read as {wrong}. What is the correct average?",
            f"({n}*{a}-{wrong}+{right})/{n}", v, [f"Recorded total = {n} × {a} = {n * a}.", f"Correct total = {n * a} − {wrong} + {right} = {n * a - wrong + right}.",
            f"Correct average = {n * a - wrong + right}/{n} = {v}."], "Correct the total, then divide")


def lin_sum_diff(r):
    x, y = r.randint(20, 90), r.randint(5, 60)
    _need(x > y)
    return (f"The sum of two numbers is {x + y} and their difference is {x - y}. What is the larger number?", f"({x + y}+{x - y})/2", x,
            [f"Adding the two facts gives 2 × larger = {2 * x}.", f"Larger = {x}."], "Larger = (sum + difference)/2")


def lin_digits(r):
    t, u = r.randint(1, 8), r.randint(1, 9)
    _need(u > t)
    n = 10 * t + u
    return (f"The digits of a two-digit number add up to {t + u}. If the digits are interchanged, the number increases by {9 * (u - t)}. What is the number?",
            f"10*({t + u}-{9 * (u - t)}/9)/2+({t + u}+{9 * (u - t)}/9)/2", n, [f"Let the digits be t and u: t + u = {t + u}.", f"Interchanging adds 9(u − t) = {9 * (u - t)}, so u − t = {u - t}.",
            f"So u = {u} and t = {t}, and the number is {n}."], "(10u + t) − (10t + u) = 9(u − t)")


def lin_legs(r):
    h, c = r.randint(8, 40), r.randint(5, 30)
    return (f"A farm has only hens and cows, {h + c} animals in all, and they have {2 * h + 4 * c} legs altogether. How many cows are there?", f"({2 * h + 4 * c}-2*{h + c})/2", c,
            [f"If every animal were a hen there would be {2 * (h + c)} legs.", f"The extra legs number {2 * h + 4 * c} − {2 * (h + c)} = {2 * c}.", f"Each cow adds 2 legs, so there are {c} cows."], "Extra legs ÷ 2 = number of cows")


# ---------------------------------------------------------------- quadratics, inequalities, functions

def quad_other_root(r):
    p, q = r.randint(2, 12), r.randint(2, 12)
    _need(p != q)
    return (f"One root of x² − kx + {p * q} = 0 is {p}. What is the value of k?", f"{p}+{p * q}/{p}", p + q,
            [f"The product of the roots is {p * q}, so the other root is {p * q}/{p} = {q}.", f"k is the sum of the roots: {p} + {q} = {p + q}."], "Sum of roots = k, product = constant term")


def quad_equal(r):
    a, m = r.choice([1, 4, 9]), r.randint(2, 12)
    k = 2 * math.isqrt(a) * m
    s = "" if a == 1 else a
    return (f"For what positive value of k does {s}x² + kx + {m * m} = 0 have two equal roots?", f"sqrt(4*{a}*{m * m})", k,
            ["Equal roots need the discriminant to be zero.", f"k² = 4 × {a} × {m * m} = {k * k}.", f"The positive value is k = {k}."], "Equal roots: b² = 4ac")


def ineq_linear_count(r):
    a, b, lo, hi = r.randint(2, 6), r.randint(1, 15), r.randint(-20, 10), r.randint(20, 70)
    n = sum(lo < a * x + b <= hi for x in range(-200, 200))
    return (f"How many integers x satisfy {lo} < {a}x + {b} ≤ {hi}?", f"floor(({hi}-{b})/{a})-floor(({lo}-{b})/{a})", n,
            [f"Subtract {b}: {lo - b} < {a}x ≤ {hi - b}.", f"Divide by {a}: x runs from {(lo - b) // a + 1} to {(hi - b) // a}, which gives {n} integers."], "Count = largest − smallest + 1")


def ineq_quad_count(r):
    p, q = r.randint(-8, 3), r.randint(4, 15)
    b, c = -(p + q), p * q
    _need(b != 0 and c != 0 and abs(b) != 1)
    n = sum((x - p) * (x - q) < 0 for x in range(-60, 60))
    return (f"How many integers satisfy x² {'+' if b > 0 else '−'} {abs(b)}x {'+' if c > 0 else '−'} {abs(c)} < 0?", f"sqrt(({b})**2-4*({c}))-1", n,
            [f"Factorise: (x − {q})(x {'+' if p <= 0 else '−'} {abs(p)}) < 0.", f"The product is negative strictly between the roots {p} and {q}.", f"The integers from {p + 1} to {q - 1} number {n}."],
            "(x − p)(x − q) < 0 between the roots")


def ineq_max_product(r):
    a, b, k = r.choice([1, 2, 3, 4]), r.choice([1, 2, 3, 5]), r.randint(2, 9)
    _need(a != b)
    s = 2 * a * b * k
    v = b * k * a * k
    return (f"Positive numbers x and y satisfy {a if a > 1 else ''}x + {b if b > 1 else ''}y = {s}. What is the greatest possible value of xy?", f"({s}/2)**2/({a}*{b})", v,
            [f"The product of {a}x and {b}y is greatest when the two are equal.", f"So {a}x = {b}y = {s // 2}, giving x = {b * k} and y = {a * k}.", f"xy = {b * k} × {a * k} = {v}."],
            "For a fixed sum, the product is greatest when the parts are equal")


def func_inverse(r):
    a, b, x = r.randint(2, 9), r.randint(1, 20), r.randint(2, 15)
    return (f"If f(x) = {a}x − {b} and f(k) = {a * x - b}, what is the value of k?", f"({a * x - b}+{b})/{a}", x,
            [f"{a}k − {b} = {a * x - b}, so {a}k = {a * x}.", f"k = {x}."], "Undo the steps of f in reverse order")


def func_iterate(r):
    a, b, x = r.choice([2, 3]), r.randint(1, 7), r.randint(1, 6)
    y = a * x + b
    z = a * y + b
    w = a * z + b
    return (f"Let f(x) = {a}x + {b}. What is the value of f(f(f({x})))?", f"{a}**3*{x}+{b}*({a}**2+{a}+1)", w,
            [f"f({x}) = {a} × {x} + {b} = {y}.", f"f({y}) = {a} × {y} + {b} = {z}.", f"f({z}) = {a} × {z} + {b} = {w}."], "Work from the innermost function outwards")


# ---------------------------------------------------------------- logarithms, progressions, indices

def log_given(r):
    p, q, m, n = r.randint(2, 6), r.randint(2, 6), r.randint(2, 4), r.randint(2, 3)
    _need(p != q)
    return (f"If log_a(x) = {p} and log_a(y) = {q}, what is the value of log_a(x^{m} · y^{n})?", f"{m}*{p}+{n}*{q}", m * p + n * q,
            [f"log_a(x^{m} · y^{n}) = {m} log_a(x) + {n} log_a(y).", f"= {m} × {p} + {n} × {q} = {m * p + n * q}."], "log(xᵐyⁿ) = m log x + n log y")


def log_chain(r):
    b, k = r.choice([2, 3, 5]), r.randint(2, 6)
    c, d = r.choice([6, 7, 10, 11]), r.choice([13, 14, 17])
    return (f"What is the value of log_{b}({c}) × log_{c}({d}) × log_{d}({b ** k})?", f"log({c},{b})*log({d},{c})*log({b ** k},{d})".replace(f"log({c},{b})", f"(log({c})/log({b}))").replace(f"log({d},{c})", f"(log({d})/log({c}))").replace(f"log({b ** k},{d})", f"(log({b ** k})/log({d}))"), k,
            [f"Change every log to one base: (log {c}/log {b}) × (log {d}/log {c}) × (log {b ** k}/log {d}).", f"The middle terms cancel, leaving log {b ** k}/log {b}, which is log_{b}({b ** k}).",
             f"Since {b}^{k} = {b ** k}, the value is {k}."], "log_a b × log_b c = log_a c")


def log_nested(r):
    b, k = r.choice([2, 3, 4, 5, 10]), r.choice([2, 3])
    return (f"If log_{b}(log_{b}(x)) = {k}, then x = {b}^n. What is the value of n?", f"{b}**{k}", b ** k,
            [f"Undo the outer log: log_{b}(x) = {b}^{k} = {b ** k}.", f"Undo the inner log: x = {b}^{b ** k}, so n = {b ** k}."], "log_b(y) = k means y = bᵏ")


def prog_sum_range(r):
    d, lo, hi = r.choice([3, 4, 6, 7, 8, 9]), r.randint(10, 100), r.randint(150, 400)
    xs = [x for x in range(lo, hi + 1) if x % d == 0]
    s = sum(xs)
    return (f"What is the sum of all multiples of {d} from {lo} to {hi}?", f"({hi}//{d}-({lo}-1)//{d})*({xs[0]}+{xs[-1]})/2".replace(f"{hi}//{d}", f"floor({hi}/{d})").replace(f"({lo}-1)//{d}", f"floor(({lo}-1)/{d})"), s,
            [f"The first multiple is {xs[0]} and the last is {xs[-1]}.", f"There are ({xs[-1]} − {xs[0]})/{d} + 1 = {len(xs)} terms.", f"Sum = {len(xs)} × ({xs[0]} + {xs[-1]})/2 = {s}."], "Sum = n(first + last)/2")


def prog_gp_term(r):
    a, q, n = r.randint(1, 6), r.choice([2, 3]), r.randint(5, 8)
    v = a * q ** (n - 1)
    return (f"In a geometric progression the first term is {a} and the second term is {a * q}. What is the {n}th term?", f"{a}*({a * q}/{a})**{n - 1}", v,
            [f"The common ratio is {a * q}/{a} = {q}.", f"Term {n} = {a} × {q}^{n - 1} = {v}."], "Tₙ = a·rⁿ⁻¹")


def ind_same_base(r):
    b, m, n = r.choice([2, 3, 5]), r.randint(2, 3), r.randint(2, 6)
    c = m * n
    return (f"If {b ** m}^x = {b}^{c}, what is the value of x?", f"{c}/{m}", n, [f"{b ** m} = {b}^{m}, so {b}^({m}x) = {b}^{c}.", f"{m}x = {c}, so x = {n}."], "(aᵐ)ⁿ = aᵐⁿ")


def ind_product(r):
    p, q, s = r.randint(2, 6), r.randint(1, 5), r.randint(1, 5)
    _need(p + 2 * q > s)
    return (f"If 2^{p} × 4^{q} ÷ 2^{s} = 2^x, what is the value of x?", f"{p}+2*{q}-{s}", p + 2 * q - s,
            [f"4^{q} = 2^{2 * q}.", f"x = {p} + {2 * q} − {s} = {p + 2 * q - s}."], "Add indices to multiply, subtract to divide")


def ind_equal_powers(r):
    a, b = r.choice([(2, 3), (2, 5), (3, 5), (3, 4), (4, 5)])
    k = r.randint(2, 9)
    return (f"If {a}^x = {b}^y = {a * b}^z and x and y are positive, what is the value of {k}z(1/x + 1/y)?", f"{k}*(log({a})+log({b}))/log({a * b})", k,
            [f"Let the common value be t. Then {a} = t^(1/x), {b} = t^(1/y) and {a * b} = t^(1/z).", f"Since {a} × {b} = {a * b}, t^(1/x + 1/y) = t^(1/z).", f"So 1/x + 1/y = 1/z, and the expression equals {k}."],
            "Equal powers: write each base as a power of the common value")


# ---------------------------------------------------------------- lines, triangles, circles, polygons

def tsd_two_parts(r):
    t, v = r.randint(4, 9), r.choice([40, 45, 50, 60, 65, 70, 75, 80])
    a = r.randrange(v, v * t - v, 5)
    return (f"A bus covers {a} km before a stop and {v * t - a} km after it, travelling for {t} hours in all. What is its average speed (in km/h)?",
            f"({a}+{v * t - a})/{t}", v, [f"Total distance = {a} + {v * t - a} = {v * t} km.", f"Average speed = {v * t}/{t} = {v} km/h."],
            "Average speed = total distance ÷ total time")


def pnc_handshakes(r):
    n = r.randint(6, 30)
    v = n * (n - 1) // 2
    return (f"Everyone at a meeting shook hands once with everyone else, and there were {v} handshakes. How many people were at the meeting?", f"(1+sqrt(1+8*{v}))/2", n,
            [f"With n people there are n(n − 1)/2 handshakes.", f"n(n − 1) = {2 * v} = {n} × {n - 1}.", f"So n = {n}."], "Handshakes = n(n − 1)/2")


def pnc_menu(r):
    a, b, c = r.randint(2, 9), r.randint(2, 9), r.randint(2, 9)
    return (f"A menu offers {a} starters, {b} main courses and {c} desserts. How many different meals of one of each are possible?", f"{a}*{b}*{c}", a * b * c,
            [f"Each course is chosen independently: {a} × {b} × {c} = {a * b * c}."], "Multiply the number of choices")


def pnc_codes(r):
    a, b, m = r.randint(3, 9), r.randint(3, 9), r.randint(2, 3)
    return (f"A code has {m} different letters taken from a list of {a}, followed by one digit taken from a list of {b}. The order of the letters matters. How many codes are possible?",
            f"factorial({a})/factorial({a}-{m})*{b}", math.perm(a, m) * b, [f"The letters can be placed in {' × '.join(str(a - i) for i in range(m))} = {math.perm(a, m)} ways.",
            f"The digit can be chosen in {b} ways.", f"Total = {math.perm(a, m)} × {b} = {math.perm(a, m) * b}."], "Multiply the choices for each position")


def line_supplement(r):
    a, b = r.randint(1, 17), r.randint(1, 19)
    _need(a != b and math.gcd(a, b) == 1 and 180 % (a + b) == 0)
    v = _whole(F(180 * max(a, b), a + b))
    return (f"Two angles on a straight line are in the ratio {a} : {b}. How large is the bigger angle (in degrees)?", f"180*{max(a, b)}/({a}+{b})", v,
            [f"The angles add up to 180°, so one part is 180/{a + b} = {180 // (a + b)}°.", f"The bigger angle = {max(a, b)} × {180 // (a + b)} = {v}°."], "Angles on a line add up to 180°")


def line_complement(r):
    x, k = r.randint(10, 80), r.randint(2, 5)
    s, c = 180 - x, 90 - x
    d = s - k * c
    _need(0 < d < 120)
    return (f"The supplement of an angle is {d}° more than {k} times its complement. What is the angle (in degrees)?", f"({k}*90+{d}-180)/({k}-1)", x,
            ["Let the angle be x. Its supplement is 180 − x and its complement is 90 − x.", f"180 − x = {k}(90 − x) + {d}.", f"So {k - 1}x = {k * 90 + d - 180}, and x = {x}°."], "Supplement = 180 − x, complement = 90 − x")


def line_parallel(r):
    m, k, x = r.randint(2, 6), r.randint(2, 40), r.randint(12, 30)
    n = r.randint(1, 6)
    c = 180 - (m + n) * x - k
    _need(m != n and c > 0)
    return (f"Two parallel lines are cut by a transversal. The interior angles on the same side are ({m}x + {k})° and ({n}x + {c})°. What is x?", f"(180-{k}-{c})/({m}+{n})", x,
            ["Interior angles on the same side of a transversal add up to 180°.", f"{m}x + {k} + {n}x + {c} = 180, so {m + n}x = {180 - k - c}.", f"x = {x}."], "Co-interior angles add up to 180°")


def line_intersections(r):
    n, p = r.randint(7, 15), r.randint(2, 5)
    v = math.comb(n, 2) - math.comb(p, 2)
    return (f"{n} straight lines are drawn in a plane. Exactly {p} of them are parallel to each other, no other two are parallel, and no three lines meet at a point. In how many points do the lines intersect?",
            f"binomial({n},2)-binomial({p},2)", v, [f"{n} lines in general position would meet in C({n}, 2) = {math.comb(n, 2)} points.", f"The {p} parallel lines lose C({p}, 2) = {math.comb(p, 2)} of these.",
            f"So there are {v} points."], "Points = C(n, 2) − C(parallel, 2)")


def tri_third_side(r):
    a, b = r.randint(5, 20), r.randint(5, 20)
    n = sum(abs(a - b) < c < a + b for c in range(1, 60))
    _need(a != b)
    return (f"Two sides of a triangle are {a} cm and {b} cm. How many whole-number lengths (in cm) are possible for the third side?", f"({a}+{b})-Abs({a}-{b})-1", n,
            [f"The third side is more than {abs(a - b)} and less than {a + b}.", f"The whole numbers from {abs(a - b) + 1} to {a + b - 1} number {n}."], "|a − b| < c < a + b")


def tri_heron(r):
    a, b, c, area = r.choice([(13, 14, 15, 84), (10, 13, 13, 60), (10, 17, 21, 84), (9, 10, 17, 36), (7, 15, 20, 42), (13, 20, 21, 126), (17, 25, 28, 210)])
    k = r.choice([1, 2, 3])
    a, b, c, area = a * k, b * k, c * k, area * k * k
    s = (a + b + c) // 2
    h = F(2 * area, c)
    _need(h.denominator == 1)
    return (f"The sides of a triangle are {a} cm, {b} cm and {c} cm. What is the length (in cm) of the altitude to the longest side?", f"2*sqrt({s}*({s}-{a})*({s}-{b})*({s}-{c}))/{c}", h,
            [f"Semi-perimeter s = ({a} + {b} + {c})/2 = {s}.", f"By Heron's formula, area = √({s} × {s - a} × {s - b} × {s - c}) = {area}.", f"Altitude = 2 × {area}/{c} = {h} cm."], "Area = √(s(s−a)(s−b)(s−c))")


def circ_tangent(r):
    a, b, c = r.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17), (7, 24, 25), (20, 21, 29)])
    if r.random() < 0.5:
        a, b = b, a
    k = r.randint(1, 8)
    return (f"A point is {c * k} cm from the centre of a circle of radius {a * k} cm. How long is a tangent from that point to the circle (in cm)?", f"sqrt({c * k}**2-{a * k}**2)", b * k,
            ["The radius to the point of contact is perpendicular to the tangent.", f"Tangent = √({c * k}² − {a * k}²) = {b * k} cm."], "Tangent² = distance² − radius²")


def circ_common_tangent(r):
    a, b, c = r.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17), (7, 24, 25)])
    r2 = r.randint(1, 9)
    r1 = r2 + a
    _need(r1 + r2 < c)
    return (f"Two circles have radii {r1} cm and {r2} cm, and their centres are {c} cm apart. How long is a direct common tangent (in cm)?", f"sqrt({c}**2-({r1}-{r2})**2)", b,
            ["The radii to the tangent are parallel, so a right triangle has the line of centres as its hypotenuse.", f"One leg is the difference of the radii: {r1} − {r2} = {a}.", f"Tangent = √({c}² − {a}²) = {b} cm."],
            "Direct tangent² = d² − (R − r)²")


def poly_sides(r):
    n = r.randint(5, 20)
    return (f"The interior angles of a polygon add up to {180 * (n - 2)}°. How many sides does it have?", f"{180 * (n - 2)}/180+2", n, [f"(n − 2) × 180 = {180 * (n - 2)}, so n − 2 = {n - 2}.", f"n = {n}."], "Angle sum = (n − 2) × 180°")


def poly_trapezium(r):
    p, q, h = r.randint(5, 20), r.randint(8, 30), r.randint(4, 16)
    _need(p < q and (p + q) * h % 2 == 0)
    return (f"A trapezium has parallel sides {p} cm and {q} cm and an area of {(p + q) * h // 2} cm². What is the distance between the parallel sides (in cm)?", f"2*{(p + q) * h // 2}/({p}+{q})", h,
            [f"½ × ({p} + {q}) × h = {(p + q) * h // 2}.", f"h = {(p + q) * h}/{p + q} = {h} cm."], "Area = ½ × (sum of parallel sides) × height")


def poly_hex_path(r):
    l, b, w = r.randint(20, 60), r.randint(12, 40), r.randint(1, 4)
    _need(l > b)
    v = (l + 2 * w) * (b + 2 * w) - l * b
    return (f"A rectangular lawn measures {l} m by {b} m. A path {w} m wide runs all around it on the outside. What is the area of the path (in m²)?", f"2*{w}*({l}+{b}+2*{w})", v,
            [f"The outer rectangle is {l + 2 * w} m by {b + 2 * w} m.", f"Its area is {(l + 2 * w) * (b + 2 * w)} m² and the lawn's area is {l * b} m².", f"Path = {(l + 2 * w) * (b + 2 * w)} − {l * b} = {v} m²."], "Path = outer area − inner area")


# ---------------------------------------------------------------- coordinates, solids, heights

def coord_mid(r):
    x1, y1, mx, my = r.randint(-9, 9), r.randint(-9, 9), r.randint(-6, 6), r.randint(-6, 6)
    x2, y2 = 2 * mx - x1, 2 * my - y1
    _need((x1, y1) != (x2, y2))
    return (f"The midpoint of AB is ({mx}, {my}) and A is ({x1}, {y1}). What is the sum of the coordinates of B?", f"2*({mx})-({x1})+2*({my})-({y1})", x2 + y2,
            [f"B = (2 × {mx} − ({x1}), 2 × {my} − ({y1})) = ({x2}, {y2}).", f"Sum = {x2 + y2}."], "Midpoint = average of the end points")


def coord_area(r):
    x1, y1, x2, y2, x3, y3 = (r.randint(-6, 9) for _ in range(6))
    d = abs(x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    _need(d >= 6 and d % 2 == 0)
    return (f"What is the area (in square units) of the triangle with vertices ({x1}, {y1}), ({x2}, {y2}) and ({x3}, {y3})?",
            f"Abs(({x2 - x1})*({y3 - y1})-({x3 - x1})*({y2 - y1}))/2", d // 2,
            ["Use area = ½|x₁(y₂ − y₃) + x₂(y₃ − y₁) + x₃(y₁ − y₂)|.", f"The three products are {x1 * (y2 - y3)}, {x2 * (y3 - y1)} and {x3 * (y1 - y2)}, and their sum has absolute value {d}.", f"Area = {d}/2 = {d // 2}."],
            "Area = ½|x₁(y₂ − y₃) + x₂(y₃ − y₁) + x₃(y₁ − y₂)|")


def coord_intercepts(r):
    p, q = r.randint(2, 12), r.randint(2, 12)
    _need(p != q and p * q % 2 == 0)
    g = math.gcd(p, q)
    a, b, c = q // g, p // g, p * q // g
    return (f"What area (in square units) does the line {a}x + {b}y = {c} cut off with the coordinate axes?", f"({c}/{a})*({c}/{b})/2", p * q // 2,
            [f"At y = 0, x = {c}/{a} = {p}.", f"At x = 0, y = {c}/{b} = {q}.", f"Area = ½ × {p} × {q} = {p * q // 2}."], "Area = ½ × x-intercept × y-intercept")


def mens_wire(r):
    s = r.randint(3, 12)
    k = r.choice([2, 3])
    return (f"The edge of a cube is increased from {s} cm to {k * s} cm. By how many cm³ does its volume increase?", f"{k * s}**3-{s}**3", (k * s) ** 3 - s ** 3,
            [f"Volumes: {s}³ = {s ** 3} and {k * s}³ = {(k * s) ** 3}.", f"Increase = {(k * s) ** 3 - s ** 3} cm³."], "Volume of a cube = edge³")


def mens_diagonal(r):
    a, b, c, d = r.choice([(1, 2, 2, 3), (2, 3, 6, 7), (1, 4, 8, 9), (4, 4, 7, 9), (2, 6, 9, 11), (6, 6, 7, 11), (3, 4, 12, 13)])
    k = r.randint(1, 5)
    l, w, h, t = a * k, b * k, c * k, d * k
    sa = 2 * (l * w + w * h + h * l)
    return (f"The edges of a box add up to {4 * (l + w + h)} cm and its longest diagonal is {t} cm. What is its total surface area (in cm²)?", f"({4 * (l + w + h)}/4)**2-{t}**2", sa,
            [f"l + w + h = {4 * (l + w + h)}/4 = {l + w + h}.", f"l² + w² + h² = {t}² = {t * t}.", f"2(lw + wh + hl) = {l + w + h}² − {t * t} = {sa} cm²."], "(l + w + h)² = l² + w² + h² + surface area")


def trig_ladder(r):
    a, b, c = r.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17), (7, 24, 25)])
    k = r.randint(1, 3)
    return (f"A ladder {c * k} m long leans against a wall with its foot {a * k} m from the wall. How high up the wall does it reach (in m)?", f"sqrt({c * k}**2-{a * k}**2)", b * k,
            ["The ladder is the hypotenuse of a right triangle.", f"Height = √({c * k}² − {a * k}²) = {b * k} m."], "Pythagoras' theorem")


def trig_shadow(r):
    h, k = r.randint(2, 6), r.randint(2, 9)
    p = r.choice([3, 4, 5])
    return (f"At the same time of day, a {h} m pole casts a shadow of {p} m and a tower casts a shadow of {p * k} m. How tall is the tower (in m)?", f"{h}*{p * k}/{p}", h * k,
            [f"The sun's angle is the same, so height ÷ shadow = {h}/{p} for both.", f"Tower = {h}/{p} × {p * k} = {h * k} m."], "Similar triangles: height ∝ shadow")


def trig_double(r):
    d = r.randint(3, 40) * 2
    return (f"The angle of elevation of the top of a tower is 30° from a point A. After walking {d} m straight towards the tower, the angle is 60°. How far from the foot of the tower is the walker now (in m)?", f"{d}/(sqrt(3)*sqrt(3)-1)", d // 2,
            [f"Let the remaining distance be x. From the second point the height is x√3.", f"From A the height is (x + {d})/√3.", f"x√3 = (x + {d})/√3 gives 3x = x + {d}, so x = {d // 2} m."], "tan 60° = √3 and tan 30° = 1/√3")


# ---------------------------------------------------------------- numbers

def div_sum_mult(r):
    a, x, y = r.choice([7, 9, 11, 13]), r.randint(2, 6), r.randint(2, 6)
    p, q = r.randint(1, a - 1), r.randint(1, a - 1)
    _need(p != q)
    v = (x * p + y * q) % a
    return (f"When divided by {a}, the numbers m and n leave remainders {p} and {q}. What is the remainder when {x}m + {y}n is divided by {a}?", f"Mod({x}*{p}+{y}*{q},{a})", v,
            [f"Replace m and n by their remainders: {x} × {p} + {y} × {q} = {x * p + y * q}.", f"{x * p + y * q} leaves remainder {v} on division by {a}."], "Remainders can be added and multiplied")


def div_missing(r):
    d = r.choice([9, 11])
    digits = [r.randint(1, 9) for _ in range(5)]
    i = r.randint(1, 3)
    vals = [k for k in range(10) if int("".join(str(k if j == i else x) for j, x in enumerate(digits))) % d == 0]
    _need(len(vals) == 1)
    v = vals[0]
    s = "".join("k" if j == i else str(x) for j, x in enumerate(digits))
    if d == 9:
        rest = sum(x for j, x in enumerate(digits) if j != i)
        return (f"The five-digit number {s} is divisible by 9. What is the digit k?", f"9*ceiling({rest}/9)-{rest}", v,
                [f"The digits other than k add up to {rest}.", f"{rest} + k must be a multiple of 9, so k = {v}."], "Divisible by 9 when the digit sum is")
    odd = sum(x for j, x in enumerate(digits) if j % 2 == 0 and j != i)
    even = sum(x for j, x in enumerate(digits) if j % 2 == 1 and j != i)
    diff = even - odd if i % 2 == 0 else odd - even
    return (f"The five-digit number {s} is divisible by 11. What is the digit k?", f"Mod({diff},11)", v,
            [f"Leaving out k, the alternate digits add up to {odd} and {even}.", f"With k in place, the two sums must differ by 0 or 11, so k = {v}."], "Divisible by 11 when the alternating digit sum is")


def hcf_tiles(r):
    g, a, b = r.randint(4, 30) * 5, r.randint(2, 9), r.randint(2, 11)
    _need(math.gcd(a, b) == 1 and a != b)
    return (f"A floor measures {a * g} cm by {b * g} cm. It is to be covered exactly with equal square tiles that are as large as possible. How many tiles are needed?", f"{a * g}*{b * g}/gcd({a * g},{b * g})**2", a * b,
            [f"The largest tile has side HCF({a * g}, {b * g}) = {g} cm.", f"Along the sides there are {a} and {b} tiles.", f"Total = {a} × {b} = {a * b}."], "Largest square tile: side = HCF")


def hcf_product(r):
    h, a, b = r.randint(2, 15), r.randint(2, 11), r.randint(2, 11)
    _need(math.gcd(a, b) == 1 and a != b)
    return (f"The HCF of two numbers is {h} and their LCM is {h * a * b}. One of the numbers is {h * a}. What is the other?", f"{h}*{h * a * b}/{h * a}", h * b,
            [f"Product of the numbers = HCF × LCM = {h * h * a * b}.", f"Other number = {h * h * a * b}/{h * a} = {h * b}."], "HCF × LCM = product of the two numbers")


def fact_odd(r):
    a, b, c = r.randint(2, 6), r.randint(1, 4), r.randint(1, 3)
    n = 2 ** a * 3 ** b * 5 ** c
    v = sum(n % d == 0 for d in range(1, n + 1, 2)) if n < 200000 else (b + 1) * (c + 1)
    return (f"How many odd factors does 2^{a} × 3^{b} × 5^{c} have?", f"({b}+1)*({c}+1)", v, ["An odd factor uses no 2s.", f"Choices for the powers of 3 and 5: ({b} + 1) × ({c} + 1) = {v}."], "Leave out the power of 2")


def fact_sum(r):
    a, b = r.randint(2, 5), r.randint(1, 3)
    n = 2 ** a * 3 ** b
    v = sum(d for d in range(1, n + 1) if n % d == 0)
    return (f"What is the sum of all the positive factors of {n}?", f"(2**{a + 1}-1)*(3**{b + 1}-1)/2", v,
            [f"{n} = 2^{a} × 3^{b}.", f"Powers of 2 add up to {2 ** (a + 1) - 1} and powers of 3 add up to {(3 ** (b + 1) - 1) // 2}.", f"Sum of factors = {2 ** (a + 1) - 1} × {(3 ** (b + 1) - 1) // 2} = {v}."],
            "Sum of factors = product of the sums of prime powers")


def dig_count(r):
    n = r.randint(105, 480)
    v = sum(len(str(i)) for i in range(1, n + 1))
    return (f"The pages of a book are numbered from 1 to {n}. How many digits are printed in all?", f"9+2*90+3*({n}-99)", v,
            ["Pages 1 to 9 use 9 digits and pages 10 to 99 use 180.", f"Pages 100 to {n} use 3 × {n - 99} = {3 * (n - 99)} digits.", f"Total = 9 + 180 + {3 * (n - 99)} = {v}."], "Count by number of digits")


def dig_book(r):
    n = r.randint(110, 450)
    t = 189 + 3 * (n - 99)
    return (f"Numbering the pages of a book from 1 onwards took {t} digits. How many pages does the book have?", f"({t}-189)/3+99", n,
            ["The first 99 pages use 9 + 180 = 189 digits.", f"The remaining {t} − 189 = {t - 189} digits number {(t - 189) // 3} three-digit pages.", f"Pages = 99 + {(t - 189) // 3} = {n}."], "Work back from the digit count")


def dig_sum_unit(r):
    a, b, m, n = r.choice([2, 3, 7, 8]), r.choice([4, 9, 6, 5]), r.randint(21, 99), r.randint(21, 99)
    v = (pow(a, m, 10) + pow(b, n, 10)) % 10
    return (f"What is the unit digit of {a}^{m} + {b}^{n}?", f"Mod({a}**{m}+{b}**{n},10)", v,
            [f"Unit digits of powers of {a} repeat every 4, and {m} leaves remainder {m % 4} on division by 4, so {a}^{m} ends in {pow(a, m, 10)}.", f"{b}^{n} ends in {pow(b, n, 10)}.",
             f"The sum ends in the unit digit of {pow(a, m, 10)} + {pow(b, n, 10)} = {pow(a, m, 10) + pow(b, n, 10)}, which is {v}."], "Unit digits of powers repeat in cycles")


def dig_reverse(r):
    k = r.randint(2, 8)
    v = sum(1 for n in range(10, 100) if n - int(str(n)[::-1]) == 9 * k)
    return (f"How many two-digit numbers become smaller by {9 * k} when their digits are reversed? (A number such as 40 becomes 04, that is 4.)", f"10-{k}", v,
            [f"Reversing changes the number by 9 × (tens − units), so tens − units = {k}.", f"The units digit can be 0 to {9 - k}, which gives {v} numbers."], "(10t + u) − (10u + t) = 9(t − u)")


def base_to_ten(r):
    b, d = r.choice([5, 6, 7, 8]), None
    x, y, z = r.randint(1, b - 1), r.randint(0, b - 1), r.randint(0, b - 1)
    v = x * b * b + y * b + z
    return (f"What is the decimal (base 10) value of the base-{b} number {x}{y}{z}?", f"{x}*{b}**2+{y}*{b}+{z}", int(f"{x}{y}{z}", b), [f"Place values in base {b} are {b * b}, {b} and 1.", f"{x} × {b * b} + {y} × {b} + {z} = {v}."],
            "Multiply each digit by its place value")


def base_add(r):
    b = r.choice([5, 6, 7, 8])
    m, n = r.randint(b, b * b - 1), r.randint(b, b * b - 1)

    def w(k):
        return (w(k // b) if k >= b else "") + str(k % b)
    s = w(m + n)
    return (f"The base-{b} numbers {w(m)} and {w(n)} are added. What is the sum, written in base {b}?",
            "+".join(f"10**{i}*Mod(floor({m + n}/{b}**{i}),{b})" for i in range(len(s))), int(s),
            [f"In decimal, {w(m)} is {m} and {w(n)} is {n}.", f"Their sum is {m + n}.", f"{m + n} in base {b} is {s}."], "Convert, add, convert back")


def base_digits(r):
    b, n = r.choice([2, 3, 4, 5]), r.randint(100, 3000)
    k, m = 0, n
    while m:
        k, m = k + 1, m // b
    return (f"How many digits does the decimal number {n} have when it is written in base {b}?", f"floor(log({n})/log({b}))+1", k,
            [f"{b}^{k - 1} = {b ** (k - 1)} is not more than {n}, and {b}^{k} = {b ** k} is more.", f"So the number needs {k} digits."], "bᵏ⁻¹ ≤ N < bᵏ means k digits")


def base_repeated(r):
    b, n = r.choice([6, 7, 8, 9]), r.randint(60, 480)
    k, s = n, ""
    while k:
        s, k = str(k % b) + s, k // b
    v = sum(map(int, s))
    return (f"The decimal number {n} is written in base {b}. What is the sum of its digits in that base?", "+".join(f"Mod(floor({n}/{b}**{i}),{b})" for i in range(len(s))), v,
            [f"Divide by {b} again and again and note the remainders.", f"This gives {n} = {s} in base {b}.", f"Digit sum = {' + '.join(s)} = {v}."], "Repeated division gives the digits from right to left")


def prop_consecutive(r):
    n, a = r.choice([3, 5, 7]), r.randint(5, 60)
    s = sum(range(a, a + n))
    return (f"The sum of {n} consecutive integers is {s}. What is the largest of them?", f"{s}/{n}+({n}-1)/2", a + n - 1, [f"The middle integer is {s}/{n} = {s // n}.", f"The largest is {s // n} + {n // 2} = {a + n - 1}."],
            "Middle term = sum ÷ number of terms")


def prop_sum_squares(r):
    x, y = r.randint(3, 25), r.randint(2, 20)
    _need(x > y)
    return (f"Two numbers have a sum of {x + y} and a product of {x * y}. What is the sum of their squares?", f"{x + y}**2-2*{x * y}", x * x + y * y,
            [f"x² + y² = (x + y)² − 2xy.", f"= {(x + y) ** 2} − {2 * x * y} = {x * x + y * y}."], "x² + y² = (x + y)² − 2xy")


def prop_count_neither(r):
    n, a, b = r.choice([200, 300, 500, 600, 1000]), r.choice([2, 3, 4]), r.choice([5, 7, 9])
    _need(math.gcd(a, b) == 1)
    v = sum(1 for i in range(1, n + 1) if i % a and i % b)
    return (f"How many integers from 1 to {n} are divisible by neither {a} nor {b}?", f"{n}-floor({n}/{a})-floor({n}/{b})+floor({n}/{a * b})", v,
            [f"Multiples of {a}: {n // a}. Multiples of {b}: {n // b}. Multiples of both: {n // (a * b)}.", f"Divisible by at least one: {n // a} + {n // b} − {n // (a * b)} = {n // a + n // b - n // (a * b)}.",
             f"Neither: {n} − {n // a + n // b - n // (a * b)} = {v}."], "Inclusion–exclusion")


def prop_factor_equation(r):
    n = r.choice([12, 18, 20, 24, 28, 30, 36, 40, 42, 45, 48, 60])
    a, b = r.randint(1, 5), r.randint(1, 5)
    v = sum(1 for d in range(1, n + 1) if n % d == 0)
    return (f"How many ordered pairs of integers (x, y) with x > {a} and y > {b} satisfy (x − {a})(y − {b}) = {n}?", "*".join(f"({e}+1)" for e in _exponents(n)), v,
            [f"x − {a} and y − {b} are positive integers whose product is {n}.", f"Each positive factor of {n} gives one value of x − {a}.", f"{n} has {v} factors, so there are {v} pairs."], "Ordered pairs = number of factors")


def _exponents(n: int) -> list[int]:
    out, p = [], 2
    while n > 1:
        e = 0
        while n % p == 0:
            n, e = n // p, e + 1
        if e:
            out.append(e)
        p += 1
    return out


# ---------------------------------------------------------------- probability, sets

def _frac(v) -> str:
    v = F(v)
    return f"{v.numerator}/{v.denominator}"


def prob_at_least(r):
    n = r.randint(3, 5)
    v = 1 - F(1, 2 ** n)
    wrong = [F(1, 2 ** n), F(n, 2 ** n), F(1, 2)]
    _need(len({v, *wrong}) == 4)
    return (f"A fair coin is tossed {n} times. What is the probability of getting at least one head?", f"1-(1/2)**{n}", v,
            [f"P(no head) = (1/2)^{n} = 1/{2 ** n}.", f"P(at least one head) = 1 − 1/{2 ** n} = {_frac(v)}."], "P(at least one) = 1 − P(none)", {"distractors": wrong, "fmt": _frac})


def prob_multiple(r):
    n, k = r.randint(20, 60), r.randint(3, 9)
    hits = n // k
    v = F(hits, n)
    wrong = [F(1, k), F(hits + 1, n), F(hits - 1, n)]
    _need(hits >= 2 and min(abs(v - w) for w in wrong) > F(1, 80) and len({v, *wrong}) == 4)
    return (f"A card is drawn at random from {n} cards numbered 1 to {n}. What is the probability that its number is a multiple of {k}?", f"floor({n}/{k})/{n}", v,
            [f"The multiples of {k} up to {n} number {hits}.", f"Probability = {hits}/{n}" + (f" = {_frac(v)}." if v.denominator != n else ".")], "Probability = favourable cases ÷ total cases",
            {"distractors": wrong, "fmt": _frac})


def dig_unit_product(r):
    a, b, c = (r.randint(12, 99) for _ in range(3))
    _need(all(x % 10 not in (0, 5) for x in (a, b, c)))
    v = a * b * c % 10
    return (f"What is the unit digit of {a} × {b} × {c}?", f"Mod({a % 10}*{b % 10}*{c % 10},10)", v,
            [f"Only the unit digits matter: {a % 10} × {b % 10} × {c % 10} = {(a % 10) * (b % 10) * (c % 10)}.", f"The unit digit is {v}."], "Unit digit of a product = unit digit of the product of unit digits")


def line_clock(r):
    h, m = r.randint(1, 12), r.choice([0, 10, 20, 30, 40, 50])
    x = abs(60 * (h % 12) - 11 * m)
    v = F(min(x, 720 - x), 2)
    _need(v.denominator == 1 and v > 0)
    return (f"What is the smaller angle (in degrees) between the hands of a clock at {h}:{m:02d}?", f"Min(Abs(30*{h % 12}-11*{m}/2),360-Abs(30*{h % 12}-11*{m}/2))", v,
            [f"The hour hand is at 30 × {h % 12} + {m}/2 = {_s(F(60 * (h % 12) + m, 2))}° from 12.", f"The minute hand is at 6 × {m} = {6 * m}°.", f"The smaller angle between them is {v}°."], "Angle = |30h − 5.5m|")


def _s(v) -> str:
    return str(v.numerator) if v.denominator == 1 else f"{float(v):g}"


def prob_solve(r):
    a, b, c = r.sample([2, 3, 4, 5, 6], 3)
    none = F(a - 1, a) * F(b - 1, b) * F(c - 1, c)
    v = 1 - none
    wrong = [none, F(1, a * b * c), F(1, a) * F(1, b) + F(1, c)]
    _need(len({v, *wrong}) == 4 and all(0 < w < 1 for w in wrong))
    return (f"Three students try a problem independently. Their chances of solving it are 1/{a}, 1/{b} and 1/{c}. What is the probability that the problem is solved?", f"1-(1-1/{a})*(1-1/{b})*(1-1/{c})", v,
            [f"The chances of failing are {a - 1}/{a}, {b - 1}/{b} and {c - 1}/{c}.", f"P(nobody solves it) = {_frac(none)}.", f"P(solved) = 1 − {_frac(none)} = {_frac(v)}."], "P(at least one) = 1 − P(none)", {"distractors": wrong, "fmt": _frac})


def sets_only_one(r):
    a, b, both = r.randint(25, 60), r.randint(20, 55), r.randint(5, 18)
    v = a + b - 2 * both
    return (f"In a club, {a} members play chess, {b} play carrom and {both} play both. How many members play exactly one of the two games?", f"{a}+{b}-2*{both}", v,
            [f"Only chess: {a} − {both} = {a - both}; only carrom: {b} − {both} = {b - both}.", f"Exactly one: {a - both} + {b - both} = {v}."], "Exactly one = A + B − 2(A ∩ B)")


def sets_percent(r):
    a, b, none = r.choice([60, 65, 70, 75, 80]), r.choice([40, 45, 50, 55]), r.choice([5, 10, 15])
    both = a + b + none - 100
    k = r.randint(2, 12)
    _need(5 <= both < b)
    n = 20 * k
    v = _whole(F(both * n, 100))
    return (f"In a town survey {a}% of the families own a car, {b}% own a scooter and {none}% own neither. If {v} families own both, how many families were surveyed?", f"100*{v}/({a}+{b}+{none}-100)", n,
            [f"Families owning at least one: 100 − {none} = {100 - none}%.", f"Families owning both: {a} + {b} − {100 - none} = {both}%.", f"{both}% of the total is {v}, so the total is {n}."], "A ∩ B = A + B − (A ∪ B)")


# topic, concept id, name, tested skill, level, function
ROWS = [
    ("QA.ARITH.AVERAGE", "AVG.REMOVE", "Average after removing a member", "find a member from two totals", "easy", avg_removed),
    ("QA.ARITH.AVERAGE", "AVG.WRONGENTRY", "Correcting a wrongly read value", "adjust the total for an error", "medium", avg_wrong_entry),
    ("QA.ALG.LINEAR", "LIN.SUMDIFF", "Sum and difference of two numbers", "add and subtract equations", "easy", lin_sum_diff),
    ("QA.ALG.LINEAR", "LIN.DIGITS", "Two-digit number and its reverse", "form equations from place value", "medium", lin_digits),
    ("QA.ALG.LINEAR", "LIN.COUNTING", "Heads and legs", "assume one kind, then adjust", "medium", lin_legs),
    ("QA.ALG.QUAD", "QUAD.OTHERROOT", "Finding the other root", "use the product and sum of roots", "easy", quad_other_root),
    ("QA.ALG.QUAD", "QUAD.EQUAL", "Condition for equal roots", "set the discriminant to zero", "medium", quad_equal),
    ("QA.ALG.INEQ", "INEQ.LINEAR", "Integers satisfying a linear inequality", "isolate x and count", "easy", ineq_linear_count),
    ("QA.ALG.INEQ", "INEQ.QUAD", "Quadratic inequalities", "find where a product is negative", "medium", ineq_quad_count),
    ("QA.ALG.INEQ", "INEQ.AMGM", "Greatest product for a fixed sum", "AM-GM equality condition", "medium", ineq_max_product),
    ("QA.ALG.FUNC", "FUNC.INVERSE", "Finding the input of a function", "undo a function", "easy", func_inverse),
    ("QA.ALG.FUNC", "FUNC.ITERATE", "Applying a function repeatedly", "evaluate from the inside out", "medium", func_iterate),
    ("QA.ALG.LOG", "LOG.GIVEN", "Logs of products and powers", "expand a logarithm", "easy", log_given),
    ("QA.ALG.LOG", "LOG.CHAIN", "Change of base", "cancel a chain of logs", "medium", log_chain),
    ("QA.ALG.LOG", "LOG.NESTED", "Nested logarithms", "undo logs one at a time", "easy", log_nested),
    ("QA.ALG.PROG", "PROG.RANGE", "Sum of multiples in a range", "find first, last and count", "medium", prog_sum_range),
    ("QA.ALG.PROG", "PROG.GPTERM", "A term of a geometric progression", "find the ratio, then the term", "easy", prog_gp_term),
    ("QA.ALG.INDICES", "IND.SAMEBASE", "Exponential equations", "write both sides with one base", "easy", ind_same_base),
    ("QA.ALG.INDICES", "IND.PRODUCT", "Products and quotients of powers", "add and subtract indices", "easy", ind_product),
    ("QA.ALG.INDICES", "IND.EQUALPOWERS", "Equal powers of different bases", "relate reciprocal exponents", "medium", ind_equal_powers),
    ("QA.GEOM.LINES", "LINES.RATIO", "Angles on a straight line", "divide 180° in a ratio", "easy", line_supplement),
    ("QA.GEOM.LINES", "LINES.CLOCK", "Angle between clock hands", "find each hand's position", "medium", line_clock),
    ("QA.GEOM.LINES", "LINES.COMPLEMENT", "Complement and supplement", "form an equation from angle pairs", "medium", line_complement),
    ("QA.GEOM.LINES", "LINES.PARALLEL", "Transversal of parallel lines", "co-interior angles", "medium", line_parallel),
    ("QA.GEOM.LINES", "LINES.INTERSECT", "Points of intersection of lines", "count pairs, remove parallels", "medium", line_intersections),
    ("QA.GEOM.TRI", "TRI.INEQUALITY", "Triangle inequality", "count possible sides", "easy", tri_third_side),
    ("QA.GEOM.TRI", "TRI.HERON", "Altitude from three sides", "Heron's formula, then height", "medium", tri_heron),
    ("QA.GEOM.CIRCLE", "CIRC.TANGENT", "Tangent from an external point", "right angle at the contact point", "easy", circ_tangent),
    ("QA.GEOM.CIRCLE", "CIRC.COMMON", "Common tangents", "right triangle from the radii", "medium", circ_common_tangent),
    ("QA.GEOM.POLY", "POLY.SIDES", "Sides from the angle sum", "invert the angle-sum formula", "easy", poly_sides),
    ("QA.GEOM.POLY", "POLY.TRAPEZIUM", "Height of a trapezium", "invert an area formula", "easy", poly_trapezium),
    ("QA.GEOM.POLY", "POLY.PATH", "Path around a rectangle", "difference of two areas", "medium", poly_hex_path),
    ("QA.GEOM.COORD", "COORD.MID", "Midpoint", "recover an end point", "easy", coord_mid),
    ("QA.GEOM.COORD", "COORD.AREA", "Area of a triangle from its vertices", "coordinate area formula", "medium", coord_area),
    ("QA.GEOM.COORD", "COORD.INTERCEPTS", "Triangle cut off by a line", "find both intercepts", "medium", coord_intercepts),
    ("QA.GEOM.MENS", "MENS.CUBE", "Growth of a cube", "compare two volumes", "easy", mens_wire),
    ("QA.GEOM.MENS", "MENS.DIAGONAL", "Diagonal and surface of a box", "square of a sum", "medium", mens_diagonal),
    ("QA.GEOM.TRIG", "TRIG.LADDER", "Ladder against a wall", "right triangle", "easy", trig_ladder),
    ("QA.GEOM.TRIG", "TRIG.SHADOW", "Heights from shadows", "similar triangles", "easy", trig_shadow),
    ("QA.GEOM.TRIG", "TRIG.WALK", "Walking towards a tower", "two angles of elevation", "medium", trig_double),
    ("QA.NUM.DIVIS", "DIVIS.COMBINE", "Remainder of a combination", "replace numbers by remainders", "easy", div_sum_mult),
    ("QA.NUM.DIVIS", "DIVIS.MISSING", "Missing digit", "tests for 9 and 11", "easy", div_missing),
    ("QA.NUM.HCFLCM", "HCF.TILES", "Largest square tiles", "HCF as a length", "medium", hcf_tiles),
    ("QA.NUM.HCFLCM", "HCF.OTHER", "Other number from HCF and LCM", "product rule", "easy", hcf_product),
    ("QA.NUM.FACTORS", "FACT.ODD", "Odd factors", "restrict the prime powers", "easy", fact_odd),
    ("QA.NUM.FACTORS", "FACT.SUM", "Sum of factors", "product of geometric sums", "medium", fact_sum),
    ("QA.NUM.DIGITS", "DIG.PAGES", "Digits used to number pages", "count by length", "medium", dig_count),
    ("QA.NUM.DIGITS", "DIG.PAGESBACK", "Pages from the digits used", "work backwards", "medium", dig_book),
    ("QA.NUM.DIGITS", "DIG.UNITSUM", "Unit digit of a sum of powers", "two cycles together", "medium", dig_sum_unit),
    ("QA.NUM.DIGITS", "DIG.UNITPRODUCT", "Unit digit of a product", "keep only unit digits", "easy", dig_unit_product),
    ("QA.NUM.DIGITS", "DIG.REVERSE", "Reversing two-digit numbers", "difference is a multiple of 9", "easy", dig_reverse),
    ("QA.NUM.BASES", "BASE.VALUE", "Value of a number in another base", "place values", "easy", base_to_ten),
    ("QA.NUM.BASES", "BASE.ADD", "Adding in another base", "convert, add, convert back", "medium", base_add),
    ("QA.NUM.BASES", "BASE.LENGTH", "Number of digits in a base", "compare with powers of the base", "easy", base_digits),
    ("QA.NUM.BASES", "BASE.DIGITSUM", "Digit sum in another base", "repeated division", "medium", base_repeated),
    ("QA.NUM.PROPS", "PROP.CONSECUTIVE", "Consecutive integers", "use the middle term", "easy", prop_consecutive),
    ("QA.NUM.PROPS", "PROP.SQUARES", "Sum of squares from sum and product", "algebraic identity", "easy", prop_sum_squares),
    ("QA.NUM.PROPS", "PROP.NEITHER", "Divisible by neither number", "inclusion-exclusion", "medium", prop_count_neither),
    ("QA.NUM.PROPS", "PROP.FACTORPAIRS", "Integer solutions by factor pairs", "count factor pairs", "medium", prop_factor_equation),
    ("QA.MODERN.PNC", "PNC.HANDSHAKES", "Handshakes", "work back from the number of pairs", "medium", pnc_handshakes),
    ("QA.MODERN.PNC", "PNC.MENU", "Independent choices", "multiplication principle", "easy", pnc_menu),
    ("QA.MODERN.PNC", "PNC.CODES", "Codes with an order", "multiply the choices", "medium", pnc_codes),
    ("QA.MODERN.PROB", "PROB.ATLEAST", "At least one head", "use the complement", "easy", prob_at_least),
    ("QA.MODERN.PROB", "PROB.MULTIPLE", "Picking a multiple", "count favourable cases", "easy", prob_multiple),
    ("QA.MODERN.PROB", "PROB.INDEPENDENT", "Independent attempts", "nobody succeeds, then subtract", "medium", prob_solve),
    ("QA.MODERN.SETS", "SETS.EXACTLYONE", "Members of exactly one set", "remove the overlap twice", "easy", sets_only_one),
    ("QA.MODERN.SETS", "SETS.PERCENT", "Overlap given in percentages", "find the total from the overlap", "medium", sets_percent),
]
# This concept already exists; its Easy question used to be a plain distance ÷ speed sum, the same as TSD.BASIC.
REPLACED = {"TSD.AVGSPEED": {"easy": _t("ARITH.TSD", tsd_two_parts)}}
TEMPLATES = {cid: {level: _t(topic.removeprefix("QA."), fn)} for topic, cid, _n, _s, level, fn in ROWS}
