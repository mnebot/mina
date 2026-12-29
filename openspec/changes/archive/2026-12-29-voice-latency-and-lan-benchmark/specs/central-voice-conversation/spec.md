# Spec Delta

## MODIFIED Requirements

### Requirement: Voice latency is measured
The system SHALL provide correlated operational timing for each voice interaction, including elapsed time from detected end of speech to the first response audio played on the Jabra and the duration of each processing phase.

#### Scenario: A voice interaction is processed
- **WHEN** a voice interaction proceeds through capture, recognition, model generation, synthesis, and playback
- **THEN** operational logs associate phase durations with that interaction and record the elapsed time from detected end of speech to first audio played
- **AND** logs may record wake-word detection to first audio as a separate elapsed time
- **AND** logs do not contain audio, transcripts, generated responses, or secrets

#### Scenario: Physical voice validation is performed
- **WHEN** an operator performs an end-to-end voice interaction on the target hardware
- **THEN** the validation records the measured latency without enforcing a predetermined numeric threshold
