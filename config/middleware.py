
import time

from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.http.cookie import SimpleCookie
from django.utils.cache import patch_vary_headers
from django.utils.http import http_date


class SeparateAdminSessionMiddleware(SessionMiddleware):
    """
    Maintain independent session cookies for Django Admin
    and the normal user application.
    """

    ADMIN_SESSION_COOKIE_NAME = "bankanalytics_admin_sessionid"
    USER_SESSION_COOKIE_NAME = "bankanalytics_user_sessionid"

    def get_cookie_name(self, request):
        if request.path_info.startswith("/admin/") or request.path_info == "/admin":
            return self.ADMIN_SESSION_COOKIE_NAME

        return self.USER_SESSION_COOKIE_NAME

    def process_request(self, request):
        cookie_name = self.get_cookie_name(request)
        session_key = request.COOKIES.get(cookie_name)
        request.session = self.SessionStore(session_key)

    def process_response(self, request, response):
        try:
            accessed = request.session.accessed
            modified = request.session.modified
            empty = request.session.is_empty()
        except AttributeError:
            return response

        cookie_name = self.get_cookie_name(request)

        if cookie_name in request.COOKIES and empty:
            response.delete_cookie(
                cookie_name,
                path=settings.SESSION_COOKIE_PATH,
                domain=settings.SESSION_COOKIE_DOMAIN,
                samesite=settings.SESSION_COOKIE_SAMESITE,
            )
            patch_vary_headers(response, ("Cookie",))

        else:
            if accessed:
                patch_vary_headers(response, ("Cookie",))

            if (modified or settings.SESSION_SAVE_EVERY_REQUEST) and not empty:

                if request.session.get_expire_at_browser_close():
                    max_age = None
                    expires = None
                else:
                    max_age = request.session.get_expiry_age()
                    expires = http_date(time.time() + max_age)

                if response.status_code < 500:
                    request.session.save()

                    response.set_cookie(
                        cookie_name,
                        request.session.session_key,
                        max_age=max_age,
                        expires=expires,
                        domain=settings.SESSION_COOKIE_DOMAIN,
                        path=settings.SESSION_COOKIE_PATH,
                        secure=settings.SESSION_COOKIE_SECURE,
                        httponly=settings.SESSION_COOKIE_HTTPONLY,
                        samesite=settings.SESSION_COOKIE_SAMESITE,
                    )

        return response
