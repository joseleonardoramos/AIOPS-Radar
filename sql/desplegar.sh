#!/usr/bin/env bash
# Despliega la base AIOPS en orden con sqlcmd. Es idempotente: se puede repetir sin perder datos.
#   ./desplegar.sh                          autenticacion integrada (-E)
#   SQL_ADMIN_USUARIO=sa SQL_ADMIN_CLAVE=... ./desplegar.sh
#   INCLUIR_USUARIOS=1 ./desplegar.sh       ademas crea los logins (edita las claves en 03_usuarios.sql ANTES)
# NOTA: este archivo fue reconstruido (el original no estaba entre los adjuntos). Mantiene el mismo uso.
set -euo pipefail
cd "$(dirname "$0")"
SERVIDOR="${SQL_SERVIDOR:-catsrvdev01.elcatador.local}"
if [ -n "${SQL_ADMIN_USUARIO:-}" ]; then AUTH=(-U "$SQL_ADMIN_USUARIO" -P "${SQL_ADMIN_CLAVE:?Falta SQL_ADMIN_CLAVE}"); else AUTH=(-E); fi

ARCHIVOS=(00_crear_bd 01_tabla 02_vistas)
[ "${INCLUIR_USUARIOS:-0}" = "1" ] && ARCHIVOS+=(03_usuarios)      # antes de 05: ahi se conceden los permisos de lectura
ARCHIVOS+=(10_excepciones 05_compliance 06_estado_pipeline 09_parches 04_verificar)   # 10 antes de 05/08/09: sus vistas lo leen. 08 (MFA) aun no esta en este script

for f in "${ARCHIVOS[@]}"; do
  echo "=== $f.sql ==="
  sqlcmd -S "$SERVIDOR" "${AUTH[@]}" -b -i "$f.sql"        # -b: se detiene ante el primer error
done
echo "Listo. Verifica con el usuario de LECTURA:  sqlcmd -S $SERVIDOR -U svc_aiops_lectura -P '***' -i 07_verificar_contrato.sql"
