# RoofIQ – production image (Google Cloud Run / any container platform)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_DEBUG=0 \
    DJANGO_ALLOWED_HOSTS=.run.app,localhost,127.0.0.1 \
    ROOFIQ_CACHE_DIR=/tmp/roofiq-cache \
    PORT=8080

WORKDIR /app

# rasterio / opencv-headless / shapely / pyproj ship manylinux wheels with their native libs
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

# Static files are collected at build time (a throw-away key is enough for this step)
RUN DJANGO_SECRET_KEY=build-only-collectstatic python manage.py collectstatic --noinput

RUN useradd --create-home --uid 1000 roofiq && chown -R roofiq /app
USER roofiq

EXPOSE 8080

# SQLite (default) lives inside the container -> migrate on every start.
# With DATABASE_ENGINE=postgresql the migrate is idempotent and fast.
# One worker by default: each worker loads numpy/scipy/rasterio/OpenCV (~250 MB);
# raise WEB_CONCURRENCY only together with the Cloud Run memory limit.
ENV WEB_CONCURRENCY=1 GUNICORN_THREADS=8
CMD python manage.py migrate --noinput && \
    exec gunicorn roofiq.wsgi:application \
      --bind 0.0.0.0:${PORT} \
      --workers ${WEB_CONCURRENCY} --threads ${GUNICORN_THREADS} \
      --timeout 120 \
      --access-logfile - --error-logfile -
