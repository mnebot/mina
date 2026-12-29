# Spec Delta

## ADDED Requirements

### Requirement: Voice capture ends after one second of silence by default
The satellite SHALL consider post-wake speech complete after one second of detected silence by default, while allowing an explicitly configured silence duration from one to 25 seconds.

#### Scenario: The default silence duration is used
- **WHEN** the satellite detects speech after the wake word and no silence duration is configured
- **THEN** it ends the utterance after one second of detected silence

#### Scenario: A silence duration is explicitly configured
- **WHEN** an operator configures a silence duration between one and 25 seconds
- **THEN** the satellite ends the utterance after the configured duration of detected silence
