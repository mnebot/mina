# Tasks

## 1. Latency logs at the central service

- [x] 1.1 Add the interaction ID and monotonic durations for central receive, STT, first Ollama fragment, first synthesizable segment, and first Piper PCM to operational logs; verify each phase is correlated in focused pipeline tests.
- [x] 1.2 Verify central timing logs contain no audio, transcript, generated response, or secrets, and document the available phase measurements in the central voice guide.

## 2. Satellite timing and correlation

- [x] 2.1 Log wake-word detection, end-of-speech, and first played audio with the same interaction ID; verify end-of-speech-to-first-audio and wake-to-first-audio durations in satellite tests.
- [x] 2.2 Set the post-wake silence default to one second in capture and CLI configuration while preserving explicit overrides from one to 25 seconds; verify the default and overrides in capture and CLI tests.
- [x] 2.3 Verify satellite timing logs contain no audio, transcript, generated response, or secrets, and document how to collect the latency measurements and that the silence default is one second.

## 3. Explicit direct-LAN benchmark mode

- [x] 3.1 Add an explicit, disabled-by-default LAN benchmark mode that binds to a configured test-network address and bypasses Tailscale, encryption, and device authentication; verify default secure mode, explicit selection, and no automatic fallback in central and satellite tests.
- [x] 3.2 Verify that LAN benchmark mode connects directly without Tailscale lookups and cannot bind to a wildcard address; document isolation, firewall, privacy risks, and how to restore normal Tailscale mode.
- [x] 3.3 Add an integration test for direct-LAN voice exchange and verify message ordering, first-audio playback, and error handling without credentials.

## 4. End-to-end latency comparison

- [ ] 4.1 On the target Pi and central PC, run comparable voice interactions over Tailscale and the isolated direct-LAN mode with the same models; record per-phase timings and end-of-speech-to-first-audio results without conversation content.
