# Before compiling the final EXE

These are anti-virus false-positive precautions. Follow them before building distributable EXEs for `Affinity Script Launcher` / `Affinity Script Launcher - MIDI`.

## Why this note exists

A forum user reported that an EXE built here triggered an anti-virus warning. On VirusTotal, the Microsoft/Defender engine reported a positive that is very likely false. Self-extracting Python EXEs and local network/keyboard-capable tools are common heuristic triggers.

## Checklist

1. **Code-sign the EXE**
   - Use a trusted code-signing certificate.
   - EV certificates are best for immediate reputation; OV also works but may take time to build reputation.
   - Always timestamp the signature.

2. **Avoid one-file self-extracting builds**
   - Prefer `onedir` packaging or a Nuitka build.
   - PyInstaller `--onefile` extracts to temp at runtime and is a common false-positive trigger.

3. **Do not use UPX or packers/obfuscators**
   - UPX strongly increases heuristic detections.

4. **Build in a clean environment**
   - Use a clean virtual environment.
   - Bundle only required modules/files.
   - Exclude unused packages and test-only code.

5. **Reduce suspicious runtime behavior**
   - The MIDI build uses a local MCP network client and MIDI device access; document this clearly.
   - The MIDI build currently uses `root.bind_all("<KeyPress>")` for shortcuts, which can resemble keylogger behavior to heuristics.
   - For final public builds, bind key handling only to the launcher window or make shortcut capture opt-in/on-demand.

6. **Submit false positives**
   - After building, submit the file/hash to Microsoft Defender Security Intelligence and any other vendor that flags it.
   - Include a short explanation: Python/Tkinter launcher, local MCP connection, optional MIDI/shortcut features.

7. **Verify and publish**
   - Scan locally with Windows Defender/SmartScreen before sharing.
   - Publish the EXE hash so users can verify the exact file.

## Note

There is no compile flag that guarantees zero detections. The best combination is: **signed onedir/Nuitka build + no UPX + minimal imports + reduced global key-hook behavior + false-positive submission**.
