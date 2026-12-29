"""Look up explicit grade/tier coordinates across page and chunk boundaries."""

import re
from dataclasses import dataclass

GRADE = re.compile(r"\bG\s*[- ]?(\d+)\b", re.I)
TIER = re.compile(r"\btier[ -]*(\d+)\b", re.I)
HEADER = "Grade and city tier Hotel (INR) Meals (INR) Local travel (INR)"
ROW = re.compile(r"^G(\d+), Tier (\d+) (\d+) (\d+) (\d+)$", re.M)
CATEGORIES = {
    "hotel": r"\b(?:hotels?|lodging|accommodation)\b",
    "meals": r"\b(?:meals?|food)\b",
    "local travel": r"\blocal (?:travel|transport(?:ation)?)\b",
}


@dataclass(frozen=True)
class Coordinates:
    grades: tuple
    tiers: tuple
    columns: tuple

    @classmethod
    def read(cls, text):
        return cls(
            tuple(dict.fromkeys(GRADE.findall(text))),
            tuple(dict.fromkeys(TIER.findall(text))),
            tuple(
                name
                for name, pattern in CATEGORIES.items()
                if re.search(pattern, text, re.I)
            ),
        )


def continue_travel(question, previous):
    old = Coordinates.read(previous)
    new = Coordinates.read(question)
    if new.grades and new.tiers and new.columns:
        return question
    if not (old.grades or old.tiers) or not (new.grades or new.tiers or new.columns):
        return None
    grades = new.grades or old.grades
    tiers = new.tiers or old.tiers
    fields = new.columns or old.columns
    return " ".join(
        [
            *(f"G{g}" for g in grades),
            *(f"Tier {t}" for t in tiers),
            *fields,
            "expense limits",
        ]
    )


def travel_answer(query, passages):
    coords = Coordinates.read(query)
    if not (coords.grades or coords.tiers) or not (
        coords.columns
        or re.search(
            r"\b(?:daily|limits?|expenses?|claims?|allowance|travel)\b", query, re.I
        )
        or (coords.grades and coords.tiers and len(query.split()) <= 5)
    ):
        return None
    tables = [p for p in passages if HEADER in p["chunk_text"]]
    if not tables:
        return None
    if not coords.grades or not coords.tiers:
        missing = "grade" if not coords.grades else "city tier"
        return dict(
            answer=f"Which {missing} should I use for the expense limit?",
            clarification=True,
            sources=[],
            evidence=[],
        )
    if len(coords.grades) > 1 and len(coords.tiers) > 1:
        return dict(
            answer="Please ask about one grade or one city tier at a time.",
            sources=[],
            evidence=[],
        )
    rows = {}
    for p in tables:
        for match in ROW.finditer(p["chunk_text"]):
            grade, tier, *values = match.groups()
            coords_key = (grade, tier)
            if grade not in coords.grades or tier not in coords.tiers:
                continue
            if coords_key in rows and rows[coords_key][0] != values:
                return dict(
                    answer="I found conflicting expense limits. Can you narrow the search to one policy?",
                    sources=[],
                    evidence=[],
                )
            rows[coords_key] = (values, dict(p, chunk_text=HEADER + "\n" + match[0]))
    evidence = []
    lines = []
    for grade in coords.grades:
        for tier in coords.tiers:
            if (grade, tier) not in rows:
                return dict(
                    answer=f"I couldn’t find a daily limit for G{grade} in Tier {tier} in the indexed table.",
                    sources=[],
                    evidence=[],
                )
            values, p = rows[grade, tier]
            evidence.append(p)
            amounts = [
                f"INR {int(v):,} for {name}"
                for name, v in zip(CATEGORIES, values)
                if not coords.columns or name in coords.columns
            ]
            parts = (
                amounts[0]
                if len(amounts) == 1
                else ", ".join(amounts[:-1]) + " and " + amounts[-1]
            )
            lines.append(
                f"For G{grade} in Tier {tier}, you can claim up to {parts} per day."
            )
    return dict(
        answer="\n".join(lines),
        sources=list(dict.fromkeys(p["file_name"] for p in evidence)),
        evidence=evidence,
    )
