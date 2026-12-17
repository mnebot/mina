# Design

## Context

The current package is a lightweight text-only core: `Core.submit()` accepts a request through `TextInputPort` and synchronously emits its response through `TextOutputPort`. The package has no audio dependencies, and the existing CLI and Unix-socket service are text interfaces. The target device is a Raspberry Pi 3 with a Jabra SPEAK 510 USB; see the proposal for motivation and the spec delta for required behavior.

## Goals / Non-Goals

**Goals:**
- Keep the core and its existing text contracts independent of hardware and speech providers.
- Connect a voice-input pipeline to the existing text input port and a voice-output adapter to the existing text output port.
- Keep the response path bounded in memory and independent of audio playback latency.

**Non-Goals:**
- Select or package a specific audio, wake-word, STT, or TTS provider.
- Add generalized remote STT/TTS endpoint configuration or a Wyoming-specific integration; that remains a separate capability decision.
- Change the existing CLI, Unix-socket protocol, or core acknowledgement behavior.

## Decisions

1. **Keep hardware and speech integrations behind project-owned adapter contracts.** Define the audio capture, wake-word, recognition, synthesis, and playback boundaries in the voice capability, and compose them in an orchestration adapter. This preserves the user's provider-neutral choice and keeps provider dependencies out of `Core`. A single end-to-end voice framework was considered but rejected because it couples the pipeline to one provider and makes the core boundary less reusable.

2. **Route recognized text through the existing input port.** The pipeline passes the captured utterance to the speech-recognition adapter with `ca`, then submits the recognized text to `TextInputPort`. This reuses the current core behavior rather than adding a second voice-specific command path.

3. **Implement spoken output as a non-blocking `TextOutputPort` adapter.** `send()` enqueues the response for a worker to synthesize with `ca` and play through the Jabra. Use a bounded queue to avoid unbounded audio work and memory growth on the Pi 3; report queue saturation and worker failures through the operational error path rather than dropping work silently. Synthesis and playback stay off the request-processing flow.

4. **Select the Jabra explicitly; do not silently fall back.** Resolve the connected device from host audio-device metadata or explicit device configuration rather than relying on a volatile device index. Fail startup or the active interaction with a clear error if the Jabra cannot be identified or opened.

5. **Leave provider binding to deployment configuration.** The contracts stay provider-neutral, but a voice-enabled deployment must supply compatible adapters for the required functions. This change does not invent a default wake phrase, model, protocol, or vendor integration.

## Risks / Trade-offs

- **A provider-neutral package is not usable until adapters are bound.** Document the required adapter contracts and fail clearly when a voice-enabled runtime lacks them; provider selection can be made without changing the core.
- **Audio device names and availability vary across hosts.** Resolve the Jabra by stable device metadata or explicit configuration and report the resolved device during startup without logging captured speech.
- **A bounded output queue can fill during long or repeated responses.** Surface saturation as an operational error and keep the request-processing path non-blocking.

## Migration Plan

Add the voice capability as an optional adapter composition around the existing core. Keep text-only startup and CLI behavior unchanged. Enable voice only when the required device and adapters are configured; rollback consists of disabling that composition, with no core data or protocol migration.
