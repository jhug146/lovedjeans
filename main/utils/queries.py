import datetime
import json
import logging
import os
import re
import subprocess

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .. import models
from .tools import HOST_URL
from .images import get_images

sold_log = logging.getLogger("main.sold")


def get_cart(request):
    cart = request.session.get("cart", [])
    items = []
    for item in cart:
        jean = models.Jean.objects.filter(sku=item["sku"]).first()
        if jean:
            # Always show the current price, as that is what PayPal charges
            items.append({"title": jean.title, "price": str(jean.price), "sku": jean.sku})
    return items

def get_recommended_items(gender, size, sku):
    items = models.Jean.objects.filter(gender=gender, measuredSize=size).filter(~Q(sku=sku)).order_by("?")[:4]
    return items

def remember_sold_items(jeans):
    """Save the size and gender of items that are about to be deleted, for their sold pages."""
    for jean in jeans:
        gender = jean.gender.lower()
        try:
            with transaction.atomic():  # so a failure here can't undo the sale it is part of
                models.SoldItem.objects.update_or_create(sku=jean.sku, defaults={
                    "gender": gender if gender in ("men", "women") else "",
                    "size": jean.measuredSize if re.fullmatch(r"W\d+ L\d+", jean.measuredSize) else "",
                    "sold_date": timezone.now()
                })
        except Exception:
            sold_log.exception("Could not save the size and gender of sold item %s", jean.sku)

def get_sold_item_details(sku):
    """Gender ("men"/"women") and size ("W32 L30") of a sold item, each "" if unknown."""
    sold = models.SoldItem.objects.filter(sku=sku).first()
    if sold:
        return sold.gender, sold.size
    order = models.Orders.objects.filter(sku=sku).exclude(title="").order_by("-sale_date").first()
    return details_from_title(order.title) if order else ("", "")

def details_from_title(title):
    if re.search(r"\b(womens|ladies|size \d+)\b", title, re.IGNORECASE):  # only women's titles give a dress size
        gender = "women"
    else:
        gender = "men" if re.search(r"\bmens\b", title, re.IGNORECASE) else ""
    # Titles can give two waists, "W31 W32 L30". The last is the measured one, as in measuredSize
    size = re.search(r"\b(W\d+) (L\d+)\b", title)
    return gender, " ".join(size.groups()) if size else ""

def get_analytic_data():
    views = []
    for view in models.Views.objects.all():
        if view.name == "/":
            name = "Home Page"
        else:
            name = view.name[1:]
        views.append({
            "name": name,
            "count": view.views
        })

    months = ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec")
    visitors_orders = []
    final = []
    for i,analytics_type in enumerate((models.Sessions.objects.all(), models.Orders.objects.all())):
        visitors_orders.append([])
        for session in analytics_type:
            if i:
                date = session.sale_date
            else:
                date = session.day
            for j,item in enumerate(visitors_orders[i]):
                if item[0] == date:
                    visitors_orders[i][j][1] += 1
                    break
            else:
                visitors_orders[i].append([date, 1])
        visitors_orders[i].sort(key=lambda x:x[0])
        final.append([])
        for visit in visitors_orders[i]:
            final[i].append((f"{visit[0].day}-{months[visit[0].month - 1]}", visit[1]))

    return json.dumps(views),json.dumps(final[0]),json.dumps(final[1])

def get_order_data():
    orders = models.Orders.objects.all()
    orders_data = []
    for order in orders:
        orders_data.append((
            order.shipping,
            order.title,
            order.sku,
            order.sale_date
        ))
    return orders_data

def save_vinted_sale(sale):
    """Sending a sale again replaces it, so the deleter can safely repeat one."""
    with transaction.atomic():
        models.VintedSale.objects.filter(email_id=sale["email_id"]).delete()
        for item in sale["items"]:
            models.VintedSale.objects.create(
                email_id=sale["email_id"],
                sold_at=datetime.datetime.fromisoformat(sale["sold_at"]),
                buyer=sale["buyer"],
                postage=sale["postage"],
                order_number=sale["order_number"],
                **item
            )

def get_vinted_sales_data(start, end):
    """Sales from the start date to the end date, both included. None means no limit."""
    sales = models.VintedSale.objects.order_by("sold_at", "id")
    if start:
        sales = sales.filter(sold_at__gte=timezone.make_aware(datetime.datetime.combine(start, datetime.time.min)))
    if end:
        sales = sales.filter(sold_at__lte=timezone.make_aware(datetime.datetime.combine(end, datetime.time.max)))
    sales_data = [("date", "sku", "code", "title", "price", "buyer", "order_postage", "order_number")]
    for sale in sales:
        sales_data.append((
            timezone.localtime(sale.sold_at).strftime("%Y-%m-%d %H:%M:%S"),
            sale.sku,
            f"#{sale.code}" if sale.code else "",  # without the #, Excel turns codes like 56E18 into numbers
            sale.title,
            sale.price,
            sale.buyer,
            sale.postage,
            sale.order_number
        ))
    return sales_data

def get_stock_data():
    stock = models.Jean.objects.all()
    stock_data = []
    for item in stock:
        try:
            images = get_images(item.sku)
        except Exception:
            images = ""
        stock_data.append((
            item.sku,
            item.title,
            item.brand,
            item.description.replace(",", ";"),
            HOST_URL + "/item/" + item.sku,
            images,
            item.price,
            item.colour,
            item.size,
            item.gender
        ))
    return stock_data

# def get_views(sku):
#     total = 0
#     views = models.Views.objects.filter(sku=sku)
#     for day in views:
#         total += day.views
#     return total

def is_deleter_running():
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", "lovedjeans-deleter"],
            timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False
