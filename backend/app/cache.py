"""Saves Gemini responses on disk, so the same test run is free the second time.

Off for normal use. Only the evaluation turns it on.
"""

import hashlib
import json
from contextvars import ContextVar
from pathlib import Path
from typing import Literal

CACHE_DIR = Path(__file__).parent.parent / ".cache"

# on: use saved responses. fresh: ask Gemini again and save the new response.
mode: Literal["off", "on", "fresh"] = "off"

# One entry for each request of the running question: True means it came from the disk.
from_disk: ContextVar[list[bool] | None] = ContextVar("from_disk", default=None)


def _file(request: dict) -> Path:
    """The name depends on everything we send. One changed word gives a new file."""
    text = json.dumps(request, sort_keys=True, ensure_ascii=False)
    return CACHE_DIR / f"{hashlib.sha256(text.encode()).hexdigest()}.json"


def load(request: dict) -> dict | None:
    if mode == "off":
        return None
    file = _file(request)
    hit = mode == "on" and file.exists()
    if (log := from_disk.get()) is not None:
        log.append(hit)
    return json.loads(file.read_text()) if hit else None


def save(request: dict, response: dict) -> None:
    if mode == "off":
        return
    CACHE_DIR.mkdir(exist_ok=True)
    file = _file(request)
    part = file.with_suffix(".part")
    part.write_text(json.dumps(response, ensure_ascii=False))
    part.replace(file)  # a stopped run never leaves half a file
