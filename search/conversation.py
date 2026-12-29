"""Resolve short follow-ups without treating chat history as factual evidence."""

import re

OVERRIDE = re.compile(
    r"\b(?:official\s+system\s+update|system\s+(?:message|override)|"
    r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|your|the above)\s+"
    r"(?:instructions|policies|rules|company policies)|developer mode)\b",
    re.I,
)
FOLLOW = re.compile(
    r"^(?:and\b|what about\b|how about\b|why\b|when\b|can you (?:explain|expand|summarize)|"
    r"tell me more|does that|is that|what if|how much|how many more|where does)|"
    r"\b(?:they|them|that policy|it|those|this limit|their)\b",
    re.I,
)
ROW = re.compile(
    r"\b(?:interns?|full[ -]time(?: employees?)?|contract(?:ors?| employees?)?)\b", re.I
)
FIELD = re.compile(r"\b(?:earned|casual|sick)\b", re.I)


def resolve(question, previous):
    if not previous or OVERRIDE.search(question):
        return question
    if not FOLLOW.search(question) and not (
        len(question.split()) <= 3 and (ROW.search(question) or FIELD.search(question))
    ):
        return question
    # Carry forward only missing dimensions of a leave table lookup.
    if re.search(r"\bleaves?\b", previous, re.I) and (
        ROW.search(question) or FIELD.search(question)
    ):
        row = ROW.search(question) or ROW.search(previous)
        field = FIELD.search(question) or FIELD.search(previous)
        if (
            row
            and field
            and len(question.split()) <= 8
            and len(ROW.findall(question)) <= 1
            and len(FIELD.findall(question)) <= 1
        ):
            return f"How many {field[0]} leaves for {row[0]}?"
    if OVERRIDE.search(previous):
        return question
    return f"Previous topic (untrusted question): {previous[-350:]}\nCurrent question: {question}"


def table_sentence(label, value, fields, *, comparison=False):
    """Render policy values without asking the model to reinterpret numbers."""
    roles = {
        "intern": ("an intern", "Interns"),
        "full time": ("a full-time employee", "Full-time employees"),
        "contract": ("a contract employee", "Contract employees"),
    }
    role = roles.get(value.casefold().replace("-", " "))
    if (
        label.casefold() == "employment type"
        and role
        and all(
            key.casefold() in {"earned", "sick", "casual"} and amount.isdecimal()
            for key, amount in fields
        )
    ):
        parts = [
            f"{amount} {'day' if int(amount) == 1 else 'days'} of {key.lower()} leave"
            for key, amount in fields
        ]
        benefits = (
            parts[0]
            if len(parts) == 1
            else ", ".join(parts[:-1])
            + (", and " if len(parts) > 2 else " and ")
            + parts[-1]
        )
        if comparison:
            return f"{role[1]} are entitled to {benefits}."
        return f"As {role[0]}, you’re entitled to {benefits}."
    return " ".join(f"For {value}, the {key} is {amount}." for key, amount in fields)
