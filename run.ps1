<#
.SYNOPSIS
  Build (only if the image is missing) and run the HeliosHR onboarding stack.
  Windows companion to run.sh.

.EXAMPLE
  .\run.ps1            # ensure .env + image, start, wait for health
  .\run.ps1 demo       # run a sample onboarding via the in-container CLI
  .\run.ps1 down       # stop and remove containers

.PARAMETER Command
  up (default) | rebuild | down | logs | status | demo
#>
param(
  [ValidateSet("up", "rebuild", "down", "logs", "status", "demo")]
  [string]$Command = "up"
)

$ErrorActionPreference = "Stop"
$Image = "helios-onboarding:latest"
$Service = "api"
Set-Location $PSScriptRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Error "Docker not found. Install Docker Desktop."
  exit 1
}

function Ensure-Env {
  if (-not (Test-Path ".env")) {
    Write-Host "==> Creating .env from .env.example (dry-run defaults; no real creds needed)"
    Copy-Item ".env.example" ".env"
  }
}

function Test-Image {
  docker image inspect $Image 2>$null | Out-Null
  return ($LASTEXITCODE -eq 0)
}

function Ensure-Image {
  if (Test-Image) { Write-Host "==> Image $Image found - skipping build." }
  else { Write-Host "==> Image $Image not found - building..."; docker compose build }
}

function Wait-Healthy {
  $cid = (docker compose ps -q $Service).Trim()
  if (-not $cid) { throw "$Service container is not running." }
  Write-Host -NoNewline "==> Waiting for API health"
  for ($i = 0; $i -lt 40; $i++) {
    $st = (docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' $cid 2>$null)
    if ($st -eq "healthy") { Write-Host " - healthy"; return }
    if ($st -eq "none")    { Write-Host " - (no healthcheck defined) assuming started"; return }
    Write-Host -NoNewline "."
    Start-Sleep -Seconds 1
  }
  Write-Warning "Timed out. Check logs: docker compose logs $Service"
}

function Show-Info {
  Write-Host ""
  Write-Host "HeliosHR onboarding API is up:  http://localhost:8080"
  Write-Host "  health:  curl http://localhost:8080/healthz"
  Write-Host "  demo:    .\run.ps1 demo"
  Write-Host "  logs:    .\run.ps1 logs"
  Write-Host "  stop:    .\run.ps1 down"
}

switch ($Command) {
  "up" {
    Ensure-Env; Ensure-Image; docker compose up -d; Wait-Healthy; Show-Info
  }
  "rebuild" {
    Ensure-Env; docker compose build --no-cache; docker compose up -d --force-recreate
    Wait-Healthy; Show-Info
  }
  "down"   { docker compose down }
  "logs"   { docker compose logs -f $Service }
  "status" { docker compose ps }
  "demo" {
    Write-Host "==> Running sample onboarding (in-container CLI)"
    docker compose exec -T $Service python -m onboarding.cli run examples/workday_event.json
  }
}
