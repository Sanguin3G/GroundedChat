from django.core.management.base import BaseCommand, CommandError

from groundedchat.apps.knowledge.models import KnowledgeBase
from groundedchat.apps.knowledge.services.graph import (
    GeminiGraphExtractionProvider,
    build_graph,
)


class Command(BaseCommand):
    help = "Build the bounded evidence-backed graph for one knowledge base."

    def add_arguments(self, parser):
        parser.add_argument("--kb", required=True, help="Knowledge-base slug or id")
        parser.add_argument("--provider", choices=("fake", "real"), default="real")

    def handle(self, *args, **options):
        value = options["kb"]
        base = KnowledgeBase.objects.filter(slug=value).first()
        if base is None and value.isdigit():
            base = KnowledgeBase.objects.filter(pk=int(value)).first()
        if base is None:
            raise CommandError(f"Unknown knowledge base: {value}")
        provider = GeminiGraphExtractionProvider()
        if options["provider"] == "fake":
            from groundedchat.apps.knowledge.services.graph import (
                FakeGraphExtractionProvider,
            )

            provider = FakeGraphExtractionProvider()
        result = build_graph(base, provider=provider)
        self.stdout.write(
            self.style.SUCCESS(
                f"Built {base.slug}: {result['nodes']} nodes, "
                f"{result['edges']} edges from {result['documents']} evidence chunks."
            )
        )
