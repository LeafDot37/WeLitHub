$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$appDir = Join-Path $here "app"

dotnet build (Join-Path $here "WeLitHubShareTarget.csproj") -c Release -o $appDir
if ($LASTEXITCODE -ne 0) { throw "dotnet build failed" }

python (Join-Path $here "make_icons.py")
Copy-Item (Join-Path $here "AppxManifest.xml") (Join-Path $appDir "AppxManifest.xml") -Force

$existing = Get-AppxPackage -Name "WeLitHub.RelayCollector" -ErrorAction SilentlyContinue
if ($existing) {
    Remove-AppxPackage -Package $existing.PackageFullName
}
Add-AppxPackage -Register (Join-Path $appDir "AppxManifest.xml")
Get-AppxPackage -Name "WeLitHub.RelayCollector" | Select-Object Name, PackageFullName, Status
