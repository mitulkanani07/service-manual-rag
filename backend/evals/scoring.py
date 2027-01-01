"""Every score that needs no AI: the same answer always gets the same score."""

import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from app.checks import DASHES

QUESTIONS = Path(__file__).parent / "questions.yaml"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typing mistake in the YAML gives an error


class Source(Strict):
    doc_code: str
    section: str
    text: str | list[str]


class Question(Strict):
    id: str
    split: Literal["dev", "test"]
    type: str
    question: str
    model: str
    serial: str
    role: Literal["technician", "manager"] = "technician"
    history: list[str] = []
    expect: Literal["answer", "not_found"]
    must_include: list[str | list[str]] = []
    must_not_include: list[str] = []
    also_right: list[str] = []
    sources: list[Source] = []


def load_questions(split: str | None = None) -> list[Question]:
    questions = [Question(**item) for item in yaml.safe_load(QUESTIONS.read_text())]
    return [q for q in questions if split in (None, q.split)]


# --- compare text ---------------------------------------------------------------------------


def clean(text: str) -> str:
    """Write the same thing the same way: '3,000 flying hours' and '3000 hours TIS'."""
    text = text.translate(DASHES).replace("*", "").lower()
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"\b(?:flying|flight|calendar)\s+(?=hours?\b|months?\b)", "", text)
    text = re.sub(r"(?<=\d)-(?=(?:hours?|months?|days?)\b)", " ", text)
    return re.sub(r"\s+", " ", text)


def contains(text: str, value: str) -> bool:
    """'5 hours' is not in '25 hours', and '0.5' is not in '0.55'. In a value, ' ... ' stands
    for other words of the same sentence."""
    words = r"\b[^.]{0,120}?\b".join(re.escape(clean(part)) for part in value.split(" ... "))
    return bool(re.search(rf"(?<![\w.]){words}(?!\w|\.\d|-\d)", clean(text)))


def missing_values(answer: str, question: Question) -> list[str]:
    missing = []
    for value in question.must_include:
        choices = value if isinstance(value, list) else [value]
        if not any(contains(answer, choice) for choice in choices):
            missing.append(" or ".join(choices))
    return missing


def _letters(text: str) -> str:
    """Only letters and numbers, because PDFs break words and lines in odd places."""
    return re.sub(r"[^a-z0-9.]", "", text.translate(DASHES).lower())


def proves(source: Source, doc_code: str, text: str) -> bool:
    choices = source.text if isinstance(source.text, list) else [source.text]
    return source.doc_code == doc_code and any(_letters(c) in _letters(text) for c in choices)


# --- score one question -----------------------------------------------------------------------


def score_one(
    question: Question, outcome: str, answer: str, found: list[dict], cited: list[dict]
) -> dict:
    """found: the pieces that Gemini could read, best first. cited: the ones in the answer.
    Each piece needs doc_code and text."""
    refused = outcome == "not_found"
    unwanted = [v for v in question.must_not_include if contains(answer, v)]
    if question.expect == "not_found":
        right = refused or any(contains(answer, v) for v in question.also_right)
        return {"correct": right and not unwanted, "missing": [], "unwanted": unwanted}

    missing = missing_values(answer, question)
    places = [
        next((n for n, p in enumerate(found, 1) if proves(s, p["doc_code"], p["text"])), None)
        for s in question.sources
    ]
    reached = [place for place in places if place]
    return {
        "correct": outcome == "answered" and not missing and not unwanted,
        "missing": missing,
        "unwanted": unwanted,
        "source_found": len(reached) == len(places),
        "rank": min(reached, default=None),
        "source_cited": any(
            proves(s, p["doc_code"], p["text"]) for s in question.sources for p in cited
        ),
        "wrong_refusal": refused,
    }


# --- score all questions ------------------------------------------------------------------------


def share(values: list[bool]) -> dict | None:
    if not values:
        return None
    return {
        "yes": sum(values),
        "of": len(values),
        "percent": round(100 * sum(values) / len(values)),
    }


def summary(results: list[dict]) -> dict:
    """results: one dict for each question, with type, expect, score and more."""
    answerable = [r for r in results if r["expect"] == "answer"]
    refusable = [r for r in results if r["expect"] == "not_found"]
    claims = [c["supported"] for r in results for c in r.get("claims") or []]
    # A saved response comes back at once, so only fresh questions show the real speed.
    times = sorted(r["seconds"] for r in results if r.get("seconds") and not r["from_cache"])
    costs = [r["cost_usd"] for r in results if r.get("cost_usd") is not None]
    ranks = [r["score"].get("rank") for r in answerable]
    return {
        "correct": share([r["score"]["correct"] for r in results]),
        "correct_value": share([r["score"]["correct"] for r in answerable]),
        "source_found": share([bool(r["score"].get("source_found")) for r in answerable]),
        "rank_quality_mrr": round(sum(1 / n for n in ranks if n) / len(ranks), 3)
        if ranks
        else None,
        "correct_source": share([bool(r["score"].get("source_cited")) for r in answerable]),
        "correct_refusal": share([r["score"]["correct"] for r in refusable]),
        "wrong_refusal": share([bool(r["score"].get("wrong_refusal")) for r in answerable]),
        "faithfulness": share(claims),
        "crashed": sum("error" in r for r in results),
        "median_seconds": round(statistics.median(times), 2) if times else None,
        "p95_seconds": round(times[min(len(times) - 1, int(0.95 * len(times)))], 2)
        if times
        else None,
        "timed_questions": len(times),
        "cost_per_question_usd": round(sum(costs) / len(costs), 5) if costs else None,
        "by_type": {
            kind: share([r["score"]["correct"] for r in results if r["type"] == kind])
            for kind in Counter(r["type"] for r in results)
        },
    }


def compare_runs(results: list[dict]) -> dict:
    """Gemini can answer the same question differently, so one run can be luck.
    Each result has the number of its run. Files from before this had only one run."""
    runs, questions = defaultdict(list), defaultdict(set)
    for r in results:
        runs[r.get("run", 1)].append(r["score"]["correct"])
        questions[r["id"]].add(r["score"]["correct"])
    correct = [sum(runs[number]) for number in sorted(runs)]
    return {
        "correct": correct,
        "of": len(questions),
        "average": round(sum(correct) / len(correct), 1),
        "sometimes_right": sum(len(seen) > 1 for seen in questions.values()),
    }
