Affinity Script Launcher - macOS build
======================================

This folder contains the macOS build scripts.

Local build on a Mac
--------------------

Main launcher:
1. Copy this entire project to a Mac.
2. Open Terminal in the "Mac Build" folder.
3. Run:
     bash "Build Mac App.sh"
4. Output:
     dist/Affinity Script Launcher.app

MIDI launcher:
1. Open Terminal in the "Mac Build" folder.
2. Run:
     bash "Build Mac MIDI App.sh"
3. Output:
     src_midi/dist/Affinity Script Launcher - MIDI.app

The MIDI build is factory-clean: no personal config, shortcuts, MIDI mappings,
MIDI device, Clara CSV path, or test scripts are bundled. The Fonts tab starts
empty.

Build from Windows using GitHub Actions
---------------------------------------

PyInstaller cannot create a macOS .app on Windows. Use GitHub's macOS runners:

1. Create a GitHub repository.
2. Initialize git in the folder that contains "Affinity Script Launcher" as a
   subfolder, or push this folder as the repository root as long as the workflow
   path is preserved at ".github/workflows/build-mac.yml".
3. Push the repository.
4. Open the "Actions" tab.
5. Select "Build macOS MIDI App".
6. Click "Run workflow".

The workflow builds two artifacts:
  - Affinity-Script-Launcher-MIDI-macOS-intel
      Intel (x86_64), built with MACOSX_DEPLOYMENT_TARGET=13.0 for wider
      compatibility (Intel Macs, and Apple Silicon Macs via Rosetta 2).
  - Affinity-Script-Launcher-MIDI-macOS-apple-silicon
      Native Apple Silicon (arm64) build for M1/M2/M3/M4 Macs.

Each artifact contains a .zip and a .sha256.txt file. Running the workflow by
pushing a tag beginning with "v" also triggers the build.

To reproduce the Intel compatibility target in a local build on an Intel Mac:
  MACOSX_DEPLOYMENT_TARGET=13.0 bash "Build Mac MIDI App.sh"

Runtime notes
-------------

The macOS app stores configuration in:

   ~/Library/Application Support/Affinity Script Launcher

MIDI on macOS may require MIDI permissions / a MIDI driver. The mido pygame
backend is bundled as a fallback. Keyboard shortcuts are app-focused, not global.

Signing / notarization
----------------------

GitHub Actions builds an unsigned app. For public distribution you still need
an Apple Developer ID and must sign/notarize on a Mac:

  codesign --deep --force --options runtime \
    --sign "Developer ID Application: NAME (TEAMID)" \
    "Affinity Script Launcher - MIDI.app"

  ditto -c -k --sequesterRsrc --keepParent \
    "Affinity Script Launcher - MIDI.app" "Affinity-Script-Launcher-MIDI.zip"

  xcrun notarytool submit "Affinity-Script-Launcher-MIDI.zip" \
    --apple-id "..." --team-id "..." --password "..." --wait

  xcrun stapler staple "Affinity Script Launcher - MIDI.app"
