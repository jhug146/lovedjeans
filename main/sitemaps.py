from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from . import models


class PageSitemap(Sitemap):
    protocol = "https"

    def items(self):
        # Not 'refunds': it only redirects to 'returns'
        return ["index", "items", "about", "contact", "faq", "sizings", "shipping", "returns", "terms", "privacy"]

    def location(self, name):
        return reverse(name)


class JeanSitemap(Sitemap):
    """Every item for sale. Read from the database on each request, so new items appear and sold ones drop out."""
    protocol = "https"

    def items(self):
        return models.Jean.objects.filter(price__gt=0).order_by("-sku").values_list("sku", flat=True)

    def location(self, sku):
        return reverse("item", kwargs={"sku": sku})


SITEMAPS = {"pages": PageSitemap, "items": JeanSitemap}
