"""Make the small photo copies for every item for sale that doesn't have an up to date one.

Uploads make their own copy, so this is only needed once, or after deleting the
thumbnails folder (e.g. to change their size). Safe to run at any time:

    nice python manage.py make_thumbnails --skip-checks
"""
from django.core.management.base import BaseCommand

from main import thumbnails
from main.models import Jean


class Command(BaseCommand):
    help = "Make any missing or out of date small photo copies."

    def handle(self, *args, **options):
        made, failed = 0, []
        for jean in Jean.objects.filter(price__gt=0).order_by("-sku"):
            photo = jean.main_photo_path
            if thumbnails.is_ready(jean.sku, photo):
                continue
            try:
                thumbnails.create(jean.sku, photo)
                made += 1
            except Exception as error:
                failed.append(f"{jean.sku} ({type(error).__name__})")
        self.stdout.write(f"Made {made}, failed {len(failed)}: {' '.join(failed)}")
