import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from groundedchat.apps.evaluation.services import render_comparison


class Command(BaseCommand):
    help = "Compare two completed grounding evaluation JSON reports."

    def add_arguments(self, parser):
        parser.add_argument("--baseline", type=Path, required=True)
        parser.add_argument("--after", type=Path, required=True)
        parser.add_argument("--output", type=Path, required=True)

    def handle(self, *args, **options):
        try:
            baseline = json.loads(options["baseline"].read_text(encoding="utf-8"))
            after = json.loads(options["after"].read_text(encoding="utf-8"))
            report = render_comparison(baseline, after)
            options["output"].parent.mkdir(parents=True, exist_ok=True)
            options["output"].write_text(report, encoding="utf-8")
        except (OSError, json.JSONDecodeError, KeyError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(
            self.style.SUCCESS(f"Comparison written to {options['output']}")
        )
