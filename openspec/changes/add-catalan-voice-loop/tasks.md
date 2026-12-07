# Tasks

## 1. Voice contracts and input flow

- [x] 1.1 Define provider-neutral audio, wake-word, and speech-recognition contracts and connect recognized `ca` text to `TextInputPort`; verify unit tests cover wake-word gating, language selection, and recognized-text submission.
- [x] 1.2 Add focused documentation for the voice-input contract and adapter binding; verify the documented flow matches the tests and `audio-and-voice-pipeline` spec.

## 2. Jabra capture and runtime binding

- [x] 2.1 Add configurable Jabra SPEAK 510 device resolution and capture-adapter binding without a silent fallback; verify tests cover successful selection and clear errors for a missing or unavailable device.
- [x] 2.2 Document the required device configuration and startup diagnostics; verify the example uses the same settings accepted by runtime configuration.

## 3. Spoken response and playback

- [x] 3.1 Implement a `TextOutputPort` adapter that queues responses for `ca` synthesis and Jabra playback off the request-processing flow; verify tests cover non-blocking submission, response delivery, queue saturation, and adapter failures.
- [x] 3.2 Document response playback lifecycle and error reporting; verify the documented failure behavior matches adapter tests.

## 4. Voice runtime integration

- [x] 4.1 Compose the input and output adapters around the existing core as an optional voice runtime; verify an end-to-end test with fake adapters exercises wake word, STT, core response, TTS, and playback in order.
- [x] 4.2 Verify text-only CLI and service behavior remains unchanged by running the existing tests and the new voice-pipeline tests; perform a Jabra SPEAK 510 acceptance check when compatible deployment adapters and hardware are available.
