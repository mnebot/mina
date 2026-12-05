# Tasks

## 1. Python package and release workflows

- [x] 1.1 Publish the `mina-voice-assistant` distribution while preserving the `mina` import package and generating unique candidate versions.
- [x] 1.2 Run CI for pull requests to `master` and manual dispatch, build and smoke-test the wheel, and enforce at least 80% coverage separately for `src/mina` and `scripts`.
- [x] 1.3 Publish candidates from successful same-repository pull request CI, and support manual candidate dispatch from `master` with the production inventory.
- [x] 1.4 Validate candidate wheel identity and PyPI visibility; retry only the exact candidate-not-yet-available condition during deployment.
- [x] 1.5 Gate stable promotion on a successful master-push candidate and deployment status; prepare Catalan version-specific PyPI metadata and generated notes for the annotated tag and GitHub Release.

## 2. Local service and device deployment

- [x] 2.1 Provide the resident local text service and CLI over a Unix socket, with operational logs that omit request and response text.
- [x] 2.2 Provide the systemd service setup and protected device inventories, Tailscale connectivity, persistent virtual-environment deployment, service restart, and redacted failure diagnostics.
- [x] 2.3 Aggregate deployment command outcomes and record the result used by the stable-promotion gate.

## Follow-up outside this change

The following behaviors are not implemented or validated by this change and must not be inferred from its completed tasks:

- Restore or replace the removed `master` push trigger so a post-merge master candidate can be produced and the stable-promotion path can receive an eligible candidate.
- Add per-version deployment environments, rollback to a prior working version, and post-restart installed-version and text-response verification.
- Validate the complete CI-to-candidate-to-stable flow and service operation on a Raspberry Pi, including first installation and failure recovery.
