# Proposal

## Why

The voice-input flow is currently planned around a Wyoming STT endpoint, but the selected design runs speech recognition locally with `onnx-community/whisper-small`. This keeps the Jabra-to-Mina transcription path independent of a separate Wyoming service while preserving the existing Mina text-service boundary.

## What Changes

- Add a real ALSA input adapter that explicitly selects the Jabra SPEAK 510 and reports missing or unusable hardware instead of silently falling back.
- Detect the fixed wake phrase `mina` locally; after detection, capture the user's utterance without including the wake phrase.
- Transcribe the utterance locally with `onnx-community/whisper-small` through ONNX Runtime, forcing Catalan (`ca`).
- Treat the `mina` wake-word model as a separate model that must be created or provisioned; it is not supplied by Whisper.
- Send the recognized transcript through the existing Mina Unix-socket text service so its Core processes the request. The voice process does not instantiate a second Core and does not synthesize or play a spoken response.
- Update bootstrap to install/configure the companion service, download and cache the configured Whisper model, and enable the service only when its required configuration and wake-word model are present.
- Keep the existing spoken-response runtime available and unchanged.

## Capabilities

### New Capabilities

- `catalan-audio-transcription`: Voice input from the Jabra SPEAK 510 to the Mina text service using the `mina` wake phrase and local Catalan STT.

### Modified Capabilities

None. The existing spoken-response runtime remains unchanged; transcription is added as a separate capability.

## Impact

- Adds deployable audio-capture, wake-word, local ONNX STT, and Unix-socket service-client adapters around the existing provider-neutral contracts.
- Requires ALSA, a compatible local `mina` wake-word model, and sufficient resources to run the configured Whisper model.
- Does not change the existing text core, CLI/service protocol, or the current TTS runtime.
