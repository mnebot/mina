# Proposal

## Why

The current release specifications do not describe the practical effect of disabling CI on pushes to `master`, and they describe a non-master manual dispatch as a failure even though the candidate job is skipped. Align the specifications with the existing workflows without changing their behavior.

## What Changes

- Document that current CI does not automatically produce new master-push candidates eligible for stable promotion; previously validated eligible candidates remain subject to the existing promotion checks.
- Specify that a manual candidate dispatch on a non-master ref skips the candidate job and does not publish or deploy.
- Preserve the current distinction between pull-request test inventory and manual master deployment inventory.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `python-package-release`: Clarify the consequences of the current CI triggers for new stable-eligible candidates.
- `raspberry-pi-deployment`: Describe non-master manual candidate dispatch as skipped rather than failed.

## Impact

- Updates OpenSpec deltas and planning artifacts only; does not change workflows, application code, or deployment behavior.
- Stable promotion still accepts only an existing successfully validated master-push candidate. A manually dispatched candidate remains ineligible.
