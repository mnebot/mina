# Satellite Secure Transport Specification

## Purpose

Protegeix les sessions de veu entre satèl·lits autoritzats i el controlador central mitjançant Tailscale, també a la mateixa Wi-Fi.

## Requirements

### Requirement: Voice transport uses the authorized Tailscale network
In normal mode, the satellite and central service SHALL exchange voice and control messages through the encrypted Tailscale network, using the authorized identities of both devices. An explicitly selected LAN benchmark mode MAY exchange them directly without Tailscale, encryption, or device authentication only on an administrator-confirmed isolated test network.

#### Scenario: An authorized satellite connects
- **WHEN** an authorized satellite connects to the configured central device through Tailscale
- **THEN** they can exchange audio and control messages over the encrypted tunnel

#### Scenario: Central device identity validation fails
- **WHEN** the intended central device cannot be verified through Tailscale
- **THEN** the satellite refuses the connection and reports the failure without sending voice data

#### Scenario: A device is not authorized
- **WHEN** a device that is not an authorized satellite attempts to connect
- **THEN** the central service rejects the connection without accepting voice data

#### Scenario: An administrator explicitly enables LAN benchmark mode
- **WHEN** an administrator selects LAN benchmark mode for an isolated test network
- **THEN** the satellite and central service exchange voice and control messages directly over that LAN without Tailscale, encryption, or device authentication

### Requirement: Satellites have individual authorization
In normal mode, each satellite SHALL have an individually identifiable Tailscale device authorization that can be disabled without disabling other authorized satellites. LAN benchmark mode SHALL NOT require or imply device authentication.

#### Scenario: A satellite is disabled
- **WHEN** an administrator disables a satellite's access
- **THEN** the central service rejects its new connections and terminates its active sessions
- **AND** other authorized satellites remain able to connect

#### Scenario: LAN benchmark mode is selected
- **WHEN** an administrator explicitly selects LAN benchmark mode
- **THEN** the service does not claim to authenticate or individually authorize connected devices

### Requirement: Devices are enrolled by an administrator
The system SHALL document how an administrator enrolls, authorizes, and removes Tailscale devices without requiring everyday users to manage credentials.

#### Scenario: A new satellite is enrolled
- **WHEN** an administrator enrolls a satellite
- **THEN** the documented process authorizes the intended device before it can connect to the central service
- **AND** ordinary voice interactions do not require entering passwords or managing certificates

#### Scenario: An authorized device is lost
- **WHEN** an administrator removes the device's access
- **THEN** the documented process prevents that device from accessing the service again

### Requirement: Network failures do not downgrade protection
The system SHALL fail closed in normal mode and SHALL NOT automatically switch to direct LAN transport. LAN benchmark mode SHALL be a separate, explicit opt-in that is disabled by default and SHALL only be used on an administrator-confirmed isolated test network.

#### Scenario: The secure endpoint is unavailable
- **WHEN** Tailscale is unavailable or the satellite cannot authenticate or connect to the central service
- **THEN** it reports the connection failure and does not fall back to a direct network connection or local transcription

#### Scenario: The system is deployed
- **WHEN** the central service is configured for normal operation
- **THEN** its listener, firewall, and Tailscale access policy restrict access to authorized satellite devices
- **AND** direct Wi-Fi and public Internet connections cannot reach the service

#### Scenario: LAN benchmark mode is enabled
- **WHEN** an administrator explicitly enables LAN benchmark mode
- **THEN** the service warns that traffic is unencrypted and unauthenticated, binds only to the configured test-network address, and does not enable that mode as a fallback

#### Scenario: The Tailscale interface changes or becomes unavailable
- **WHEN** the central Tailscale interface changes address, restarts, or stops while normal mode is selected
- **THEN** the service does not become reachable through a direct Wi-Fi or public Internet interface
