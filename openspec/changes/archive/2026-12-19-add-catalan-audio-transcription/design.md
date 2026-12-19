# Design

## Context

The companion flow captures Jabra audio, detects a local wake phrase, transcribes locally, and submits the transcript through the Mina Unix-socket text service. The original ONNX Whisper Small implementation exhausted memory on the Raspberry Pi 3; the deployed companion now uses faster-whisper Tiny. The existing spoken-response runtime remains unchanged.

## Goals / Non-Goals

**Goals:**
- Capture real microphone audio from the Jabra SPEAK 510 via ALSA.
- Gate transcription on the local wake phrase `mina`.
- Transcribe only the post-wake utterance locally as Catalan.
- Submit the transcript to the existing Mina text service without starting a second Core or invoking TTS.
- Provision the speech model during bootstrap, configure the companion service from environment-supplied settings, and enable it only when required settings and model assets are ready.
- Surface device, model, and adapter errors explicitly.

**Non-Goals:**
- Change or remove the existing voice runtime and its spoken responses.
- Add TTS or speaker playback to transcription mode.
- Train wake-word or speech models on the Raspberry Pi during bootstrap.
- Change the Core, CLI, or text-service protocol.

## Decisions

1. **Keep voice capture separate from the text service.** Compose audio capture, wake-word detection, local recognition, and a Unix-socket `TextInputPort` client in the companion runtime. The existing service remains responsible for creating the Core and processing each transcript. The voice process ignores the returned text response and does not run TTS.

2. **Use ALSA with explicit Jabra selection.** Bind the existing audio-device abstraction to a real ALSA input implementation. Resolve the configured Jabra SPEAK 510 input explicitly and report detection/open failures; do not fall back to another microphone.

3. **Keep the wake-word model separate from STT.** Keep wake-word processing behind the existing adapter contract and provision a compatible local model specifically for `mina`. Create or obtain that model separately from Whisper; bootstrap installs the model but does not train it. Never substitute another phrase when the model is missing.

4. **Use local faster-whisper for Catalan STT.** Load the multilingual `Systran/faster-whisper-tiny` model from the local cache with CPU int8 inference, process 16 kHz audio, and select Catalan (`ca`). Do not require or contact a Wyoming endpoint. Keep the model identifier configurable through environment-supplied deployment settings. Whisper Small via ONNX was rejected for this target after an out-of-memory failure; Tiny's accuracy and latency still require acceptance measurements.

5. **Provision and enable the companion in bootstrap.** Install the runtime and systemd unit, write its environment configuration, and download/cache the configured Whisper model during bootstrap. Enable the service only after configuration and both speech and wake-word model assets are ready; report download or prerequisite failures and leave the service disabled.

6. **End utterance capture on silence.** For the transcription service, classify post-wake PCM in 20 ms frames with WebRTC VAD, stop after 3 seconds without detected speech following speech onset, and cap capture at 25 seconds even if no speech is detected. Exclude the wake-word block and leading silence. When the silence threshold ends capture, trim the final silence; a maximum-duration exit does not necessarily trim it. The existing capture adapter retains its RMS-based behavior when no VAD is supplied.

7. **Keep transcripts as text requests.** Send the recognized transcript unchanged through the existing Unix-socket request protocol. Do not enqueue TTS or play audio in the voice process.

8. **Verify resource feasibility on the target Pi.** Measure peak memory and transcription latency with the selected model on the documented target hardware. Treat an out-of-memory failure or unusable latency as a blocker to report; do not silently substitute another model.

## Risks / Trade-offs

- A compatible local wake-word model for `mina` must be created or obtained and provisioned separately; its accuracy depends on representative positive and negative audio.
- ALSA device identifiers can vary by host. Use explicit device configuration or stable device metadata and report which Jabra input was selected.
- Whisper Small exhausted memory on the Raspberry Pi 3. Faster-whisper Tiny has transcribed real utterances, but its peak memory, latency, speech detection, and accuracy have not yet passed a representative acceptance benchmark.
- Bootstrap requires network access and disk space to fetch/cache Whisper. A failed download or missing model must be explicit and must not lead to enabling a broken service.
- The voice companion must remain disabled until runtime dependencies, configuration, and both model assets are ready.

## Migration Plan

Use local faster-whisper inference while preserving the Jabra capture, wake-word boundary, Mina Unix-socket protocol, and existing text-only and spoken-response behavior. Bootstrap installs dependencies, configures environment settings, caches the CTranslate2 model, provisions the separate `mina` wake-word model, and enables the companion service when its configured assets are present. Existing devices need their trusted root-owned bootstrap updated separately.
