# Design

## Context

`Core` accepts a `TextOutputPort` and sends its response through `send()`. The text service currently captures that response in a private `_Response` adapter before returning it to its client, while `VoiceRuntime` uses `QueuedSpeechOutput`. The service logs a generic request-processed message but not the Core response. The existing output contract can be composed without changing `Core`.

## Goals / Non-Goals

**Goals:**
- Fan each Core response out to the existing output adapter, hosting-process stdout, and a local UTF-8 log.
- Keep response text and existing client or playback behavior unchanged.
- Make the log path configurable, defaulting to `logs/mina.log`.
- Surface failures from required output destinations.
- Avoid separate input logging and raw-audio persistence.

**Non-Goals:**
- Change Core response wording or its ports.
- Add transcript or audio history.
- Log text produced by a transcription-only flow that bypasses `Core`.
- Change the CLI client's existing behavior of printing the response it receives.

## Decisions

1. **Use a composable output-port decorator.** Add a `TextOutputPort` implementation that writes to stdout and the response log, then forwards the unchanged response to the existing destination. This keeps `Core` independent of file and process I/O and preserves current service responses and voice playback.

2. **Configure a local append-only log.** Read `MINA_OUTPUT_LOG_PATH` from the environment, with `logs/mina.log` as the default for local runs. Create the parent directory when needed and write UTF-8 timestamped entries. Rotate at 5 MiB and retain three backups so a long-running Raspberry Pi service cannot grow the log without limit.

3. **Use a service-owned log directory under systemd.** Set `MINA_OUTPUT_LOG_PATH=/var/log/mina/output/mina.log` in `mina.service`. The installer creates `/var/log/mina/output` owned by `mina:mina` with mode `0750`; this stays within the existing `/var/log/mina` systemd write allowance and does not make the parent directory writable by the service account. Create log files with owner-only permissions.

4. **Log Core output only.** Do not record raw audio or write separate recognized-input entries. The current Core response can echo its request (for example, `He rebut: <text>`), so response logs may contain recognized words when the voice runtime routes through Core. A transcription-only runtime that bypasses Core remains outside this adapter.

5. **Treat delivery failures as errors.** Failures writing to a required destination are propagated to the caller's operational error path; they are not silently ignored or reported as successful delivery.

6. **Distinguish process stdout from client stdout.** The adapter writes to stdout of the process hosting Core. The CLI client continues to print the response it receives to its own stdout.

## Risks / Trade-offs

- Output logs may contain user text echoed in a Core response. Restrict file permissions appropriately and do not log raw audio or separate input records.
- File permission or disk-space errors can prevent a response from being fully delivered; make these failures visible.
- The default relative log path depends on the process working directory; systemd uses an explicit path under `/var/log/mina/output` to work with `ProtectSystem=strict`.

## Migration Plan

Add the tee adapter as an optional composition around existing output ports, then bind it in the Core-driven text-service and voice-runtime paths. Keep current output contracts and text-only interfaces unchanged. Deployments can override the default log path.
