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

# rasterio / opencv-headless / shapely / pyproj ship manylinux wheels with their native libs,
# except libexpat (needed by rasterio's GDAL), which newer slim base images no longer include
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

# Static files are collected at build time (a throw-away key is enough for this step)
RUN DJANGO_SECRET_KEY=build-only-collectstatic python manage.py collectstatic --noinput

# Fail the BUILD (visible in the Cloud Build log) instead of the container start if any
# module cannot be imported; `check` loads the URLconf and therefore every view/service.
RUN python -c "import numpy, scipy, rasterio, shapely, pyproj, reportlab; print('native libs OK')" && \
    (python -c "import cv2; print('OpenCV', cv2.__version__)" || echo "OpenCV unavailable - SciPy fallback will be used") && \
    DJANGO_SECRET_KEY=build-only-check python manage.py check

# The build steps above run as root and may create the cache dir; the app runs as `roofiq`
# and must be able to write it (DRF throttling + geodata cache), otherwise every API call is a 500.
RUN useradd --create-home --uid 1000 roofiq && chown -R roofiq /app \
    && mkdir -p "$ROOFIQ_CACHE_DIR" && chown -R roofiq "$ROOFIQ_CACHE_DIR"
USER roofiq

EXPOSE 8080

# Gunicorn binds $PORT first, then runs migrations (see gunicorn.conf.py) so the
# Cloud Run startup probe passes even when migrations are slow or fail (errors are logged).
# One worker by default: each worker loads numpy/scipy/rasterio (~250 MB);
# raise WEB_CONCURRENCY only together with the Cloud Run memory limit.
ENV WEB_CONCURRENCY=1 GUNICORN_THREADS=8
CMD ["gunicorn", "-c", "gunicorn.conf.py", "roofiq.wsgi:application"]
