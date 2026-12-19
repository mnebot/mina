# Tasks

## 1. Align release contracts

- [x] 1.1 Compare the CI, candidate, and stable workflow triggers and guards; capture the master-push promotion limitation in the Python package release delta.
- [x] 1.2 Compare the manual dispatch job guard with the deployment specification; capture non-master dispatch as skipped in the deployment delta.
- [x] 1.3 Validate this change with `openspec validate align-release-specs-with-implementation --strict` and confirm both deltas target the existing requirements.
