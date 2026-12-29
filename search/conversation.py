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
