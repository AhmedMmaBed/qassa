from django.core.management.base import BaseCommand

from apps.platform.services import shop_plans


class Command(BaseCommand):
    help = "Add the plans sold to shops. Existing plans are not touched. Hidden from the public pages unless --show is given."

    def add_arguments(self, parser):
        parser.add_argument("--show", action="store_true", help="offer them at once: their prices become public")

    def handle(self, *args, show, **opts):
        added = shop_plans.add(show=show)
        self.stdout.write(f"Shop plans added: {', '.join(added) or 'none'}")
