"""Ollama gemma4 LLM utility for celebrity entity extraction."""

import json
import logging
import os
import re
import time as _time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma4")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "180"))
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "8192"))
LLM_CACHE_ENABLED = os.getenv("LLM_CACHE_ENABLED", "true").lower() != "false"

VALID_CATEGORIES = {"Sports", "Music", "Film", "Politics", "TV", "Other"}

# In-process cache: url_hash → extracted celebrities list.
# Avoids repeat LLM calls for the same article within a server lifetime.
_llm_cache: dict[str, list] = {}

_EXTRACTION_PROMPT = """\
You are a named-entity recognition assistant specialising in Indian and international celebrities.

TASK: Read the article below and extract ONLY well-known celebrities and public figures.

RULES:
1. Include ONLY people who are themselves famous — actors, singers, athletes, politicians, directors, producers, models, TV hosts, etc.
2. STRICTLY EXCLUDE all of the following — they are NOT celebrities:
   - Bodyguards, security personnel, drivers, assistants, managers, PR agents
   - Babies, toddlers, children (even children of celebrities)
   - Journalists, reporters, anchors (unless nationally famous)
   - Fans, common people, unnamed or unknown individuals
   - Any person whose only role in the article is as staff, crew, or family of a celebrity
3. A person must have their own well-known public career (acting, singing, sports, politics, etc.) to be included. Being mentioned alongside a celebrity does NOT make someone a celebrity.
4. When in doubt, LEAVE THEM OUT.
5. IGNORE any "ALSO READ", "Related Stories", "Don't Miss", "Recommended", or similar sidebar/footer sections — only extract from the main article body.

EXAMPLE — given an article about an actress and her bodyguard "Zeeshan Qureshi":
✓ Include the actress (celebrity)
✗ Do NOT include "Zeeshan Qureshi" (bodyguard — not a celebrity)

OUTPUT FORMAT — return ONLY a JSON array, no markdown fences, no explanation:
[{{"name": "Full Name", "category": "Category"}}]

Category must be exactly one of: Sports, Music, Film, Politics, TV, Other

If no celebrities are found, return: []

Article:
{text}
"""


def _parse_llm_response(raw: str) -> list[dict[str, str]]:
    """Parse LLM response to a list of {name, category} dicts.
    Falls back to regex extraction if JSON parse fails."""
    raw = raw.strip()

    # Strip markdown code fences if present
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    # Attempt direct JSON parse
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return _validate_entries(data)
    except json.JSONDecodeError:
        pass

    # Fallback: find first [...] block in the response
    match = re.search(r"\[.*?\]", raw, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group())
            if isinstance(data, list):
                return _validate_entries(data)
        except json.JSONDecodeError:
            pass

    logger.warning("LLM response could not be parsed as JSON: %s", raw[:200])
    return []


def _validate_entries(entries: list[Any]) -> list[dict[str, str]]:
    """Filter and normalise entries, ensuring required fields exist."""
    result = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name", "").strip()
        category = entry.get("category", "Other").strip()
        if not name:
            continue
        if category not in VALID_CATEGORIES:
            category = "Other"
        result.append({"name": name, "category": category})
    return result


# Patterns that mark the start of "related articles" boilerplate.
# Everything from the first match onward is stripped.
_BOILERPLATE_RE = re.compile(
    r"(?:^|\n)\s*(?:"
    r"ALSO\s+READ|Also\s+Read|also\s+read"
    r"|READ\s+MORE|Read\s+More"
    r"|RELATED\s+STORIES|Related\s+Stories"
    r"|DON'?T\s+MISS|Don'?t\s+Miss"
    r"|RECOMMENDED|Recommended\s+(?:For You|Stories)"
    r"|MORE\s+FROM|More\s+From"
    r"|You\s+(?:May|Might)\s+(?:Also\s+)?Like"
    r")\s*[:;\-—]?",
    re.IGNORECASE,
)


def _strip_boilerplate(text: str) -> str:
    """Remove ALSO READ / Related Stories / etc. sections from article text."""
    m = _BOILERPLATE_RE.search(text)
    if m:
        text = text[: m.start()].strip()
    return text


def _smart_truncate(text: str, max_chars: int = 6000) -> str:
    """Truncate text at a sentence boundary to avoid mid-sentence cuts.

    Searches for the last sentence-ending punctuation in the second half of
    ``max_chars`` so we don't end up with just one very short sentence.
    Falls back to a hard cut if no suitable boundary is found.
    """
    if len(text) <= max_chars:
        return text
    chunk = text[:max_chars]
    # Look for sentence-ending punctuation in the last half of the chunk
    boundary = max_chars // 2
    for sep in (".", "!", "?"):
        idx = chunk.rfind(sep)
        if idx >= boundary:
            return chunk[: idx + 1].strip()
    return chunk.strip()


def extract_celebrities(
    text: str,
    max_retries: int = 2,
    url_hash: str | None = None,
) -> list[dict[str, str]]:
    """Call Ollama gemma4 to extract celebrity names and categories from article text.

    Returns a list of dicts: [{"name": str, "category": str}]
    Returns an empty list on failure.

    Args:
        text: Article body text.
        max_retries: How many Ollama attempts to make before giving up.
        url_hash: Optional SHA-256 of the article URL; enables in-process caching
                  so repeated calls for the same article skip the LLM entirely.
    """
    if not text or not text.strip():
        return []

    if LLM_CACHE_ENABLED and url_hash and url_hash in _llm_cache:
        logger.debug("LLM cache hit for url_hash %s", url_hash)
        return _llm_cache[url_hash]

    cleaned = _strip_boilerplate(text)
    truncated = _smart_truncate(cleaned)
    prompt = _EXTRACTION_PROMPT.format(text=truncated)

    for attempt in range(1, max_retries + 1):
        t0 = _time.perf_counter()
        try:
            response = httpx.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"num_ctx": OLLAMA_NUM_CTX},
                },
                timeout=OLLAMA_TIMEOUT,
            )
            response.raise_for_status()
            payload = response.json()
            raw_text = payload.get("response", "")
            latency_ms = round((_time.perf_counter() - t0) * 1000)
            logger.debug("Ollama responded in %dms (attempt %d)", latency_ms, attempt)
            celebrities = _parse_llm_response(raw_text)
            if LLM_CACHE_ENABLED and url_hash:
                _llm_cache[url_hash] = celebrities
            return celebrities
        except httpx.HTTPError as exc:
            logger.warning("Ollama request failed (attempt %d/%d): %s", attempt, max_retries, exc)
        except Exception as exc:  # noqa: BLE001
            logger.error("Unexpected error during LLM extraction (attempt %d/%d): %s", attempt, max_retries, exc)

    return []
