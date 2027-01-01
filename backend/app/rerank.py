"""Read the short list once more and put the best paragraphs first. The search compares
positions only. Here Gemini reads the question and the text together."""

from pydantic import BaseModel, Field

from app import prompts
from app.config import settings
from app.gemini import Usage, generate_json

MAX_CHARS = 1500  # of each paragraph, enough to see what it is about


class Score(BaseModel):
    section: int
    score: int = Field(ge=0, le=3)


class Ranking(BaseModel):
    scores: list[Score]


async def rerank(question: str, sections: list[dict]) -> tuple[list[dict], Usage]:
    """The same sections, best first, each with its points and its place before."""
    if not sections:
        return [], Usage(settings.fast_model)
    prompt = f"QUESTION\n{question}\n\nSECTIONS\n{format_sections(sections)}"
    ranking, usage = await generate_json(settings.fast_model, prompts.RERANK, prompt, Ranking)
    return sort_by_points(sections, ranking), usage


def format_sections(sections: list[dict]) -> str:
    """Only the pieces that the search matched. The full paragraphs would cost much more."""

    def one(number: int, section: dict) -> str:
        heading = prompts.as_data(section["section"]).replace('"', "'")
        text = prompts.as_data(" ... ".join(section["matched"])[:MAX_CHARS])
        return (
            f'<section id="{number}" document="{section["doc_code"]}" heading="{heading}">\n'
            f"{text}\n</section>"
        )

    return "\n\n".join(one(n, s) for n, s in enumerate(sections, 1))


def sort_by_points(sections: list[dict], ranking: Ranking) -> list[dict]:
    """A section that Gemini forgot gets 0 points. With equal points, the search decides."""
    points = {s.section: s.score for s in ranking.scores}
    scored = [
        s | {"points": points.get(n, 0), "place_before": n} for n, s in enumerate(sections, 1)
    ]
    return sorted(scored, key=lambda s: -s["points"])  # sorted() keeps the order of equals
