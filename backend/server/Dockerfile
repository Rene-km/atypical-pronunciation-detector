FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libsndfile1 libcurl4 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-ml.txt ./
# pycurl is compiled against the system libcurl (so it finds the system CA
# certificates); the build tools are removed again in the same layer.
# CPU-only PyTorch wheels keep the image far smaller than the default CUDA build.
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libcurl4-openssl-dev libssl-dev \
    && pip install --no-binary pycurl -r requirements.txt \
    && pip install -r requirements-ml.txt --extra-index-url https://download.pytorch.org/whl/cpu \
    && apt-get purge -y --auto-remove gcc libcurl4-openssl-dev libssl-dev \
    && rm -rf /var/lib/apt/lists/* \
    && python -c "import pycurl; print(pycurl.version)"

COPY . .

RUN useradd --create-home app \
    && mkdir -p /app/media /app/staticfiles \
    && chown -R app:app /app
USER app

EXPOSE 8000
ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["gunicorn", "server.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120"]
