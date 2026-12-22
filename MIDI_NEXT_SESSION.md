# MIDI / Shortcut – Next Session Notes

Recorded before shutdown (no code changes made).

## Current status
- MIDI capture is working.
- A MIDI note/message can be assigned to a button.
- The MIDI test build is `Affinity Script Launcher - MIDI.py` (config: `affinity_script_launcher_midi_config.json`).

## Issue to fix next session
- When the assigned MIDI note/event is transmitted, **nothing happens**.
- Expected behavior: when a captured/assigned MIDI event is received, the mapped button action must launch immediately.

## UI requirement to add/fix
- In **Button Setup**, show which MIDI event is assigned to the button (same visibility as shortcut).
- In **Button Setup**, also show which keyboard shortcut is assigned to the button.
- Make assignment status clear (e.g., displayed field/label for Shortcut and MIDI mapping; easy to see/clear).

## Implementation hints (for next session)
- Check MIDI listener dispatch in `Affinity Script Launcher - MIDI.py`:
  - confirm received MIDI events are normalized to the same key format used in stored `midi_mappings`.
  - confirm mapping lookup finds the target button and calls the same execution path as button click (`run_script_for_button` / action runner) on the Tk main thread (`root.after`).
  - confirm listener is started and uses the selected device from config.
- Check Button Setup UI:
  - display current shortcut and MIDI mapping for the selected button.
  - keep capture buttons but also show the assigned value text.
- Verify end-to-end: capture -> save mapping -> transmit same MIDI event -> button launches.
