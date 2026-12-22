from django.shortcuts import render, redirect
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .. import models
from .. import utils as tools
from .constants import WEBSITE_URL
from decimal import Decimal
from django.db import transaction
import json, logging, time

payment_log = logging.getLogger("main.payment")

# The order matters: it is the order the details are saved in on the Orders table
SHIPPING_FIELDS = (
    "firstname", "surname", "postcode", "address1", "address2", "address3", "address4",
    "email", "phonenumber", "country", "method", "price", "postage", "total"
)
REQUIRED_FIELDS = ("firstname", "surname", "postcode", "address1", "address3", "email", "phonenumber", "country")

# Seconds. PayPal calls can take another 26 after this, and gunicorn kills the request at 45 (its --timeout).
# Being killed after charging could lose the order, so keep this + 26 well below gunicorn's limit.
MAX_WAIT_BEFORE_CHARGING = 12

def clean_shipping(content):
    """Returns the delivery details from the checkout form, or None if any are missing or invalid."""
    try:
        shipping = {field: str(content["shipping"].get(field) or "").strip() for field in SHIPPING_FIELDS}
    except (KeyError, TypeError, AttributeError):
        return None
    if shipping["method"] not in tools.SHIPPING_COSTS or not all(shipping[field] for field in REQUIRED_FIELDS):
        return None
    return shipping


@csrf_exempt
def checkout_captcha(request):
    correct = tools.verify_captcha(request.POST["g-recaptcha-response"])
    return HttpResponse("Success" if correct else "Failure")

def payment(request):
    if request.method == "POST":
        try:
            shipping = clean_shipping(json.loads(request.POST.get("details", "")))
        except ValueError:
            shipping = None
        if not shipping:
            return redirect("checkout")
        cart = tools.get_cart(request)
        if not cart:
            return redirect("cart")
        items = [models.Jean.objects.get(sku=item['sku']) for item in cart]
        postage = float(tools.get_shipping(shipping["method"], items))
        price = float(tools.cart_total(cart))
        total = tools.float_to_currency(round(price + postage, 2))
        context = {
            # What make_payment will charge for. It uses the same cart as the page, so they always match
            "details": {"cart": cart, "shipping": shipping, "shown_total": total},
            "price": tools.float_to_currency(price),
            "postage": tools.float_to_currency(postage),
            "total": total,
            "cart": items
        }
        return render(request, "payment.html", context=context)
    # Opened directly (bot, refresh, back button): there are no checkout details to pay for.
    return redirect("checkout")

def from_payment_page(request):
    # Some browsers and privacy extensions strip the referrer, so a missing one is allowed.
    # Django's CSRF middleware is what actually blocks requests from other sites.
    return request.META.get("HTTP_REFERER", "") in ("", WEBSITE_URL + "/", WEBSITE_URL + "/payment/")

def payment_error(message, status=400):
    return JsonResponse({"error": message}, status=status)

def make_payment(request):
    if request.method != "POST" or not from_payment_page(request):
        return payment_error("Payment request is invalid.")
    try:
        content = json.loads(request.body)
        skus = {str(item["sku"]) for item in content["cart"]}
    except (ValueError, KeyError, TypeError):
        return payment_error("Payment request is invalid.")
    if not skus:
        return payment_error("Payment request is invalid.")
    shipping = clean_shipping(content)
    if not shipping:
        return payment_error("Sorry, some of your delivery details are missing. Please go back to the checkout and fill them in.")

    jeans = models.Jean.objects.filter(sku__in=skus, price__gt=0)
    items = [{"title": jean.title, "price": str(jean.price), "sku": jean.sku} for jean in jeans]
    if len(items) != len(skus):
        return payment_error("Sorry, an item in your cart is no longer available. Please go back to your cart and try again.")

    price = float(tools.cart_total(items))
    postage = float(tools.get_shipping(shipping["method"], items))
    total = tools.float_to_currency(round(price + postage, 2))
    if content.get("shown_total", total) != total:
        return payment_error("Sorry, a price has changed since you opened this page. You have not been charged. Please go back to your cart to see the new total.")
    shipping["price"] = f"Price: £{tools.float_to_currency(price)}"
    shipping["postage"] = f"Postage: £{tools.float_to_currency(postage)}"
    shipping["total"] = f"Total: £{total}"
    # Checked now because saving the order would otherwise fail after the customer has paid
    if len(tools.order_shipping_string(shipping)) > models.Orders._meta.get_field("shipping").max_length:
        return payment_error("Sorry, your delivery details are too long. Please go back and shorten them.")

    order = tools.CreateOrder().create_order(items, shipping)

    # Remember what this PayPal order is for, so execute_payment never has to trust the browser
    pending = request.session.get("pending_orders", {})
    pending = dict(list(pending.items())[-4:])
    pending[order.id] = {"items": items, "shipping": shipping, "total": total}
    request.session["pending_orders"] = pending
    return JsonResponse(order.id, safe=False)

def execute_payment(request):
    ID_START = 27091
    started = time.monotonic()
    if request.method != "POST" or not from_payment_page(request):
        return payment_error("Payment execution is invalid.")
    try:
        order_id = str(json.loads(request.body)["orderID"])
    except (ValueError, KeyError, TypeError):
        return payment_error("Payment execution is invalid.")
    pending = request.session.get("pending_orders", {}).get(order_id)
    if not pending:
        return payment_error("Sorry, we could not find your order. Please check your email for a confirmation, or contact us before trying again.")

    items, shipping = pending["items"], pending["shipping"]
    skus = [item["sku"] for item in items]
    charging = False
    try:
        with transaction.atomic():
            # Locking the items makes a second buyer wait here, then find them gone before being charged.
            # They are locked by id, in order, so that buyers of different items never block each other.
            ids = sorted(models.Jean.objects.filter(sku__in=skus).values_list("id", flat=True))
            jeans = [models.Jean.objects.select_for_update().filter(id=id).first() for id in ids]
            if None in jeans or len(jeans) != len(skus):
                return payment_error("Sorry, an item in your cart has just been sold. You have not been charged.", 409)
            if time.monotonic() - started > MAX_WAIT_BEFORE_CHARGING:
                return payment_error("Sorry, the site is busy. You have not been charged. Please try again.", 503)

            # The order is saved before charging, so a database problem can't lose a paid order.
            # If anything below fails, the transaction undoes the save.
            order_num = ID_START + models.Orders.objects.count()
            tools.record_sale(jeans, shipping)

            charging = True
            capture = tools.CaptureOrder().capture_order(order_id)
            if capture.amount.currency_code != "GBP" or Decimal(capture.amount.value) != Decimal(pending["total"]):
                raise ValueError(f"Expected {pending['total']} GBP but {capture.amount.value} {capture.amount.currency_code} was paid")
    except tools.PaymentDeclined as error:
        payment_log.warning("Payment declined: order=%s %s", order_id, error)
        return payment_error("Sorry, your payment was declined. You have not been charged. Please try again or use another payment method.", 402)
    except Exception as error:
        payment_log.exception("Payment failed: order=%s skus=%s", order_id, skus)
        if not charging:
            return payment_error("Sorry, something went wrong. You have not been charged. Please try again.", 500)
        tools.alert_admins(
            "CHECK PAYPAL: a payment may have been taken without an order being saved",
            f"PayPal order: {order_id}\nItems: {', '.join(skus)}\nTotal: £{pending['total']}\n"
            f"Customer: {tools.order_shipping_string(shipping)}\nError: {type(error).__name__}: {error}\n\n"
            "The items are still listed for sale. If PayPal shows this payment, contact the customer to refund or fulfil it."
        )
        return payment_error("Sorry, we could not confirm your payment. Please contact us before trying again.", 500)

    del request.session["pending_orders"]
    request.session["cart"] = []

    try:
        tools.send_sale_emails(items, shipping, order_num, payment_pending=capture.status == "PENDING")
    except Exception:
        payment_log.exception("Order %s was recorded but its emails failed: skus=%s", order_num, skus)

    first = jeans[0]
    return JsonResponse({
        "item": {"gender": first.gender, "size": first.measuredSize, "sku": first.sku},
        "order_id": str(order_num)
    })

def payment_done(request):
    # Opened directly (bot, typed address, back button): there is no order to show
    if request.method != "POST":
        return redirect("index")
    try:
        details = json.loads(request.POST.get("details", ""))
        order_id = details["order_id"]
    except (ValueError, KeyError, TypeError):
        return redirect("index")

    # The customer has already paid, so a problem finding suggestions must not break their confirmation
    try:
        item = details["item"]
        more_items = list(tools.get_recommended_items(item["gender"], item["size"], item["sku"]))
    except Exception:
        payment_log.exception("Could not get suggestions for the order confirmation page")
        more_items = []
    return render(request, "payment-done.html", context={"order_id": order_id, "more_items": more_items})
