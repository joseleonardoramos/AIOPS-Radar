#!/usr/bin/env bash
# Atajos de siempre + los nuevos. Corre en un venv local (python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt).
#   ./ejecutar.sh validar        prueba las 3 fuentes por separado (necesita .env)
#   ./ejecutar.sh ous            lista las OUs disponibles
#   ./ejecutar.sh diagnostico    CSV completo, sin base de datos
#   ./ejecutar.sh completo       extrae, concilia y carga a SQL Server (con guardia)
#   ./ejecutar.sh json           JSON puro por stdout (para n8n)
#   ./ejecutar.sh prueba         las 45 pruebas originales, sin tocar APIs
#   ./ejecutar.sh tests          toda la suite (pytest)
#   ./ejecutar.sh demo           dashboard con datos de ejemplo en http://localhost:8080
#   ./ejecutar.sh preparar       crea ./salida con el dueño correcto para el contenedor
# NOTA: reconstruido (el original no estaba entre los adjuntos); mantiene los mismos subcomandos.
set -euo pipefail
cd "$(dirname "$0")"
cargar_env() { [ -f .env ] || { echo "Falta .env (cp .env.ejemplo .env)"; exit 1; }; set -a; . ./.env; set +a; }
case "${1:-ayuda}" in
  validar)      cargar_env; for s in ad pmp epdr; do echo "=== $s ==="; python extractores/main.py --solo "$s"; done ;;
  ous)          cargar_env; python extractores/main.py --listar-ous ;;
  diagnostico)  cargar_env; python extractores/main.py --modo diagnostico --salida ./salida ;;
  completo)     cargar_env; shift; python extractores/main.py --modo completo --salida ./salida "$@" ;;
  json)         cargar_env; python extractores/main.py --modo json --silencioso ;;
  prueba)       python extractores/prueba_conciliacion.py ;;
  tests)        PYTHONPATH=. python -m pytest tests -q ;;
  demo)         MODO_DEMO=true PORT="${PORT:-8080}" python -m app.run ;;
  preparar)     mkdir -p salida && (chown "${PIPELINE_USER:-10001}" salida 2>/dev/null || echo "Ejecuta:  sudo chown ${PIPELINE_USER:-10001} salida   (o define PIPELINE_USER=0)") ;;
  *)            sed -n '2,12p' "$0" ;;
esac
