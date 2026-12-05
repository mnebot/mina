# Spec Delta

## Purpose

Defines the voice input and spoken output path around the existing text core. It lets the assistant operate in Catalan through the Jabra SPEAK 510 while keeping audio and speech providers replaceable.

## ADDED Requirements

### Requirement: Voice capture uses the Jabra SPEAK 510
The system SHALL capture user speech through the detected Jabra SPEAK 510 USB microphone when the voice pipeline is active.

#### Scenario: Jabra is available
- **WHEN** the voice pipeline starts and the Jabra SPEAK 510 is available
- **THEN** the pipeline captures microphone audio from that device

#### Scenario: Jabra is unavailable
- **WHEN** the voice pipeline starts and the Jabra SPEAK 510 cannot be detected or opened
- **THEN** the system reports an explicit audio-device error and does not silently select another device

### Requirement: Wake-word detection gates speech recognition
The system SHALL submit a user utterance for recognition only after the configured wake-word adapter signals detection.

#### Scenario: Wake word is detected
- **WHEN** the wake-word adapter signals detection and an utterance is captured
- **THEN** the pipeline submits that utterance to the speech-recognition adapter

#### Scenario: No wake word is detected
- **WHEN** audio is captured without a wake-word detection event
- **THEN** the pipeline does not submit that audio as a user request

### Requirement: Speech recognition uses Catalan
The system SHALL request speech recognition for captured user utterances in Catalan (`ca`).

#### Scenario: Catalan utterance is recognized
- **WHEN** a captured utterance is submitted for recognition
- **THEN** the speech-recognition adapter receives the audio and language `ca`

### Requirement: Spoken responses use Catalan synthesis
The system SHALL send the core's text response to speech synthesis with Catalan (`ca`) selected.

#### Scenario: Core produces a response
- **WHEN** the core produces a text response for a voice request
- **THEN** the speech-synthesis adapter receives that response and language `ca`

### Requirement: Spoken responses play through the Jabra without blocking
The system SHALL play synthesized responses through the Jabra SPEAK 510 speaker without blocking the main request-processing flow.

#### Scenario: Response audio is ready
- **WHEN** speech synthesis produces audio for a response
- **THEN** the pipeline schedules playback through the Jabra and can continue processing independently of playback completion

### Requirement: Voice adapter failures are reported
The system SHALL surface failures from wake-word, speech-recognition, speech-synthesis, or audio-playback adapters instead of silently dropping a voice interaction.

#### Scenario: A speech adapter fails
- **WHEN** a voice adapter reports a failure while processing an interaction
- **THEN** the system reports the failure through its operational error path and does not treat the interaction as successfully completed
