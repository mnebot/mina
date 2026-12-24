# Design

## Context

See `proposal.md` for the motivation and confirmed scope. The existing Python project is built from the repository root, and its CI, release, and deployment workflows use root-relative paths. GitHub Actions only discovers workflows under the repository-root `.github/workflows/` directory.

## Goals / Non-Goals

**Goals:**
- Keep each satellite project self-contained under its own directory, beginning with `satelit-mina/`.
- Keep repository-wide automation and OpenSpec planning at the monorepo root.
- Preserve the current package identity, commands, tests, and deployment behavior.
- Reserve `central/` without introducing central-controller functionality.

**Non-Goals:**
- Implementing the central controller, network transport, Ollama integration, or streamed audio/actions.
- Changing the satellite's runtime architecture, package API, or release policy.
- Adding another satellite or a shared code package in this reorganization.

## Decisions

### Move Mina's project as a cohesive subproject

Move the existing Mina application, tests, package/build configuration, deployment assets, and project documentation together into `satelit-mina/`, preserving their relative layout where possible. This keeps existing internal path relationships stable and makes the satellite independently buildable and testable.

Alternative considered: move only `src/` and leave package and deployment files at the root. That would leave the satellite dependent on root-level project configuration and weaken the intended boundary.

### Keep repository-wide infrastructure at the root

Keep `.github/` and `openspec/` at the root. Workflows remain discoverable by GitHub and can coordinate CI/release for multiple subprojects; OpenSpec continues to describe the whole monorepo. Update workflow commands and inputs to target `satelit-mina/`.

Alternative considered: move these directories under `satelit-mina/`. GitHub would stop discovering the workflows, and root-level OpenSpec operations would no longer manage the monorepo.

### Reserve the central directory with documentation only

Add `central/README.md` as a tracked placeholder. Do not add application scaffolding or dependencies until the central controller's design is taken up separately.

### Keep package and runtime behavior stable

Build and publish the existing Python distribution from `satelit-mina/` without renaming it or changing its entry points. The relocation changes repository paths, not the installed artifact or Raspberry Pi runtime contract.

## Risks / Trade-offs

- [Missed root-relative path in CI, release, or deployment tooling] -> Search and update all workflow/script references, then run the existing test, wheel smoke-test, and workflow validation paths from the new subproject location.
- [Subproject boundaries are less visible to users at the root] -> Add a root README that explains the monorepo layout and links to `satelit-mina/` and `central/`.
- [Existing satellite-specific OpenSpec specs remain at the root] -> Keep them there for now because OpenSpec is shared by the monorepo; their requirements describe behavior and do not need path changes for this structural move.

## Migration Plan

Move the current project files and directories into `satelit-mina/`, retain root-level `.github/` and `openspec/`, add the root and central placeholder READMEs, and update repository automation to use the new paths. Validate the package build, tests, wheel smoke test, and shell/workflow path checks before merging. Roll back by reverting the structural and workflow changes together; no runtime data migration is introduced.
