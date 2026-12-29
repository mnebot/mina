# Spec Delta

## ADDED Requirements

### Requirement: Post-wake speech is streamed to central recognition
The satellite SHALL stream post-wake utterance audio to the central service, which SHALL transcribe the completed utterance in Catalan.

#### Scenario: An utterance follows the wake phrase
- **WHEN** a user speaks after «mina» is detected
- **THEN** the satellite streams the utterance audio to the central service
- **AND** the central recognizer transcribes the completed utterance with language `ca`

### Requirement: Voice mode exchanges audio with the central service
The deployed voice process SHALL use the authenticated central service for recognition and spoken responses instead of submitting voice transcripts to the local Mina text socket.

#### Scenario: Catalan speech is recognized and the central service is available
- **WHEN** the central recognizer returns a transcript for a captured utterance
- **THEN** the central service processes the request and returns response audio for the satellite to play
- **AND** the satellite does not submit the transcript to the local Mina text service

#### Scenario: The central service is unavailable
- **WHEN** the voice process cannot connect to the configured central endpoint
- **THEN** it reports a service-delivery error and does not treat the interaction as successfully delivered

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: Speech recognition transcribes locally in Catalan
**Reason**: Catalan transcription moves to the central PC to avoid running Whisper on the Pi.
**Migration**: Configure the secure central endpoint and run the central recognizer; local transcription is not a fallback.

### Requirement: Transcription mode submits text to the Mina service
**Reason**: The voice flow exchanges audio with the central service and no longer sends transcripts to the local text socket.
**Migration**: Provision the central voice service and authorize the satellite in Tailscale; retain the local text service for its separate CLI use.
