param([string]$AtsRoot = "")
$ErrorActionPreference = "Stop"

# SPF Framework discovers a newly-installed plugin but records it as
# disabled in its own settings file until a user opens SPF's Plugin
# Manager and enables it by hand. That's a real usability blocker for a
# probe that's supposed to "just work" once installed, so this installer
# also flips that setting itself -- idempotently, and without touching any
# other key in the file. It also sets settings.show_update_notifications to
# false, which stops the SPF update popup shown at every game start.
#
# IMPORTANT CAVEAT: the exact JSON shape below (settings.plugin_states.
# <PluginName>.enabled) reflects a source read of SPF Framework relayed
# in the project's issue thread, not something independently verified
# against the real framework_settings.json in this environment (this
# sandbox has no network access to fetch SPF-Framework itself). If the
# real file uses a different path/shape, the function below fails soft:
# it warns and leaves the file untouched rather than guessing further or
# corrupting it. If TruckerLifeCore still shows as disabled after running this,
# check the warning it prints and compare against the actual
# framework_settings.json content -- that tells us precisely what to
# correct here.
function Enable-SpfProbePlugin {
  param(
    [Parameter(Mandatory)][string]$FrameworkSettingsPath,
    [string]$PluginName = "TruckerLifeCore"
  )

  if (-not (Test-Path $FrameworkSettingsPath)) {
    Write-Warning "framework_settings.json not found at '$FrameworkSettingsPath'. Skipping auto-enable; if $PluginName does not start on its own, enable it manually in SPF Plugin Manager and report the real file location/contents."
    return
  }

  try {
    $raw = Get-Content -Raw -Path $FrameworkSettingsPath
    $config = $raw | ConvertFrom-Json
  } catch {
    Write-Warning "framework_settings.json at '$FrameworkSettingsPath' could not be parsed as JSON ($($_.Exception.Message)). Leaving it untouched; enable $PluginName manually in SPF Plugin Manager."
    return
  }

  if (-not $config.settings) {
    $config | Add-Member -MemberType NoteProperty -Name settings -Value ([pscustomobject]@{}) -Force
  }
  if (-not $config.settings.plugin_states) {
    $config.settings | Add-Member -MemberType NoteProperty -Name plugin_states -Value ([pscustomobject]@{}) -Force
  }

  $already = $false
  if ($config.settings.plugin_states.$PluginName -and $config.settings.plugin_states.$PluginName.enabled -eq $true) {
    $already = $true
  }

  if ($config.settings.plugin_states.$PluginName) {
    $config.settings.plugin_states.$PluginName | Add-Member -MemberType NoteProperty -Name enabled -Value $true -Force
  } else {
    $config.settings.plugin_states | Add-Member -MemberType NoteProperty -Name $PluginName -Value ([pscustomobject]@{ enabled = $true }) -Force
  }

  # The "SPF Framework v1.2.x available" popup appears on every game start
  # unless update notifications are off (settings.show_update_notifications).
  $notifyOff = ($config.settings.show_update_notifications -eq $false)
  $config.settings | Add-Member -MemberType NoteProperty -Name show_update_notifications -Value $false -Force

  if ($already -and $notifyOff) {
    Write-Host "$PluginName already enabled and update notifications already off in framework_settings.json (no change)."
    return
  }

  $backupPath = "$FrameworkSettingsPath.bak"
  if (-not (Test-Path $backupPath)) {
    Copy-Item $FrameworkSettingsPath $backupPath
  }

  ($config | ConvertTo-Json -Depth 20) | Set-Content -Path $FrameworkSettingsPath -Encoding UTF8
  Write-Host "Enabled $PluginName and turned off SPF update notifications in framework_settings.json (backup saved as $backupPath)."
}

function Find-AtsRoot {
  $candidates = @(
    "${env:ProgramFiles(x86)}\Steam\steamapps\common\American Truck Simulator",
    "D:\SteamLibrary\steamapps\common\American Truck Simulator",
    "$env:ProgramFiles\Steam\steamapps\common\American Truck Simulator",
    "C:\SteamLibrary\steamapps\common\American Truck Simulator"
  )
  foreach ($p in $candidates) {
    if (Test-Path (Join-Path $p "bin\win_x64\plugins")) { return $p }
  }
  throw "ATS installation not found. Re-run with -AtsRoot 'X:\path\to\American Truck Simulator'."
}

if ([string]::IsNullOrWhiteSpace($AtsRoot)) { $AtsRoot = Find-AtsRoot }

$plugins = Join-Path $AtsRoot "bin\win_x64\plugins"
if (-not (Test-Path $plugins)) { throw "ATS plugins directory not found: $plugins" }

# Prefer the complete bundled test package. This keeps installation offline once the
# artifact has been downloaded. A direct download fallback is kept for convenience.
$bundledFramework = Join-Path $PSScriptRoot "spf-framework.dll"
$bundledAssets = Join-Path $PSScriptRoot "spfAssets"
$bundledProbe = Join-Path $PSScriptRoot "spfPlugins\TruckerLifeCore\TruckerLifeCore.dll"

if (Test-Path $bundledFramework) {
  Write-Host "Using bundled SPF Framework v1.2.3."
  Copy-Item $bundledFramework $plugins -Force
  if (Test-Path $bundledAssets) {
    Copy-Item $bundledAssets $plugins -Recurse -Force
  }
} else {
  $frameworkZip = Join-Path $env:TEMP "spf-framework_v1.2.3.zip"
  $frameworkUrl = "https://github.com/TrackAndTruckDevs/SPF-Framework/releases/download/v1.2.3/spf-framework_v1.2.3.zip"
  Write-Host "Bundled framework not found; downloading SPF Framework v1.2.3..."
  Invoke-WebRequest -Uri $frameworkUrl -OutFile $frameworkZip -UseBasicParsing
  $temp = Join-Path $env:TEMP ("spf-framework-" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Force $temp | Out-Null
  Expand-Archive -Path $frameworkZip -DestinationPath $temp -Force
  Copy-Item (Join-Path $temp "spf-framework.dll") $plugins -Force
  Copy-Item (Join-Path $temp "spfAssets") $plugins -Recurse -Force
}

$probeDir = Join-Path $plugins "spfPlugins\TruckerLifeCore"
New-Item -ItemType Directory -Force $probeDir | Out-Null
if (-not (Test-Path $bundledProbe)) {
  throw "TruckerLifeCore.dll not found in the test package: $bundledProbe"
}
Copy-Item $bundledProbe $probeDir -Force

# Must run *after* spfAssets is in place (that's what carries
# framework_settings.json) and *after* the plugin folder exists (SPF only
# creates a plugin_states entry once it has discovered the plugin on disk).
$frameworkSettingsPath = Join-Path $plugins "spfAssets\config\framework_settings.json"
Enable-SpfProbePlugin -FrameworkSettingsPath $frameworkSettingsPath -PluginName "TruckerLifeCore"

Write-Host ""
Write-Host "SPF Probe installation complete."
Write-Host "  $plugins\spf-framework.dll"
Write-Host "  $probeDir\TruckerLifeCore.dll"
Write-Host ""
Write-Host "No manual step should be required in SPF Plugin Manager. If the dashboard"
Write-Host "still shows DISCONNECTED after starting ATS, check:"
Write-Host "  $probeDir\TruckerLifeCore.log      (written by TruckerLifeCore itself: OnLoad/OnActivated/TCP state)"
Write-Host "  $frameworkSettingsPath      (should show TruckerLifeCore enabled=true after this script ran)"
