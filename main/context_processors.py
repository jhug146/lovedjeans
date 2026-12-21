BUSINESS = {
    "trading_name": "Lovedjeans",
    "company_name": "Luv Jeans Limited",
    "company_number": "09695219",
    "address_lines": ("Finmere Cottage", "Mere Road", "Finmere", "Buckingham", "MK18 4AR"),
    "address": "Finmere Cottage, Mere Road, Finmere, Buckingham, MK18 4AR",
    # Change this one line to switch the contact address shown across the site.
    "email": "jubblyjeans@gmail.com",
}


def business(request):
    return {"business": BUSINESS}
