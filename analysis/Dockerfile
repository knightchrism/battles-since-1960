# OAKOC analysis service: GDAL (viewshed, warping, COG access) + numpy/scipy/scikit-image + FastAPI.
# Uses Ubuntu packages only (no pip), so versions stay consistent with the GDAL build.
FROM ghcr.io/osgeo/gdal:ubuntu-small-3.13.3

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      python3-fastapi python3-uvicorn python3-psycopg python3-skimage python3-scipy python3-requests \
      ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# GDAL tuning for reading Cloud-Optimized GeoTIFFs over HTTPS
ENV GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR \
    CPL_VSIL_CURL_ALLOWED_EXTENSIONS=.tif \
    CPL_VSIL_CURL_CACHE_SIZE=268435456 \
    GDAL_CACHEMAX=512 \
    GDAL_HTTP_MULTIPLEX=YES \
    GDAL_HTTP_MERGE_CONSECUTIVE_RANGES=YES \
    GDAL_HTTP_MAX_RETRY=4 \
    GDAL_HTTP_RETRY_DELAY=1 \
    GDAL_NUM_THREADS=ALL_CPUS \
    VSI_CACHE=TRUE \
    CACHE_DIR=/cache \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY app/ /app/
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --retries=5 CMD curl -fsS http://127.0.0.1:8000/health || exit 1
CMD ["python3", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
