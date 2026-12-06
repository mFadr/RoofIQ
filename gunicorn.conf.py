"""Gunicorn configuration for container platforms (Google Cloud Run).

The port is bound first, then database migrations run in a subprocess, so the platform's
startup probe succeeds even if migrations are slow; a failing migration is logged loudly
instead of silently killing the container.
"""
import os
import subprocess
import sys

bind = f"0.0.0.0:{os.environ.get('PORT', '8080')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "1"))
threads = int(os.environ.get("GUNICORN_THREADS", "8"))
worker_class = "gthread"
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 20
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")
capture_output = True


def when_ready(server):
    """Called after the listening socket is bound, before workers start."""
    if os.environ.get("ROOFIQ_SKIP_MIGRATE") == "1":
        return
    server.log.info("RoofIQ: running database migrations…")
    proc = subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"],
                          capture_output=True, text=True)
    for line in (proc.stdout + proc.stderr).splitlines():
        server.log.info("migrate: %s", line)
    if proc.returncode != 0:
        server.log.error("RoofIQ: MIGRATIONS FAILED (exit %s) – the app will start but database pages "
                         "will fail. See the 'migrate:' lines above.", proc.returncode)
    else:
        server.log.info("RoofIQ: migrations OK, listening on %s", bind)
