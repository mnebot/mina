# Design

## Context

The CI, candidate, and stable workflows interact across separate GitHub Actions runs. See the proposal for the discrepancy addressed by this documentation change.

## Goals / Non-Goals

**Goals:**
- Make the consequences of the existing workflow triggers and job guards explicit.
- Preserve the promotion eligibility checks, including for previously validated candidates.

**Non-Goals:**
- Enable push-triggered CI, change promotion eligibility, or alter deployment workflows.

## Decisions

1. Document the current CI-to-promotion gap rather than enable a new trigger. A push to `master` does not start CI automatically, while stable promotion requires a candidate whose recorded source event was a push to `master`. A manual candidate can deploy but is not eligible for stable promotion.
2. Describe a non-master manual candidate as a skipped job rather than a failure. The candidate job has a master-only condition; no publication or deployment follows when it is skipped.
3. Keep the existing eligible-candidate scenario. The absence of automatic new candidates does not prove that no previously validated candidate can qualify.

## Risks / Trade-offs

- Stable releases may be blocked when no eligible historical candidate exists; the specification makes this limitation visible but does not resolve it.
- If workflow triggers or eligibility checks change later, these deltas and the corresponding specifications must be revisited.

## Migration Plan

Validate the deltas against the existing specifications and workflows. Synchronization or archival is a separate action; no software deployment or rollback is needed for these artifacts.
