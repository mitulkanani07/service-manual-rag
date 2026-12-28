"""The only file that talks to Google. Everything else calls these functions."""

import asyncio
import base64
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.config import settings

T = TypeVar("T", bound=BaseModel)


@lru_cache
def client() -> genai.Client:
    """Created on first use, so tests and demo mode work without an API key."""
    return genai.Client(api_key=settings.gemini_api_key)


@dataclass
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0  # includes thinking tokens, which are billed as output


def _usage(model: str, raw) -> Usage:
    if raw is None:
        return Usage(model)
    out = (raw.total_output_tokens or 0) + (raw.total_thought_tokens or 0)
    return Usage(model, raw.total_input_tokens or 0, out)


async def generate_json(
    model: str,
    system: str,
    prompt: str,
    schema: type[T],
    thinking: str = "low",
    image_png: bytes | None = None,
) -> tuple[T, Usage]:
    """Ask Gemini for an answer that matches a Pydantic schema."""
    parts: list[dict] = []
    if image_png:
        parts.append(
            {
                "type": "image",
                "mime_type": "image/png",
                "data": base64.b64encode(image_png).decode(),
            }
        )
    parts.append({"type": "text", "text": prompt})
    result = await client().aio.interactions.create(
        model=model,
        system_instruction=system,
        input=parts,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": schema.model_json_schema(),
        },
        generation_config={"thinking_level": thinking},
        store=False,
    )
    return schema.model_validate_json(result.output_text), _usage(model, result.usage)


async def stream_text(
    model: str, system: str, prompt: str, thinking: str = "low"
) -> AsyncIterator[str | Usage]:
    """Yield text pieces, then one final Usage object."""
    stream = await client().aio.interactions.create(
        model=model,
        system_instruction=system,
        input=prompt,
        generation_config={"thinking_level": thinking},
        store=False,
        stream=True,
    )
    async for event in stream:
        if event.event_type == "step.delta" and event.delta.type == "text":
            yield event.delta.text
        elif event.event_type == "interaction.completed":
            yield _usage(model, event.interaction.usage)


def as_query(text: str) -> str:
    return f"task: search result | query: {text}"


def as_document(title: str, text: str) -> str:
    return f"title: {title} | text: {text}"


async def embed(texts: list[str]) -> list[list[float]]:
    """One vector per text. Each text needs its own Content object, because a plain
    list of strings gives a single combined vector with gemini-embedding-2."""
    vectors: list[list[float]] = []
    for start in range(0, len(texts), 50):
        batch = texts[start : start + 50]
        response = await client().aio.models.embed_content(
            model=settings.embed_model,
            contents=[types.Content(parts=[types.Part(text=t)]) for t in batch],
            config=types.EmbedContentConfig(output_dimensionality=settings.embed_dim),
        )
        got = [e.values for e in response.embeddings]
        if len(got) != len(batch):
            raise RuntimeError(f"Sent {len(batch)} texts but got {len(got)} vectors")
        vectors.extend(got)
        await asyncio.sleep(settings.embed_pause_seconds)
    return vectors
