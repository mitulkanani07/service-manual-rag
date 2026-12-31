"""The only file that talks to Google. Everything else calls these functions."""

import asyncio
import base64
import hashlib
from collections.abc import AsyncIterator, Awaitable
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app import cache
from app.config import settings

T = TypeVar("T", bound=BaseModel)


@lru_cache
def client() -> genai.Client:
    """Created on first use, so tests and demo mode work without an API key."""
    return genai.Client(api_key=settings.gemini_api_key)


async def in_time(call: Awaitable):
    """Never wait forever. Without a limit, a reached spending limit looks like a frozen app."""
    try:
        return await asyncio.wait_for(call, settings.gemini_timeout_seconds)
    except TimeoutError:
        raise TimeoutError(
            f"Gemini did not answer within {settings.gemini_timeout_seconds:g} seconds. It may be "
            "busy, or the spending limit of your Google project is reached. Please try again later."
        ) from None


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
    request = {
        "call": "json",
        "model": model,
        "system": system,
        "prompt": prompt,
        "schema": schema.model_json_schema(),
        "thinking": thinking,
        "image": hashlib.sha256(image_png).hexdigest() if image_png else None,
    }
    if saved := cache.load(request):
        return schema.model_validate_json(saved["text"]), Usage(**saved["usage"])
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
    result = await in_time(
        client().aio.interactions.create(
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
    )
    value, usage = schema.model_validate_json(result.output_text), _usage(model, result.usage)
    cache.save(request, {"text": result.output_text, "usage": asdict(usage)})
    return value, usage


async def stream_text(
    model: str, system: str, prompt: str, thinking: str = "low"
) -> AsyncIterator[str | Usage]:
    """Yield text pieces, then one final Usage object."""
    request = {
        "call": "stream",
        "model": model,
        "system": system,
        "prompt": prompt,
        "thinking": thinking,
    }
    if saved := cache.load(request):
        yield saved["text"]
        yield Usage(**saved["usage"])
        return
    text = ""
    stream = await in_time(
        client().aio.interactions.create(
            model=model,
            system_instruction=system,
            input=prompt,
            generation_config={"thinking_level": thinking},
            store=False,
            stream=True,
        )
    )
    events = aiter(stream)
    while (event := await in_time(anext(events, None))) is not None:
        if event.event_type == "step.start" and event.step.type == "model_output":
            # Usually empty, but the first words may arrive here. Never lose them.
            for part in event.step.content or []:
                if part.type == "text" and part.text:
                    text += part.text
                    yield part.text
        elif event.event_type == "step.delta" and event.delta.type == "text":
            text += event.delta.text
            yield event.delta.text
        elif event.event_type == "interaction.completed":
            usage = _usage(model, event.interaction.usage)
            cache.save(request, {"text": text, "usage": asdict(usage)})
            yield usage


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
        request = {
            "call": "embed",
            "model": settings.embed_model,
            "dim": settings.embed_dim,
            "texts": batch,
        }
        if saved := cache.load(request):
            vectors.extend(saved["vectors"])
            continue
        response = await in_time(
            client().aio.models.embed_content(
                model=settings.embed_model,
                contents=[types.Content(parts=[types.Part(text=t)]) for t in batch],
                config=types.EmbedContentConfig(output_dimensionality=settings.embed_dim),
            )
        )
        got = [e.values for e in response.embeddings]
        if len(got) != len(batch):
            raise RuntimeError(f"Sent {len(batch)} texts but got {len(got)} vectors")
        cache.save(request, {"vectors": got})
        vectors.extend(got)
        await asyncio.sleep(settings.embed_pause_seconds)
    return vectors
