"""Direct Gemini generation for plain and structured grounded answers."""

from __future__ import annotations

import json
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
    StructuredGenerationRequest,
)

SYSTEM_INSTRUCTION = (
    "You are GroundedChat, a careful educational assistant. Answer the user's "
    "request directly and clearly. You may describe your approach briefly, but "
    "never reveal hidden chain-of-thought or claim to expose private reasoning. "
    "If an attachment is present, use it as immediate context for this request; "
    "do not describe this as retrieval or RAG."
)
GROUNDED_SYSTEM_INSTRUCTION = (
    "You are GroundedChat in grounded knowledge mode. Answer factual claims "
    "using only the supplied evidence from the selected knowledge base. "
    "Classify the answer as supported, partial, contradicted, or insufficient. "
    "Relevant evidence that contradicts the user's premise is contradicted, "
    "not insufficient. In Hybrid mode, clearly separate general domain context "
    "from company-specific claims. Never infer facts about fictional companies "
    "from real-world namesakes. Company-specific claims require supplied evidence. "
    "When relevant evidence conflicts, prefer the latest applicable addendum, "
    "then a specific policy, then a general handbook or FAQ; use effective dates "
    "and authority metadata rather than guessing. "
    "Return a small JSON object with status, answer_markdown, citations, "
    "general_context_markdown, and explore_questions. Citations may only use "
    "the supplied evidence IDs. Never reveal hidden chain-of-thought."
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
            raise ProviderConfigurationError()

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
        grounding_result: dict[str, object] | None = None
        if request.grounding is not None:
            content, grounding_result = self._parse_grounded_output(content)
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
            grounding=grounding_result,
        )

    def generate_structured(
        self, request: StructuredGenerationRequest
    ) -> dict[str, object]:
        """Run one bounded JSON request for non-chat product assistance."""
        if not self.api_key and self._client is None:
            raise ProviderConfigurationError()
        try:
            response = self._get_client().models.generate_content(
                model=request.model,
                contents=request.prompt,
                config=types.GenerateContentConfig(
                    systemInstruction=request.system_instruction,
                    responseMimeType="application/json",
                    responseSchema=request.schema,
                    maxOutputTokens=request.max_output_tokens,
                ),
            )
        except Exception as error:
            raise self._classify_error(error) from error
        content, _thought_summary = self._response_parts(response)
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as error:
            raise ProviderError(
                "Gemini returned invalid structured exploration data."
            ) from error
        if not isinstance(payload, dict):
            raise ProviderError("Gemini returned invalid structured exploration data.")
        return payload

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
            if index == last_index and request.grounding:
                parts[0] = types.Part(
                    text=_grounded_prompt(message.content, request.grounding)
                )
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
        config_kwargs: dict[str, Any] = {
            "systemInstruction": GROUNDED_SYSTEM_INSTRUCTION
            if request.grounding
            else SYSTEM_INSTRUCTION,
            "maxOutputTokens": 2048,
            "thinkingConfig": types.ThinkingConfig(**thinking_kwargs),
        }
        if request.grounding:
            config_kwargs.update(
                {
                    "responseMimeType": "application/json",
                    "responseSchema": {
                        "type": "OBJECT",
                        "properties": {
                            "status": {
                                "type": "STRING",
                                "enum": [
                                    "supported",
                                    "partial",
                                    "contradicted",
                                    "insufficient",
                                ],
                            },
                            "answer_markdown": {"type": "STRING"},
                            "citations": {
                                "type": "ARRAY",
                                "items": {"type": "STRING"},
                            },
                            "general_context_markdown": {"type": "STRING"},
                            "explore_questions": {
                                "type": "ARRAY",
                                "items": {"type": "STRING"},
                            },
                        },
                        "required": [
                            "status",
                            "answer_markdown",
                            "citations",
                            "general_context_markdown",
                            "explore_questions",
                        ],
                    },
                },
            )
        return types.GenerateContentConfig(
            **config_kwargs,
        )

    @staticmethod
    def _parse_grounded_output(content: str) -> tuple[str, dict[str, object]]:
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as error:
            raise ProviderError(
                "Gemini returned an invalid grounded response. The answer was not rendered.",
            ) from error
        if not isinstance(payload, dict):
            raise ProviderError("Gemini returned an invalid grounded response.")
        answer = str(payload.get("answer_markdown", "")).strip()
        citations = payload.get("citations", [])
        if not isinstance(citations, list):
            citations = []
        explore_questions = payload.get("explore_questions", [])
        if not isinstance(explore_questions, list):
            explore_questions = []
        return answer, {
            "status": str(payload.get("status", "insufficient")),
            "citations": [str(item) for item in citations],
            "general_context_markdown": str(
                payload.get("general_context_markdown", "") or ""
            ),
            "explore_questions": [str(item) for item in explore_questions],
        }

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
        status = getattr(error, "code", None) or getattr(error, "status_code", None)
        rate_limited = (
            status == 429
            or "429" in message
            or "RESOURCE_EXHAUSTED" in message.upper()
            or "RATE LIMIT" in message.upper()
            or "QUOTA" in message.upper()
        )
        if rate_limited:
            return ProviderRateLimitError()
        return ProviderError(
            "Gemini request failed. Check the provider status and retry."
        )


def _grounded_prompt(question: str, grounding: dict[str, object]) -> str:
    evidence = grounding.get("evidence", [])
    mode = grounding.get("mode", "balanced")
    allow_general_context = bool(grounding.get("allow_general_context"))
    lines = [
        f"Selected knowledge base: {grounding.get('knowledge_base', 'selected base')}",
        f"Grounding mode: {mode}",
        "Use only the evidence below for knowledge-base factual claims.",
        "The selected company and its documents are fictional and unrelated to real-world namesakes.",
        "Classify the answer as supported, partial, contradicted, or insufficient.",
        "If the question contains a false premise and evidence corrects it, use contradicted.",
        "If only part of a compound question is supported, use partial and identify the gap.",
        (
            "In general_context_markdown, you may add clearly general domain explanation, "
            "but never add an unsupported fact about the selected company."
            if allow_general_context
            else "Do not use general knowledge to fill gaps. Set general_context_markdown to an empty string."
        ),
        (
            "If exploration is enabled, include at most three useful follow-up questions "
            "whose answers are represented by the evidence."
            if grounding.get("exploration_enabled")
            else "Set explore_questions to an empty array."
        ),
        "",
        f"Question:\n{question}",
    ]
    # Repair context must precede the evidence block so that "Evidence:" heads
    # only evidence items.
    repair = grounding.get("repair")
    if isinstance(repair, dict):
        lines.extend(
            [
                "",
                "This is the single allowed repair pass.",
                f"Original answer:\n{repair.get('original_answer', '')}",
                f"Verifier findings:\n{json.dumps(repair.get('issues', {}), ensure_ascii=False)}",
                str(repair.get("instruction", "")),
                "Return only the repaired grounded JSON object; do not mention the repair process.",
            ]
        )
    lines.extend(["", "Evidence:"])
    for item in evidence if isinstance(evidence, list) else []:
        if not isinstance(item, dict):
            continue
        location = f" page {item.get('page_number')}" if item.get("page_number") else ""
        if item.get("start_seconds") is not None:
            location = f" {item.get('start_seconds')}–{item.get('end_seconds')} seconds"
        lines.append(
            f"{item.get('evidence_id')}: {item.get('title')}"
            f"{location} (authority={item.get('authority_rank', 0)}, "
            f"version={item.get('version', '')}, effective={item.get('effective_date', '')})\n"
            f"{item.get('text', '')}",
        )
    return "\n".join(lines)
