# Core Output Logging Specification

## Purpose

Defines how Core responses are delivered to existing output adapters, standard output, and a local response log.

## Requirements

### Requirement: Core responses are written to standard output and a local log
The system SHALL send each Core response unchanged to its existing output destination, the standard output of the process hosting the output adapter, and a local UTF-8 log file.

#### Scenario: Core produces a response
- **WHEN** Core sends a response through its configured `TextOutputPort`
- **THEN** the existing output destination receives the unchanged response, the hosting process writes it to standard output, and the log receives a timestamped entry containing the response

### Requirement: The response log path is configurable
The system SHALL append response entries to `logs/mina.log` by default and SHALL allow deployment configuration through `MINA_OUTPUT_LOG_PATH` to select a different local file path.

#### Scenario: A custom log path is configured
- **WHEN** the output adapter starts with `MINA_OUTPUT_LOG_PATH` configured
- **THEN** it appends response entries to that path using UTF-8

#### Scenario: The default log path is used
- **WHEN** no log path is configured
- **THEN** the output adapter appends response entries to `logs/mina.log`

### Requirement: The systemd service uses a dedicated writable log directory
The systemd deployment SHALL set `MINA_OUTPUT_LOG_PATH` to `/var/log/mina/output/mina.log` and provision `/var/log/mina/output` as writable by the `mina` service account without broadening write permissions on `/var/log/mina`.

#### Scenario: The service is installed
- **WHEN** the systemd service is installed and starts under its filesystem sandbox
- **THEN** the `mina` account can append and rotate the response log in `/var/log/mina/output`

### Requirement: Output delivery failures are reported
The system SHALL surface failures writing a response to the existing output destination, standard output, or response log and SHALL NOT report the response as successfully delivered when a required destination fails.

#### Scenario: A required output destination fails
- **WHEN** writing a Core response to a required destination fails
- **THEN** the failure is surfaced through the caller's operational error path

### Requirement: Input audio is not persisted by Core output logging
The system SHALL log Core responses only and SHALL NOT separately log recognized input or persist raw audio as part of this capability.

#### Scenario: A voice request reaches Core
- **WHEN** Core sends a response that includes or echoes recognized text
- **THEN** the response is logged, but the adapter does not create a separate input record or audio recording
