"""Delete image folders of sold products once the sale is more than 90 days old.

When an item sells on the website, admin.delete_item keeps only its first image
(order confirmation emails link to it) and stamps the folder's mtime with the
sale time. Folders whose SKU is no longer a product and whose mtime is older
than MAX_AGE_DAYS are removed here. Small copies
(thumbnails) of anything no longer for sale are removed straight away. The saved size and
gender of sold items (SoldItem) are removed after SOLD_ITEM_MAX_AGE_DAYS. Run daily from cron:

    python manage.py prune_sold_images --skip-checks [--dry-run]
"""
import datetime
import os
import shutil
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from main import thumbnails
from main.models import Jean, SoldItem

MAX_AGE_DAYS = 90
SOLD_ITEM_MAX_AGE_DAYS = 365
MIN_EXPECTED_PRODUCTS = 500  # safety: abort if the DB looks empty or broken


class Command(BaseCommand):
    help = "Delete image folders of sold products once the sale is >90 days old."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="List what would be deleted without deleting anything.")

    def handle(self, *args, dry_run=False, **options):
        base = os.path.realpath(os.path.join(settings.BASE_DIR, "staticfiles/media/product-images"))
        live = {s.strip().upper() for s in Jean.objects.values_list("sku", flat=True)}
        if len(live) < MIN_EXPECTED_PRODUCTS:
            raise CommandError(f"Only {len(live)} products in DB - refusing to prune.")

        cutoff = time.time() - MAX_AGE_DAYS * 86400
        removed = []
        for name in sorted(os.listdir(base)):
            path = os.path.join(base, name)
            if name.strip().upper() in live:  # live product: never touch
                continue
            if os.path.islink(path) or not os.path.isdir(path):
                continue
            if os.path.dirname(os.path.realpath(path)) != base:  # stay inside the folder
                continue
            if os.path.getmtime(path) > cutoff:  # sold less than 90 days ago
                continue
            if dry_run:
                self.stdout.write(f"would delete {name}")
            else:
                shutil.rmtree(path)
            removed.append(name)

        if not dry_run:
            thumbnails.delete_unused(live)
            SoldItem.objects.filter(
                sold_date__lt=timezone.now() - datetime.timedelta(days=SOLD_ITEM_MAX_AGE_DAYS)
            ).delete()

        stamp = datetime.datetime.now().isoformat(timespec="seconds")
        verb = "Would delete" if dry_run else "Deleted"
        self.stdout.write(f"{stamp} {verb} {len(removed)} folder(s): {' '.join(removed)}")
