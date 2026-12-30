# Proposal

## Why

The satellite's round screen does not yet communicate whether Mina is ready, listening, processing, or speaking. A calm visual indication will make voice interactions and connection failures understandable without reading logs.

## What Changes

- Add an optional GC9A01 round-screen display using the existing blue-lens visual direction and smooth, audio-reactive animation.
- Show idle, listening, thinking, and speaking from the satellite's actual interaction and playback lifecycle, including interruption and playback drain.
- Show a distinct, softly pulsing amber indication for connection or interaction errors, and recover when the underlying condition clears.
- Integrate the display without blocking voice capture or playback, and report display failures without disabling voice.
- Document installation, hardware configuration, permissions, and validation; use the user-provided working GC9A01 example as a hardware reference, subject to provenance and compatibility checks.
- Keep circadian brightness scheduling and a separate confirmation animation out of scope.

## Capabilities

### New Capabilities

- `satellite-voice-display`: Round-display rendering, voice-state transitions, error indication, and optional hardware operation on the satellite.

### Modified Capabilities

None.

## Impact

- Satellite voice-client lifecycle, capture and playback adapters, optional display renderer and hardware driver.
- Satellite voice service configuration, installation/bootstrap, Raspberry Pi SPI and GPIO permissions, and operational documentation.
- Tests with simulated audio and display hardware; final verification on a Raspberry Pi with the GC9A01 is required.
- No change to the central service, wire protocol, transport security, or existing voice behavior is intended.
