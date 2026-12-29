"""Concept catalogue and coverage planner for the AI Practice Generator.

A *concept* is one CAT problem pattern inside a syllabus subtopic (for example, "reverse percentage" inside
QA › Arithmetic › Percentages). Before generating, the planner assigns every requested question its own
concept, so a session explores different reasoning inside the chosen chapter instead of repeating one template
with new numbers. When a topic has fewer distinct concepts than questions requested, the planner says so
rather than padding the session with near-duplicates.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from app.services import concept_templates, more_templates, taxonomy

LEVELS = ("easy", "medium", "hard")


@dataclass(frozen=True)
class Concept:
    id: str
    topic: str
    name: str
    skill: str  # the tested skill / problem-solving pattern

    @property
    def template_levels(self) -> set[str]:
        t = concept_templates.TEMPLATES.get(self.id)
        return set(t[1]) if t else set()


def _c(topic: str, rows: list[tuple[str, str, str]]) -> list[Concept]:
    return [Concept(cid, topic, name, skill) for cid, name, skill in rows]


CATALOGUE: list[Concept] = [
    *_c("QA.ARITH.PERCENT", [
        ("PCT.CHANGE", "Percentage increase and decrease", "apply a single percentage change"),
        ("PCT.SUCCESSIVE", "Successive percentage changes", "combine or invert multiplicative change factors"),
        ("PCT.REVERSE", "Reverse percentage (find the original)", "divide back through one or more change factors"),
        ("PCT.GROWTH", "Population growth and depreciation", "compound a rate over periods; solve for periods"),
        ("PCT.EXPENDITURE", "Price, consumption and expenditure", "hold a product constant while one factor changes"),
        ("PCT.COMPARISON", "Percentage comparison between quantities", "compare quantities through a common base"),
        ("PCT.ELECTION", "Votes and elections", "track successive percentage bases (list, cast, valid)"),
        ("PCT.MARKS", "Pass marks and maximum marks", "equate two expressions for the same threshold"),
        ("PCT.SAVINGS", "Income, expenditure and savings", "reason about a difference of two changing quantities"),
        ("PCT.WEIGHTED", "Percentages of sub-groups (weighted)", "weighted average of percentages; alligation"),
        ("PCT.PARTWHOLE", "Percentage of one quantity equal to another's", "convert a percentage equation to a ratio"),
    ]),
    *_c("QA.ARITH.PLD", [
        ("PLD.BASIC", "Cost price, selling price and profit", "apply a profit or loss percentage"),
        ("PLD.MARKUP", "Mark-up and discount", "chain mark-up and discount; solve for the mark-up"),
        ("PLD.FALSEWEIGHT", "False weights and dishonest dealing", "separate the quantity gain from the price gain"),
        ("PLD.TWOITEMS", "Two items at the same selling price", "combine transactions on different cost bases"),
        ("PLD.SUCCESSIVEDISC", "Successive discounts", "equivalent single discount"),
        ("PLD.PARTNERSHIP", "Partnership and profit sharing", "share profit by capital × time"),
    ]),
    *_c("QA.ARITH.INTEREST", [
        ("INT.CISI", "Compound versus simple interest", "difference between CI and SI"),
        ("INT.SIBASIC", "Simple interest", "SI = PRT/100 and its inversions"),
        ("INT.DOUBLING", "Time for a sum to grow by a factor", "compounding to reach a multiple"),
        ("INT.INSTALMENTS", "Equal instalments", "present value of instalments"),
    ]),
    *_c("QA.ARITH.RATIO", [
        ("RATIO.ADD", "Changing a ratio by addition", "ratio after adding a constant"),
        ("RATIO.COMBINE", "Combining ratios", "chain A:B and B:C"),
        ("RATIO.VARIATION", "Direct and inverse variation", "set up a variation equation"),
        ("RATIO.PARTITION", "Dividing an amount in a ratio with conditions", "partition with constraints"),
    ]),
    *_c("QA.ARITH.MIXTURE", [
        ("MIX.ALLIGATION", "Alligation of two mixtures", "ratio by alligation"),
        ("MIX.REPLACEMENT", "Repeated replacement", "concentration after repeated removal"),
        ("MIX.THREE", "Mixing three or more solutions", "weighted concentration with several parts"),
    ]),
    *_c("QA.ARITH.AVERAGE", [
        ("AVG.REPLACE", "Average after adding or replacing a member", "sum = average × count"),
        ("AVG.WEIGHTED", "Weighted averages of groups", "combine group averages"),
        ("AVG.CONSECUTIVE", "Averages of consecutive numbers", "use symmetry of evenly spaced terms"),
    ]),
    *_c("QA.ARITH.WORK", [
        ("WORK.TOGETHER", "Two people working together", "add rates"),
        ("WORK.PIPES", "Pipes and cisterns with a leak", "signed rates"),
        ("WORK.LEAVING", "Workers joining or leaving midway", "work done in phases"),
        ("WORK.WAGES", "Wages shared by work done", "share in proportion to work"),
    ]),
    *_c("QA.ARITH.TSD", [
        ("TSD.BASIC", "Speed, time and distance", "D = S × T"),
        ("TSD.AVGSPEED", "Average speed over a round trip", "harmonic mean of speeds"),
        ("TSD.RELATIVE", "Relative speed and trains", "add or subtract speeds"),
        ("TSD.BOATS", "Boats and streams", "upstream and downstream speeds"),
        ("TSD.RACES", "Races and circular tracks", "meeting points and leads"),
    ]),
    *_c("QA.ALG.LINEAR", [("LIN.TWOVAR", "Two linear equations", "solve a 2×2 system"),
                          ("LIN.WORD", "Word problems leading to linear equations", "translate conditions into equations")]),
    *_c("QA.ALG.QUAD", [("QUAD.ROOTS", "Sum and product of roots", "symmetric functions of roots"),
                        ("QUAD.NATURE", "Nature of roots", "discriminant conditions"),
                        ("QUAD.MAXMIN", "Maximum or minimum of a quadratic", "complete the square")]),
    *_c("QA.ALG.INEQ", [("INEQ.MODULUS", "Modulus equations", "case analysis on |x|"),
                        ("INEQ.RANGE", "Solving inequalities", "sign analysis")]),
    *_c("QA.ALG.FUNC", [("FUNC.COMPOSE", "Composite and inverse functions", "evaluate f(g(x))"),
                        ("FUNC.PROPERTY", "Functional equations", "use given properties to find values")]),
    *_c("QA.ALG.LOG", [("LOG.RULES", "Laws of logarithms", "combine logs"),
                       ("LOG.EQUATION", "Logarithmic equations", "solve with domain checks")]),
    *_c("QA.ALG.PROG", [("PROG.APSUM", "Sum of an AP", "Sₙ formula"),
                        ("PROG.GP", "Geometric progressions", "ratio and sum of a GP"),
                        ("PROG.MIXED", "Series and patterns", "find the general term")]),
    *_c("QA.ALG.INDICES", [("IND.LAWS", "Laws of indices", "equate exponents"),
                           ("IND.SURDS", "Surds", "rationalise and compare")]),
    *_c("QA.GEOM.LINES", [("LINES.ANGLES", "Angles and parallel lines", "angle relations")]),
    *_c("QA.GEOM.TRI", [("TRI.AREA", "Area of a triangle", "½ × base × height"),
                        ("TRI.INRADIUS", "Inradius and circumradius", "r = Area/s"),
                        ("TRI.SIMILAR", "Similar triangles", "ratio of sides and areas")]),
    *_c("QA.GEOM.CIRCLE", [("CIRC.CHORDS", "Chords and tangents", "perpendicular from the centre"),
                           ("CIRC.ANGLES", "Angles in circles", "inscribed angle theorem")]),
    *_c("QA.GEOM.POLY", [("POLY.ANGLES", "Interior and exterior angles", "angle sum"),
                         ("POLY.QUAD", "Quadrilaterals", "area and diagonal properties")]),
    *_c("QA.GEOM.COORD", [("COORD.DIST", "Distance between points", "distance formula"),
                          ("COORD.LINES", "Slopes and lines", "equation of a line")]),
    *_c("QA.GEOM.MENS", [("MENS.CONE", "Volume of solids", "volume formulas"),
                         ("MENS.SURFACE", "Surface area and melting/recasting", "conserve volume")]),
    *_c("QA.GEOM.TRIG", [("TRIG.HEIGHTS", "Heights and distances", "tan of angles of elevation")]),
    *_c("QA.NUM.DIVIS", [("DIVIS.FERMAT", "Remainders of large powers", "cyclicity and Fermat's theorem"),
                         ("DIVIS.RULES", "Divisibility rules", "test divisibility"),
                         ("DIVIS.CRT", "Numbers with given remainders", "combine remainder conditions")]),
    *_c("QA.NUM.HCFLCM", [("HCF.LCM", "HCF and LCM", "HCF × LCM = product"),
                          ("HCF.WORD", "HCF/LCM word problems", "bells, tiles and groupings")]),
    *_c("QA.NUM.FACTORS", [("FACT.COUNT", "Number of factors", "Π(e + 1)"),
                           ("FACT.TRAILING", "Trailing zeros and powers in factorials", "Legendre's formula")]),
    *_c("QA.NUM.DIGITS", [("DIG.UNIT", "Unit digit of powers", "cyclicity of last digits")]),
    *_c("QA.NUM.BASES", [("BASE.CONVERT", "Base conversion", "positional value")]),
    *_c("QA.NUM.PROPS", [("PROP.PARITY", "Parity and properties of integers", "even/odd and sign reasoning")]),
    *_c("QA.MODERN.PNC", [("PNC.COMMITTEE", "Selections (combinations)", "ⁿCᵣ"),
                          ("PNC.ARRANGE", "Arrangements with restrictions", "fix, then arrange"),
                          ("PNC.DISTRIBUTE", "Distributing identical objects", "stars and bars")]),
    *_c("QA.MODERN.PROB", [("PROB.DICE", "Dice and coins", "count favourable outcomes"),
                           ("PROB.CONDITIONAL", "Conditional probability", "restrict the sample space"),
                           ("PROB.CARDS", "Drawing without replacement", "dependent events")]),
    *_c("QA.MODERN.SETS", [("SETS.TWO", "Two-set Venn diagrams", "inclusion–exclusion"),
                           ("SETS.THREE", "Three-set Venn diagrams with bounds", "maximise or minimise an overlap")]),
    *[Concept(cid, topic, name, skill) for topic, cid, name, skill, _level, _fn in more_templates.ROWS],
    # DILR: one concept per set structure; each set's questions must test different reasoning inside it.
    *_c("DILR.DI.TABLES", [("DI.TAB.MISSING", "Table with missing values to deduce", "fill gaps from totals"),
                           ("DI.TAB.GROWTH", "Year-on-year comparisons", "growth rates and ranking"),
                           ("DI.TAB.TWOWAY", "Two-way classification table", "row and column consistency")]),
    *_c("DILR.DI.CHARTS", [("DI.CHART.BAR", "Bar chart comparisons", "read and compare series"),
                           ("DI.CHART.LINE", "Line chart trends", "rates of change")]),
    *_c("DILR.DI.PIE", [("DI.PIE.SHARE", "Pie chart shares", "convert shares to values")]),
    *_c("DILR.DI.CASELET", [("DI.CASE.MIXED", "Caselet with mixed data", "build a table from text")]),
    *_c("DILR.LR.ARRANGE", [("LR.ARR.LINEAR", "Linear arrangement", "place items under ordering constraints"),
                            ("LR.ARR.CIRCULAR", "Circular arrangement", "relative positions around a table")]),
    *_c("DILR.LR.SCHED", [("LR.SCHED.SLOTS", "Scheduling in time slots", "assign events to slots")]),
    *_c("DILR.LR.GAMES", [("LR.GAMES.ROUNDROBIN", "Round-robin tournaments", "points and results tables"),
                          ("LR.GAMES.KNOCKOUT", "Knock-out tournaments", "bracket deduction")]),
    *_c("DILR.LR.SELECT", [("LR.SEL.CONDITIONS", "Selection under conditions", "if-then constraints"),
                           ("LR.SEL.DISTRIBUTE", "Distribution among people", "allocate under limits")]),
    *_c("DILR.LR.ROUTES", [("LR.ROUTES.NETWORK", "Networks and flows", "paths and capacities")]),
    *_c("DILR.LR.QUANTLR", [("LR.QUANT.SCORES", "Scores and averages puzzles", "numeric constraints")]),
    *_c("DILR.LR.VENN", [("LR.VENN.SURVEY", "Survey-based Venn reasoning", "overlaps with bounds")]),
    # VARC
    *_c("VARC.RC.MAINIDEA", [("RC.MAIN", "Main idea and primary purpose", "identify the central claim")]),
    *_c("VARC.RC.INFER", [("RC.INFER", "Inference", "what must be true from the passage")]),
    *_c("VARC.RC.DETAIL", [("RC.DETAIL", "Specific detail", "locate and paraphrase")]),
    *_c("VARC.RC.TONE", [("RC.TONE", "Tone and attitude", "author's stance")]),
    *_c("VARC.RC.ARGUE", [("RC.ARGUE", "Strengthen, weaken and assumptions", "evaluate the argument")]),
    *_c("VARC.VA.PARAJUMBLE", [("VA.JUMBLE", "Para jumbles", "order by logical links")]),
    *_c("VARC.VA.SUMMARY", [("VA.SUMMARY", "Para summary", "capture the core idea")]),
    *_c("VARC.VA.ODDOUT", [("VA.ODDOUT", "Odd sentence out", "spot the break in coherence")]),
    *_c("VARC.VA.PLACEMENT", [("VA.PLACEMENT", "Sentence placement", "fit a sentence into a paragraph")]),
    *_c("VARC.VA.COMPLETION", [("VA.COMPLETION", "Para completion", "conclude a paragraph from its own logic")]),
]

BY_ID = {c.id: c for c in CATALOGUE}
assert len(BY_ID) == len(CATALOGUE), "duplicate concept ids"


def for_topics(topics: list[str]) -> list[Concept]:
    wanted = set(topics)
    return [c for c in CATALOGUE if c.topic in wanted and taxonomy.is_valid(c.topic)]


@dataclass
class Slot:
    concept: Concept
    difficulty: str
    # Revision sets may use a concept at several levels, and more than once when a topic runs out of patterns.
    tag: str = ""
    repeat: bool = False

    @property
    def key(self) -> str:
        return self.concept.id + self.tag

    def as_dict(self) -> dict:
        return {"concept_id": self.concept.id, "concept": self.concept.name, "skill": self.concept.skill,
                "topic_code": self.concept.topic, "difficulty": self.difficulty, **({"repeat": True} if self.repeat else {})}


class PlanError(Exception):
    def __init__(self, message: str, available: int):
        super().__init__(message)
        self.available = available


def level_mix(count: int, rng: random.Random) -> list[str]:
    """Deliberate Mixed distribution: roughly 30% easy, 40% medium, 30% hard."""
    e = round(count * 0.3)
    h = round(count * 0.3)
    m = count - e - h
    out = ["easy"] * e + ["medium"] * m + ["hard"] * h
    rng.shuffle(out)
    return out


def plan(topics: list[str], difficulty: str, count: int, *, offline: bool, recent_concepts: dict[str, int] | None = None,
         seed: int = 0, scope_label: str = "this topic", preferred: set[str] | None = None) -> list[Slot]:
    """Assign each question a distinct concept that can be asked at its difficulty.

    offline=True restricts to concepts with a computed template at that level. recent_concepts maps
    concept ids to how often the student saw them recently; less-practised concepts are preferred.
    """
    rng = random.Random(seed)
    recent = recent_concepts or {}
    pool = for_topics(topics)
    levels = level_mix(count, rng) if difficulty == "mixed" else [difficulty] * count

    def usable(c: Concept, lvl: str) -> bool:
        return lvl in c.template_levels if offline else True

    # Order concepts: ones found in the student's own material first (grounding), then least recently practised,
    # random tie-break.
    pref = preferred or set()
    order = sorted(pool, key=lambda c: (c.id not in pref, recent.get(c.id, 0), rng.random()))
    slots: list[Slot] = []
    used: set[str] = set()
    # Fill harder levels first: they have the fewest eligible concepts.
    for lvl in sorted(levels, key=lambda x: {"hard": 0, "medium": 1, "easy": 2}[x]):
        pick = next((c for c in order if c.id not in used and usable(c, lvl)), None)
        if pick is None and difficulty == "mixed":
            # Mixed: when no unused concept exists at this level, use the nearest level that has one (labelled accurately).
            for alt in sorted(LEVELS, key=lambda x: abs(LEVELS.index(x) - LEVELS.index(lvl))):
                pick = next((c for c in order if c.id not in used and usable(c, alt)), None)
                if pick:
                    lvl = alt
                    break
        if pick is None:
            break
        used.add(pick.id)
        slots.append(Slot(pick, lvl))

    if len(slots) < count:
        avail = len(slots)
        where = "offline question templates" if offline else "the concept catalogue"
        lvl_txt = "" if difficulty == "mixed" else f" at {difficulty} difficulty"
        raise PlanError(
            f"{scope_label} has {avail} genuinely different question pattern{'s' if avail != 1 else ''}{lvl_txt} in {where}, "
            f"so Zenith can't make {count} distinct questions without repeating a pattern with new numbers. "
            + (f"Choose {avail} or fewer questions, or pick a broader topic such as the whole chapter."
               if avail else "Choose a broader topic or a different difficulty."), avail)
    rng.shuffle(slots)
    return slots


def patterns(topics: list[str], difficulty: str, *, offline: bool) -> list[tuple[Concept, str]]:
    """Every genuinely different (concept, level) question type available. A higher level is a different question, not bigger numbers."""
    levels = LEVELS if difficulty == "mixed" else (difficulty,)
    return [(c, lvl) for c in for_topics(topics) for lvl in levels if not offline or lvl in c.template_levels]


def plan_exact(topics: list[str], difficulty: str, count: int, *, offline: bool, recent_concepts: dict[str, int] | None = None, seed: int = 0,
               preferred: set[str] | None = None, taken: list[tuple[str | None, str]] = ()) -> list[Slot]:
    """Exactly `count` slots for a revision set: new concepts first, then a used concept at another level, and only when the
    topic has nothing left the least used pattern again (marked `repeat`, so the student can be told).

    taken: (concept id, level) of questions already in the set. They use up their pattern and their share of the level mix.
    """
    rng = random.Random(seed)
    avail = patterns(topics, difficulty, offline=offline)
    if not avail:
        raise PlanError("no patterns", 0)
    levels = level_mix(count + len(taken), rng) if difficulty == "mixed" else [difficulty] * count
    if difficulty == "mixed":
        for _, lvl in taken:
            levels.remove(lvl if lvl in levels else max(LEVELS, key=levels.count))
    recent, pref = recent_concepts or {}, preferred or set()
    rank = {c.id: (c.id not in pref, recent.get(c.id, 0), rng.random()) for c, _ in avail}
    uses: dict[tuple[str, str], int] = {}
    concept_uses: dict[str, int] = {}

    def use(cid: str, lvl: str) -> int:
        uses[cid, lvl] = uses.get((cid, lvl), 0) + 1
        concept_uses[cid] = concept_uses.get(cid, 0) + 1
        return uses[cid, lvl]

    for cid, lvl in taken:
        if cid:
            use(cid, lvl)
    slots: list[Slot] = []
    for lvl in sorted(levels, key=lambda x: {"hard": 0, "medium": 1, "easy": 2}[x]):
        def cost(p: tuple[Concept, str]):
            c, at = p
            off = abs(LEVELS.index(at) - LEVELS.index(lvl))
            return (uses.get((c.id, at), 0), off, concept_uses.get(c.id, 0), rank[c.id])
        c, at = min(avail, key=cost)
        n = use(c.id, at)
        slots.append(Slot(c, at, f"@{at}" + (f"#{n}" if n > 1 else ""), n > 1))
    return slots
