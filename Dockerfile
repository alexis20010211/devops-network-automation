# ---------- Etapa 1: builder (instala dependencias) ----------
FROM python:3.8-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
COPY requirements.txt .
RUN pip install --prefix=/install --progress-bar off -r requirements.txt

# ---------- Etapa 2: imagen final (solo lo necesario) ----------
FROM python:3.8-slim AS final

LABEL org.opencontainers.image.title="devops-network-automation" \
      org.opencontainers.image.description="Automatizacion de red Cisco (RESTCONF, NETCONF, Webex)"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Usuario sin privilegios: el contenedor no corre como root
RUN useradd --create-home --uid 1000 appuser

WORKDIR /app

# Dependencias ya instaladas en la etapa builder
COPY --from=builder /install /usr/local

# Codigo y datos de la aplicacion (sin secretos: ver .dockerignore)
COPY --chown=appuser:appuser app/ app/
COPY --chown=appuser:appuser data/ data/
RUN mkdir -p /app/reports && chown appuser:appuser /app/reports

USER appuser

ENTRYPOINT ["python", "-m", "app.main"]
CMD ["--source", "demo"]
