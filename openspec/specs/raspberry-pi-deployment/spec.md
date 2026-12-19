# raspberry-pi-deployment Specification

## Purpose

Describes how candidate releases are installed on configured Raspberry Pi devices and how deployment results and diagnostics are reported.

## Requirements

### Requirement: Candidate deployments use the inventory selected by their source
The candidate workflow SHALL use the protected PR inventory for same-repository pull requests and the protected deployment inventory for master candidates. Manual dispatch SHALL be restricted to `master` and resolve its current commit.

#### Scenario: A same-repository pull request passes CI
- **WHEN** the candidate workflow receives successful CI for a same-repository pull request targeting `master`
- **THEN** it publishes the candidate and deploys it to the configured PR test inventory

#### Scenario: A master-push candidate is received
- **WHEN** the candidate workflow receives successful CI for a push to `master`
- **THEN** it publishes the candidate and deploys it to the configured production inventory

#### Scenario: A candidate is manually dispatched from master
- **WHEN** an operator dispatches the candidate workflow from `master`
- **THEN** it resolves the current `master` commit and deploys to the configured production inventory

#### Scenario: A candidate is manually dispatched from another branch
- **WHEN** an operator dispatches the candidate workflow from a ref other than `master`
- **THEN** the candidate job is skipped and no candidate is published or deployed

#### Scenario: A pull request comes from a fork
- **WHEN** a pull request from a fork passes CI
- **THEN** no privileged candidate publication or device deployment runs

### Requirement: Invalid device inventories prevent deployment
The deployment workflow SHALL validate the protected inventory before connecting to devices and SHALL fail if the inventory is missing, empty, or invalid.

#### Scenario: A valid inventory is provided
- **WHEN** deployment starts with a valid protected inventory
- **THEN** it attempts deployment only to the devices listed in that inventory

#### Scenario: The device inventory is missing or invalid
- **WHEN** deployment starts without a valid protected device inventory
- **THEN** it fails without attempting to connect to unconfigured devices

### Requirement: Devices are reached through the private tailnet
The deployment flow SHALL reach devices through the configured Tailscale network and SHALL NOT require publicly exposed SSH access.

#### Scenario: A configured device is online
- **WHEN** the deployment flow connects to a configured device
- **THEN** it can manage the device without making its SSH service publicly reachable

### Requirement: Candidates install in the persistent Mina environment
Deployment SHALL install the candidate into `/opt/mina/versions/mina` and restart the existing `mina.service`. It SHALL fail when the required service or deployment prerequisites are absent.

#### Scenario: An existing service is updated
- **WHEN** deployment installs a candidate on a configured device with the required service setup
- **THEN** it updates the persistent virtual environment and restarts `mina.service`

#### Scenario: Required service setup is absent
- **WHEN** the Mina service account, service unit, logging setup, or deployment directories are missing or unsafe
- **THEN** deployment fails with an actionable prerequisite error

### Requirement: PyPI visibility failures receive bounded retries
When pip reports that the exact candidate version is not yet available on PyPI, deployment SHALL retry installation up to six attempts with 15 seconds between attempts. Other pip failures SHALL fail without this retry.

#### Scenario: The candidate is not yet visible on PyPI
- **WHEN** pip reports `No matching distribution found` for the requested candidate
- **THEN** deployment retries after 15 seconds, up to six total installation attempts

#### Scenario: Installation fails for another reason
- **WHEN** pip returns an error other than the exact candidate-not-found condition
- **THEN** deployment fails without retrying

#### Scenario: The candidate remains unavailable
- **WHEN** all six attempts report the candidate is not available
- **THEN** deployment fails and reports that the candidate remained unavailable

### Requirement: Deployment results gate stable promotion
The workflow SHALL record a deployment result for the candidate run, and stable promotion SHALL be blocked unless the latest matching master-push deployment status is successful.

#### Scenario: All configured device deployment commands succeed
- **WHEN** candidate installation and service restart commands succeed on every configured device
- **THEN** the deployment job records success for that candidate

#### Scenario: A device deployment command fails
- **WHEN** installation or service restart fails on any configured device
- **THEN** the deployment job records failure and stable promotion is blocked

#### Scenario: A PR or manual candidate is submitted for stable promotion
- **WHEN** the candidate source event is not a push to `master`
- **THEN** stable promotion rejects the candidate

### Requirement: Deployment diagnostics omit submitted text and redact device hosts
Deployment SHALL retain full logs on each device, upload a redacted diagnostic artifact for workflow failures, and redact device hostnames from surfaced remote command errors.

#### Scenario: A device deployment fails
- **WHEN** deployment reports a device failure
- **THEN** the workflow identifies the redacted diagnostic artifact and on-device log locations without including submitted request text or secrets

#### Scenario: A remote deployment command fails
- **WHEN** the remote deployment command returns an error
- **THEN** the workflow log includes actionable output while replacing the device hostname with its inventory alias

### Requirement: Deployment success does not imply application smoke verification
A successful deployment result SHALL indicate that the configured installation and service-restart commands completed; it SHALL NOT claim post-restart version or text-response verification.

#### Scenario: Installation and restart complete
- **WHEN** the remote installation command and `mina.service` restart complete successfully
- **THEN** the workflow records command success without claiming the service's version or text-response behavior was verified
