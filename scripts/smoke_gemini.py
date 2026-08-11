"""Small, opt-in Gemini configuration smoke tests.

This script is development tooling only. It does not belong to the Django
application and never persists embeddings or prints the API key.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

FLASH_LITE_MODEL = "gemini-3.5-flash-lite"
EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_DIMENSIONS = 768
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _safe_error(error: Exception, api_key: str) -> str:
    """Return a short error description with the configured key redacted."""
    message = str(error).replace(api_key, "[REDACTED]")
    message = " ".join(message.split())
    return message[:240] or error.__class__.__name__


def _response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    return text.strip() if isinstance(text, str) else ""


def _has_grounding_metadata(response: Any) -> bool:
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return False

    metadata = getattr(candidates[0], "grounding_metadata", None)
    if metadata is None:
        return False

    return any(
        getattr(metadata, field, None)
        for field in (
            "grounding_chunks",
            "grounding_supports",
            "search_entry_point",
            "web_search_queries",
        )
    )


def _generation_smoke(client: genai.Client, api_key: str) -> bool:
    try:
        response = client.models.generate_content(
            model=FLASH_LITE_MODEL,
            contents="Reply with the exact marker READY.",
            config=types.GenerateContentConfig(maxOutputTokens=8),
        )
    except Exception as error:  # SDK errors vary by transport and endpoint.
        print(f"Generation: FAIL — {_safe_error(error, api_key)}")
        return False

    if not _response_text(response):
        print("Generation: FAIL — response was empty")
        return False

    print(f"Generation: PASS — {FLASH_LITE_MODEL}")
    return True


def _embedding_smoke(client: genai.Client, api_key: str) -> bool:
    try:
        response = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents="GroundedChat embedding smoke.",
            config=types.EmbedContentConfig(
                outputDimensionality=EMBEDDING_DIMENSIONS,
            ),
        )
    except Exception as error:  # SDK errors vary by transport and endpoint.
        print(f"Embedding: FAIL — {_safe_error(error, api_key)}")
        return False

    embeddings = getattr(response, "embeddings", None) or []
    values = getattr(embeddings[0], "values", None) if embeddings else None
    if len(embeddings) != 1 or values is None:
        print("Embedding: FAIL — response did not contain one vector")
        return False
    if len(values) != EMBEDDING_DIMENSIONS:
        print(
            "Embedding: FAIL — expected "
            f"{EMBEDDING_DIMENSIONS} dimensions, received {len(values)}",
        )
        return False

    print(f"Embedding: PASS — {EMBEDDING_MODEL} @ {EMBEDDING_DIMENSIONS}")
    return True


def _search_smoke(client: genai.Client, api_key: str) -> None:
    """Run one non-fatal Search grounding capability probe."""
    try:
        response = client.models.generate_content(
            model=FLASH_LITE_MODEL,
            contents="What is one current technology news headline today?",
            config=types.GenerateContentConfig(
                maxOutputTokens=64,
                tools=[types.Tool(googleSearch=types.GoogleSearch())],
            ),
        )
    except Exception as error:  # Search availability varies by account/region.
        print(f"Search grounding: FAIL — {_safe_error(error, api_key)}")
        return

    if not _response_text(response):
        print("Search grounding: FAIL — response was empty")
        return
    if not _has_grounding_metadata(response):
        print("Search grounding: FAIL — no grounding metadata returned")
        return

    print("Search grounding: PASS — grounding metadata returned")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--search",
        action="store_true",
        help="Run exactly one Search grounding capability probe instead.",
    )
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        if args.search:
            print("Search grounding: SKIPPED — GEMINI_API_KEY is not configured")
        else:
            print("Generation: SKIPPED — GEMINI_API_KEY is not configured")
            print("Embedding: SKIPPED — GEMINI_API_KEY is not configured")
        return 0

    try:
        client = genai.Client(api_key=api_key)
    except Exception as error:
        reason = _safe_error(error, api_key)
        if args.search:
            print(f"Search grounding: FAIL — {reason}")
            return 0
        print(f"Generation: FAIL — {reason}")
        print(f"Embedding: FAIL — {reason}")
        return 1

    if args.search:
        _search_smoke(client, api_key)
        return 0

    generation_ok = _generation_smoke(client, api_key)
    embedding_ok = _embedding_smoke(client, api_key)
    return 0 if generation_ok and embedding_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
