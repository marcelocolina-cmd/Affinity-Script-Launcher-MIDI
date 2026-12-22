# Portable Windows build (lower AV false-positive risk)

This project now includes `build_windows_portable.ps1`, which builds a portable,
**onedir** Windows package (not a single-file self-extractor), with **no UPX**,
from a clean virtual environment.

## Build

Open PowerShell in this folder and run one of:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_windows_portable.ps1 -Target midi
powershell -ExecutionPolicy Bypass -File .\build_windows_portable.ps1 -Target main
```

Outputs are written to:

```text
dist_portable/
  Affinity Script Launcher - MIDI-<timestamp>/
  Affinity Script Launcher - MIDI-portable-win64-<timestamp>.zip
  Affinity Script Launcher - MIDI-portable-win64-<timestamp>.sha256.txt

  Affinity Script Launcher-<timestamp>/
  Affinity Script Launcher-portable-win64-<timestamp>.zip
  Affinity Script Launcher-portable-win64-<timestamp>.sha256.txt
```

The ZIP contains files at the root (EXE, DLLs, data folder, config, README), so the user
can unzip it into any folder and run the EXE directly. Keep the whole folder together.

The MIDI ZIP is **factory-clean**: it includes one empty button and no test scripts,
shortcuts, MIDI mappings, selected MIDI device, or Clara CSV path. The Fonts tab starts
empty until the user chooses their own CSV. The main launcher build still includes its
existing config.

## Portable behavior

The build script injects small build-time overrides into the Python source:

```python
if IS_FROZEN: DATA_DIR = APP_DIR
PORTABLE_CLEAN_START = True
```

So the compiled app stores/reads its config and log next to the EXE, not in
`%APPDATA%`. `PORTABLE_CLEAN_START` also prevents the Fonts tab from auto-detecting a
Clara CSV from the build machine. The MIDI ZIP includes a factory-clean config with one
empty button. On first run, if config is missing, the app creates defaults.

## What the script does to reduce false positives

- Uses PyInstaller `--onedir` instead of `--onefile` (no temp self-extraction).
- Uses `--noupx` (no packer/compressor heuristics).
- Uses `--windowed` (GUI app).
- Creates a fresh `.venv_build_*` and installs only needed dependencies.
- Does not obfuscate or pack the code.
- Includes a `README_PORTABLE.txt` explaining local MCP/MIDI behavior to users.
- Emits a SHA256 file for publication/verification.

## Still recommended before publishing

1. Scan the produced folder/ZIP with Windows Defender and, if possible, VirusTotal.
2. If Microsoft Defender flags it, submit the EXE/ZIP and SHA256 to Microsoft Security
   Intelligence as a false positive (Python/Tkinter launcher, local MCP client,
   optional MIDI/keyboard mapping).
3. If a code-signing certificate becomes available, sign the EXE with a timestamp:

```powershell
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a ".\dist_portable\Affinity Script Launcher - MIDI\Affinity Script Launcher - MIDI.exe"
```

4. Publish the SHA256 from the `.sha256.txt` file with the download.

## Notes

- Microsoft-signed / trusted-certificate signing is not done here because no certificate
  is configured. Unsigned PyInstaller apps can still trigger SmartScreen or AV warnings;
  there is no compile flag that guarantees zero detections.
- The MIDI build must be compiled on Windows if you want Windows MIDI backends bundled.
- The ZIP is portable but not an installer; it does not add Start Menu entries or file associations.
