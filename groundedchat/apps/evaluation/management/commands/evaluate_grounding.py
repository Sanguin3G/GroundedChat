from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from groundedchat.apps.evaluation.services import MODES, SPLITS, run_evaluation


class Command(BaseCommand):
    help = "Run the checkpointed GroundedChat grounding evaluation."

    def add_arguments(self, parser):
        parser.add_argument("--provider", choices=("fake", "real"), default="fake")
        parser.add_argument("--split", choices=SPLITS, default="all")
        parser.add_argument("--mode", choices=(*MODES, "all"), default="all")
        parser.add_argument("--resume", action="store_true")
        parser.add_argument("--output", type=Path)
        parser.add_argument("--max-cases", type=int)
        parser.add_argument("--max-rpm", type=int, default=12)
        parser.add_argument(
            "--verify",
            choices=("on", "off"),
            default="on",
            help="Disable only for the preserved pre-verifier baseline run.",
        )

    def handle(self, *args, **options):
        try:
            report = run_evaluation(
                provider_name=options["provider"],
                split=options["split"],
                mode=options["mode"],
                output=options.get("output"),
                resume=options["resume"],
                max_cases=options.get("max_cases"),
                max_rpm=options["max_rpm"],
                verify=options["verify"] == "on",
            )
        except (ValueError, OSError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS("Grounding evaluation completed."))
        self.stdout.write(f"Cases: {report.get('completed', 0)}")
        self.stdout.write(
            f"JSON: {options.get('output') or 'data/evaluation/<generated>.json'}"
        )
        self.stdout.write(
            f"Markdown: {report.get('report_markdown', 'generated beside JSON')}"
        )
