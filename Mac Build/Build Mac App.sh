#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi

source .venv/bin/activate
python -m pip install --upgrade pip wheel setuptools
python -m pip install --upgrade pyinstaller==6.22.3 pillow

python -m PyInstaller \
    --onedir \
    --windowed \
    --noupx \
    --clean \
    --noconfirm \
    --name "Affinity Script Launcher" \
    --icon "Affinity Script Launcher.icns" \
    --add-data "Affinity Script Launcher.ico:." \
    --hidden-import=PIL \
    --hidden-import=PIL.ImageTk \
    --hidden-import=PIL.ImageDraw \
    --hidden-import=PIL.Image \
    --hidden-import=PIL._tkinter_finder \
    --hidden-import=PIL._imagingtk \
    --collect-submodules=PIL \
    "Affinity Script Launcher.py"

echo ""
echo "Built: dist/Affinity Script Launcher.app"
