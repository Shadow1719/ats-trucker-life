# Trucker Life Look: installs the plugin next to this script. It needs SPF, which Trucker Life has already put in the game.
param([switch]$Remove, [switch]$OpenIni)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Find-Game {
  $steam = (Get-ItemProperty 'HKCU:\Software\Valve\Steam' -ErrorAction SilentlyContinue).SteamPath
  $roots = @()
  if ($steam) {
    $roots += $steam
    $vdf = Join-Path $steam 'steamapps\libraryfolders.vdf'
    if (Test-Path $vdf) {
      foreach ($m in [regex]::Matches((Get-Content $vdf -Raw), '"path"\s+"([^"]+)"')) { $roots += $m.Groups[1].Value -replace '\\\\', '\' }
    }
  }
  foreach ($d in [IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq 'Fixed' }) {   # the usual library places
    foreach ($s in 'Program Files (x86)\Steam', 'Program Files\Steam', 'SteamLibrary', 'Steam', 'Games\Steam', 'Games\SteamLibrary') { $roots += Join-Path $d.RootDirectory.FullName $s }
  }
  foreach ($r in ($roots | Select-Object -Unique)) {
    $b = Join-Path $r 'steamapps\common\American Truck Simulator\bin\win_x64'
    if (Test-Path (Join-Path $b 'amtrucks.exe')) { return $b }
  }
  Write-Host 'American Truck Simulator was not found by itself.'
  $typed = Read-Host 'Paste the game folder (the one with bin, def, base.scs...) and press Enter'
  if ($typed) {
    $b = Join-Path $typed.Trim('" ') 'bin\win_x64'
    if (Test-Path (Join-Path $b 'amtrucks.exe')) { return $b }
  }
  return $null
}
trap { Write-Host "ERROR: $_"; exit 1 }

if (-not $OpenIni -and (Get-Process amtrucks -ErrorAction SilentlyContinue)) { Write-Host 'Close the game first.'; exit 1 }
$bin = Find-Game
if (-not $bin) { Write-Host 'American Truck Simulator was not found through Steam.'; exit 1 }
$plugins = Join-Path $bin 'plugins'
$dest = Join-Path $plugins 'spfPlugins\TruckerLifeLook'
$cfg = Join-Path $plugins 'spfAssets\config\framework_settings.json'

if ($Remove) {
  if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
  Write-Host 'Trucker Life Look removed.'
  exit 0
}
if (-not (Test-Path (Join-Path $plugins 'spf-framework.dll'))) { Write-Host 'SPF is not in this game. Start Trucker Life once first.'; exit 1 }
if ($OpenIni) {
  $live = Join-Path $dest 'look.ini'
  if (Test-Path $live) { Start-Process notepad.exe $live; exit 0 }
  Write-Host 'Trucker Life Look is not installed yet: run INSTALL.bat first.'; exit 1
}
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item (Join-Path $here 'TruckerLifeLook.dll') $dest -Force
$ini = Join-Path $dest 'look.ini'
if (Test-Path $ini) {                     # a new version brings new keys and new defaults: the old file is kept beside it
  Copy-Item $ini (Join-Path $dest 'look.ini.previous') -Force
  Write-Host 'Your previous look.ini is kept as look.ini.previous'
}
Copy-Item (Join-Path $here 'look.ini') $dest -Force
Write-Host "The live look.ini (edit THIS one, OPEN_LOOK_INI.bat opens it): $ini"
if (Test-Path $cfg) {
  $t = [IO.File]::ReadAllText($cfg)
  if ($t -notmatch '"TruckerLifeLook"' -and $t -match '"plugin_states"\s*:\s*\{') {
    Copy-Item $cfg "$cfg.bak_look" -Force
    $t = $t -replace '("plugin_states"\s*:\s*\{)', '$1"TruckerLifeLook":{"enabled":true},'
    [IO.File]::WriteAllText($cfg, $t, (New-Object Text.UTF8Encoding $false))
  }
}
Write-Host "Installed: $dest"
foreach ($f in 'dxgi.dll', 'd3d11.dll') {
  $p = Join-Path $bin $f
  if (Test-Path $p) {
    $v = (Get-Item $p).VersionInfo.ProductName
    Write-Host "WARNING: $f is in the game's folder ($v). Our passes do not run while it stays there. Move it out to test."
  }
}
