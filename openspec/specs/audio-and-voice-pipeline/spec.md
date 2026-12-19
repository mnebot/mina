# Audio And Voice Pipeline Specification

## Purpose

Defines voice input and the optional spoken-output contracts around the existing text core. The deployed transcription service uses the Jabra SPEAK 510; audio and speech providers remain replaceable.

## Requirements

### Requirement: Voice capture uses the Jabra SPEAK 510
The deployed transcription service SHALL capture user speech through the detected Jabra SPEAK 510 USB microphone.

#### Scenario: Jabra is available
- **WHEN** the transcription service starts and the Jabra SPEAK 510 is available
- **THEN** the pipeline captures microphone audio from that device

#### Scenario: Jabra is unavailable
- **WHEN** the transcription service starts and the Jabra SPEAK 510 cannot be detected or opened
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
When a spoken-response runtime is configured with a synthesis adapter, the system SHALL send the core's text response to that adapter with Catalan (`ca`) selected. The deployed transcription service does not provide a synthesis adapter.

#### Scenario: Core produces a response
- **WHEN** the configured spoken-response runtime produces a text response for a voice request
- **THEN** the speech-synthesis adapter receives that response and language `ca`

#### Scenario: The deployed transcription service processes a request
- **WHEN** the transcription service submits a recognized request to the text service
- **THEN** it does not synthesize or play the response

### Requirement: Spoken responses play through the configured adapter without blocking
When a spoken-response runtime is configured with synthesis and playback adapters, the system SHALL queue responses for playback through the configured adapter without blocking the main request-processing flow. No concrete playback adapter is included in the deployed transcription service.

#### Scenario: Response audio is ready
- **WHEN** speech synthesis produces audio for a response
- **THEN** the pipeline plays it through the configured adapter and can continue processing independently of playback completion

### Requirement: Voice adapter failures are reported
The system SHALL surface failures from wake-word, speech-recognition, speech-synthesis, or audio-playback adapters instead of silently dropping a voice interaction.

#### Scenario: A speech adapter fails
- **WHEN** a voice adapter reports a failure while processing an interaction
- **THEN** the system reports the failure through its operational error path
