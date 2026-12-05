# Design

## Context

See `proposal.md` for the delivered scope and deferred work. The repository has a `src/mina` core, a local Unix-socket service and CLI, GitHub Actions for CI/candidate/stable workflows, and deployment helpers for configured Raspberry Pi devices.

## Goals / Non-Goals

**Goals:**
- Describe the currently configured CI and candidate triggers without claiming a post-merge CI run.
- Record the package metadata, coverage gates, release notes, and bounded PyPI visibility retry that are present in the implementation.
- Keep outstanding release-path and device-verification limitations explicit.

**Non-Goals:**
- Restore automatic CI or candidate publication on `master` pushes.
- Claim an operational stable-promotion path while its required master-push candidate cannot be produced by the current CI triggers.
- Claim per-version virtual environments, rollback, or device-side version and text-response verification.
- Add audio, Hue, network API, or other hardware integrations.

## Decisions

### CI and candidate event sources

CI runs on pull requests targeting `master` and on manual dispatch. The workflow intentionally has no `push` trigger. A successful same-repository PR CI run can start the candidate workflow for the PR test inventory. A manually dispatched candidate from `master` resolves the current master commit and uses the production inventory; it is recorded as `workflow_dispatch` and is ineligible for stable promotion.

The candidate workflow still contains a `workflow_run` branch for successful CI pushes to `master`. Because CI no longer runs on those pushes, that branch is currently unreachable through the configured triggers. The stable workflow requires a successful candidate whose source event is `push` to `master`; therefore the normal merge-to-stable route is not currently available. Re-enabling a suitable validated master-candidate event or designing a different promotion gate is deferred.

### Coverage and package build

Coverage.py measures `src/mina` and `scripts` from the same pytest run. CI checks the two report subsets independently at 80% and also applies the configured overall 80% minimum. CI builds the wheel and smoke-tests the installed package.

The project metadata points to `pypi-description.md`. For a stable build, the workflow writes a Catalan description containing a version-specific GitHub release URL before building, then verifies that URL is present in the wheel metadata.

### Candidate deployment

The deployment helper validates its preconditions, installs the exact candidate into the persistent `/opt/mina/versions/mina` virtual environment, and restarts `mina.service`. If pip reports that the exact candidate distribution is not yet available, it retries up to six attempts with 15 seconds between attempts; other installation errors fail immediately.

The helper does not create a separate environment per candidate, stop the service before pip runs, roll back a failed update, or perform a post-restart version/text smoke check. These behaviors remain deferred rather than being represented as delivered guarantees.

### Stable tag and release notes

When the stable workflow receives an eligible master-push candidate, it finds the nearest preceding version tag, asks GitHub to generate release notes for that range, and uses the notes for both an annotated version tag and the GitHub Release. It publishes the stable wheel with the Catalan, version-specific PyPI description. Existing matching tags are reused rather than rewritten.

This code path is conditional on an eligible master-push candidate; the current CI trigger configuration does not create one. Live PyPI/GitHub release execution remains unverified.

### Local service

The service runs under systemd as the unprivileged `mina` account and accepts local Unix-socket requests. The one-time setup script installs the unit and prepares logging and deployment paths. Operational logs exclude request and response text.

## Risks / Trade-offs

- **No post-merge CI trigger** -> merges do not run CI, and the automatic master-candidate/stable-promotion chain is unavailable until a separate validated event/gate is designed.
- **Persistent environment without rollback or smoke verification** -> a failed pip update or service restart can leave the package changed or the service unavailable; no previous version is restored automatically.
- **No live Raspberry Pi/end-to-end run recorded** -> local tests do not establish that the configured systemd, PyPI, Tailscale, and device path works in production.
- **Immutable PyPI versions and tags** -> retries must use identical artifacts and matching tags are not rewritten.
