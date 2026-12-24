# Spec Delta

## MODIFIED Requirements

### Requirement: Wake-word detection gates speech recognition
The satellite SHALL submit a user utterance for remote recognition only after the configured local wake-word adapter signals detection.

#### Scenario: Wake word is detected
- **WHEN** the wake-word adapter signals detection and an utterance is captured
- **THEN** the satellite streams the post-wake utterance to the central service for recognition

#### Scenario: No wake word is detected
- **WHEN** audio is captured without a wake-word detection event
- **THEN** the pipeline does not submit that audio as a user request

#### Scenario: Wake word is detected during playback
- **WHEN** the wake-word adapter detects «mina» while the Jabra is playing a response
- **THEN** the satellite stops the current playback and starts a new voice interaction

### Requirement: Spoken responses use Catalan synthesis
The central voice service SHALL synthesize its model response in Catalan (`ca`) using the configured Ona voice.

#### Scenario: Core produces a response
- **WHEN** the model produces text in response to a voice request
- **THEN** the speech-synthesis adapter receives the response text and language `ca`

#### Scenario: The deployed transcription service processes a request
- **WHEN** the satellite submits captured speech to the central service
- **THEN** the central service synthesizes the response and sends audio back to that satellite

### Requirement: Spoken responses play through the configured adapter without blocking
The satellite SHALL play progressive response audio through the configured Jabra output without blocking wake-word detection or the main request-processing flow.

#### Scenario: Response audio is ready
- **WHEN** a response audio chunk is received from the central service
- **THEN** the satellite plays it in order through the configured Jabra output and continues processing independently of playback completion

### Requirement: Voice adapter failures are reported
The system SHALL surface failures from wake-word, audio capture, transport, speech recognition, speech synthesis, or audio playback instead of silently dropping a voice interaction.

#### Scenario: A speech adapter fails
- **WHEN** a voice adapter reports a failure while processing an interaction
- **THEN** the system reports the failure through its operational error path
