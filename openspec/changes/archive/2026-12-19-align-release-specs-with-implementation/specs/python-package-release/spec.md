# Spec Delta

## MODIFIED Requirements

### Requirement: Stable promotion accepts only a validated master-push candidate
The stable workflow SHALL require a manual release dispatch referencing a successful candidate built from a CI push to `master` and a successful deployment validation for that candidate. The current CI triggers do not automatically produce new master-push candidates.

#### Scenario: An eligible master-push candidate is promoted
- **WHEN** an operator dispatches stable promotion with a successful master-push candidate that passed device validation
- **THEN** the workflow publishes the matching stable version and creates its version tag and GitHub Release

#### Scenario: No eligible master-push candidate is available
- **WHEN** stable promotion is requested without a successful master-push candidate and deployment record
- **THEN** the workflow rejects the request and publishes no stable version

#### Scenario: A new push reaches master
- **WHEN** a new push reaches `master` under the current CI triggers
- **THEN** that push does not automatically start CI or produce a new stable-eligible master-push candidate
