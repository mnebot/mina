# Spec Delta

## Purpose

Defines a transcription-only path from real Jabra SPEAK 510 audio to Catalan text, gated by the wake phrase `mina`.

## ADDED Requirements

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

### Requirement: Speech recognition uses Wyoming and Catalan
The system SHALL submit the post-wake user utterance to the configured Wyoming speech-recognition service with language `ca`.

#### Scenario: An utterance follows the wake phrase
- **WHEN** a user utterance is captured after `mina` is detected
- **THEN** the Wyoming adapter receives the utterance audio and language `ca`, without the wake phrase

### Requirement: Transcription mode emits plain text only
The system SHALL deliver the recognized Catalan transcript as plain text through the configured text-output port, without submitting it to the assistant core or invoking speech synthesis or playback.

#### Scenario: Catalan speech is recognized
- **WHEN** Wyoming returns a transcript for a captured utterance
- **THEN** the text-output port receives that transcript, and the transcription runtime does not call the assistant core or audio-output adapters

### Requirement: Transcription adapter failures are reported
The system SHALL report ALSA, wake-word, Wyoming, or text-output adapter failures through its operational error path.

#### Scenario: An adapter fails
- **WHEN** an adapter fails while processing an utterance
- **THEN** the system reports the failure and does not treat the transcription as successfully delivered
