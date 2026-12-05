## 1. Response output adapter

- [x] 1.1 Implement a composable `TextOutputPort` that forwards each response unchanged to the existing destination and writes it to hosting-process stdout and a UTF-8 response log.
- [x] 1.2 Add `MINA_OUTPUT_LOG_PATH` handling with default `logs/mina.log`, parent-directory creation, 5 MiB rotation with three backups, owner-only log-file permissions, and explicit errors for unwritable paths.
- [x] 1.3 Add focused tests for response fan-out, unchanged text, timestamps, UTF-8, default/custom paths, rotation, and output failures.

## 2. Runtime integration

- [x] 2.1 Bind the adapter to Core-driven text-service and voice-runtime compositions without changing client responses or existing playback behavior.
- [x] 2.2 Verify a Core response reaches the existing destination, hosting-process stdout, and the configured log exactly once.
- [x] 2.3 Verify a failure from a required output destination is surfaced and is not reported as successful delivery.
- [x] 2.4 Configure `mina.service` to use `/var/log/mina/output/mina.log` and provision the dedicated `mina:mina` log directory with mode `0750` in the systemd installer.

## 3. Documentation and compatibility

- [x] 3.1 Document log-path configuration, default location, rotation policy, permissions, and the distinction between service stdout and CLI-client stdout.
- [x] 3.2 Document that only Core responses are logged, responses may echo recognized text, raw audio is not persisted, and Core-bypassing transcription output is not covered.
- [x] 3.3 Verify the existing text-service protocol and voice playback behavior remain unchanged.
