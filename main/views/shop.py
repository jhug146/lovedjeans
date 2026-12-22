from django.shortcuts import render
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect
from django.views.decorators.csrf import csrf_exempt
from django.template.context_processors import csrf

from .. import models
from .. import thumbnails
from .. import utils as tools
from .constants import CART_MAX_SIZE
import json, logging, simplejson
from urllib.parse import quote, urlencode

thumbnail_log = logging.getLogger("main.thumbnail")


def index(request):
    return render(request, 'index.html')

def cart(request):
    cart = tools.get_cart(request)
    context = {
        'items': [models.Jean.objects.get(sku=item["sku"]) for item in cart],
        'cart': cart,
        'total': tools.cart_total(cart),
        'js_data': simplejson.dumps(cart)
    }
    return render(request, 'cart.html', context=context)

def checkout(request):
    cart = tools.get_cart(request)
    context = {
        'cart': {'cart': cart},
        'total': tools.cart_total(cart)
    }
    return render(request, 'checkout.html', context=context)

def canonical_items_path(request, page):
    """The main address for a filtered list, so search engines treat its sorted versions as one page.

    Filters are kept, always in the same order. Sorting, page 1 and anything unknown are dropped.
    """
    params = []
    for name in ("gen", "br", "ws", "il", "st", "col", "con", "cl"):
        allowed = ("men", "women") if name == "gen" else models.FormValues.selectors[name]
        params += [(name, value) for value in allowed if value in request.GET.getlist(name)]
    search = request.GET.get("search", "").strip()
    if search:
        params.append(("search", search))
    if page > 1:
        params.append(("pg", page))
    return request.path + ("?" + urlencode(params) if params else "")

def page_link(request, page):
    """Address of another page of the same list, keeping the filters and sorting."""
    params = request.GET.copy()
    params["pg"] = page
    return "?" + params.urlencode()

def items(request, t1="", t2="", t3="", t4="", t5=""):
    #Converts requests from Facebook links that have /collections/ and then all the item specifics into normal requests
    data = {
        'gen': ('men','women'),
        'ws': ('26','27','28','29','30','31','32','33','34','35','36','37','38','39','40','42','48','50'),
        'il': ('26','28','30','32','34','36','38','40'),
        'st': ('Straight','Slim','Skinny','Relaxed','Regular','Flared','Classic','Bootcut','Tapered','Wide-Leg'),
        'br': ('7 For All Mankind','AllSaints','Diesel','EDWIN','G-Star','HUGO BOSS','Lee','Levis','Nudie','Replay','SuperDry','Tommy Hilfiger','Wrangler'),
        'col': ('Blue','Black','Grey','Red','White','Green','Yellow','Pink'),
    }
    if t1:
        args = "-".join((t1,t2,t3,t4,t5))
        red_params = []
        for k,v in data.items():
            for val in v:
                if val.lower() in args:
                    red_params.append(f"{k}={val}")

        joined_params = "&".join(red_params)
        return HttpResponseRedirect(f"/items/?{joined_params}")

    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])

    vals = {}
    req = dict(request.GET)
    for param in ('gen','ws','il','br','st','col','cl','con','search','pg','ord'):
        if param in req:
            vals[param] = req[param]

    # Use the validated page number: the raw 'pg' value must never reach the template's script
    results, total, page, pages = models.Jean.objects.search(vals)
    form_values = models.FormValues(request.GET)

    # Named in the title when the list is for just one gender or brand
    genders = [g for g in ("men", "women") if g in request.GET.getlist("gen")]
    brands = [b for b in models.FormValues.selectors["br"] if b in request.GET.getlist("br")]
    names = []
    if len(genders) == 1:
        names.append({"men": "Mens", "women": "Womens"}[genders[0]])
    if len(brands) == 1:
        names.append("Levi's" if brands[0] == "Levis" else brands[0])

    skus = []
    for item in request.session.get('cart', []):
        skus.append(item['sku'])
    context = {
        'results': results,
        'query': request.GET,
        'results_number': total,
        'page': page,
        'pages': pages,
        'prev_url': page_link(request, page - 1) if page > 1 else '',
        'next_url': page_link(request, page + 1) if page < pages else '',
        'skus': skus,
        'form_values': form_values,
        'list_name': ' '.join(names),
        'canonical_path': canonical_items_path(request, page)
    }
    context.update(csrf(request))
    return render(request, 'items.html', context)

def item(request, sku):
    if request.method not in ('GET', 'HEAD'):
        return HttpResponseNotAllowed(['GET', 'HEAD'])

    try:
        current_item = models.Jean.objects.get(sku=sku)
    except models.Jean.DoesNotExist:
        return sold_item(request, sku)
    skus = []
    for item in request.session.get('cart', []):
        skus.append(item['sku'])
    more_items = tools.get_recommended_items(current_item.gender, current_item.measuredSize, current_item.sku)
    context = {
        'more_items': more_items,
        'item': current_item,
        'skus': skus
    }
    return render(request, 'item.html', context=context)

def thumbnail(request, sku):
    """Makes the small copy of an item's main photo the first time it is viewed. Later views skip this."""
    jean = models.Jean.objects.filter(sku=sku).first()
    if not jean or not jean.main_photo_path:
        raise Http404
    try:
        # jean.sku rather than sku: the database ignores upper/lower case, but file names don't
        if not thumbnails.is_ready(jean.sku, jean.main_photo_path):
            thumbnails.create(jean.sku, jean.main_photo_path)
        return FileResponse(open(thumbnails.path_for(jean.sku), "rb"), content_type="image/jpeg")
    except Exception:
        thumbnail_log.exception("Could not make a small photo for %s", jean.sku)
        return HttpResponseRedirect(quote(jean.image_title[0]))  # show the full size photo instead

def sold_item(request, sku):
    """Page for an item that has sold (or never existed).

    Returns 410 Gone rather than 404: search engines treat 410 as permanent and stop
    re-crawling the page and its images much sooner. Visitors from old links get
    similar live items instead of a dead end.
    """
    gender = ""
    order = models.Orders.objects.filter(sku=sku).order_by("-sale_date").first()
    if order:  # only website sales are recorded; eBay/Vinted sales leave no trace
        title = order.title.lower()
        gender = "women" if title.startswith("womens") else "men" if title.startswith("mens") else ""
    suggestions = models.Jean.objects.filter(price__gt=0)
    if gender:
        suggestions = suggestions.filter(gender=gender)
    context = {"more_items": suggestions.order_by("?")[:8], "gender": gender}
    return render(request, "item-sold.html", context=context, status=410)

@csrf_exempt
def add_to_cart(request):
    if not tools.is_ajax(request) or not request.method=='POST':
        return HttpResponseNotAllowed(['POST'])
    sku = request.POST['sku']
    session_cart = tools.get_cart(request)
    full = False
    for item in session_cart:
        if item['sku'] == sku:
            break
    else:
        jean = models.Jean.objects.filter(sku=sku).first()
        if len(session_cart) < CART_MAX_SIZE and jean:
            # Title and price come from the database, never from the browser
            session_cart.append({
                'title': jean.title,
                'price': str(jean.price),
                'sku': jean.sku
            })
        else:
            full = True
    request.session['cart'] = session_cart
    request.session['amount'] = str(len(session_cart))
    request.session['total'] = tools.cart_total(session_cart)
    return HttpResponse(json.dumps({
        "SKU": sku,
        "full":  full
    }))

@csrf_exempt
def remove_from_cart(request):
    if not tools.is_ajax(request) or not request.method == 'POST':
        return HttpResponseNotAllowed(['POST'])

    sku = request.POST['sku']
    session_cart = tools.get_cart(request)
    for item in session_cart:
        if item['sku'] == sku:
            session_cart.remove(item)

    request.session['cart'] = session_cart
    request.session['amount'] = str(len(session_cart))
    request.session['total'] = tools.cart_total(session_cart)
    return HttpResponse(sku)

@csrf_exempt
def get_var(request, key):
    if key == 'checkout_info':
        cart = tools.get_cart(request)
        request.session['cart'] = cart
        request.session['amount'] = str(len(cart))
        request.session['total'] = tools.cart_total(cart)
        amount = request.session['amount'] if 'amount' in request.session else '0'
        total = request.session['total'] if 'total' in request.session else '0.00'
        return HttpResponse(f"{amount}:{total}")
