"""Small timestamp-preserving audio transcription seam."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from django.conf import settings
from google import genai
from google.genai import types


@dataclass(frozen=True)
class TranscriptSegment:
    start_seconds: float
    end_seconds: float
    text: str
    speaker: str = ""


@dataclass(frozen=True)
class TranscriptResult:
    segments: list[TranscriptSegment]
    language: str = ""


def transcript_from_payload(payload: object) -> TranscriptResult:
    """Validate transcript JSON; raises KeyError, TypeError, or ValueError."""
    if not isinstance(payload, dict):
        raise TypeError("Transcript payload must be an object.")
    segments = [
        TranscriptSegment(
            max(0.0, float(item["start_seconds"])),
            max(0.0, float(item["end_seconds"])),
            " ".join(str(item["text"]).split()),
            str(item.get("speaker", "") or ""),
        )
        for item in payload.get("segments", [])
        if float(item["end_seconds"]) > float(item["start_seconds"])
        and str(item.get("text", "")).strip()
    ]
    return TranscriptResult(
        segments=segments, language=str(payload.get("language", "") or "")
    )


def transcript_path(document) -> Path | None:
    if not document.transcript_path:
        return None
    return Path(settings.MEDIA_ROOT) / document.transcript_path


def read_transcript(document) -> TranscriptResult | None:
    """Read a persisted transcript sidecar without invoking a provider."""
    path = transcript_path(document)
    if path is None:
        return None
    try:
        return transcript_from_payload(json.loads(path.read_text(encoding="utf-8")))
    except OSError, KeyError, TypeError, ValueError:
        return None


def write_transcript(document, result: TranscriptResult) -> str:
    """Persist a transcript sidecar under MEDIA_ROOT and return its relative path."""
    relative = Path("transcripts") / f"{document.pk}-{document.sha256[:12]}.json"
    path = Path(settings.MEDIA_ROOT) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "language": result.language,
        "segments": [
            {
                "start_seconds": segment.start_seconds,
                "end_seconds": segment.end_seconds,
                "text": segment.text,
                "speaker": segment.speaker,
            }
            for segment in result.segments
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return relative.as_posix()


def delete_transcript(document) -> None:
    path = transcript_path(document)
    if path is not None and path.is_file():
        path.unlink()


class AudioTranscriptionProvider(Protocol):
    def transcribe(
        self, data: bytes, mime_type: str, filename: str
    ) -> TranscriptResult:
        """Transcribe one bounded audio source with timestamped segments."""


def get_transcription_provider() -> AudioTranscriptionProvider:
    from groundedchat.apps.chat.providers import fake_providers_enabled

    if fake_providers_enabled():
        return FakeAudioTranscriptionProvider()
    return GeminiAudioTranscriptionProvider(api_key=settings.GEMINI_API_KEY)


class FakeAudioTranscriptionProvider:
    def __init__(self, result: TranscriptResult | None = None) -> None:
        self.result = result or TranscriptResult(
            language="en",
            segments=[
                TranscriptSegment(
                    0,
                    18,
                    "The official store accepts defective electronics returns with the order record.",
                ),
                TranscriptSegment(
                    18,
                    36,
                    "Support reviews the product category and the applicable return window.",
                ),
            ],
        )
        self.calls: list[tuple[str, str]] = []

    def transcribe(
        self, data: bytes, mime_type: str, filename: str
    ) -> TranscriptResult:
        del data
        self.calls.append((mime_type, filename))
        return self.result


class GeminiAudioTranscriptionProvider:
    """Gemini structured transcription adapter; no diarization is assumed."""

    def __init__(
        self, api_key: str | None = None, client: genai.Client | None = None
    ) -> None:
        self.api_key = (
            api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        ).strip()
        self._client = client

    def transcribe(
        self, data: bytes, mime_type: str, filename: str
    ) -> TranscriptResult:
        if not self.api_key and self._client is None:
            raise ValueError("Gemini is not configured for audio transcription.")
        response = self._get_client().models.generate_content(
            model=settings.GEMINI_DEFAULT_MODEL,
            contents=[
                (
                    "Transcribe this private knowledge-base audio file. Return only "
                    "speech explicitly present in the audio, split into short adjacent "
                    "segments with seconds from the start. Do not infer speakers or facts. "
                    f"Filename: {filename}"
                ),
                types.Part.from_bytes(data=data, mime_type=mime_type),
            ],
            config=types.GenerateContentConfig(
                responseMimeType="application/json",
                responseSchema={
                    "type": "OBJECT",
                    "properties": {
                        "language": {"type": "STRING"},
                        "segments": {
                            "type": "ARRAY",
                            "items": {
                                "type": "OBJECT",
                                "properties": {
                                    "start_seconds": {"type": "NUMBER"},
                                    "end_seconds": {"type": "NUMBER"},
                                    "text": {"type": "STRING"},
                                },
                                "required": [
                                    "start_seconds",
                                    "end_seconds",
                                    "text",
                                ],
                            },
                        },
                    },
                    "required": ["segments"],
                },
                maxOutputTokens=4096,
            ),
        )
        content = getattr(response, "text", "") or ""
        try:
            result = transcript_from_payload(json.loads(content))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("Gemini returned an invalid audio transcript.") from error
        if not result.segments:
            raise ValueError("The audio contained no usable transcript segments.")
        return result

    def _get_client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client
