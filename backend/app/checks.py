"""Checks that need no AI. They run on every answer before it is marked as good."""

import re

MARKER = re.compile(r"\[S\d+(?:\s*,\s*S\d+)*\]")  # [S1] or [S1, S2]
LIST_NUMBER = re.compile(r"(?m)^\s*\d+[.)]\s+")  # "1. " at the start of a step
TOKEN = re.compile(r"[A-Z0-9]+(?:-[A-Z0-9]+)*")
NUMBER = re.compile(r"(?<![\w-])\d+(?:,\d{3})*(?:\.\d+)?(?![\d-]*-\d)")
DASHES = str.maketrans("–—−", "---")


def _is_code(token: str) -> bool:
    parts = token.split("-")
    digits = sum(ch.isdigit() for ch in token)
    letters = any(ch.isalpha() for ch in token)
    if digits < 3 or not all(any(ch.isdigit() for ch in part) for part in parts[1:]):
        return False  # 100-HOUR, 40-AMP
    return letters or digits >= (6 if len(parts) > 1 else 5)


def find_codes(text: str) -> list[str]:
    """Notice, part and serial numbers and models: 2013-11-11, 0500118-49, 77041, 172R."""
    return sorted({t for t in TOKEN.findall(text.translate(DASHES).upper()) if _is_code(t)})


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(text.translate(DASHES))}


def check_answer(answer: str, sources: dict[int, str], known_text: str = "") -> list[str]:
    """Return a list of problems. An empty list means the answer passed.

    sources:    {1: "title, dates, heading and full text of source S1", 2: ...}
    known_text: the question, model and serial number. Numbers from here are allowed.
    """
    problems = []
    cited = {int(n) for marker in MARKER.findall(answer) for n in re.findall(r"\d+", marker)}
    if not cited:
        problems.append("no citation")
    problems += [f"unknown source S{n}" for n in sorted(cited - sources.keys())]

    body = LIST_NUMBER.sub("", MARKER.sub("", answer))
    cited_text = " ".join(sources[n] for n in cited if n in sources)
    allowed_codes = set(find_codes(cited_text + " " + known_text))
    answer_codes = find_codes(body)
    problems += [
        f"code {c} is not in the cited sources" for c in answer_codes if c not in allowed_codes
    ]
    allowed = _numbers(cited_text) | _numbers(known_text)
    problems += [
        f"number {n} is not in the cited sources"
        for n in sorted(_numbers(body) - allowed - set(answer_codes))
    ]
    return problems
