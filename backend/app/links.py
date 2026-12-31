"""Links such as "2013-11-11 replaces 2000-04-01". Gemini suggests them, a person decides."""

import re

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from app.checks import DASHES


async def load_links(conn: AsyncConnection, codes: list[str] | None = None) -> list[dict]:
    """Every link, or only those that name one of the codes. Each link brings its proof (the
    sentence in the new notice) and its problems (reasons why nobody may approve it)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            """SELECT s.id, n.doc_code AS new_code, n.title, n.published_on, n.effective_on,
                      n.access_level, s.old_doc_code AS old_code, s.summary, s.review_status,
                      o.effective_on AS old_effective_on, o.access_level AS old_access_level,
                      (SELECT array_agg(x.content ORDER BY x.id)
                       FROM sections x WHERE x.document_id = n.id) AS texts
               FROM supersessions s
               JOIN documents n ON n.id = s.new_document_id
               LEFT JOIN documents o ON o.doc_code = s.old_doc_code
               WHERE %(codes)s::text[] IS NULL
                  OR s.old_doc_code = ANY(%(codes)s) OR n.doc_code = ANY(%(codes)s)
               ORDER BY n.effective_on""",
            {"codes": codes or None},
        )
        links = await cur.fetchall()
    for link in links:
        link["proof"] = find_proof(link.pop("texts") or [], link["old_code"])
        link["problems"] = link_problems(link)
    return links


def find_proof(texts: list[str], old_code: str) -> str:
    """The words "This AD supersedes AD 2000-04-01" in the new notice, or an empty text."""
    words = rf"(?:\bThis AD )?supersed\w*[^.;]{{0,80}}?(?<![\w-]){re.escape(old_code)}(?![\w-])"
    found = [
        match[0]
        for text in texts
        for match in re.finditer(words, " ".join(text.translate(DASHES).split()), re.IGNORECASE)
    ]
    # The rule itself says "This AD supersedes". The introduction only talks about the plan.
    return max(found, key=lambda text: text.lower().startswith("this ad supersedes"), default="")


def link_problems(link: dict) -> list[str]:
    problems = []
    if not link["proof"]:
        problems.append(f"the new notice does not say that it supersedes {link['old_code']}")
    # Also prevents two notices that replace each other. An old notice that is not loaded has
    # no date to compare.
    if link["old_effective_on"] and link["effective_on"] <= link["old_effective_on"]:
        problems.append("the new notice does not start later than the old one")
    if link["access_level"] == "manager" and link["old_access_level"] == "technician":
        problems.append("technicians can read the old notice but not the new one")
    return problems


async def decide_link(conn: AsyncConnection, link: dict, status: str) -> None:
    if status == "approved" and link["problems"]:
        raise ValueError(f"This link cannot be approved: {'; '.join(link['problems'])}.")
    await conn.execute(
        "UPDATE supersessions SET review_status = %s WHERE id = %s", (status, link["id"])
    )
