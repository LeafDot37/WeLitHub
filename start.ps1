$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path "config.json") -and (Test-Path "config.example.json")) {
    Copy-Item "config.example.json" "config.json"
}

# Auto-register Windows Share Target ("WeLitHub 文献中转站") on first run when supported
if (-not $env:WELITHUB_SKIP_SHARE_REGISTER) {
    $pkg = Get-AppxPackage -Name "WeLitHub.RelayCollector" -ErrorAction SilentlyContinue
    if (-not $pkg) {
        $regScript = Join-Path $PSScriptRoot "integrations\windows_share_target\register.ps1"
        if ((Test-Path $regScript) -and (Get-Command dotnet -ErrorAction SilentlyContinue)) {
            Write-Host "[WeLitHub] Registering Windows Share Target (for WeChat '其他应用' -> WeLitHub)..."
            try {
                powershell -ExecutionPolicy Bypass -File $regScript
            } catch {
                Write-Warning "[WeLitHub] Share Target auto-registration skipped: $_"
                Write-Warning "[WeLitHub] To enable WeChat '其他应用' forwarding, turn on Windows Developer Mode + install .NET 8+ SDK, then run: powershell -ExecutionPolicy Bypass -File integrations\windows_share_target\register.ps1"
            }
        }
    }
}

python -m welithub.server
