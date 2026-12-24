"""Load the practice phrases (and their reference audio) into the database.

Idempotent: safe to run on every container start.
"""
import json
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand

from atypical_pronunciation.models import Module, Phrase

SEED_DIR = Path(__file__).resolve().parents[2] / "seed_data"
LEVELS = ["Easy", "Medium", "Hard"]  # module ids 1-3; the frontend relies on this order


class Command(BaseCommand):
    help = "Create the Easy/Medium/Hard modules and the starter practice phrases."

    def handle(self, *args, **options):
        modules = {}
        for position, level in enumerate(LEVELS, start=1):
            modules[level], _ = Module.objects.get_or_create(id=position, defaults={"diff": level})

        created = 0
        for item in json.loads((SEED_DIR / "phrases.json").read_text()):
            phrase, was_created = Phrase.objects.get_or_create(
                phrase=item["phrase"], defaults={"module": modules[item["level"]]}
            )
            created += was_created
            audio_file = SEED_DIR / "audio" / item["audio"]
            if was_created and audio_file.exists():
                with audio_file.open("rb") as handle:
                    phrase.audio.save(item["audio"], File(handle), save=True)

        self.stdout.write(self.style.SUCCESS(f"{created} new phrases ({Phrase.objects.count()} total)"))
