import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "roofiq.settings")
_django_app = get_wsgi_application()


def application(environ, start_response):
    """WSGI entry point with a /healthz endpoint that bypasses Django (no ALLOWED_HOSTS / DB),
    usable as an HTTP startup or liveness probe on Cloud Run."""
    if environ.get("PATH_INFO") == "/healthz":
        start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", "2")])
        return [b"ok"]
    return _django_app(environ, start_response)
