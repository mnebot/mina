## 1. Audio capture and Mina wake word

- [x] 1.1 Implement and bind an ALSA capture adapter for the explicitly configured Jabra SPEAK 510; test device selection, capture, and clear errors for unavailable hardware.
- [x] 1.2 Bind a local wake-word adapter to the fixed phrase `mina`; ensure the post-wake utterance is captured separately and the wake phrase is excluded from STT input.
- [ ] 1.3 Create or obtain and provision a compatible local wake-word model specifically for `mina`; verify detection with positive and negative audio samples and fail clearly when the model is missing.

## 2. Local Catalan transcription and text delivery

- [ ] 2.1 Replace Wyoming STT with local `onnx-community/whisper-small` inference via ONNX Runtime CPU and Catalan decoding; test transcript output, forced `ca`, and model-loading/inference errors.
- [ ] 2.2 Connect the local recognizer to the existing Unix-socket Mina text client; test the complete flow with fake audio/model adapters and verify no second Core, TTS, or playback is started.
- [ ] 2.3 Report ALSA, wake-word, local model, and Mina delivery failures through the operational error path; test that failures are not reported as successful delivery.
- [ ] 2.4 On the target Raspberry Pi, measure peak memory and transcription latency for a representative utterance; verify it completes without out-of-memory failure and report the measurements.

## 3. Bootstrap, documentation, and compatibility

- [ ] 3.1 Update bootstrap to install dependencies, configure environment settings, download/cache Whisper, provision the `mina` wake-word model, and enable the service only when all prerequisites are ready; test successful setup, missing-model handling, and idempotence.
- [ ] 3.2 Document model provisioning, environment configuration, bootstrap behavior, service enablement, and how to verify local Catalan transcription reaches the Mina text service.
- [ ] 3.3 Verify existing text-only and spoken-response behavior remains unchanged, then run an end-to-end Jabra-to-Mina acceptance check on the target hardware without a Wyoming endpoint.
