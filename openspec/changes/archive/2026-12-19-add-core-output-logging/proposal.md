# Proposal

## Why

`Core` already sends each response through `TextOutputPort`, but the current output bindings do not consistently make that response visible on the hosting process's standard output or preserve it in a local log file. A tee-style output adapter will make Core responses observable in both places while preserving delivery to the existing caller or adapter.

## What Changes

- Add a composable `TextOutputPort` adapter that forwards each Core response unchanged to its existing destination, writes the response to the hosting process's standard output, and appends a timestamped UTF-8 entry to a local log.
- Use `logs/mina.log` as the default log path and allow deployment configuration through `MINA_OUTPUT_LOG_PATH` to select another path. The systemd service uses `/var/log/mina/output/mina.log`.
- Log Core responses only; do not separately log recognized input or persist raw audio.
- Surface output or log-write failures instead of treating an incomplete delivery as successful.

## Capabilities

### New Capabilities

- `core-output-logging`: Fan out Core text responses to the existing output destination, standard output, and a local log file.

### Modified Capabilities

- `local-text-service`: Clarify that response content, including echoed request text, is written to the service's operational log through its stdout.

## Impact

- Adds a tee-style output adapter and binds it where Core responses are composed, including text-service and voice-runtime paths.
- Provisions a dedicated systemd log directory owned by the service account, without broadening write permissions on `/var/log/mina`.
- Preserves the current response text and its existing delivery behavior.
- A response may contain recognized user text when the Core echoes a request; raw audio and separate input records are not logged.
- A transcription-only flow that bypasses `Core` is outside this change and will not be logged by this adapter.
