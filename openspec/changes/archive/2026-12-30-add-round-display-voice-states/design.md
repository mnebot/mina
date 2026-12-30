# Design

## Context

The existing satellite client tracks capture, response waiting, and playback, while the central service streams audio. `response.end` marks the end of received response data, not the end of buffered playback; `JabraAudioPlayback.finish()` currently does not notify when output drains. The transport reconnects outside the client's connection loop, so availability must also be reported outside individual interactions.

The existing visual direction is in `satelit-mina/docs/spec_hal_blau.md`. The user supplied a Python GC9A01 example and reports it works with the physical display. It uses a 240x240 panel, SPI bus 0/chip select 0 at 32 MHz in mode 0, and BCM GPIO 25 (DC), 27 (reset), and 18 (backlight). It uses `spidev`, `gpiozero`, and Pillow, with optional NumPy for pixel conversion. These settings are from the example and have not been independently tested here. The systemd voice unit currently grants audio access, not necessarily SPI/GPIO access.

## Goals / Non-Goals

**Goals:**
- Keep the display local to the satellite and independent of the central protocol.
- Preserve voice responsiveness, audio ordering, interruption, existing security, and existing deployments without a display.
- Make timing, failures, audio levels, and hardware dependencies testable without a physical display.

**Non-Goals:**
- Add conversation text, central-side display messages, day/night scheduling, or a separate confirmation animation.
- Treat the standalone display test as validation of the integrated voice service.

## Decisions

### A local state coordinator owns the visual state

The satellite publishes local connection, capture, error, and playback events to one coordinator, keyed by interaction ID. It chooses the latest valid visual state instead of parsing logs or changing the central wire protocol. A connection unavailable state has priority over idle; a new valid wake replaces the current interaction and stale events cannot override it. A connected interaction failure displays amber briefly before idle unless a new interaction starts. A disconnected state stays amber until reconnection; shutdown releases the display.

Starting and stopping the coordinator with the satellite service, outside the per-connection handler, allows it to remain visible during reconnects. Display failure is logged and disables that display instance without stopping voice; disabled display mode creates no hardware requirement. This keeps display state out of the voice protocol and avoids a separate mandatory service.

### Real audio boundaries and bounded level updates

Capture start and speech end drive listening and thinking. Existing first-audio notification, associated with the current interaction, begins speaking. Add a playback-drained notification that accounts for queued and pending audio after `response.end` and the output device's scheduled playback; do not treat network completion or a temporary empty queue as the end. Cancellation clears queued output and invalidates the old interaction's notifications. If timing information is unavailable, handle completion conservatively rather than indicating idle before buffered audio plays.

Compute a bounded level from the existing microphone and output PCM paths, not a second capture stream. Pass only scalar levels and state, never audio or text, to the display. Smooth and throttle updates; the audio callback must not perform rendering, SPI I/O, blocking waits, or unbounded allocation. These constraints avoid perturbing capture and playback while permitting voice-reactive animation.

### Separate rendering from hardware

Use a small display adapter boundary with a replaceable GC9A01 backend and a fake backend for tests. A bounded latest-value mailbox and a renderer worker decouple state updates from rendering and SPI; obsolete level/frame updates are discarded rather than queued. Limit render rate and use precomputed or cached assets where appropriate for the Pi. Render the blue lens, slow idle breathing, listening and speaking level response, thinking drift, and amber error with the documented visual guardrails.

Use the user-provided standalone example and its working configuration as the starting hardware reference. Confirm its provenance and license before copying or adapting code, and verify dependency, OS, and Python compatibility; otherwise select an independently licensed compatible backend. Pin the selected installable dependencies. The example's rotating diamond is only a hardware demonstration and does not replace the agreed blue-lens design. Keep display dependencies optional and make the SPI device and GPIO pins explicitly configurable.

### Deployment and failure isolation

Enable the display only through explicit satellite configuration, preserving current deployments when omitted. When enabled, install the selected dependencies and configure least-privilege SPI/GPIO device access for the `mina` service account, retaining systemd hardening. Document permissions, wiring, verification, and disabling the feature. Report startup and runtime display errors explicitly; never make display availability a prerequisite for the existing voice bootstrap or connection.

## Risks / Trade-offs

- **Example integration and licensing unverified** -> Confirm provenance and license before code reuse, and verify the backend, dependencies, and example wiring with the service account on the target Pi; use a fake backend for automated development meanwhile.
- **Display work competes with audio on the Pi** -> Limit frame rate and use bounded nonblocking handoff; compare voice timings and interruption behavior with the display disabled and enabled on target hardware.
- **Premature idle or stale callbacks** -> Track interaction identity and actual output drain, with tests for delayed buffers, cancellation, reconnection, and out-of-order events.
- **Output timing and device buffering vary** -> Use device timing where available, conservative completion otherwise, and physically verify synchronization.
- **Permissions or display failure prevent voice startup** -> Make configuration optional, separate display initialization from voice prerequisites, and explicitly log failures.

## Migration Plan

Deploy without enabling the display to preserve the existing voice service. On the target Pi, configure the verified driver, wiring, permissions, and display option, then check all five states and voice latency. Disable the option to roll back the display without changing the central service or voice transport.

## Open Questions

- The unknown-provenance user-provided controller example was not reused. The implementation uses the independently licensed MIT Adafruit CircuitPython RGB Display backend and related pinned dependencies instead. Remaining physical integration and timing verification are tracked under tasks 4.2 and 4.3.
