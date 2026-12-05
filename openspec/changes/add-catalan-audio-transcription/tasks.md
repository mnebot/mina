## 1. Real audio and wake-word input

- [ ] 1.1 Implement and bind an ALSA capture adapter for the explicitly configured Jabra SPEAK 510; test device selection, capture, and clear errors for unavailable hardware.
- [ ] 1.2 Bind a local wake-word adapter to the fixed phrase `mina`; ensure the post-wake utterance is captured separately and the wake phrase is excluded from STT input.
- [ ] 1.3 Document ALSA/Jabra setup and the required compatible `mina` wake-word model; report a missing model without substituting another phrase.

## 2. Wyoming transcription and text output

- [ ] 2.1 Implement a Wyoming STT adapter that sends captured utterances with language `ca`; test request language, transcript result, and service failures.
- [ ] 2.2 Add a transcription-only runtime that emits the recognized transcript through a text-output port without invoking `Core`, TTS, or playback; test the complete flow with fake adapters.
- [ ] 2.3 Surface audio, wake-word, Wyoming, and output failures through the operational error path.

## 3. Documentation and compatibility

- [ ] 3.1 Document runtime configuration, deployment prerequisites, and how to verify that `mina` activates Catalan text transcription.
- [ ] 3.2 Verify the existing text-only interfaces and spoken-response runtime remain unchanged; document a Jabra/Wyoming acceptance check for compatible hardware and services.
