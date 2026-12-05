# Proposal

## Why

The current MVP core accepts text but has no voice path, so it cannot yet be used hands-free. Adding a Catalan voice loop around the existing core enables the first real assistant interaction while keeping hardware and speech providers replaceable.

## What Changes

- Add a voice pipeline that captures speech through the detected Jabra SPEAK 510 USB, detects a wake word, and submits the resulting utterance to speech recognition with Catalan (`ca`) selected.
- Deliver the core's Catalan text response through speech synthesis and play it on the Jabra without blocking the main control flow.
- Define provider-neutral contracts for wake-word detection, speech recognition, and speech synthesis; do not mandate a specific library, protocol, or vendor.
- Report unavailable audio hardware or adapter failures explicitly instead of silently switching devices or dropping the interaction.

## Capabilities

### New Capabilities

- `audio-and-voice-pipeline`: Catalan voice input and spoken output through the Jabra, with replaceable audio and speech adapters.

### Modified Capabilities

None. The existing core text input/output contracts remain unchanged; this change adds adapters around them.

## Impact

- Adds an audio-and-voice-pipeline capability and its adapter boundaries around the existing core.
- Affects runtime audio-device selection, wake-word detection, STT/TTS integration, and asynchronous playback.
- Does not select or add a specific audio, wake-word, STT, or TTS provider. Concrete provider selection and generalized remote-backend configuration remain separate decisions.
