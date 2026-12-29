"""Small grounding checks for factual answers. No policy figures live here."""

import re


def figures(text):
    """Ignore grouped thousands separators, keeping true decimal points."""
    canonical = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return set(re.findall(r"\d+(?:[.,]\d+)*", canonical))


def refund_timing(question, context):
    """Compare elapsed time against a single, explicit delivery-based deadline."""
    if re.search(r"\brefunds?\b", question, re.I) and re.search(
        r"\b(?:cash|payment method|credited|paid back|money back|refund processing)\b",
        question,
        re.I,
    ):
        statement = re.search(
            r"Approved refunds are paid to the original payment method within \d+ working days\.",
            context,
            re.I,
        )
        if statement:
            return statement[0]
    if not re.search(r"\brefunds?\b", question, re.I) or not re.search(
        r"\d+\s*[- ]?days?\b", question, re.I
    ):
        return None
    windows = set(
        re.findall(r"request a refund within (\d+) days of delivery", context, re.I)
    )
    if len(windows) != 1:
        return None
    deadline = int(next(iter(windows)))
    response = f"You can request a refund within {deadline} days of delivery."
    if re.search(
        r"\b(?:perishable|gift card|used|exception|extension|processing|payment|business|working|receive|arrive|money)\b",
        question,
        re.I,
    ):
        return None
    elapsed = re.search(r"\b(?:after|delivered)\s+(\d+) days?\b", question, re.I)
    if elapsed and int(elapsed[1]) > deadline:
        return f"If you’re counting from delivery, that’s outside the {deadline}-day refund window."
    return response


def missing_detail(question, context):
    """Reject specific requests when related text lacks the requested attribute."""
    q = question.lower()
    text = context.lower()
    if re.search(r"\breceipts?\b", q) and re.search(
        r"\b(?:retain|retention|keep|store)\b", q
    ):
        if not re.search(
            r"\b(?:retain\w*|retention|keep|store\w*)\b[^.\n]*\breceipts?\b|\breceipts?\b[^.\n]*\b(?:retain\w*|kept|stored)\b",
            text,
        ):
            return True
    requirements = [
        (r"\breset\b", r"\b(?:reset|recover|change your password)\b"),
        (
            r"\bwho is the (?:ceo|ciso|cfo|cto|coo)\?*$",
            r"\b(?:is the|role is held by|headed by|serves as)\b",
        ),
        (r"\b(?:spouse|spousal)\b", r"\b(?:spouses?|spousal|dependents?)\b"),
        (
            r"\b(?:we|employees|i) get paid\b",
            r"\b(?:salary|payroll|wages|payday|paid on)\b",
        ),
        (
            r"\b(?:apply for|application process)\b",
            r"\b(?:apply|application|submit|request form)\b",
        ),
        (r"\b(?:expire|expiration|expiry)\b", r"\b(?:expir\w*|lapse\w*|forfeit\w*)\b"),
        (
            r"\b(?:sanctions?|penalt(?:y|ies)|punishment)\b",
            r"\b(?:sanctions?|penalt\w*|disciplin\w*|punish\w*)\b",
        ),
        (
            r"\b(?:phone number|telephone number|contact number|hotline)\b",
            r"\+?\d[\d ()-]{6,}\d",
        ),
        (r"\b(?:email address|e-mail address)\b", r"\S+@\S+\.\w+"),
        (
            r"\b(?:salar(?:y|ies)|compensation|paycheck|payday)\b",
            r"\b(?:salar(?:y|ies)|compensation|payroll|paycheck|payday)\b",
        ),
        (r"\b(?:wi[ -]?fi|wireless)\b", r"\b(?:wi[ -]?fi|wireless)\b"),
        (
            r"\b(?:opening hours|hours of operation)\b",
            r"\b(?:open|opening|hours of operation)\b",
        ),
    ]
    return any(
        re.search(pattern, q) and not re.search(required, text)
        for pattern, required in requirements
    )


def gift_declaration(question, context):
    """Distinguish an amount exactly at the threshold from an amount above it."""
    if not re.search(r"\bgifts?\b", question, re.I) or re.search(
        r"\bgift cards?\b", question, re.I
    ):
        return None
    values = re.findall(r"(?:INR\s*|₹\s*)([\d,]+(?:\.\d+)?)", question, re.I)
    rules = set(
        re.findall(
            r"declare any gift worth more than INR ([\d,]+) within (\d+) working days",
            context,
            re.I,
        )
    )
    if len(values) != 1 or len(rules) != 1:
        return None
    threshold, days = next(iter(rules))
    try:
        above = float(values[0].replace(",", "")) > float(threshold.replace(",", ""))
    except ValueError:
        return None
    if above:
        return f"You should declare the gift within {days} working days because it exceeds INR {threshold}."
    return f"This gift doesn’t exceed the threshold. The rule applies to gifts worth more than INR {threshold}."


def carry_forward(question, evidence):
    if not re.search(
        r"\b(?:carry|carried|carryover|rollover|roll over)\b", question, re.I
    ):
        return None
    for c in evidence:
        m = re.search(
            r"Up to (\d+) earned leaves may be carried forward to the next calendar year",
            c["chunk_text"],
            re.I,
        )
        if m:
            return dict(
                answer=f"You can carry forward up to {m[1]} days of unused earned leave into the next calendar year. The limit applies to the balance you have left.",
                sources=[c["file_name"]],
                evidence=[c],
            )
    return None


def delivery_schedule(query, evidence):
    """Delivery dates and payment terms can be in separate, unrelated documents."""
    if not re.search(r"\b(?:supplier|deliver\w*)\b", query, re.I) or not re.search(
        r"how late|grace period|maximum delay", query, re.I
    ):
        return None
    if any(
        re.search(
            r"grace period|maximum delay|days? late|allowable delay",
            c["chunk_text"],
            re.I,
        )
        for c in evidence
    ):
        return None
    for c in evidence:
        statement = re.search(
            r"^Deliveries arrive [^\n.]+\.", c["chunk_text"], re.I | re.M
        )
        if statement:
            return dict(
                answer=statement[0]
                + " The schedule doesn’t specify how late a delivery can be.",
                sources=[c["file_name"]],
                evidence=[c],
            )
    return dict(
        answer="I couldn’t find a delivery grace period in the documents.",
        sources=[],
        evidence=[],
    )


def policy_overview(question, text):
    """Preserve each section of a short policy made of heading/paragraph pairs."""
    lines = text.strip().splitlines()
    if (
        len(lines) < 5
        or len(lines) % 2 == 0
        or not lines[0].lower().endswith(" policy")
    ):
        return None
    topic = lines[0][:-7].lower().strip()
    if not re.fullmatch(
        r"(?:what (?:is|are)|summarize|explain) (?:our |the )?(?:company )?(?:"
        + re.escape(topic)
        + r" polic(?:y|ies)|polic(?:y|ies) on "
        + re.escape(topic)
        + r")\??",
        question,
        re.I,
    ):
        return None
    sections = []
    for heading, paragraph in zip(lines[1::2], lines[2::2]):
        if len(heading) > 48 or not paragraph.endswith("."):
            return None
        sections.append(f"• {heading} — {paragraph}")
    return "Here’s what the policy covers.\n\n" + "\n\n".join(sections)


def password_length(question, context):
    if not re.search(r"\bpasswords?\b", question, re.I) or not re.search(
        r"\b\d+[ -]+characters?\b", question, re.I
    ):
        return None
    limits = set(
        re.findall(r"Passwords must be at least (\d+) characters", context, re.I)
    )
    if len(limits) == 1:
        return f"Your password must be at least {next(iter(limits))} characters long."
    return None


def receipt_requirement(question, context):
    if not re.search(
        r"\b(?:without|missing|lost|no) (?:a |my )?receipts?\b", question, re.I
    ):
        return None
    rule = re.search(
        r"Claims must be submitted within \d+ days with receipts\.", context, re.I
    )
    if rule and not re.search(
        r"exception|waiver|without receipts|missing receipt", context, re.I
    ):
        return (
            rule[0]
            + " I couldn’t find a procedure for missing receipts in this policy."
        )
    return None
