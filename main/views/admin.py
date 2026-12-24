from django.shortcuts import render, redirect
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth import authenticate, login
from django.utils import timezone

from .. import models
from .. import thumbnails
from .. import utils as tools
from .constants import APPROVED_USERS
import json, datetime, io, csv, logging

upload_log = logging.getLogger("main.upload")


def admin_page(request):
    if not request.user.is_authenticated:
        logged = False
        if request.method == "POST":
            if "username" in request.POST:
                username = request.POST["username"]
                password = request.POST["password"]
                user = authenticate(request, username=username, password=password)
                if (user is not None) and (username in APPROVED_USERS):
                    login(request, user)
                    logged = True
        if not logged:
            return render(request, 'admin-login.html')
    views,visitors,orders = tools.get_analytic_data()
    context = {
        "views": views,
        "orders": orders,
        "visitors": visitors
    }
    return render(request, 'admin.html', context=context)

@csrf_exempt
def upload_image(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if (user is not None) and (username in APPROVED_USERS):
            login(request, user)
            if models.Jean.objects.filter(sku=request.POST["sku"]).exists():
                return HttpResponse("Failure - Item is a duplicate")
            url_mode = request.POST['urls']
            if url_mode == "file":
                urls = tools.save_images(request.FILES, request.POST["sku"], request.POST["title"])
            else:
                urls = tools.download_images(json.loads(request.POST["urls"]), request.POST["sku"], request.POST["title"])
            return HttpResponse(f"Success - Images uploaded: {json.dumps(urls)}")
    return HttpResponse("Failure")

@csrf_exempt
def get_orders(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if (user is not None) and (username in APPROVED_USERS):
            login(request, user)
            last_check = timezone.now() + datetime.timedelta(minutes=-10)
            orders = models.Orders.objects.filter(sale_date__gte=last_check)
            orders.update(checked=True)
            for item in orders:
                item.save()
            skus = []
            for order in orders:
                skus.append(order.sku)
            if not orders:
                return HttpResponse("No Orders")
            else:
                return HttpResponse(json.dumps(skus))
    return HttpResponse("Failure")

@csrf_exempt
def upload_item(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if (user is not None) and (username in APPROVED_USERS):
            login(request, user)
            raw_item = request.POST.get("item", "")
            sku = "?"
            try:
                item = json.loads(raw_item)
                sku = item.get("sku", "?")
                if models.Jean.objects.filter(sku=item["sku"]).exists():
                    return HttpResponse("Failure - Item is a duplicate")
                new_item = models.Jean(**item)
                new_item.save()
            except Exception as e:
                # Log the reason and the item data (product fields only, never the
                # credentials) so failed uploads can be diagnosed and re-run.
                upload_log.exception("upload_item failed for sku=%s item=%s", sku, raw_item[:4000])
                # Keep the 500 status so the upload script treats it as a failure, as before.
                return HttpResponse(f"Failure - {type(e).__name__}: {e}", status=500)
            try:
                thumbnails.create(new_item.sku, new_item.main_photo_path)
            except Exception:
                # The item is saved, so this isn't a failed upload. The copy is made on first view instead.
                upload_log.exception("Could not make a small photo for sku=%s", new_item.sku)
            return HttpResponse("Success")
    return HttpResponse("Failure")

@csrf_exempt
def delete_item(request):
    if request.method != "POST":
        return HttpResponse("Failure")
    if not request.user.is_authenticated:
        logged = False
        if "username" in request.POST:
            username = request.POST["username"]
            password = request.POST["password"]
            user = authenticate(request, username=username, password=password)
            if (user is not None) and (username in APPROVED_USERS):
                login(request, user)
                logged = True
        if not logged:
            return HttpResponse("Failure")

    sku = request.POST["sku"]
    try:
        tools.remember_sold_items(models.Jean.objects.filter(sku=sku))
        models.Jean.objects.filter(sku=sku).delete()
    except models.Jean.DoesNotExist:
        pass
    if "website_order" in request.POST:
        try:
            if request.POST["website_order"] == "no":
                tools.delete_folder(f"staticfiles/media/product-images/{sku}")
            else:
                # Website sale: order emails link to the first image, so keep only that.
                # prune_sold_images removes the folder 90 days later.
                tools.keep_only_first_image(f"staticfiles/media/product-images/{sku}")
        except (ValueError, OSError):
            return HttpResponse("Failure")
    if "stay" in request.POST:
        return redirect("/admin_page/")
    return HttpResponse("Success")

@csrf_exempt
def get_orders_csv(request):
    if request.method == "POST":
        if "username" in request.POST:
            username = request.POST["username"]
            password = request.POST["password"]
            user = authenticate(request, username=username, password=password)
            if (user is not None) and (username in APPROVED_USERS):
                login(request, user)

                orders_data = tools.get_order_data()
                buffer = io.StringIO()
                writer = csv.writer(buffer)
                writer.writerows(orders_data)

                buffer.seek(0)
                response = HttpResponse(buffer, content_type="text/csv")
                response["Content-Disposition"] = "attachment; filename=lovedjeans_orders.csv"
                return response
    return HttpResponse("")

@csrf_exempt
def get_stock_csv(request):
    if request.method == "POST":
        if "username" in request.POST:
            username = request.POST["username"]
            password = request.POST["password"]
            user = authenticate(request, username=username, password=password)
            if (user is not None) and (username in APPROVED_USERS):
                login(request, user)

                orders_data = tools.get_stock_data()
                buffer = io.StringIO()
                writer = csv.writer(buffer)
                writer.writerows(orders_data)

                buffer.seek(0)
                response = HttpResponse(buffer, content_type="text/csv")
                response["Content-Disposition"] = "attachment; filename=lovedjeans_stock.csv"
                return response
    return HttpResponse("")

def has_approved_login(request):
    username = request.POST.get("username", "")
    password = request.POST.get("password", "")
    return username in APPROVED_USERS and authenticate(request, username=username, password=password) is not None

@csrf_exempt
def upload_vinted_sale(request):
    """The deleter sends each Vinted sale here."""
    if not has_approved_login(request):
        return HttpResponse("Failure", status=403)
    try:
        tools.save_vinted_sale(json.loads(request.POST["sale"]))
    except Exception as e:
        upload_log.exception("upload_vinted_sale failed")
        return HttpResponse(f"Failure - {type(e).__name__}: {e}", status=500)
    return HttpResponse("Success")

@csrf_exempt
def get_vinted_csv(request):
    """Vinted sales between two optional dates, "from" and "to", both included and written like 2026-12-31."""
    if not has_approved_login(request):
        return HttpResponse("Failure", status=403)
    try:
        start, end = (
            datetime.date.fromisoformat(request.POST[name]) if request.POST.get(name) else None
            for name in ("from", "to")
        )
    except ValueError:
        return HttpResponse("Failure - Dates must be written like 2026-12-31", status=400)

    buffer = io.StringIO()
    csv.writer(buffer).writerows(tools.get_vinted_sales_data(start, end))
    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = "attachment; filename=lovedjeans_vinted_sales.csv"
    return response

@csrf_exempt
def get_deleter_status(request):
    if request.method == "POST":
        if "username" in request.POST:
            username = request.POST["username"]
            password = request.POST["password"]
            user = authenticate(request, username=username, password=password)
            if (user is not None) and (username in APPROVED_USERS):
                login(request, user)
                return HttpResponse(str(tools.is_deleter_running()))
    return HttpResponse("")
