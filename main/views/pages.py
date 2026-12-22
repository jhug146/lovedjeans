from django.http import HttpResponse
from django.shortcuts import render, redirect

from .. import utils as tools
from .constants import WEBSITE_URL
import logging

contact_log = logging.getLogger("main.contact")

# Only a request to well-behaved bots, not security. Don't add /item/ or /staticfiles/ here:
# Google needs both to show products and their photos.
ROBOTS_TXT = f"""User-agent: *
Disallow: /cart/
Disallow: /checkout/
Disallow: /payment/
Disallow: /admin_page/

Sitemap: {WEBSITE_URL}/sitemap.xml
"""


def robots(request):
    return HttpResponse(ROBOTS_TXT, content_type="text/plain")


def returns(request):
    return render(request, 'policies/returns.html')

def shipping(request):
    return render(request, 'policies/shipping.html')

def sizing(request):
    return render(request, 'policies/sizing.html')

def faq(request):
    return render(request, 'policies/faq.html')

def refunds(request):
    # Returns and refunds are one merged policy page.
    return redirect('returns', permanent=True)

def privacy(request):
    return render(request, 'policies/privacy.html')

def about(request):
    return render(request, 'policies/about.html')

def contact(request):
    return render(request, 'policies/contact.html')

def terms(request):
    return render(request, 'policies/terms.html')

def contact_form(request):
    # Opened directly (bot, refresh, back button): there is no message to send
    if request.method != "POST":
        return redirect('contact')

    email = request.POST.get("email", "").strip()
    message = request.POST.get("info", "").strip()
    captcha = request.POST.get("g-recaptcha-response", "")
    status = 400
    if not email or not message:
        error = "Please fill in your email and message."
    elif not captcha:
        error = "Please tick the \"I'm not a robot\" box."
    else:
        try:
            if tools.verify_captcha(captcha):
                tools.question(request)
                return render(request, 'policies/contact_complete.html')
            error = "The \"I'm not a robot\" check failed or expired. Please tick it again."
        except Exception:
            contact_log.exception("Contact form could not be sent")
            error = "Sorry, we could not send your message. Please try again, or email us directly."
            status = 503
    # Give back what they typed, so they don't have to write it again
    context = {"error": error, "email": email, "message": message}
    return render(request, 'policies/contact.html', context=context, status=status)
