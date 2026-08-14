"""Run one isolated real-provider Audio RAG smoke without touching project data."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
from pathlib import Path

import django
from django.core import management
from django.core.files.base import ContentFile


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="Short local MP3, WAV, or M4A fixture")
    parser.add_argument(
        "--question",
        default="What does the recording say about defective electronics returns?",
    )
    parser.add_argument(
        "--runtime", type=Path, default=Path("data/audio-smoke-runtime")
    )
    args = parser.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    from django.conf import settings
    from django.db import connection

    runtime = args.runtime.resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    settings.DATABASES["default"]["NAME"] = str(runtime / "db.sqlite3")
    settings.MEDIA_ROOT = runtime / "media"
    settings.TRANSCRIPT_ROOT = settings.MEDIA_ROOT / "transcripts"
    settings.CHROMA_PERSIST_DIRECTORY = runtime / "chroma"
    connection.close()
    connection.settings_dict["NAME"] = str(runtime / "db.sqlite3")
    management.call_command("migrate", verbosity=0, interactive=False)

    from groundedchat.apps.chat.models import Conversation
    from groundedchat.apps.chat.providers.gemini import GeminiGenerationProvider
    from groundedchat.apps.chat.services.generation import send_message
    from groundedchat.apps.knowledge.models import KnowledgeBase, KnowledgeDocument
    from groundedchat.apps.knowledge.services.embeddings import GeminiEmbeddingProvider
    from groundedchat.apps.knowledge.services.indexing import (
        checksum_bytes,
        index_document,
    )
    from groundedchat.apps.knowledge.services.transcription import (
        GeminiAudioTranscriptionProvider,
    )
    from groundedchat.apps.knowledge.services.vector_store import ChromaKnowledgeStore

    data = args.audio.read_bytes()
    mime_type = mimetypes.guess_type(args.audio.name)[0] or "application/octet-stream"
    knowledge_base = KnowledgeBase.objects.create(
        name="Audio smoke KB",
        slug="audio-smoke-kb",
        description="Temporary real-provider Audio RAG smoke.",
    )
    document = KnowledgeDocument(
        knowledge_base=knowledge_base,
        title=args.audio.stem,
        original_name=args.audio.name,
        mime_type=mime_type,
        size_bytes=len(data),
        sha256=checksum_bytes(data),
        document_type="audio",
    )
    document.file.save(args.audio.name, ContentFile(data), save=False)
    document.save()

    class CountingTranscription:
        def __init__(self):
            self.calls = 0
            self.provider = GeminiAudioTranscriptionProvider(
                api_key=settings.GEMINI_API_KEY
            )

        def transcribe(self, data, mime_type, filename):
            self.calls += 1
            return self.provider.transcribe(data, mime_type, filename)

    class CountingEmbedding:
        def __init__(self):
            self.document_calls = 0
            self.query_calls = 0
            self.provider = GeminiEmbeddingProvider()

        def embed_documents(self, texts):
            self.document_calls += 1
            return self.provider.embed_documents(texts)

        def embed_query(self, text):
            self.query_calls += 1
            return self.provider.embed_query(text)

    class CountingGeneration:
        def __init__(self):
            self.generation_calls = 0
            self.verifier_calls = 0
            self.provider = GeminiGenerationProvider(api_key=settings.GEMINI_API_KEY)

        def generate(self, request):
            self.generation_calls += 1
            return self.provider.generate(request)

        def generate_structured(self, request):
            self.verifier_calls += 1
            return self.provider.generate_structured(request)

    transcription = CountingTranscription()
    embedding = CountingEmbedding()
    generation = CountingGeneration()
    store = ChromaKnowledgeStore(settings.CHROMA_PERSIST_DIRECTORY)
    index_document(
        document,
        embedding_provider=embedding,
        vector_store=store,
        transcription_provider=transcription,
    )
    document.refresh_from_db()
    transcript = json.loads(
        (settings.MEDIA_ROOT / document.transcript_path).read_text(encoding="utf-8")
    )
    conversation = Conversation.objects.create(
        title="Audio smoke",
        model=settings.GEMINI_DEFAULT_MODEL,
        thinking_level="low",
        knowledge_base=knowledge_base,
        rag_strategy="balanced",
        exploration_enabled=False,
    )
    assistant = send_message(
        conversation,
        args.question,
        [],
        provider=generation,
        retrieval_provider=embedding,
        vector_store=store,
        verifier_provider=generation,
    )
    retained = assistant.generation_metadata.get("grounding", {}).get("retained", [])
    print(f"audio={document.original_name}")
    print(f"duration_seconds={document.duration_seconds}")
    print(f"segments={len(transcript.get('segments', []))}")
    print(f"chunks={document.chunk_count}")
    print(f"question={args.question}")
    print(
        f"retrieved_timestamps={[(item.get('start_seconds'), item.get('end_seconds')) for item in retained if item.get('source_kind') == 'audio']}"
    )
    print(
        f"citations={assistant.generation_metadata.get('grounding', {}).get('citations', [])}"
    )
    print(f"transcription_calls={transcription.calls}")
    print(f"embedding_document_calls={embedding.document_calls}")
    print(f"embedding_query_calls={embedding.query_calls}")
    print(f"generation_calls={generation.generation_calls}")
    print(f"verifier_calls={generation.verifier_calls}")
    print(f"answer_status={assistant.generation_metadata.get('answer_status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
