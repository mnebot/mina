# Conversation History Privacy Specification

## Purpose

Defineix la conservació privada de l'historial de conversa i la recuperació controlada de les seves claus.

## Requirements

### Requirement: Conversation history persists encrypted
The central service SHALL persist conversation history encrypted at rest and protect its encryption key using the Windows account that runs the service.

#### Scenario: The service restarts
- **WHEN** the central service restarts under its authorized account
- **THEN** it can recover the encrypted conversation history and use a bounded portion as context

#### Scenario: The history file is read without its key
- **WHEN** an unauthorized reader accesses the persisted history file without the necessary key
- **THEN** the stored conversation content is not available as plaintext

#### Scenario: The protected key is unavailable
- **WHEN** the service cannot unlock the history key
- **THEN** it reports the error and does not create an unencrypted history or silently replace the existing history

### Requirement: Conversation context is shared
The central service SHALL use a shared conversation history for voice users rather than separate histories or individual voice authentication.

#### Scenario: Another person speaks to Mina
- **WHEN** another person starts an interaction through an authorized satellite
- **THEN** the service can use the same bounded shared history as context
- **AND** deployment guidance explains that people near the device can access information from prior conversations

### Requirement: The user can erase conversation history
The central service SHALL provide an explicit user-operated way to erase the active stored conversation history.

#### Scenario: History is erased
- **WHEN** the user requests deletion of conversation history
- **THEN** subsequent interactions do not receive the erased history as context
- **AND** the system makes clear that separately retained backups require separate deletion

### Requirement: Recovery backups are encrypted
The system SHALL provide a recovery backup of the history and its key encrypted with a user-supplied secret phrase, suitable for storage outside the central PC.

#### Scenario: A backup is restored on another Windows installation
- **WHEN** the user supplies a valid recovery backup and its secret phrase
- **THEN** the authorized service can restore the history and re-protect its key for the new service account

#### Scenario: Recovery authentication fails
- **WHEN** a backup is damaged or the supplied secret phrase is incorrect
- **THEN** restoration fails explicitly without exposing partial plaintext or overwriting the existing history

### Requirement: Voice interactions minimize sensitive data exposure
The new voice flow SHALL NOT persist raw audio or include transcripts, generated responses, secret phrases, or private keys in application logs and diagnostics.

#### Scenario: An interaction succeeds or fails
- **WHEN** the satellite or central service records operational diagnostics for a voice interaction
- **THEN** the diagnostics contain no audio, transcript, generated response, secret phrase, or private key

#### Scenario: An external component is configured
- **WHEN** the operator configures Ollama, models, the operating system, or backup storage
- **THEN** the deployment guidance identifies their independent logging, retention, and recovery limitations

### Requirement: Voice processing stays local to the configured devices
The voice flow SHALL use the configured central PC and its local Ollama instance for inference without sending voice interactions to a third-party inference service.

#### Scenario: A satellite submits an utterance
- **WHEN** a voice interaction is processed
- **THEN** its audio, transcript, context, and response are not sent to an external inference provider
