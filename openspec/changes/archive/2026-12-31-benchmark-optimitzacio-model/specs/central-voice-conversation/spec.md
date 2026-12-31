# Spec Delta

## ADDED Requirements

### Requirement: Central Ollama runtime options and keep-alive are configurable
The central service SHALL allow operators to explicitly configure local Ollama inference options and `keep_alive` without modifying source code or rebuilding the model, while keeping inference restricted to local Ollama.

#### Scenario: Custom Ollama options and keep-alive are provided
- **WHEN** the operator starts the central service with a valid `keep_alive` setting or JSON inference options file
- **THEN** the central service forwards those `keep_alive` and `options` fields in `/api/chat` requests to `http://127.0.0.1:11434`

#### Scenario: Invalid Ollama options are provided
- **WHEN** the operator supplies malformed or non-object Ollama options
- **THEN** the central service fails startup with an explicit configuration error instead of silently ignoring them

### Requirement: The central pipeline system instruction takes precedence over the Modelfile
The central voice pipeline SHALL remain the authoritative source for the runtime system instruction sent to Ollama, and the repository Modelfile documentation SHALL state that pipeline system instructions override the Modelfile `SYSTEM` directive during `/api/chat` requests.

#### Scenario: Sending a voice turn to Ollama
- **WHEN** the central voice pipeline sends a user transcript to Ollama
- **THEN** it includes its configured Catalan single-turn system instruction in the request messages

## MODIFIED Requirements

### Requirement: Voice latency is measured
The system SHALL provide correlated operational timing for each voice interaction, including elapsed time from detected end of speech to the first response audio played on the Jabra and the duration of each processing phase.

#### Scenario: A voice interaction is processed
- **WHEN** a voice interaction proceeds through capture, recognition, model generation, synthesis, and playback
- **THEN** operational logs associate phase durations with that interaction and record the elapsed time from detected end of speech to first audio played
- **AND** logs may record wake-word detection to first audio as a separate elapsed time
- **AND** when local Ollama provides final chunk telemetry (`load_duration`, `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`, `total_duration`, `done_reason`), operational logs associate those numeric metrics and completion reason with the interaction
- **AND** timing logs do not contain audio, transcripts, generated responses, or secrets

#### Scenario: Physical voice validation is performed
- **WHEN** an operator performs an end-to-end voice interaction on the target hardware
- **THEN** the validation records the measured latency without enforcing a predetermined numeric threshold
