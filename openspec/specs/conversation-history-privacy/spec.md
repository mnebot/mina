# Conversation History Privacy Specification

## Purpose

Defineix la privacitat de les converses de veu sense conservar-ne l'historial.

## Requirements

### Requirement: Voice interactions have no conversation history
The central service SHALL process each voice interaction without storing conversation history or providing previous turns as model context.

#### Scenario: A subsequent interaction is processed
- **WHEN** a voice interaction is submitted after an earlier interaction
- **THEN** the model receives the current transcript and system instructions without previous turns

#### Scenario: Existing history files are present
- **WHEN** the service starts after an upgrade
- **THEN** existing history files and backups are not accessed or deleted

### Requirement: Voice interactions minimize sensitive data exposure
The voice flow SHALL NOT persist raw audio or include transcripts or generated responses in application logs by default. Explicit conversation logging MAY be enabled for diagnostics.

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
