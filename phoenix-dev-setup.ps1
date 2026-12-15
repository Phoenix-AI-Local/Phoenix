# Phoenix Dev Setup (Windows)
# Optional helper script referenced by system health checks.

$ErrorActionPreference = 'Stop'

Write-Host '[phoenix-setup] Starting optional environment checks...'

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  Write-Warning 'python not found in PATH'
} else {
  $pyv = (& python --version) 2>&1
  Write-Host "[phoenix-setup] python: $pyv"
}

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Warning 'ollama not found in PATH'
} else {
  Write-Host '[phoenix-setup] ollama found in PATH'
}

Write-Host '[phoenix-setup] Done.'
