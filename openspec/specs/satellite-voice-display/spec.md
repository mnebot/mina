# satellite-voice-display Specification

## Purpose

Communicate the satellite's voice interaction and availability through a calm, animated round display.

## Requirements

### Requirement: The display presents a calm blue lens
When enabled, the satellite SHALL render a circular blue lens without text or complex icons, using smooth transitions and the visual direction in `satelit-mina/docs/spec_hal_blau.md`.

#### Scenario: The ready satellite is idle
- **WHEN** voice input is ready and no interaction or error is active
- **THEN** the lens shows the slow breathing idle animation.

#### Scenario: A visual state changes
- **WHEN** the display changes between states
- **THEN** the transition is smooth, avoids abrupt motion, and keeps active light inside the screen's perimeter.

### Requirement: Display states follow the active voice interaction
The display SHALL distinguish listening, thinking, and speaking using the active satellite interaction rather than elapsed-time estimates or log parsing.

#### Scenario: Wake word is detected
- **WHEN** the satellite detects the wake word on an available connection
- **THEN** the display changes to listening.

#### Scenario: Speech capture completes
- **WHEN** the current utterance ends and the satellite waits for the central response
- **THEN** the display changes to thinking.

#### Scenario: Response audio begins
- **WHEN** the current response starts playing through the output device
- **THEN** the display changes to speaking.

#### Scenario: Response audio finishes
- **WHEN** the current response has ended and its buffered output audio has finished playing
- **THEN** the display returns to idle.

#### Scenario: The response is interrupted
- **WHEN** a new wake word interrupts a response
- **THEN** the display changes to listening for the new interaction
- **AND** late events from the previous interaction do not change the new visual state.

### Requirement: The lens reacts smoothly to voice activity
The listening and speaking animations SHALL respond to the respective input and output audio levels with bounded, smoothed motion.

#### Scenario: The user speaks
- **WHEN** speech is captured in the listening state
- **THEN** the lens changes in response to the microphone signal without abrupt jitter.

#### Scenario: Mina speaks or pauses
- **WHEN** response audio plays or pauses in the speaking state
- **THEN** the lens follows the output signal and settles smoothly during silence.

### Requirement: The display indicates voice unavailability
The display SHALL use a distinct softly pulsing amber indication for connection or interaction errors, and SHALL leave it when the underlying condition has cleared.

#### Scenario: The central connection is unavailable
- **WHEN** the satellite is disconnected or cannot connect to the central service
- **THEN** the display shows the amber indication instead of presenting the satellite as ready.

#### Scenario: The central connection recovers
- **WHEN** a usable central connection is restored
- **THEN** the display returns to the current ready or interaction state.

#### Scenario: A voice interaction fails
- **WHEN** the current interaction fails while the connection remains available
- **THEN** the display briefly shows the amber indication and returns to idle unless a new interaction begins.

### Requirement: The display is optional and isolated from voice
The satellite SHALL support running without display hardware and SHALL report display initialization or runtime errors without stopping or delaying the voice interaction.

#### Scenario: Display hardware is disabled or absent
- **WHEN** the display is not configured or available
- **THEN** existing voice operation continues and a configured display failure is reported.

#### Scenario: Display rendering fails during speech
- **WHEN** the configured display fails or is slow while audio is captured or played
- **THEN** voice processing and interruption remain responsive and the display failure is reported.

### Requirement: Display operation protects voice privacy
The display SHALL use only interaction state and audio levels for animation and SHALL NOT display, persist, or log audio, transcriptions, or generated response text.

#### Scenario: A conversation is processed
- **WHEN** the display receives the information needed to animate an interaction
- **THEN** it renders the animation without storing or exposing conversation content.

### Requirement: Thinking and speaking have distinctive visual patterns
The display SHALL make thinking and speaking readily distinguishable from idle and from each other while retaining the blue lens and smooth transitions.

#### Scenario: The satellite is thinking
- **WHEN** the satellite is waiting for a response
- **THEN** multiple visible points of light move in an orbit within the lens
- **AND** the pattern is distinguishable from the idle breathing animation and the speaking point.

#### Scenario: The satellite is speaking
- **WHEN** the satellite plays response audio
- **THEN** a single soft-edged central point widens and narrows smoothly with the output audio level, including ordinary speech levels
- **AND** no rings are drawn
- **AND** the pattern is distinguishable from idle and thinking.

#### Scenario: Speech pauses
- **WHEN** the satellite remains in the speaking state during a pause in output audio
- **THEN** the point narrows smoothly, keeps breathing gently and remains recognizable as the speaking pattern.

#### Scenario: Idle or error is displayed
- **WHEN** the satellite is idle, disconnected, or indicating an interaction error
- **THEN** the existing idle or amber indication, respectively, remains unchanged.
