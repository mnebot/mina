# Model Benchmarking Specification

## Purpose

Defineix un benchmark local i reproduïble per comparar models i configuracions d'Ollama en català, tant en conversa de veu com en capacitat futura de selecció d'accions del satèl·lit.

## Requirements

### Requirement: Benchmarking runs exclusively against local Ollama
The benchmark tool SHALL execute inference requests only against the local Ollama instance (`127.0.0.1:11434`) without downloading models or contacting external inference services.

#### Scenario: A configured model is available locally
- **WHEN** an operator runs the benchmark with a configuration whose model is listed by local Ollama `/api/tags`
- **THEN** the tool runs the configured synthetic prompts against `http://127.0.0.1:11434/api/chat` and records the results

#### Scenario: A configured model is missing locally
- **WHEN** a benchmark configuration references a model not present in local Ollama `/api/tags`
- **THEN** the tool skips or reports that configuration as unavailable without pulling or downloading the model

### Requirement: Benchmarking supports configurable model matrices
The benchmark tool SHALL accept a declarative matrix of configurations specifying the local model name, optional inference options, optional `keep_alive`, optional `think` flag, and optional system prompt, plus warm-up and repetition counts.

#### Scenario: Comparing multiple parameter presets on the same model
- **WHEN** the operator defines configurations that differ in options such as `num_thread`, `num_ctx`, `num_predict`, `temperature`, `repeat_penalty`, or `think`
- **THEN** the tool executes each configuration independently and labels its results distinctly

#### Scenario: Warm-up runs are requested
- **WHEN** warm-up is enabled for a configuration
- **THEN** the tool performs the warm-up request before timed repetitions and excludes warm-up timings from aggregated latency metrics

### Requirement: Conversation track measures voice-relevant latency and quality heuristics
The benchmark tool SHALL evaluate each configuration on a fixed set of synthetic Catalan conversation prompts and report latency metrics including time to first token, time to first synthesizable segment, internal Ollama durations, token counts, tokens per second, and completion reason, alongside text heuristics relevant to speech output.

#### Scenario: Evaluating a Catalan conversation prompt
- **WHEN** the benchmark streams a response for a synthetic conversation prompt
- **THEN** it measures time to first token and time to first synthesizable segment using the same sentence-segmentation and emoticon-filtering rules as the central voice pipeline
- **AND** it records `load_duration`, `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`, `total_duration`, and `done_reason` when provided by Ollama

#### Scenario: Detecting speech-unfriendly or truncated outputs
- **WHEN** a generated response contains Markdown formatting, list markers, emojis, emoticons, or ends with `done_reason` equal to `length`
- **THEN** the benchmark flags those conditions in the per-prompt record and aggregates counts per configuration

### Requirement: Action-capability track probes structured action selection
The benchmark tool SHALL provide an optional synthetic action-selection track that tests whether candidate models can select sample satellite actions with arguments in Catalan while leaving spoken replies in Catalan and avoiding spurious actions on conversational prompts.

#### Scenario: Probing structured JSON action output
- **WHEN** the operator runs the action track in JSON schema mode with sample actions such as lights, dance, nod, radio, and Spotify
- **THEN** the tool submits the schema to local Ollama, validates syntax and schema compliance of the returned payload, checks whether expected action names and arguments match, and reports whether `done_reason` indicates truncation

#### Scenario: Probing native tool calling
- **WHEN** the operator runs the action track in native tool-calling mode
- **THEN** the tool sends sample tool definitions to local Ollama, records whether the model emits valid tool calls with expected names and arguments, and reports an explicit unsupported or invalid result when a model cannot perform tool calling

#### Scenario: Conversational prompt with actions available
- **WHEN** a synthetic prompt is purely conversational even though sample actions are provided
- **THEN** the benchmark records a false positive if the model triggers an action

### Requirement: Benchmark reports are machine-readable and human-reviewable
The benchmark tool SHALL print a comparative summary table and optionally write a structured report containing aggregated metrics and the raw outputs for the synthetic prompts so an operator can review Catalan naturalness and accuracy.

#### Scenario: Writing a benchmark report
- **WHEN** the operator specifies an output path for a benchmark run
- **THEN** the tool writes structured results including configuration metadata, per-configuration aggregates (median and p95 latencies), quality heuristic counts, and synthetic prompt responses
- **AND** the tool does not read, include, or persist real user voice interactions

### Requirement: Benchmark exposes an optional TTS timing hook boundary
The benchmark evaluation pipeline SHALL keep response generation and post-processing decoupled so an optional Piper first-PCM timing stage can be added later without changing the Ollama benchmarking contract or requiring Piper during model-only runs.

#### Scenario: Running without TTS
- **WHEN** the operator runs the benchmark with default settings
- **THEN** the tool completes without loading Piper or requiring TTS model files
