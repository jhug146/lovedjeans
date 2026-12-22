"""Small copies of each item's main photo, for the items page.

A copy is made the first time it is viewed (see views.thumbnail), then served from disk by nginx.
"""
import os
import tempfile

from django.conf import settings
from PIL import Image

SIZE = 600     # pixels; full size photos are 1200
QUALITY = 75
URL = "/staticfiles/media/thumbnails/"
# Not inside product-images: the site counts the files there to know how many photos an item has
FOLDER = os.path.join(settings.BASE_DIR, "staticfiles/media/thumbnails")


def path_for(sku):
    return os.path.join(FOLDER, f"{sku}.jpg")

def is_ready(sku, photo):
    """True if the copy exists and is no older than the photo, so a replaced photo gets a new copy."""
    try:
        return os.path.getmtime(path_for(sku)) >= os.path.getmtime(photo)
    except OSError:
        return False

def create(sku, photo):
    os.makedirs(FOLDER, exist_ok=True)
    with Image.open(photo) as image:
        image.draft("RGB", (SIZE, SIZE))
        image.thumbnail((SIZE, SIZE), Image.LANCZOS)
        small = image.convert("RGB")
    # Saved under a temporary name first, so a half-written copy is never shown
    handle, temporary = tempfile.mkstemp(dir=FOLDER, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            small.save(file, "JPEG", quality=QUALITY, optimize=True, progressive=True)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path_for(sku))
    except BaseException:
        os.unlink(temporary)
        raise

def delete_unused(live_skus):
    """Deletes copies for items no longer for sale and returns how many. live_skus must be upper case."""
    if not os.path.isdir(FOLDER):
        return 0
    count = 0
    for name in os.listdir(FOLDER):
        sku, extension = os.path.splitext(name)
        if extension == ".jpg" and sku.strip().upper() not in live_skus:
            os.unlink(os.path.join(FOLDER, name))
            count += 1
    return count
