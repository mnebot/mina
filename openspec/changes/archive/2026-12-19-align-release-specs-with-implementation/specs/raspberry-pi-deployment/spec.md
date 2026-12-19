# Spec Delta

## MODIFIED Requirements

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
