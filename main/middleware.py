import logging

from django.db.models import F
from . import models

analytics_log = logging.getLogger("main.analytics")

NO_RECORD = ("session/", "_cart", "upload_", "lookup_", "get_", "delete_", "_payment", "analytics/", "favicon", "jsonws", "_ignition", "thumbnail/")

def analytics(get_response):

    def middleware(request):
        response = get_response(request)

        page = request.path

        for value in NO_RECORD:
            if value in page:
                return response

        # Analytics must never break a page. Simultaneous requests can create duplicate rows,
        # so these use the first match instead of get(), which fails when there are several.
        try:
            view_id = models.Views.objects.filter(name=page).order_by("id").values_list("id", flat=True).first()
            if view_id:
                models.Views.objects.filter(id=view_id).update(views=F('views') + 1)
            else:
                models.Views.objects.create(name=page, views=1)

            session_id = request.COOKIES.get("sessionid")
            if session_id and not models.Sessions.objects.filter(session_id=session_id).exists():
                models.Sessions.objects.create(session_id=session_id)
        except Exception:
            analytics_log.exception("Could not record analytics for %s", page[:200])

        return response

    return middleware