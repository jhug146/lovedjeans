import os
import pathlib
import shutil
import urllib.request
from PIL import Image

from lovedjeans.settings import BASE_DIR
from .tools import IMAGES_URL


def save_images(images, sku, title):
    image_folder = os.path.join(BASE_DIR, pathlib.Path("staticfiles/media/product-images"), sku)
    urls = []
    try:
        os.mkdir(image_folder)
    except FileExistsError:
        pass
    image_files = [None] * 12
    for key,value in images.items():
        image_files[int(key[4])] = value
    for i,image in enumerate(image_files):
        if not image:
            continue
        fixed_title = title.replace(" ", "-")
        img = Image.open(image)
        img_save_location = os.path.join(image_folder, f"{fixed_title}_{i}.jpg")
        img.save(img_save_location)
        urls.append((IMAGES_URL + sku + f"/{fixed_title}_{i}.jpg").replace("'",'"'))
    return urls

def download_images(urls, sku, title):
    image_folder = os.path.join(BASE_DIR, pathlib.Path("staticfiles/media/product-images"), sku)
    try:
        os.mkdir(image_folder)
    except FileExistsError:
        pass
    for i,url in enumerate(urls):
        fixed_title = title.replace(" ", "-")
        image = urllib.request.urlopen(url)
        image = Image.open(image)
        save_location = os.path.join(image_folder, f"{fixed_title}_{i}.jpg")
        image.save(save_location)
    return urls

def delete_folder(path):
    abs_path = os.path.realpath(path)
    allowed_base = os.path.realpath("staticfiles/media/product-images")
    if not abs_path.startswith(allowed_base + os.sep):
        raise ValueError(f"Refusing to delete path outside media directory: {abs_path}")
    shutil.rmtree(abs_path, ignore_errors=True)

def keep_only_first_image(path):
    """For sold website items: keep only the *_0.jpg image(s) that order emails link to.

    The folder's mtime is then stamped with the sale time, which the
    prune_sold_images command uses to delete the folder after 90 days.
    """
    abs_path = os.path.realpath(path)
    allowed_base = os.path.realpath("staticfiles/media/product-images")
    if os.path.dirname(abs_path) != allowed_base:
        raise ValueError(f"Refusing to delete path outside media directory: {abs_path}")
    if not os.path.isdir(abs_path):
        return
    files = os.listdir(abs_path)
    if not any(f.endswith("_0.jpg") for f in files):
        return  # never leave a sold item with no image at all
    for f in files:
        full = os.path.join(abs_path, f)
        if not f.endswith("_0.jpg") and os.path.isfile(full) and not os.path.islink(full):
            os.remove(full)
    os.utime(abs_path)  # mark the sale time for the 90-day prune

def get_images(sku):
    image_folder = os.path.join(BASE_DIR, pathlib.Path("static_files/media/product-images"), sku)
    images = []
    for image in os.listdir(image_folder):
        images.append(f"{IMAGES_URL}{sku}/{image}")
    return ";".join(images)
