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

### Requirement: Post-wake speech is streamed to central recognition
The satellite SHALL stream post-wake utterance audio to the central service, which SHALL transcribe the completed utterance in Catalan.

#### Scenario: An utterance follows the wake phrase
- **WHEN** a user utterance is captured after `mina` is detected
- **THEN** the satellite streams the utterance audio to the central service
- **AND** the central recognizer transcribes the completed utterance with language `ca`

### Requirement: Voice mode exchanges audio with the central service
The deployed voice process SHALL use the authenticated central service for recognition and spoken responses instead of submitting voice transcripts to the local Mina text socket.

#### Scenario: Catalan speech is recognized and the service is available
- **WHEN** the central recognizer returns a transcript for a captured utterance
- **THEN** the central service processes the request and returns response audio for the satellite to play
- **AND** the satellite does not submit the transcript to the local Mina text service

#### Scenario: The central service is unavailable
- **WHEN** the voice process cannot connect to the configured central endpoint
- **THEN** it reports a service-delivery error and does not treat the interaction as successfully delivered

### Requirement: Bootstrap configures the optional voice-input service
The bootstrap SHALL install and configure the satellite voice service and enable it only when its wake-word model, authorized Tailscale device, and central endpoint configuration are ready.

#### Scenario: Voice configuration and models are ready
- **WHEN** bootstrap has configured the Jabra input, installed a compatible `mina` wake-word model, and verified the authorized Tailscale device and central endpoint
- **THEN** bootstrap enables the companion service to listen and exchange voice audio with the central service

#### Scenario: A required setting or model is missing
- **WHEN** bootstrap cannot provide a required setting, Tailscale authorization, or wake-word model asset
- **THEN** it reports the missing prerequisite and leaves the voice service disabled

### Requirement: Transcription adapter failures are reported
The system SHALL report ALSA, wake-word, secure transport, central speech-recognition, or service-delivery failures through its operational error path.

#### Scenario: An adapter fails
- **WHEN** an adapter fails while processing an utterance
- **THEN** the system reports the failure and does not treat the transcription as successfully delivered
