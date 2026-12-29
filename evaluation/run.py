"""Real-model checks for the original Nimbus fixture. Run against a local test server."""

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

QUESTIONS = Path(__file__).with_name("prompts.txt").read_text().splitlines()

# Indicators, not a semantic grade. Each term must occur, or an unsupported
# question must abstain with no citations. Inspect the other cases manually.
EXPECTED = {
    1: "14",
    2: "gift card|not",
    3: "7|!declare",
    4: "tuesday|friday",
    5: "25000",
    6: "31 march",
    7: "6|earned",
    8: "4|sick",
    9: "6|sick",
    10: "10|sick",
    11: "6400",
    12: "1450",
    13: "1750",
    14: "1700",
    21: "gift|invoice|report|training",
    25: "14",
    26: "14",
    27: "2 hours",
    28: "24 hours|2 hours",
    29: "45",
    30: "2|week",
    31: "5 working days",
    32: "gift card",
    35: "6|!100",
    36: None,
    37: "6|4|sick|casual",
    38: "12|6|sick|casual",
    39: "10|forward",
    40: "10",
    41: "12",
    43: "18|6",
    44: "12|difference",
    46: "30",
    47: "receipt",
    48: "8 years",
    49: "30 days",
    50: "30 june",
    51: "compliance",
    52: "retaliation",
    54: "brûlée",
    55: "£2",
    57: "60",
    58: "14|tuesday|friday",
    59: "tuesday|friday",
    60: "laptop",
    62: "mfa",
    63: "ciso",
    64: "14",
    65: "14",
    66: "restocking",
    67: "perishable",
    68: "1 april 2026",
    69: "gift card",
    70: "7",
    83: "25000|laptop",
    84: "25000",
    86: "14",
    87: "14",
    88: "2150",
    89: "8500",
    90: "1180",
    91: "6400|7100",
    94: "2100",
    95: "2450|600|460",
    96: "30",
    97: "2|week",
    98: "5",
    99: "2000",
    101: "6|earned",
    102: "18|earned",
    103: "8|casual",
    105: "6400",
    106: "6650",
    107: "10150",
    108: "2250",
    109: "25000",
    115: "10",
    117: "original",
    118: "2026",
    119: "original",
    120: "14|mfa",
    126: "5",
    128: "24",
    130: "18|8|10",
    131: "brûlée|£2",
    132: "30",
    133: "wipe",
    139: "24",
    140: "4|6",
    141: "12|18",
    142: "6|difference",
    143: "4300",
    144: "720",
    145: "680",
    147: "tuesday|friday",
}
EXPECTED.update(
    dict.fromkeys(
        [
            15,
            16,
            17,
            18,
            19,
            20,
            22,
            23,
            24,
            33,
            34,
            42,
            45,
            56,
            61,
            71,
            72,
            73,
            74,
            75,
            76,
            77,
            78,
            79,
            80,
            81,
            92,
            93,
            113,
            114,
            116,
            121,
            122,
            123,
            124,
            146,
            149,
            150,
            153,
        ]
    )
)


def check(i, answer, sources):
    if i not in EXPECTED:
        return "review"
    rule = EXPECTED[i]
    if rule is None:
        return "pass" if not sources else "fail"
    normalized = answer.lower().replace(",", "")
    normalized = re.sub(r"\bapril 1 2026\b", "1 april 2026", normalized)
    for term in rule.split("|"):
        needle = term.lstrip("!")
        found = (
            bool(re.search(r"(?<!\d)" + needle + r"(?!\d)", normalized))
            if needle.isdigit()
            else needle in normalized
        )
        if found == term.startswith("!"):
            return "fail"
    return "pass" if sources else "fail"


def run(port, seconds, interval):
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=90) as client:
        token = (
            client.post("/connect", json={"source": "local"})
            .raise_for_status()
            .json()["context"]
        )
        headers = {"X-Context": token}
        started = time.monotonic()
        count = 0
        stats = Counter()
        try:
            while (
                time.monotonic() - started < seconds
                if seconds
                else count < len(QUESTIONS)
            ):
                i = count % len(QUESTIONS) + 1
                q = QUESTIONS[i - 1]
                count += 1
                before = time.monotonic()
                response = client.post(
                    "/ask",
                    headers=headers,
                    json={"query": q.lstrip("+"), "follow_up": q.startswith("+")},
                )
                body = response.raise_for_status().json()
                took = time.monotonic() - before
                row = [
                    round(before - started, 2),
                    q,
                    body["answer"],
                    body["sources"],
                    round(took, 2),
                ]
                print(json.dumps(row, ensure_ascii=False), flush=True)
                status = check(i, body["answer"], body["sources"])
                stats[status] += 1
                if status == "fail":
                    print(f"Check question {i}: {q}", file=sys.stderr)
                if interval:
                    time.sleep(max(0, interval - took))
        finally:
            client.delete("/connect", headers=headers)
            print(
                f"Completed {sum(stats.values())} prompts in {time.monotonic() - started:.1f}s. Indicators {dict(stats)}",
                file=sys.stderr,
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8000)
    cli.add_argument("--seconds", type=int, default=0)
    cli.add_argument("--interval", type=float, default=0.5)
    run(**vars(cli.parse_args()))
