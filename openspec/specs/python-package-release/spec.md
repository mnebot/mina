# python-package-release Specification

## Purpose

Defines the validation, candidate publication, and stable-release information currently provided for Mina's Python distribution.

## Requirements

### Requirement: CI runs for pull requests and manual dispatch
CI SHALL run for pull requests targeting `master` and for manual dispatches. CI SHALL NOT run automatically on pushes to `master`.

#### Scenario: A pull request is checked
- **WHEN** a pull request targeting `master` is opened or updated
- **THEN** CI runs its regression tests, package build, and built-wheel smoke test

#### Scenario: CI is manually dispatched
- **WHEN** an operator manually starts CI for a selected ref
- **THEN** CI runs the same regression tests, package build, and built-wheel smoke test for that ref

#### Scenario: A pull request is merged
- **WHEN** the merge creates a push to `master`
- **THEN** that push does not start CI automatically

### Requirement: CI enforces separate source and script coverage thresholds
CI SHALL require at least 80% line coverage for `src/mina` and for `scripts` independently.

#### Scenario: Both coverage groups meet the threshold
- **WHEN** the regression suite completes and both coverage reports are at least 80%
- **THEN** the coverage checks pass

#### Scenario: Either coverage group is below the threshold
- **WHEN** the `src/mina` or `scripts` report is below 80%
- **THEN** CI fails the coverage check

### Requirement: The published distribution has a distinct PyPI name
The Python distribution published to PyPI SHALL be named `mina-voice-assistant` and SHALL continue to provide the `mina` import package.

#### Scenario: A user installs the distribution
- **WHEN** a user installs `mina-voice-assistant`
- **THEN** the installed package can be imported as `mina`

### Requirement: Successful same-repository pull request CI can publish a candidate
After successful CI for a same-repository pull request targeting `master`, the candidate workflow SHALL publish a unique prerelease for validation against the protected PR test inventory. Fork pull requests SHALL NOT receive PyPI publishing or device-deployment credentials.

#### Scenario: Same-repository pull request passes CI
- **WHEN** a same-repository pull request targeting `master` passes CI
- **THEN** a unique `x.y.z.devN` version is published for candidate validation

#### Scenario: CI validation fails
- **WHEN** the pull-request CI run does not succeed
- **THEN** no candidate is published from that run

#### Scenario: A fork pull request passes CI
- **WHEN** a pull request from a fork passes CI
- **THEN** no privileged candidate publication or device-deployment job runs

### Requirement: Manual candidate dispatch is limited to master
An operator SHALL be able to dispatch a candidate from `master`; the workflow SHALL resolve the current `master` commit and use the protected production inventory. A manually dispatched candidate SHALL NOT be eligible for stable promotion.

#### Scenario: A candidate is manually dispatched from master
- **WHEN** an operator dispatches the candidate workflow from `master`
- **THEN** it builds the current `master` commit and publishes a unique prerelease after candidate validations pass

#### Scenario: A candidate is manually dispatched from another branch
- **WHEN** an operator dispatches the candidate workflow from a ref other than `master`
- **THEN** no candidate is published or deployed

#### Scenario: A manually dispatched candidate is submitted for promotion
- **WHEN** an operator submits a `workflow_dispatch` candidate run for stable promotion
- **THEN** the promotion workflow rejects it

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

### Requirement: Stable PyPI metadata links to its GitHub release in Catalan
The stable distribution description SHALL be in Catalan and SHALL link to the GitHub Release associated with that stable version's tag.

#### Scenario: A stable wheel is built
- **WHEN** the stable workflow builds the release wheel
- **THEN** its package description contains Catalan release information and the version-specific GitHub Release URL

### Requirement: Stable tags and releases describe the changes since the preceding tag
For a newly created stable tag, the release workflow SHALL generate user-facing notes relative to the preceding version tag and include them in the annotated tag and GitHub Release.

#### Scenario: A new stable tag and release are created
- **WHEN** stable promotion creates a version tag
- **THEN** its tag annotation and GitHub Release contain the generated change notes, installation command, and PyPI/documentation links
