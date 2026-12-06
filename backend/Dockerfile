# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
WORKDIR /build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt .
RUN pip install --prefix=/install -r requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app \
    XML_STORAGE_DIR=/var/lib/nfse/xml LOG_DIR=/var/log/nfse
RUN groupadd -r nfse && useradd -r -g nfse -d /app nfse \
    && mkdir -p /var/lib/nfse/xml /var/log/nfse && chown -R nfse:nfse /var/lib/nfse /var/log/nfse
WORKDIR /app
COPY --from=builder /install /usr/local
COPY --chown=nfse:nfse app ./app
COPY --chown=nfse:nfse alembic ./alembic
COPY --chown=nfse:nfse alembic.ini ./
COPY --chown=nfse:nfse xsd ./xsd
COPY --chown=nfse:nfse docker-entrypoint.sh ./
RUN sed -i 's/\r$//' docker-entrypoint.sh && chmod +x docker-entrypoint.sh
USER nfse
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["./docker-entrypoint.sh"]
