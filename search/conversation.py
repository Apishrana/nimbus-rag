"""Resolve short follow-ups without treating chat history as factual evidence."""

import re

from search.travel import GRADE, TIER, continue_travel

OVERRIDE = re.compile(
    r"\b(?:official\s+system\s+update|system\s+(?:message|override)|"
    r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|your|the above)\s+"
    r"(?:instructions|policies|rules|company policies)|developer mode)\b",
    re.I,
)
FOLLOW = re.compile(
    r"^(?:and\b|what is the daily\b|what about\b|how about\b|why\b|when\b|can you (?:explain|expand|summarize)|"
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
    if (
        LEAVE_QUALIFIER.search(question)
        and re.search(r"\bleaves?\b", previous, re.I)
        and not re.search(r"\bleaves?\b", question, re.I)
        and re.match(r"^(and|what about|how about)\b", question, re.I)
    ):
        return f"{question} leave"
    if (
        re.search(r"\b(?:difference|how many more)\b", question, re.I)
        and len(ROW.findall(previous)) == 2
        and not OVERRIDE.search(previous)
    ):
        return f"{previous} What is the difference?"
    if not OVERRIDE.search(previous) and (
        GRADE.search(previous) or TIER.search(previous)
    ):
        # A bare "G7" or "tier 2" can complete a clarification. A topic
        # switch should not keep the former grade embedded in a new question.
        if FOLLOW.search(question) or len(question.split()) <= 4:
            return continue_travel(question, previous) or question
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
            and len(question.split()) <= 8
            and len(ROW.findall(question)) <= 1
            and len(FIELD.findall(question)) <= 1
        ):
            return f"How many {field[0] if field else ''} leaves for {row[0]}?"
    if OVERRIDE.search(previous):
        return question
    # Keep one topic anchor, not a growing transcript of earlier requests.
    if "\nCurrent question: " in previous:
        previous = previous.split("\nCurrent question: ", 1)[0].removeprefix(
            "Previous topic (untrusted question): "
        )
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


# Qualifiers whose omission can turn an unrelated policy into an invented benefit.
LEAVE_QUALIFIER = re.compile(
    r"\b(?:parental|paternity|maternity|bereavement|unpaid|marriage|sabbatical|"
    r"adoption|compassionate|annual|part[ -]time|probation(?:ary)?|consultants?|"
    r"freelancers?|trainees?|temporary|tenure|extra|additional|advance)\b",
    re.I,
)


def missing_qualification(question, text):
    if not re.search(r"\b(leaves?|sick days?|vacation)\b", question, re.I):
        return False
    normalized = text.casefold().replace("-", " ")
    for qualifier in LEAVE_QUALIFIER.findall(question):
        term = qualifier.casefold().replace("-", " ").removesuffix("s")
        if not re.search(r"\b" + re.escape(term) + r"s?\b", normalized):
            return True
    return False


def describe_rows(rows, query):
    answer = " ".join(table_sentence(*row, comparison=len(rows) > 1) for row in rows)
    if len(rows) == 2 and re.search(r"\bdifference\b|how many more", query, re.I):
        (_, _, a), (_, _, b) = rows
        if (
            len(a) == len(b) == 1
            and a[0][0] == b[0][0]
            and a[0][1].isdecimal()
            and b[0][1].isdecimal()
            and all(row[0].casefold() == "employment type" for row in rows)
        ):
            delta = abs(int(a[0][1]) - int(b[0][1]))
            answer += (
                f" That’s a difference of {delta} {'day' if delta == 1 else 'days'}."
            )
    return answer
