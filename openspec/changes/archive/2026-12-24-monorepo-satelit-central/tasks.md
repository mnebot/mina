# Tasks

## 1. Move Mina into its satellite boundary

- [x] 1.1 Move the existing Python package, tests, packaging configuration, and package metadata into `satelit-mina/`, preserving their relative layout; verify the test suite and wheel build run from that directory.
- [x] 1.2 Move Mina-specific scripts, systemd units, wakeword assets, and project documentation into `satelit-mina/`, preserving their relative paths; verify deployment-related tests and shell syntax checks pass.

## 2. Establish monorepo root and central placeholder

- [x] 2.1 Keep `.github/` and `openspec/` at the root, update CI/release workflow paths and shared ignore rules for `satelit-mina/`, and verify the existing package smoke test and workflow path checks pass.
- [x] 2.2 Add a root README describing the monorepo and linking to both subprojects, plus `central/README.md` documenting that implementation is out of scope; verify the links resolve and both directories are tracked.

## 3. Verify preserved project behavior

- [x] 3.1 Run the satellite's full test suite and build/smoke-test its wheel from `satelit-mina/`; confirm the distribution name and CLI entry points remain unchanged.
- [x] 3.2 Review the final diff for stale root-relative paths in packaging, workflows, Dependabot, deployment scripts, and documentation; verify `git diff --check` passes.
