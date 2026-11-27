# 0.6.0: install ONLY a freshly built TruckerLifeCore.dll, with a backup of the installed one.
# Unlike install_spf_probe.ps1 this never touches spf-framework.dll, spfAssets or framework_settings.json
# (the SPF framework stays at the installed version). ATS must be closed.
#
#   powershell -ExecutionPolicy Bypass -File tools\spf-probe\install_probe_only.ps1 `
#     -Dll build\spf-probe\Release\TruckerLifeCore.dll [-AtsRoot "D:\SteamLibrary\steamapps\common\American Truck Simulator"]
#
# Restore: copy the backup printed at the end back over ...\spfPlugins\TruckerLifeCore\TruckerLifeCore.dll (ATS closed).
param(
  [Parameter(Mandatory = $true)][string]$Dll,
  [string]$AtsRoot = ""
)
$ErrorActionPreference = "Stop"

if (Get-Process -Name "amtrucks" -ErrorAction SilentlyContinue) {
  throw "American Truck Simulator is running. Close it, then run this again."
}
$Dll = (Resolve-Path $Dll).Path
if ([string]::IsNullOrWhiteSpace($AtsRoot)) {
  $candidates = @(
    "C:\Program Files (x86)\Steam\steamapps\common\American Truck Simulator",
    "C:\Program Files\Steam\steamapps\common\American Truck Simulator",
    "D:\SteamLibrary\steamapps\common\American Truck Simulator",
    "E:\SteamLibrary\steamapps\common\American Truck Simulator"
  )
  $AtsRoot = $candidates | Where-Object { Test-Path (Join-Path $_ "bin\win_x64\plugins\spfPlugins\TruckerLifeCore") } |
    Select-Object -First 1
  if (-not $AtsRoot) { throw "Installed TruckerLifeCore not found. Re-run with -AtsRoot 'X:\...\American Truck Simulator'." }
}
$probeDir = Join-Path $AtsRoot "bin\win_x64\plugins\spfPlugins\TruckerLifeCore"
$target = Join-Path $probeDir "TruckerLifeCore.dll"
if (-not (Test-Path $target)) { throw "No installed TruckerLifeCore.dll in $probeDir (use the full installer for a first install)." }

# the backup goes OUTSIDE the plugins folder, so SPF can never load the old copy
$backupDir = Join-Path $env:LOCALAPPDATA "ATS-Trucker-Life\probe-backup"
New-Item -ItemType Directory -Force $backupDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$backup = Join-Path $backupDir "TruckerLifeCore-$stamp.dll"
Copy-Item $target $backup -Force
if ((Get-FileHash $backup).Hash -ne (Get-FileHash $target).Hash) { throw "Backup check failed - nothing installed." }

Copy-Item $Dll $target -Force
Write-Host "TruckerLifeCore installed (framework untouched)."
Write-Host "  new:    $target  $((Get-FileHash $target).Hash.Substring(0, 16))"
Write-Host "  backup: $backup  $((Get-FileHash $backup).Hash.Substring(0, 16))"
Write-Host "  SPF framework: $(Join-Path $AtsRoot 'bin\win_x64\plugins\spf-framework.dll') (not changed)"
