<#
.SYNOPSIS
  Start the HeliosHR onboarding stack. Builds the image first if it doesn't exist yet.
  Companion: stop.ps1.
.EXAMPLE
  .\start.ps1
#>
$ErrorActionPreference = "Stop"
$Image = "helios-onboarding:latest"
$Service = "api"
Set-Location $PSScriptRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Error "Docker not found. Install Docker Desktop."
  exit 1
}

if (-not (Test-Path ".env")) {
  Write-Host "==> Creating .env from .env.example (dry-run defaults; no real creds needed)"
  Copy-Item ".env.example" ".env"
}

docker image inspect $Image 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
  Write-Host "==> Image $Image found - skipping build."
} else {
  Write-Host "==> Image $Image not found - building..."
  docker compose build
}

Write-Host "==> Starting stack..."
docker compose up -d

$cid = (docker compose ps -q $Service).Trim()
if (-not $cid) { throw "$Service container failed to start." }

Write-Host -NoNewline "==> Waiting for API health"
$healthy = $false
for ($i = 0; $i -lt 40; $i++) {
  $st = (docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' $cid 2>$null)
  if ($st -eq "healthy") { Write-Host " - healthy"; $healthy = $true; break }
  if ($st -eq "none")    { Write-Host " - (no healthcheck defined) assuming started"; $healthy = $true; break }
  Write-Host -NoNewline "."
  Start-Sleep -Seconds 1
}
if (-not $healthy) { Write-Warning "Timed out. Check logs: docker compose logs $Service" }

Write-Host ""
Write-Host "HeliosHR onboarding API is up:"
Write-Host "  Dashboard:  http://localhost:8080/"
Write-Host "  Health:     curl http://localhost:8080/healthz"
Write-Host "  Stop with:  .\stop.ps1"
