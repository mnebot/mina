# Design

## Context

The project currently has provider-neutral audio and speech protocols in `mina.voice` and a Jabra device-selection wrapper in `mina.audio`. `VoiceInputPipeline` sends recognized text to the core, while `VoiceRuntime` also constructs queued TTS output. There is no concrete ALSA or Wyoming adapter. This change adds a separate transcription-only composition so the existing spoken-response runtime remains unchanged.

## Goals / Non-Goals

**Goals:**
- Capture real microphone audio from the Jabra SPEAK 510 via ALSA.
- Gate transcription on the local wake phrase `mina`.
- Send only the post-wake utterance to Wyoming STT with `ca`.
- Emit the transcript as plain text without calling the core or TTS.
- Surface device and adapter errors explicitly.

**Non-Goals:**
- Change or remove the existing voice runtime and its spoken responses.
- Add TTS or speaker playback to transcription mode.
- Select a particular Wyoming server model or host.
- Change the core, CLI, or text-service protocols.

## Decisions

1. **Keep transcription-only orchestration separate.** Add a runtime that composes audio capture, wake-word detection, Wyoming recognition, and a text-output port directly. Do not route the transcript through `Core`, because the core currently formats a response (`He rebut: ...`) and the requested output is the transcript itself.

2. **Use ALSA with explicit Jabra selection.** Bind the existing audio-device abstraction to a real ALSA input implementation. Resolve the configured Jabra SPEAK 510 input explicitly and report detection/open failures; do not fall back to another microphone.

3. **Use a local detector for the fixed phrase `mina`.** Keep wake-word processing behind the existing adapter contract. Use a compatible local openWakeWord model where available; if a model for `mina` must be supplied or trained, make that requirement explicit in deployment configuration rather than substituting another phrase.

4. **Use Wyoming for Catalan STT.** Bind the recognition contract to a configured Wyoming service, pass `ca`, and leave server address and model selection to deployment configuration.

5. **Keep transcripts as text.** Deliver the recognized transcript unchanged to a configured `TextOutputPort`. Do not enqueue TTS or play audio in this runtime.

## Risks / Trade-offs

- A compatible local wake-word model for `mina` may need to be supplied or trained; startup must report a missing model rather than silently using a different wake phrase.
- ALSA device identifiers can vary by host. Use explicit device configuration or stable device metadata and report which Jabra input was selected.
- Wyoming endpoint availability and Catalan model support are deployment prerequisites; connection or recognition failures must be surfaced.

## Migration Plan

Add the transcription runtime as an optional composition. Preserve current text-only and spoken-response behavior. A deployment enables transcription by configuring ALSA/Jabra, the `mina` wake-word model, the Wyoming endpoint, and a text-output adapter.
