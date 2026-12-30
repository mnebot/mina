# Spec Delta

## ADDED Requirements

### Requirement: Thinking and speaking have distinctive visual patterns
The display SHALL make thinking and speaking readily distinguishable from idle and from each other while retaining the blue lens and smooth transitions.

#### Scenario: The satellite is thinking
- **WHEN** the satellite is waiting for a response
- **THEN** multiple visible points of light move in an orbit within the lens
- **AND** the pattern is distinguishable from the idle breathing animation and the speaking rings.

#### Scenario: The satellite is speaking
- **WHEN** the satellite plays response audio
- **THEN** concentric rings travel outwards within the lens
- **AND** their reach, thickness and brightness visibly grow with the output audio level, including ordinary speech levels
- **AND** the pattern is distinguishable from idle and thinking.

#### Scenario: Speech pauses
- **WHEN** the satellite remains in the speaking state during a pause in output audio
- **THEN** the rings keep moving, settle smoothly and remain recognizable as the speaking pattern.

#### Scenario: Idle or error is displayed
- **WHEN** the satellite is idle, disconnected, or indicating an interaction error
- **THEN** the existing idle or amber indication, respectively, remains unchanged.
