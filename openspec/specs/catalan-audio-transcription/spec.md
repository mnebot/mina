# Catalan Audio Transcription Specification

## Purpose

Defines Catalan transcription of Jabra speech gated by `mina`, with satellite capture and processing by the central service.

## Requirements

### Requirement: Transcription capture uses the Jabra SPEAK 510 through ALSA
The system SHALL capture audio from the Jabra SPEAK 510 using ALSA when transcription mode is active.

#### Scenario: Jabra input is available
- **WHEN** transcription mode starts and the configured Jabra input is available
- **THEN** the ALSA adapter captures microphone audio from that device

#### Scenario: Jabra input is unavailable
- **WHEN** the configured Jabra input cannot be detected or opened
- **THEN** the system reports an explicit device error and does not silently select another input

### Requirement: The wake phrase is `mina`
The system SHALL activate transcription only when the configured local wake-word detector recognizes the phrase `mina`.

#### Scenario: The wake phrase is detected
- **WHEN** the detector recognizes `mina`
- **THEN** the system begins capturing the user's utterance for transcription

#### Scenario: The wake phrase is not detected
- **WHEN** captured audio does not contain the wake phrase `mina`
- **THEN** the system does not submit that audio to speech recognition or emit a transcript

### Requirement: Speech recognition transcribes locally in Catalan
The system SHALL transcribe the post-wake utterance locally as Catalan speech without requiring a Wyoming endpoint.

#### Scenario: An utterance follows the wake phrase
- **WHEN** a user utterance is captured after `mina` is detected
- **THEN** the local speech recognizer receives only the utterance audio, transcribes it in Catalan, and returns text without the wake phrase

#### Scenario: No Wyoming endpoint is configured
- **WHEN** the local speech model is ready and no Wyoming endpoint is configured
- **THEN** the system can still transcribe the utterance

### Requirement: Transcription mode submits text to the Mina service
The system SHALL submit the recognized Catalan transcript to the existing Mina text service through its configured Unix socket. The voice process SHALL NOT instantiate a separate Core or invoke speech synthesis or playback.

#### Scenario: Catalan speech is recognized and the service is available
- **WHEN** the local speech recognizer returns a transcript for a captured utterance
- **THEN** the voice process sends it as a text request to the Mina service, which processes it through its existing Core
- **AND** the voice process does not synthesize or play the Core response

#### Scenario: Mina service is unavailable
- **WHEN** the voice process cannot connect to the configured Mina Unix socket
- **THEN** it reports a service-delivery error and does not treat the transcript as successfully submitted

### Requirement: Bootstrap configures the optional voice-input service
The bootstrap SHALL install and configure the voice-input service from environment-supplied settings and enable it only when its required model assets and configuration are ready.

#### Scenario: Voice configuration and models are ready
- **WHEN** bootstrap has configured the Jabra input, cached the speech model, and installed a compatible `mina` wake-word model
- **THEN** bootstrap enables the companion service to listen and submit recognized utterances to the Mina text service

#### Scenario: A required setting or model is missing
- **WHEN** bootstrap cannot provide a required setting or model asset
- **THEN** it reports the missing prerequisite and leaves the voice-input service disabled

### Requirement: Transcription adapter failures are reported
The system SHALL report ALSA, wake-word, local speech-recognition, or service-delivery failures through its operational error path.

#### Scenario: An adapter fails
- **WHEN** an adapter fails while processing an utterance
- **THEN** the system reports the failure and does not treat the transcription as successfully delivered
