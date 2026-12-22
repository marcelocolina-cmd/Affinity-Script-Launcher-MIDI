Affinity Script Launcher - MIDI (macOS)
======================================

Local build
-----------
Run from a Mac Terminal in this folder:

  bash "Build Mac MIDI App.sh"

Output:

  src_midi/dist/Affinity Script Launcher - MIDI.app

The build is factory-clean: no personal config, shortcuts, MIDI mappings, MIDI
device, Clara CSV path, or test scripts are bundled. The Fonts tab starts empty.

GitHub Actions build
--------------------
A workflow is included at:

  .github/workflows/build-mac.yml

Workflow name:

  Build macOS MIDI App

Trigger it manually from the Actions tab, or push a tag beginning with "v".

Artifacts:

  Affinity-Script-Launcher-MIDI-macOS-intel
      Intel (x86_64), MACOSX_DEPLOYMENT_TARGET=13.0; also runs on Apple
      Silicon Macs through Rosetta 2.
  Affinity-Script-Launcher-MIDI-macOS-apple-silicon
      Native Apple Silicon (arm64) build for M1/M2/M3/M4 Macs.

Each artifact contains a .zip and a .sha256.txt file.

Runtime notes
-------------
- Config: ~/Library/Application Support/Affinity Script Launcher
- MIDI may require macOS MIDI permissions/driver.
- Keyboard shortcuts are app-focused (Tkinter), not global.
- The app connects to Affinity through a local MCP connection.

Distribution
------------
GitHub builds unsigned apps. For public distribution, sign/notarize with an
Apple Developer ID certificate. See README.txt for commands.
