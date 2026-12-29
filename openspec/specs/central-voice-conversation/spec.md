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
- **AND** timing logs do not contain audio, transcripts, generated responses, or secrets

#### Scenario: Physical voice validation is performed
- **WHEN** an operator performs an end-to-end voice interaction on the target hardware
- **THEN** the validation records the measured latency without enforcing a predetermined numeric threshold
