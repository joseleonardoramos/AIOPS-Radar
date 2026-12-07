# Despliega la base AIOPS en orden con sqlcmd (Windows). Idempotente.
#   .\desplegar.ps1                       autenticacion integrada
#   .\desplegar.ps1 -IncluirUsuarios      ademas crea los logins (edita las claves en 03_usuarios.sql ANTES)
# NOTA: archivo reconstruido (el original no estaba entre los adjuntos). Mismo uso.
param([string]$Servidor = "catsrvdev01.elcatador.local", [switch]$IncluirUsuarios, [string]$Usuario, [string]$Clave)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$auth = if ($Usuario) { @("-U", $Usuario, "-P", $Clave) } else { @("-E") }
$archivos = @("00_crear_bd", "01_tabla", "02_vistas")
if ($IncluirUsuarios) { $archivos += "03_usuarios" }            # antes de 05: ahi se conceden los permisos de lectura
$archivos += @("10_excepciones", "05_compliance", "06_estado_pipeline", "09_parches", "04_verificar")   # 10 antes de 05/08/09: sus vistas lo leen. 08 (MFA) aun no esta en este script
foreach ($f in $archivos) {
    Write-Host "=== $f.sql ==="
    & sqlcmd -S $Servidor @auth -b -i "$f.sql"
    if ($LASTEXITCODE -ne 0) { throw "Fallo $f.sql" }
}
Write-Host "Listo. Verifica con el usuario de LECTURA: sqlcmd -S $Servidor -U svc_aiops_lectura -P '***' -i 07_verificar_contrato.sql"
