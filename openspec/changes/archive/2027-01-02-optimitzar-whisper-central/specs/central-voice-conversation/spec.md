# Spec Delta

## ADDED Requirements

### Requirement: Local STT decoding is configurable
The central service SHALL allow operators to configure local Catalan speech recognition model path and decoding settings via CLI options while preserving offline local-only loading (`local_files_only`), Catalan language selection (`ca`), and independent single-utterance decoding (`condition_on_previous_text=False`).

#### Scenario: Operator selects an alternate local Whisper model and decoding options
- **WHEN** the operator starts the central service with `--stt-model-dir`, `--stt-cpu-threads`, `--stt-beam-size`, `--stt-compute-type`, `--stt-initial-prompt`, or `--stt-vad-filter`
- **THEN** the service validates those values, checks model completeness in the selected directory before starting inference, and passes the settings to local Whisper with `language="ca"` and `condition_on_previous_text=False`

#### Scenario: Invalid STT options are supplied
- **WHEN** the operator passes a non-positive `--stt-cpu-threads` or `--stt-beam-size`, an empty `--stt-compute-type`, or an incomplete `--stt-model-dir`
- **THEN** the central service fails startup with an explicit error without downloading any model

#### Scenario: Startup diagnostics omit prompt text
- **WHEN** the central service logs its effective STT configuration at startup
- **THEN** the log records numeric and boolean flags and whether an initial prompt is configured, without logging the prompt text itself

### Requirement: Recognition logs include input audio duration
The central service SHALL include the input utterance audio duration in seconds alongside the speech-recognition elapsed time so operators can compare recognition speed relative to real time across Whisper models without logging audio or transcripts.

#### Scenario: A completed utterance is recognized
- **WHEN** the central service finishes transcribing a 16 kHz mono 16-bit PCM utterance
- **THEN** the `Voice recognition` INFO log entry records both `duration` and `audio_duration` correlated with `interaction_id`
- **AND** it contains no audio data or transcript text
