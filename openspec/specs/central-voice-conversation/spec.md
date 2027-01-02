# Central Voice Conversation Specification

## Purpose

Defineix la conversa de veu en català processada pel controlador central i retornada progressivament al satèl·lit.

## Requirements

### Requirement: The central service processes Catalan voice requests
The Windows central service SHALL transcribe completed utterances in Catalan and submit recognized text to the local Ollama model `catala`.

#### Scenario: An utterance is complete
- **WHEN** the central service receives a complete utterance from an authenticated satellite
- **THEN** it transcribes the utterance with language `ca` and sends the recognized text to the local `catala` model

#### Scenario: Transcription is empty or fails
- **WHEN** transcription fails or produces no usable text
- **THEN** the service reports the failure and does not submit an empty request to Ollama

### Requirement: The central service streams Catalan speech responses
The central service SHALL synthesize the model's response in Catalan using Piper and the Ona voice, and SHALL send audio progressively as synthesizable text becomes available without deliberately waiting for the entire response.

#### Scenario: The model generates multiple sentences
- **WHEN** the model produces a synthesizable portion of a response
- **THEN** the service sends its audio to the satellite without waiting for the entire model response
- **AND** audio portions preserve the spoken order of the response

### Requirement: A new wake word cancels the active response
The central service SHALL cancel the active response when the satellite signals a new wake-word detection and SHALL prevent audio from that response from being delivered as part of the new interaction.

#### Scenario: The user interrupts a response
- **WHEN** an authenticated satellite signals a new detection of «mina» during a response
- **THEN** the central service stops producing or forwarding audio for the interrupted response and accepts the new utterance

#### Scenario: An obsolete audio chunk arrives after interruption
- **WHEN** a chunk from an interrupted response arrives after the new interaction begins
- **THEN** the obsolete chunk is not played as part of the new interaction

### Requirement: Conversation components report failures
The service SHALL surface STT, model, synthesis and connection failures without reporting a voice interaction as successful.

#### Scenario: Ollama or Piper is unavailable
- **WHEN** the configured local model or speech synthesis cannot process a request
- **THEN** the interaction ends with an explicit operational error without silently using a different service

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
