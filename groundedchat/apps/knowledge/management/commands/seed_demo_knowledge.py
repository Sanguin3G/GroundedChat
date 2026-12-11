"""Create and index the tracked fictional Vietnam demo knowledge bases."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from groundedchat.apps.knowledge.models import KnowledgeBase, KnowledgeDocument
from groundedchat.apps.knowledge.services.fake_runtime import (
    FakeEmbeddingProvider,
    iter_sample_bases,
)
from groundedchat.apps.knowledge.services.indexing import (
    checksum_bytes,
    document_type_for_name,
    index_document,
)
from groundedchat.apps.knowledge.services.transcription import (
    FakeAudioTranscriptionProvider,
    TranscriptResult,
    TranscriptSegment,
)

MIME_TYPES = {
    ".md": "text/markdown",
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
}


class Command(BaseCommand):
    help = "Create/update and index the tracked fictional demo knowledge corpus."

    def add_arguments(self, parser):
        parser.add_argument(
            "--base",
            choices=[path.name for path in iter_sample_bases()],
            help="Seed only one demo knowledge base.",
        )
        parser.add_argument(
            "--provider",
            choices=("real", "fake"),
            default="real",
            help=(
                "fake: hashed embeddings and the tracked transcript sidecar, "
                "no Gemini calls (offline UI demos)."
            ),
        )

    def handle(self, *args, **options):
        bases = [
            path
            for path in iter_sample_bases()
            if not options.get("base") or path.name == options["base"]
        ]
        fake = options["provider"] == "fake"
        total = sum(self._seed_base(base_dir, fake=fake) for base_dir in bases)
        self.stdout.write(
            self.style.SUCCESS(
                _ascii(
                    f"Demo knowledge seed complete: {total} documents indexed or already ready."
                )
            )
        )

    def _seed_base(self, directory: Path, *, fake: bool) -> int:
        manifest_path = directory / "manifest.json"
        if not manifest_path.exists():
            raise CommandError(f"Missing demo manifest: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        base_data = manifest["knowledge_base"]
        knowledge_base, _created = KnowledgeBase.objects.update_or_create(
            slug=base_data["slug"],
            defaults={
                "name": base_data["name"],
                "description": base_data["description"],
                "is_demo": bool(base_data.get("is_demo", True)),
                "sample_questions": list(base_data.get("sample_questions", [])),
            },
        )
        indexed = 0
        for item in manifest["documents"]:
            path = directory / item["filename"]
            data = path.read_bytes()
            document, created = KnowledgeDocument.objects.get_or_create(
                knowledge_base=knowledge_base,
                sha256=checksum_bytes(data),
                defaults=_document_fields(item, path, data),
            )
            if not created and document.status == KnowledgeDocument.STATUS_READY:
                self.stdout.write(_ascii(f"  already ready: {document.title}"))
                indexed += 1
                continue
            for field, value in _document_fields(item, path, data).items():
                setattr(document, field, value)
            document.file.save(path.name, ContentFile(data), save=False)
            document.save()
            self.stdout.write(
                _ascii(f"  indexing: {knowledge_base.name} / {item['title']}")
            )
            index_document(document, **_fake_providers(directory, item) if fake else {})
            indexed += 1
        return indexed


def _document_fields(item, path: Path, data: bytes) -> dict[str, object]:
    fields = {
        "title": item["title"],
        "original_name": path.name,
        "mime_type": MIME_TYPES.get(path.suffix.lower(), "application/octet-stream"),
        "size_bytes": len(data),
        "document_type": document_type_for_name(path.name),
        "is_overview": bool(item.get("is_overview", False)),
        "version": item.get("version", ""),
        "authority_rank": int(item.get("authority_rank", 0)),
        "office_scope": item.get("office_scope", ""),
        "department_scope": item.get("department_scope", ""),
    }
    if item.get("effective_date"):
        fields["effective_date"] = date.fromisoformat(item["effective_date"])
    return fields


def _fake_providers(directory: Path, item) -> dict[str, object]:
    """Offline seeding: hashed embeddings; audio uses its tracked transcript."""
    providers: dict[str, object] = {"embedding_provider": FakeEmbeddingProvider()}
    transcript_file = item.get("transcript_filename")
    if transcript_file:
        payload = json.loads((directory / transcript_file).read_text(encoding="utf-8"))
        providers["transcription_provider"] = FakeAudioTranscriptionProvider(
            TranscriptResult(
                language=payload.get("language", ""),
                segments=[
                    TranscriptSegment(
                        float(segment["start_seconds"]),
                        float(segment["end_seconds"]),
                        str(segment["text"]),
                    )
                    for segment in payload["segments"]
                ],
            )
        )
    return providers


def _ascii(value: str) -> str:
    """Keep management output usable on legacy Windows console encodings."""
    return value.encode("ascii", errors="replace").decode("ascii")
