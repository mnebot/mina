# Proposal

## Why

The repository currently combines Mina's Raspberry Pi application and its project tooling at the repository root, leaving no clear place for a central controller or future satellite projects. Establishing the monorepo boundaries now gives those components room to grow independently while preserving the current satellite's behavior.

## What Changes

- Move the existing Mina satellite project into `satelit-mina/`, including its source, tests, packaging and dependency files, scripts, systemd units, wakeword model, and project documentation.
- Keep `.github/` and `openspec/` at the repository root as shared monorepo infrastructure; update CI and release workflows to use the satellite project's new paths.
- Add a root README as the monorepo entry point and a minimal README in `central/` to reserve that location without implementing the controller.
- Preserve the existing Python distribution, commands, and satellite deployment behavior.

## Capabilities

### New Capabilities

None. This is a repository-structure change and introduces no new system behavior.

### Modified Capabilities

None. Existing system behavior and capability requirements remain unchanged.

## Impact

- Repository paths and workflow working directories change.
- Python packaging, test, release, and deployment automation must continue to target `satelit-mina/`.
- Existing user-facing commands, published package identity, and Raspberry Pi runtime behavior remain unchanged.
