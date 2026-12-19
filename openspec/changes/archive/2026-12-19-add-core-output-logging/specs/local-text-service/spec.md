# Spec Delta

## ADDED Requirements

### Requirement: Core responses are present in service logs
The service SHALL write Core responses to standard output and to the configured response log. The deployed service SHALL capture its standard output in its operational log. Responses can contain submitted or recognized text.

#### Scenario: A response echoes submitted text
- **WHEN** Core responds with text that includes the submitted request
- **THEN** the response, including that text, appears in the response log and the deployed service's operational log

#### Scenario: A voice transcript is echoed in a response
- **WHEN** Core responds with text that includes a voice transcript
- **THEN** the recognized text appears as part of the logged response, without a separate input or raw-audio record from Core output logging

## REMOVED Requirements

### Requirement: Logs omit submitted request contents
**Reason**: Core responses are logged and can include submitted request contents.
**Migration**: Treat the response and operational logs as potentially containing request and recognized speech text.
