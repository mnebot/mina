# local-text-service Specification

## Purpose

Provides a lightweight resident service and local command-line interface for submitting text to Mina's core and receiving its response.

## Requirements

### Requirement: The text service remains available as a managed process
The Mina runtime SHALL run as a resident Linux service that can be started, stopped, and restarted by the operating system service manager.

#### Scenario: The service starts successfully
- **WHEN** the Mina service is started
- **THEN** it becomes ready to accept local text requests and remains available between requests

#### Scenario: The service is restarted
- **WHEN** the service manager restarts Mina after an update
- **THEN** the service becomes ready again without requiring a hardware adapter

### Requirement: A local CLI submits text to the resident service
The CLI SHALL send a text request to the running service through a local-only inter-process channel and print the response returned by the core.

#### Scenario: A text request is submitted
- **WHEN** a user submits `encén el llum` through the CLI
- **THEN** the CLI prints `He rebut: encén el llum` from the resident service

#### Scenario: The service is unavailable
- **WHEN** the CLI cannot connect to the resident service
- **THEN** it reports the connection failure and exits unsuccessfully

### Requirement: The service does not expose a network listener
Text requests to the resident service SHALL be available only through local inter-process communication and SHALL NOT require a network port.

#### Scenario: A local client submits a request
- **WHEN** a CLI running on the same device connects to Mina
- **THEN** the request is handled without exposing a network listener

### Requirement: Core responses are present in service logs
The service SHALL write Core responses to standard output and to the configured response log. The deployed service SHALL capture its standard output in its operational log. Responses can contain submitted or recognized text.

#### Scenario: A response echoes submitted text
- **WHEN** Core responds with text that includes the submitted request
- **THEN** the response, including that text, appears in the response log and the deployed service's operational log

#### Scenario: A voice transcript is echoed in a response
- **WHEN** Core responds with text that includes a voice transcript
- **THEN** the recognized text appears as part of the logged response, without a separate input or raw-audio record from Core output logging
