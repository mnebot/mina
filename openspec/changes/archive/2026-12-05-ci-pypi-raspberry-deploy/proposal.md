# Proposal

## Why

The repository now has a local text service, CI checks, candidate publication, and deployment workflows, but the original planning artifacts describe behavior that the delivered configuration no longer provides. This change records the implemented release and deployment contract accurately and makes unverified device/release work explicit rather than implying it is complete.

## What Changes

- Run CI for pull requests targeting `master` and for manual dispatches. CI does not run on pushes to `master`, including merges; it runs regression tests, checks at least 80% line coverage separately for `src/mina` and `scripts`, builds the package, and smoke-tests the wheel.
- Publish and deploy a candidate after successful CI for a same-repository pull request, using the protected PR test inventory. Allow manual candidate dispatch from `master`, resolving the current `master` commit and using the production inventory. Manual candidates are not eligible for stable promotion.
- Keep the local Unix-socket service, CLI, systemd unit, and one-time service setup.
- Deploy candidates by installing into the persistent `/opt/mina/versions/mina` virtual environment and restarting `mina.service`. Retry installation up to six times, 15 seconds apart, only while PyPI reports that the exact candidate distribution is not yet available.
- Build stable package metadata with a Catalan description linking to the version's GitHub release. When the stable workflow receives an eligible master-push candidate, generate release notes relative to the preceding tag and use them for the annotated tag and GitHub Release.
- Explicitly defer automatic post-merge master candidates, stable-promotion availability under the current CI triggers, per-version environments, deployment rollback, device-side version/smoke verification, and live Raspberry Pi/end-to-end validation.

## Capabilities

### New Capabilities

- `python-package-release`: Validate, build, and publish versioned Python packages and describe their release information.
- `raspberry-pi-deployment`: Deploy candidates to protected device inventories and report deployment outcomes.
- `local-text-service`: Run the core behind a local Unix-socket service and CLI.

### Modified Capabilities

None. The existing core request/response contract remains unchanged.

## Impact

- Affects GitHub Actions CI, candidate, and stable-promotion workflows; the Python package metadata; candidate and remote-deployment helpers; systemd service setup; and the release process documentation.
- Requires the existing PyPI Trusted Publisher, GitHub release app, protected device inventories, and Tailscale configuration.
- Deferred behaviors are recorded in the change's workflow follow-up and require a future implementation/validation decision; this proposal does not claim that they are delivered.
