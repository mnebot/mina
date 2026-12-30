# Tasks

## 1. Voice and availability state

- [x] 1.1 Add an optional local display-state coordinator keyed by interaction ID; verify idle, listening, thinking, speaking, disconnected, error, and recovery transitions with focused fake-clock tests.
- [x] 1.2 Connect wake, capture-end, interaction-error, and transport connection/retry events to the coordinator; test disconnects, reconnects, and interruption with stale events.
- [x] 1.3 Add playback-start and playback-drained notifications that respect queued audio, device timing, and cancellation; test delayed output, streaming pauses, response end, and interrupted interactions using the fake audio device.

## 2. Lens animation and audio levels

- [x] 2.1 Implement the blue lens and amber error animations with smooth transitions, bounded movement, and a fake display backend; verify representative frames and transitions against the visual specification.
- [x] 2.2 Feed bounded, smoothed microphone and output levels to listening and speaking animations without passing PCM or text to the renderer; test level changes, silence, and privacy.
- [x] 2.3 Isolate rendering and hardware I/O from voice and audio callbacks using a bounded latest-value handoff; test slow and failed renderers, bounded queues, cleanup, and continued voice interruption.

## 3. GC9A01 integration and deployment

- [x] 3.1 Use the user-provided GC9A01 example and its 240x240, SPI 0/0, 32 MHz, BCM 25/27/18 configuration as a starting point; confirm code provenance and license before reuse, check dependency compatibility, and verify a reproducible display test on the target Pi.
- [x] 3.2 Implement and configure the optional GC9A01 backend, including safe startup and shutdown; test initialization and runtime errors and confirm disabled or missing hardware does not prevent voice startup.
- [x] 3.3 Update optional dependencies, bootstrap/service configuration, and least-privilege SPI/GPIO access without weakening existing service hardening; verify deployment with the display both disabled and enabled.
- [x] 3.4 Document wiring, dependencies, configuration, troubleshooting, logs, and rollback in the satellite display and voice guides; verify the documented steps against the selected backend and target setup.

## 4. End-to-end verification

- [x] 4.1 Run focused automated satellite tests covering voice capture, playback, transport, display state and rendering; verify the existing no-display workflow still passes.
- [x] 4.2 On the Raspberry Pi with the GC9A01 and Jabra, verify idle, listening, thinking, speaking, amber failures, reconnect, and interruption; record observations and confirm speaking lasts until audible playback ends.
- [x] 4.3 Compare voice response timing and interruption behavior on the target Pi with the display enabled and disabled; record the measurements and investigate any regression before declaring the feature complete. Aprovació condicional, només 3 proves comparades.
