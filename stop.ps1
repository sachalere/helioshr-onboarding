<#
.SYNOPSIS
  Stop the HeliosHR onboarding stack (containers + network). Volumes/data are kept.
  Companion: start.ps1.
.EXAMPLE
  .\stop.ps1
#>
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Error "Docker not found. Install Docker Desktop."
  exit 1
}

Write-Host "==> Stopping stack..."
docker compose down
Write-Host "==> Stopped. (state/audit under .\data are preserved; rerun .\start.ps1 to resume)"
