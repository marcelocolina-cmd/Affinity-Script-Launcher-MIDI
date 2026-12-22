#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# Build the MIDI test launcher as a macOS .app using onedir + no UPX.
# PyInstaller cannot cross-compile: run this on a Mac (Intel or Apple Silicon).

if [ ! -d ".venv_midi" ]; then
    python3 -m venv .venv_midi
fi

source .venv_midi/bin/activate
python -m pip install --upgrade pip wheel setuptools
python -m pip install --upgrade pyinstaller==6.22.3 pillow mido==1.3.3 pygame==2.6.1

# Copy the MIDI source and MCP client into a clean build folder.
mkdir -p src_midi
cp "../Affinity Script Launcher - MIDI.py" src_midi/
cp "../affinity_mcp_client.py" src_midi/
cp "Affinity Script Launcher.icns" src_midi/
cp "Affinity Script Launcher.ico" src_midi/

# Inject clean-start flag into the build-time copy only: the Fonts tab must not
# auto-detect a Clara CSV from the build machine, and no personal config is bundled.
python - <<'PY'
from pathlib import Path
p = Path("src_midi/Affinity Script Launcher - MIDI.py")
s = p.read_text(encoding="utf-8-sig")
marker = "__AFFINITY_LAUNCHER_CLEAN_MAC__"
line = "# " + marker + "\nif IS_FROZEN: PORTABLE_CLEAN_START = True\n"
if marker not in s:
    import_line = "from affinity_mcp_client import AffinityMCPClient, DEFAULT_HOST, DEFAULT_PORT, DEFAULT_SSE_PATH"
    idx = s.find(import_line)
    if idx < 0:
        raise SystemExit("Could not find MCP import line in MIDI source")
    s = s[:idx] + line + s[idx:]
    p.write_text(s, encoding="utf-8-sig")
PY

cd src_midi

python -m PyInstaller \
    --onedir \
    --windowed \
    --noupx \
    --clean \
    --noconfirm \
    --name "Affinity Script Launcher - MIDI" \
    --icon "Affinity Script Launcher.icns" \
    --add-data "Affinity Script Launcher.ico:." \
    --hidden-import=affinity_mcp_client \
    --hidden-import=mido \
    --hidden-import=mido.backends \
    --hidden-import=mido.backends.pygame \
    --hidden-import=pygame \
    --hidden-import=pygame.midi \
    --hidden-import=PIL._tkinter_finder \
    --hidden-import=PIL._imagingtk \
    --collect-submodules=mido \
    --collect-submodules=PIL \
    --exclude-module=pygame.tests \
    --exclude-module=pygame.examples \
    "Affinity Script Launcher - MIDI.py"

echo ""
echo "Built: src_midi/dist/Affinity Script Launcher - MIDI.app"
