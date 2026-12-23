# Start the whole demo locally: Postgres + Mailpit (Docker), the API on :8010, the web app on :5173.
# The API and the web app open in their own PowerShell windows; close those windows to stop them.
#
#   .\start-dev.ps1            uses the LLM keys from .env or your environment
#   .\start-dev.ps1 -Offline   no LLM calls at all (intake falls back to similar past cases)
#
# First-time setup (database seed, embeddings, npm install) is in README.md.
param([switch]$Offline)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

docker compose -f "$root\docker-compose.yml" up -d db mailpit
if (-not $?) { throw "docker compose failed: is Docker Desktop running?" }

# Local demo defaults, unless .env or the environment already set them.
$envs = @(
  'WEBHOOK_BASE_URL=http://127.0.0.1:8010/api/mock-departments',  # built-in mock department receiver
  'SMTP_HOST=127.0.0.1',                                           # Mailpit: http://127.0.0.1:8025
  'HF_HUB_DISABLE_TELEMETRY=1'
)
$dotenv = if (Test-Path "$root\.env") { Get-Content "$root\.env" } else { @() }
$set = ($envs | ForEach-Object {
  $k, $v = $_ -split '=', 2
  $inDotenv = $dotenv | Where-Object { $_ -match "^\s*$k\s*=\s*\S" }
  if (-not [Environment]::GetEnvironmentVariable($k) -and -not $inDotenv) { "`$env:$k='$v';" }
}) -join ' '
# PowerShell deletes a variable set to '', so blank keys would fall back to .env: switch providers off instead.
if ($Offline) { $set += " `$env:LLM_ORDER='none';" }

$api = "$set Set-Location '$root\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010"
Start-Process powershell -ArgumentList '-NoExit', '-Command', $api
Start-Process powershell -ArgumentList '-NoExit', '-Command', "Set-Location '$root\frontend'; npm run dev -- --host 127.0.0.1 --port 5173"

Write-Host ""
Write-Host "Citizen:  http://127.0.0.1:5173/          (Marathi: http://127.0.0.1:5173/?lang=mr#/)"
Write-Host "Officer:  http://127.0.0.1:5173/#/officer  (demo sign-in officer / officer-demo unless OFFICER_ACCOUNTS is set)"
Write-Host "API docs: http://127.0.0.1:8010/docs       Mail: http://127.0.0.1:8025"
if ($Offline) { Write-Host "Offline mode: no LLM calls." }
