# Zenith API / worker image.
#   docker build -t zenith-api backend
#   docker build -t zenith-worker --build-arg INSTALL_ML=1 backend   # adds OCR + Sentence Transformers
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-ml.txt ./
ARG INSTALL_ML=0
RUN pip install -r requirements.txt \
 && if [ "$INSTALL_ML" = "1" ]; then pip install -r requirements-ml.txt; fi

COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
 && useradd --create-home --uid 10001 zenith \
 && mkdir -p /data && chown zenith:zenith /data
USER zenith

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD [ "sh", "-c", "[ \"$ZENITH_ROLE\" != api ] || curl -fsS http://localhost:8000/api/health || exit 1" ]
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["api"]
