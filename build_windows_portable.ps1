# Build portable onedir EXE (Windows) with lower AV false-positive risk.
# Run from PowerShell in this folder:
#   powershell -ExecutionPolicy Bypass -File .\build_windows_portable.ps1 -Target midi
#   powershell -ExecutionPolicy Bypass -File .\build_windows_portable.ps1 -Target main
# By default the MIDI build is portable: config/log live next to the EXE.

param(
  [ValidateSet("midi","main")]
  [string]$Target = "midi"
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

if ($Target -eq "midi") {
  $AppName = "Affinity Script Launcher - MIDI"
  $Entry = "Affinity Script Launcher - MIDI.py"
  $NeedsMidi = $true
} else {
  $AppName = "Affinity Script Launcher"
  $Entry = "Affinity Script Launcher.py"
  $NeedsMidi = $false
}

$py = "C:\Program Files\Python313\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

$venv = Join-Path $here ".venv_build_$Target"
$dist = Join-Path $here "dist_portable"
$build = Join-Path $here "build_portable"

# Build into a unique temp dist/work path to avoid locked files from a running app.
$stamp = Get-Date -Format "yyyyMMdd_HHmmss_fff"
$buildDist = Join-Path $build ("dist_" + $Target + "_" + $stamp)
$buildWork = Join-Path $build ("work_" + $Target + "_" + $stamp)
New-Item -ItemType Directory -Force -Path $buildDist | Out-Null
New-Item -ItemType Directory -Force -Path $buildWork | Out-Null

Write-Host "==> Creating clean build venv: $venv"
if (Test-Path $venv) { Remove-Item -Recurse -Force $venv }
& $py -m venv $venv
$vp = Join-Path $venv "Scripts\python.exe"

Write-Host "==> Installing minimal build deps"
& $vp -m pip install --upgrade pip wheel setuptools
& $vp -m pip install --upgrade pyinstaller==6.22.3 pillow==11.3.0
if ($NeedsMidi) {
  # MIDI build runtime deps (keep minimal; no UPX, no obfuscators)
  & $vp -m pip install --upgrade mido==1.3.3 pygame==2.6.1
}

$icon = Join-Path $here "Affinity Script Launcher.ico"
if (-not (Test-Path $icon)) { throw "Missing icon: $icon" }

New-Item -ItemType Directory -Force -Path $dist | Out-Null

# Prepare a BUILD-TIME source copy that forces portable config/log storage
# (next to the EXE instead of %APPDATA%), so a fresh unzip is ready to use.
$srcBuildDir = Join-Path $buildWork "src"
if (Test-Path $srcBuildDir) { Remove-Item -Recurse -Force $srcBuildDir }
New-Item -ItemType Directory -Force -Path $srcBuildDir | Out-Null
$srcEntry = Join-Path $here $Entry
$buildEntry = Join-Path $srcBuildDir $Entry
$sourceText = Get-Content -LiteralPath $srcEntry -Raw -Encoding UTF8
$portableMarker = "__AFFINITY_LAUNCHER_PORTABLE_DATA__"
$portableLine = "# $portableMarker - injected by build_windows_portable.ps1`nif IS_FROZEN: DATA_DIR = APP_DIR`nPORTABLE_CLEAN_START = True`n"
if ($sourceText -notmatch [regex]::Escape($portableMarker)) {
    # Insert BEFORE the MCP import so the override is applied before runtime paths are used.
    $importLine = "from affinity_mcp_client import AffinityMCPClient, DEFAULT_HOST, DEFAULT_PORT, DEFAULT_SSE_PATH"
    $idx = $sourceText.IndexOf($importLine)
    if ($idx -lt 0) { throw "Could not find MCP import line in $Entry" }
    $sourceText = $sourceText.Substring(0, $idx) + $portableLine + $sourceText.Substring($idx)
}
Set-Content -LiteralPath $buildEntry -Value $sourceText -Encoding UTF8
Copy-Item -LiteralPath (Join-Path $here "affinity_mcp_client.py") -Destination (Join-Path $srcBuildDir "affinity_mcp_client.py") -Force
$iconDst = Join-Path $srcBuildDir "Affinity Script Launcher.ico"
Copy-Item -LiteralPath $icon -Destination $iconDst -Force

# PyInstaller args: ONEDIR (no self-extracting onefile), no UPX, windowed, clean.
$pargs = @(
  "-m","PyInstaller",
  "--noconfirm","--clean",
  "--onedir",
  "--windowed",
  "--noupx",
  "--name",$AppName,
  "--icon",$icon,
  "--distpath",$buildDist,
  "--workpath",$buildWork,
  "--specpath",$buildWork,
  "--paths",$srcBuildDir,
  "--hidden-import","affinity_mcp_client",
  "--hidden-import","PIL._tkinter_finder",
  "--hidden-import","PIL._imagingtk",
  "--collect-submodules","PIL"
)

if ($NeedsMidi) {
  # Ensure mido backends / pygame backend are bundled.
  $pargs += @(
    "--hidden-import","mido",
    "--hidden-import","mido.backends",
    "--hidden-import","mido.backends.rtmidi",
    "--hidden-import","mido.backends.pygame",
    "--hidden-import","mido.backends.rtmidi_python",
    "--hidden-import","mido.backends.portmidi",
    "--collect-submodules","mido",
    "--hidden-import","pygame",
    "--hidden-import","pygame.midi",
    "--exclude-module","pygame.tests",
    "--exclude-module","pygame.examples"
  )
}

# Bundle icon (used at runtime by the app)
$pargs += @("--add-data", "$iconDst;.")

# Entry point
$pargs += $buildEntry

Write-Host "==> Building ($Target) with PyInstaller (onedir, no UPX)..."
& $vp @pargs

if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed ($LASTEXITCODE)" }

# Add a small README for the portable package.
$pkg = Join-Path $buildDist $AppName

# Config handling.
$configName = if ($Target -eq "midi") { "affinity_script_launcher_midi_config.json" } else { "affinity_script_launcher_config.json" }
$configOut = Join-Path $pkg $configName
if ($Target -eq "midi") {
  # Factory-clean MIDI config: no test scripts, no personal shortcuts/MIDI device,
  # no saved MIDI mappings, no Clara CSV path. One empty button only.
  $cleanButtonId = [guid]::NewGuid().ToString("N").Substring(0, 10)
  $cleanConfig = [ordered]@{
    version = 1
    host = "::1"
    port = 6767
    sse_path = "/sse"
    always_on_top = $false
    button_size = "small"
    selected_category = "default"
    categories = @([ordered]@{ name = "default"; expanded = $true })
    buttons = @([ordered]@{
      id = $cleanButtonId
      label = "empty"
      script = ""
      source = ""
      icon = ""
      icon_data = ""
      category = "default"
    })
    shortcuts = [ordered]@{}
    midi_mappings = [ordered]@{}
    midi_device = ""
    clara_csv_path = ""
  }
  $cleanJson = $cleanConfig | ConvertTo-Json -Depth 8
  [System.IO.File]::WriteAllText($configOut, $cleanJson + "`n", (New-Object System.Text.UTF8Encoding($false)))
  Write-Host "==> Included FACTORY-CLEAN config: $configName"
} else {
  # Main launcher keeps existing config behavior.
  $configSrc = Join-Path $here $configName
  if (Test-Path $configSrc) {
    Copy-Item -LiteralPath $configSrc -Destination $configOut -Force
    Write-Host "==> Included config: $configName"
  } else {
    Write-Host "==> WARNING: config not found, app will create defaults: $configName"
  }
}

$readme = Join-Path $pkg "README_PORTABLE.txt"
@"
$AppName (Windows portable)

How to use:
1. Unzip the whole folder somewhere (e.g. Desktop or C:\Tools).
2. Run "$AppName.exe".
3. No installer needed. Keep the whole folder together (do not move only the EXE).

Notes:
- Portable build: config and log files are stored next to the EXE. The first run creates default config if missing.
- MIDI build starts factory-clean: one empty button, no scripts, no shortcuts, no MIDI mappings, no selected MIDI device, and no Clara CSV path.
- Fonts tab is empty until you choose your own Clara CSV file.
- MIDI build needs a MIDI device/driver; Windows usually works with the built-in MIDI stack + pygame backend.
- This app connects to Affinity via local MCP (localhost). Allow local network access if prompted.
- If Windows SmartScreen/Defender warns: this may be a false positive for an unsigned PyInstaller onedir app. Verify the published SHA256 and scan the folder.

Build notes (for maintainers): onedir + --noupx, clean venv, no obfuscation.
"@ | Set-Content -LiteralPath $readme -Encoding UTF8

# Keep a timestamped folder (avoids locked files from a running previous build).
$finalPkg = Join-Path $dist ($AppName + "-" + $stamp)
New-Item -ItemType Directory -Force -Path $finalPkg | Out-Null
Copy-Item -Path (Join-Path $pkg "*") -Destination $finalPkg -Recurse -Force

$zip = Join-Path $dist ($AppName + "-portable-win64-" + $stamp + ".zip")
Write-Host "==> Creating zip: $zip"
Compress-Archive -Path (Join-Path $finalPkg "*") -DestinationPath $zip -Force

# Hash
$hash = Get-FileHash -Algorithm SHA256 $zip
$hashFile = Join-Path $dist ($AppName + "-portable-win64-" + $stamp + ".sha256.txt")
"$($hash.Hash)  $(Split-Path -Leaf $zip)" | Set-Content -LiteralPath $hashFile -Encoding ASCII

Write-Host ""
Write-Host "DONE"
Write-Host "Folder: $finalPkg"
Write-Host "Zip:    $zip"
Write-Host "SHA256: $($hash.Hash)"
Write-Host ""
Write-Host "Anti-false-positive checklist:"
Write-Host " - Built as ONEDIR (not onefile) and NO UPX"
Write-Host " - Scan the folder/zip with Windows Defender before sharing"
Write-Host " - Code-sign the EXE if/when a certificate is available (timestamped)"
Write-Host " - Submit the file/hash to Microsoft Security Intelligence if flagged"
