"""Rebuild a temporary database, vector index, audio transcript, and graph locally."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import django
from django.core import management
from django.core.files.base import ContentFile


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()
    from django.conf import settings
    from django.db import connection

    runtime = (
        Path(__file__).resolve().parents[1] / "data" / "clean-runtime-check"
    ).resolve()
    if runtime.exists():
        shutil.rmtree(runtime)
    runtime.mkdir(parents=True)
    settings.DATABASES["default"]["NAME"] = str(runtime / "db.sqlite3")
    settings.MEDIA_ROOT = runtime / "media"
    settings.TRANSCRIPT_ROOT = settings.MEDIA_ROOT / "transcripts"
    settings.CHROMA_PERSIST_DIRECTORY = runtime / "chroma"
    connection.close()
    connection.settings_dict["NAME"] = str(runtime / "db.sqlite3")
    management.call_command("migrate", verbosity=0, interactive=False)

    from groundedchat.apps.knowledge.models import KnowledgeBase, KnowledgeDocument
    from groundedchat.apps.knowledge.services.fake_runtime import FakeEmbeddingProvider
    from groundedchat.apps.knowledge.services.graph import (
        FakeGraphExtractionProvider,
        build_graph,
        compare_retrieval,
    )
    from groundedchat.apps.knowledge.services.indexing import (
        checksum_bytes,
        index_document,
    )
    from groundedchat.apps.knowledge.services.transcription import (
        FakeAudioTranscriptionProvider,
    )
    from groundedchat.apps.knowledge.services.vector_store import ChromaKnowledgeStore

    base = KnowledgeBase.objects.create(
        name="Clean runtime KB", slug="clean-runtime-kb"
    )
    store = ChromaKnowledgeStore(settings.CHROMA_PERSIST_DIRECTORY)
    embedder = FakeEmbeddingProvider()
    text = KnowledgeDocument.objects.create(
        knowledge_base=base,
        title="Returns policy",
        original_name="returns.md",
        mime_type="text/markdown",
        size_bytes=72,
        sha256=checksum_bytes(
            b"Official sellers accept defective electronics returns with the order record."
        ),
        document_type="md",
    )
    text.file.save(
        "returns.md",
        ContentFile(
            "Official sellers accept defective electronics returns with the order record."
        ),
        save=True,
    )
    audio_data = b"RIFF" + b"\x00" * 4 + b"WAVE"
    audio = KnowledgeDocument.objects.create(
        knowledge_base=base,
        title="Returns meeting",
        original_name="meeting.wav",
        mime_type="audio/wav",
        size_bytes=len(audio_data),
        sha256=checksum_bytes(audio_data),
        document_type="audio",
    )
    audio.file.save("meeting.wav", ContentFile(audio_data), save=True)
    index_document(text, embedding_provider=embedder, vector_store=store)
    index_document(
        audio,
        embedding_provider=embedder,
        vector_store=store,
        transcription_provider=FakeAudioTranscriptionProvider(),
    )
    graph = build_graph(base, FakeGraphExtractionProvider(), store)
    comparison = compare_retrieval(
        base,
        "defective electronics returns",
        embedding_provider=embedder,
        vector_store=store,
    )
    audio.refresh_from_db()
    vector_count_before_delete = store.collection_for(base).count()
    store.delete_document(base, audio.pk)
    transcript_path = settings.MEDIA_ROOT / audio.transcript_path
    if transcript_path.is_file():
        transcript_path.unlink()
    audio.file.delete(save=False)
    audio.delete()
    vector_count_after_delete = store.collection_for(base).count()
    print(f"runtime={runtime}")
    print(f"text_status={text.status} audio_status=ready")
    print(f"audio_chunks={audio.chunk_count} audio_duration={audio.duration_seconds}")
    print(f"vector_count_before_delete={vector_count_before_delete}")
    print(f"vector_count_after_delete={vector_count_after_delete}")
    print(f"graph_nodes={graph['nodes']} graph_edges={graph['edges']}")
    print(
        f"lab_vector_retained={len(comparison['vector']['retained'])} lab_graph_evidence={len(comparison['graph_evidence'])}"
    )
    print(f"audio_deleted={not KnowledgeDocument.objects.filter(pk=audio.pk).exists()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
