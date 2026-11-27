# Installs a TruckerLife deploy package on a test PC. Run from the unzipped package folder, with ATS closed:
#   powershell -ExecutionPolicy Bypass -File .\deploy.ps1
# 1. backs up the app source, 2. copies files\ over it, 3. installs TruckerLifeCore.dll (old one kept as .bak-<time>),
# 4. starts the app again. Nothing else is touched.
param([string]$App = "C:\ade\src\ats-driver-expenses-dev")
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"

if (Get-Process amtrucks -ErrorAction SilentlyContinue) { throw "Close American Truck Simulator first." }
if (-not (Test-Path "$App\companion\ade.py")) { throw "App not found at $App (use -App <folder>)." }

# stop the app (it holds files and port 37651)
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
  Where-Object { $_.CommandLine -match 'companion\.ade' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep 2

$backup = Join-Path (Split-Path (Split-Path $App)) "backup-src-predeploy-$stamp"
robocopy $App $backup /E /XD build dist __pycache__ /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Backup failed (robocopy $LASTEXITCODE)." }
Write-Host "Backup: $backup"

$files = Join-Path $here "files"
if (Test-Path $files) {
  $n = 0
  Get-ChildItem $files -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring($files.Length + 1)
    $dst = Join-Path $App $rel
    New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
    Copy-Item $_.FullName $dst -Force
    $n++
  }
  Write-Host "Copied $n file(s) into $App"
}

$dll = Join-Path $here "TruckerLifeCore.dll"
if (Test-Path $dll) {
  $roots = @
  foreach ($k in @(@("HKCU:\Software\Valve\Steam", "SteamPath"), @("HKLM:\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"))) {
    try { $roots += (Get-ItemProperty $k[0] -ErrorAction Stop).($k[1]) } catch {}
  }
  $libs = @
  foreach ($r in $roots) {
    $libs += $r
    $vdf = Join-Path $r "steamapps\libraryfolders.vdf"
    if (Test-Path $vdf) { $libs += [regex]::Matches((Get-Content $vdf -Raw), '"path"\s+"([^"]+)"') | ForEach-Object { $_.Groups[1].Value -replace '\\\\', '\' } }
  }
  $libs += "D:\SteamLibrary", "C:\Program Files (x86)\Steam"
  $ats = $libs | ForEach-Object { Join-Path $_ "steamapps\common\American Truck Simulator" } |
    Where-Object { Test-Path (Join-Path $_ "base.scs") } | Select-Object -First 1
  if (-not $ats) { throw "ATS not found; the app files are installed, the probe is not." }
  $probeDir = Join-Path $ats "bin\win_x64\plugins\spfPlugins\TruckerLifeCore"
  $oldDir = Join-Path $ats "bin\win_x64\plugins\spfPlugins\SPFProbe"
  if ((Test-Path $oldDir) -and -not (Test-Path $probeDir)) { Rename-Item $oldDir "TruckerLifeCore" }   # 0.74.24: renamed
  $oldDll = Join-Path $probeDir "TruckerLifeCore.dll"
  if (Test-Path $oldDll) { Remove-Item $oldDll -Force }
  if (-not (Test-Path (Join-Path $ats "bin\win_x64\plugins\spf-framework.dll"))) { Write-Warning "SPF Framework is not installed in $ats." }
  New-Item -ItemType Directory -Force $probeDir | Out-Null
  $cur = Join-Path $probeDir "TruckerLifeCore.dll"
  # the backup goes OUTSIDE the game folder, so SPF can never load the old copy and the folder stays clean
  $backupDir = Join-Path $env:LOCALAPPDATA "ATS-Trucker-Life\plugin-backup"
  New-Item -ItemType Directory -Force $backupDir | Out-Null
  if (Test-Path $cur) { Copy-Item $cur (Join-Path $backupDir "TruckerLifeCore.dll.bak-$stamp") -Force }
  Copy-Item $dll $cur -Force
  if ((Get-FileHash $cur).Hash -ne (Get-FileHash $dll).Hash) { throw "Probe copy did not verify." }
  Write-Host "Trucker Life Core installed: $cur (previous kept in $backupDir)"
}

$ver = Select-String -Path "$App\companion\ade.py" -Pattern '^VERSION = "(.+)"' | ForEach-Object { $_.Matches[0].Groups[1].Value }
Write-Host "App version now: $ver"
Start-Process (Join-Path $App "run.bat") -WorkingDirectory $App
Write-Host "App started. Undo: copy $backup back over $App; restore the probe from %LOCALAPPDATA%\ATS-Trucker-Life\plugin-backup if needed."
