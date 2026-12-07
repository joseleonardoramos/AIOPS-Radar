# syntax=docker/dockerfile:1
# Una sola receta, dos imagenes:
#   --target pipeline   aiops-radar-pipeline:2.0    extractores + conciliacion + carga a SQL (job y programador)
#   --target dashboard  aiops-radar-dashboard:2.0  API + pantalla web (solo lectura)   <- ultimo stage: es el que se construye por defecto
FROM python:3.12-slim-bookworm AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 TZ=America/Santo_Domingo

# Controlador ODBC 17 de Microsoft (el mismo que ya usan los dos proyectos) + unixODBC
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gnupg ca-certificates unixodbc \
 && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
 && echo "deb [arch=amd64,arm64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" \
      > /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql17 \
 && apt-get purge -y --auto-remove curl gnupg \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN useradd --system --uid 10001 --no-create-home appuser && mkdir -p /app/salida && chown appuser /app/salida


# ------------------------------------------------------------------------------------------ pipeline
FROM base AS pipeline
COPY requirements-pipeline.txt .
RUN pip install -r requirements-pipeline.txt
COPY extractores/ extractores/
USER appuser
# Mismo contrato que el contenedor original: `docker run ... aiops-radar-pipeline --modo json --silencioso`
ENTRYPOINT ["python", "extractores/main.py"]
CMD ["--modo", "diagnostico"]


# ------------------------------------------------------------------------------------------ dashboard
FROM base AS dashboard
# INCLUDE_DEMO=true solo para probar sin SQL Server. La imagen de produccion NO lleva el codigo demo.
ARG INCLUDE_DEMO=false
COPY requirements-dashboard.txt .
RUN pip install -r requirements-dashboard.txt && if [ "$INCLUDE_DEMO" = "true" ]; then pip install "requests>=2.31,<3"; fi
COPY app/ app/
COPY static/ static/
COPY extractores/ extractores/
RUN if [ "$INCLUDE_DEMO" != "true" ]; then rm -rf app/demo extractores; fi
# La gestion de excepciones (app/gestion.py) normaliza el host con la misma funcion que el pipeline: es la llave de cruce
COPY extractores/normalizar.py extractores/normalizar.py
USER appuser
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/healthz', timeout=3)"
CMD ["python", "-m", "app.run"]
