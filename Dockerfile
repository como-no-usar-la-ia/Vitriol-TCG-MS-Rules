# Multi-stage build for Rules Service
FROM python:3.11-slim

# Defaults: docker-compose (context: project root). CI: --build-arg SVC=. --build-arg PKGS=vendor
ARG SVC=microservices/rules
ARG PKGS=packages

WORKDIR /app

# Install runtime dependencies and build tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Shared package instalado desde su propio pyproject (trae sus deps declaradas:
# pydantic, sqlalchemy[asyncio], alembic, prometheus-client, structlog)
COPY ${PKGS}/mtcg-common/ /tmp/vendor/mtcg-common/
RUN pip install --no-cache-dir /tmp/vendor/mtcg-common/

# Servicio instalado desde su pyproject.toml: única fuente de verdad de deps
# (lección VIT-63: la lista manual de pip divergía del pyproject y crasheaba prod)
COPY ${SVC}/pyproject.toml /tmp/service/pyproject.toml
COPY ${SVC}/src/ /tmp/service/src/
RUN pip install --no-cache-dir /tmp/service/

# PYTHONPATH=/app se mantiene para compatibilidad con mounts de desarrollo
ENV PYTHONPATH=/app

# Create non-root user
RUN useradd -m -u 1000 rules && \
    chown -R rules:rules /app

USER rules

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8007/health')"

# Default command
CMD ["python", "-m", "rules_service.main", "serve"]
