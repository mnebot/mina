# Proposal

## Why

The current voice pipeline defines injectable audio and speech contracts, but it does not provide a real ALSA capture backend or a Wyoming speech-recognition adapter. Its existing runtime also sends recognized text through the core and speaks the core response. A transcription-only runtime is needed to turn Catalan speech captured by the Jabra SPEAK 510 into Catalan text without invoking the core or TTS.

## What Changes

- Add a real ALSA input adapter that explicitly selects the Jabra SPEAK 510 and reports missing or unusable hardware instead of silently falling back.
- Detect the fixed wake phrase `mina` locally; after detection, capture the user's utterance without including the wake phrase.
- Send the utterance to a Wyoming speech-recognition service with Catalan (`ca`) selected.
- Emit the recognized transcript as plain text through a configured text-output port. This mode bypasses the assistant core and does not synthesize or play a spoken response.
- Keep the existing spoken-response runtime available and unchanged.

## Capabilities

### New Capabilities

- `catalan-audio-transcription`: Transcription-only voice input from the Jabra SPEAK 510 to Catalan text using the `mina` wake phrase and Wyoming STT.

### Modified Capabilities

None. The existing spoken-response runtime remains unchanged; transcription is added as a separate capability.

## Impact

- Adds deployable audio-capture, wake-word, Wyoming STT, and transcript-output adapters around the existing provider-neutral contracts.
- Requires ALSA and a Wyoming-compatible STT service configured to support Catalan.
- Does not change the existing text core, CLI/service contracts, or the current TTS runtime.
