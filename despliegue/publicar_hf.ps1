# Publica el proyecto en un Space de Hugging Face (SDK Docker). Uso:
#   .\despliegue\publicar_hf.ps1 -Usuario TU_USUARIO -Space cafe-ai
# Pide el token (permiso write) por consola; no se guarda en ningún archivo.
param([Parameter(Mandatory)][string]$Usuario, [string]$Space = "cafe-ai")
$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
$tmp = Join-Path $env:TEMP "hf_$Space"
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
New-Item -ItemType Directory $tmp | Out-Null
# Solo archivos versionados (sin db, media, .secret_key ni respaldos)
$tar = Join-Path $env:TEMP "hf_$Space.tar"
git -C $raiz archive -o $tar HEAD
tar -xf $tar -C $tmp
Remove-Item $tar
Set-Location $tmp
$cab = "---`ntitle: Cafe AI`nemoji: ☕`ncolorFrom: green`ncolorTo: yellow`nsdk: docker`napp_port: 7860`npinned: false`n---`n`n"
$cab + (Get-Content README.md -Raw -Encoding utf8) | Set-Content README.md -Encoding utf8
git init -b main | Out-Null
git lfs install --local | Out-Null
git lfs track "*.pt" "*.pth" | Out-Null
git add -A
git commit -m "Despliegue Cafe AI" | Out-Null
$tok = Read-Host "Token de Hugging Face (write)" -AsSecureString
$t = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($tok))
git push --force "https://${Usuario}:${t}@huggingface.co/spaces/$Usuario/$Space" main
if ($LASTEXITCODE -ne 0) { Write-Host "FALLO la subida: revisa que el Space exista (SDK Docker) y que el token sea Write." -ForegroundColor Red; exit 1 }
Write-Host "Listo. Abre https://$($Usuario.ToLower())-$Space.hf.space (la primera construccion tarda ~10 min)."
