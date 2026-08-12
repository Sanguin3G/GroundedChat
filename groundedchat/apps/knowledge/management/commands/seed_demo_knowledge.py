"""Create and index the tracked fictional Vietnam demo knowledge bases."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from groundedchat.apps.knowledge.models import KnowledgeBase, KnowledgeDocument
from groundedchat.apps.knowledge.services.indexing import checksum_bytes, index_document


class Command(BaseCommand):
    help = "Create/update and index the tracked fictional demo knowledge corpus."

    def add_arguments(self, parser):
        parser.add_argument(
            "--base",
            choices=("macrosoft-vietnam", "sam-di-vietnam", "vinaquick-motors"),
            help="Seed only one demo knowledge base.",
        )

    def handle(self, *args, **options):
        root = Path(__file__).resolve().parents[5] / "samples" / "knowledge"
        names = (
            [options["base"]]
            if options.get("base")
            else [
                "macrosoft-vietnam",
                "sam-di-vietnam",
                "vinaquick-motors",
            ]
        )
        total = 0
        for slug in names:
            total += self._seed_base(root / slug)
        self.stdout.write(
            self.style.SUCCESS(
                _safe_console_text(
                    f"Demo knowledge seed complete: {total} documents indexed or already ready."
                )
            )
        )

    def _seed_base(self, directory: Path) -> int:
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
            },
        )
        indexed = 0
        for item in manifest["documents"]:
            path = directory / item["filename"]
            data = path.read_bytes()
            checksum = checksum_bytes(data)
            document, created = KnowledgeDocument.objects.get_or_create(
                knowledge_base=knowledge_base,
                sha256=checksum,
                defaults=self._document_defaults(item, path, data),
            )
            if created:
                self._update_document(document, item, path, data)
            else:
                if document.status == KnowledgeDocument.STATUS_READY:
                    self.stdout.write(
                        _safe_console_text(f"  already ready: {document.title}")
                    )
                    indexed += 1
                    continue
                self._update_document(document, item, path, data)
            self.stdout.write(
                _safe_console_text(
                    f"  indexing: {knowledge_base.name} / {item['title']}"
                )
            )
            index_document(document)
            indexed += 1
        return indexed

    @staticmethod
    def _document_defaults(item, path: Path, data: bytes) -> dict[str, object]:
        defaults = {
            "title": item["title"],
            "original_name": path.name,
            "mime_type": "text/markdown",
            "size_bytes": len(data),
            "document_type": "md",
            "is_overview": bool(item.get("is_overview", False)),
            "version": item.get("version", ""),
            "authority_rank": int(item.get("authority_rank", 0)),
            "office_scope": item.get("office_scope", ""),
            "department_scope": item.get("department_scope", ""),
        }
        if item.get("effective_date"):
            defaults["effective_date"] = date.fromisoformat(item["effective_date"])
        return defaults

    @classmethod
    def _update_document(cls, document, item, path, data) -> None:
        for field, value in cls._document_defaults(item, path, data).items():
            setattr(document, field, value)
        document.file.save(path.name, ContentFile(data), save=False)
        document.save()


def _safe_console_text(value: str) -> str:
    """Keep management output usable on legacy Windows console encodings."""
    return value.encode("ascii", errors="replace").decode("ascii")
