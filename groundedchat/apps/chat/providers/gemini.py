"""Direct Gemini generation for Day 1's plain multimodal baseline."""

from __future__ import annotations

import os
import time
from typing import Any

from google import genai
from google.genai import types

from . import (
    GenerationRequest,
    GenerationResult,
    ProviderConfigurationError,
    ProviderError,
    ProviderRateLimitError,
)

SYSTEM_INSTRUCTION = (
    "You are GroundedChat, a careful educational assistant. Answer the user's "
    "request directly and clearly. You may describe your approach briefly, but "
    "never reveal hidden chain-of-thought or claim to expose private reasoning. "
    "If an attachment is present, use it as immediate context for this request; "
    "do not describe this as retrieval or RAG."
)


class GeminiGenerationProvider:
    """A deliberately small adapter around the official Google GenAI SDK."""

    provider_name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        client: genai.Client | None = None,
    ) -> None:
        self.api_key = (
            api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        ).strip()
        self._client = client

    def generate(self, request: GenerationRequest) -> GenerationResult:
        if not self.api_key and self._client is None:
            raise ProviderConfigurationError

        started = time.perf_counter()
        try:
            response = self._get_client().models.generate_content(
                model=request.model,
                contents=self._contents(request),
                config=self._config(request),
            )
        except Exception as error:  # SDK transport exceptions vary by release.
            raise self._classify_error(error) from error

        content, thought_summary = self._response_parts(response)
        if not content:
            raise ProviderError("Gemini returned an empty response.")

        return GenerationResult(
            content=content,
            provider=self.provider_name,
            model=request.model,
            thinking_level=request.thinking_level,
            thought_summary=thought_summary,
            latency_ms=round((time.perf_counter() - started) * 1000),
            usage=self._usage(response),
        )

    def _get_client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    @staticmethod
    def _contents(request: GenerationRequest) -> list[types.Content]:
        contents: list[types.Content] = []
        last_index = len(request.messages) - 1
        for index, message in enumerate(request.messages):
            role = "model" if message.role == "assistant" else "user"
            parts = [types.Part(text=message.content)]
            if index == last_index and request.attachments:
                parts.extend(
                    types.Part.from_bytes(
                        data=attachment.data,
                        mime_type=attachment.mime_type,
                    )
                    for attachment in request.attachments
                )
            contents.append(types.Content(role=role, parts=parts))
        return contents

    @staticmethod
    def _config(request: GenerationRequest) -> types.GenerateContentConfig:
        thinking_kwargs: dict[str, Any] = {"includeThoughts": True}
        if request.thinking_level != "default":
            thinking_kwargs["thinkingLevel"] = types.ThinkingLevel(
                request.thinking_level.upper(),
            )
        return types.GenerateContentConfig(
            systemInstruction=SYSTEM_INSTRUCTION,
            maxOutputTokens=2048,
            thinkingConfig=types.ThinkingConfig(**thinking_kwargs),
        )

    @staticmethod
    def _response_parts(response: Any) -> tuple[str, str]:
        answer_parts: list[str] = []
        thought_parts: list[str] = []
        candidates = getattr(response, "candidates", None) or []
        if candidates:
            content = getattr(candidates[0], "content", None)
            for part in getattr(content, "parts", None) or []:
                text = getattr(part, "text", None)
                if not isinstance(text, str) or not text.strip():
                    continue
                if getattr(part, "thought", False):
                    thought_parts.append(text.strip())
                else:
                    answer_parts.append(text.strip())

        if not answer_parts and not thought_parts:
            fallback = getattr(response, "text", "")
            if isinstance(fallback, str):
                answer_parts.append(fallback.strip())
        return "\n\n".join(answer_parts).strip(), "\n\n".join(thought_parts).strip()

    @staticmethod
    def _usage(response: Any) -> dict[str, int]:
        usage = getattr(response, "usage_metadata", None)
        if usage is None:
            return {}
        names = {
            "input_tokens": "prompt_token_count",
            "output_tokens": "response_token_count",
            "thought_tokens": "thoughts_token_count",
            "total_tokens": "total_token_count",
        }
        return {
            key: value
            for key, name in names.items()
            if isinstance(value := getattr(usage, name, None), int)
        }

    def _classify_error(self, error: Exception) -> ProviderError:
        message = " ".join(str(error).split())
        status = getattr(error, "status_code", None) or getattr(error, "code", None)
        rate_limited = (
            status == 429
            or "429" in message
            or "RESOURCE_EXHAUSTED" in message.upper()
            or "RATE LIMIT" in message.upper()
            or "QUOTA" in message.upper()
        )
        if rate_limited:
            return ProviderRateLimitError
        return ProviderError(
            "Gemini request failed. Check the provider status and retry."
        )
