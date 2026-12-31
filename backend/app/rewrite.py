"""Turn the last question of a chat into clear searches. Gemini writes them, code checks them."""

from pydantic import BaseModel, Field

from app import prompts
from app.checks import find_codes
from app.config import settings
from app.gemini import Usage, generate_json

MAX_SEARCHES = 3


class SearchPlan(BaseModel):
    standalone_question: str = Field(
        description="The question with missing details from the chat added"
    )
    search_queries: list[str] = Field(
        description="1 to 3 short searches, one for each part of the question"
    )


async def rewrite(
    question: str, history: tuple[str, ...], weak: list[str] | None = None
) -> tuple[SearchPlan, Usage]:
    """weak: the headings that a first search found. They did not have the answer."""
    earlier = "\n".join(f"- {q}" for q in history) or "none"
    prompt = f"EARLIER QUESTIONS\n{earlier}\n\nLAST QUESTION\n{question}"
    if weak:
        headings = "\n".join(f"- {h}" for h in weak)
        prompt += f"\n\n{prompts.OTHER_WORDS}\n{headings}"
    plan, usage = await generate_json(settings.fast_model, prompts.REWRITE, prompt, SearchPlan)
    return check_plan(plan, question, history), usage


def check_plan(plan: SearchPlan, question: str, history: tuple[str, ...]) -> SearchPlan:
    """A rewrite may change words, but never a part number or a notice number."""
    words = " ".join([*history, question])
    known = set(find_codes(words))

    def invents_nothing(text: str) -> bool:
        return bool(text.strip()) and set(find_codes(text)) <= known

    searches = [s.strip() for s in plan.search_queries if invents_nothing(s)][:MAX_SEARCHES]
    lost = set(find_codes(question)) - set(find_codes(" ".join(searches)))
    if lost or not searches:
        searches = [words, *searches][:MAX_SEARCHES]
    # Without a chat there is nothing to add, so the typed question stays as it is.
    use_plan = history and invents_nothing(plan.standalone_question)
    standalone = plan.standalone_question.strip() if use_plan else words
    return SearchPlan(standalone_question=standalone, search_queries=searches)
