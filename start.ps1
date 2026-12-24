$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path "config.json") -and (Test-Path "config.example.json")) {
    Copy-Item "config.example.json" "config.json"
}
python -m welithub.server
