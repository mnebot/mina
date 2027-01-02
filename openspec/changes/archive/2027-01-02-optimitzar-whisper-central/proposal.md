# Proposal

## Why

Els logs reals de conversa en català (`2026-12-31`) mostren que `faster-whisper-tiny` (amb `cpu_threads=2` i `condition_on_previous_text=True` per defecte) va fallar **4 de 5 frases** (`preferit` → `per fer-hi-t`, `a quina ciutat vius` → `aquí na ciutat Bios`, `Quina hora és` → `Tina hora és...`, `despertador` → `despartador`), enviant text trencat al model Ollama i trigant `0.73–1.17 s` (`17%–32%` del temps total `end_of_speech_to_first_audio`). Cal poder provar i mesurar `faster-whisper-base` i `small` a `central` amb `cpu_threads=4` i `condition_on_previous_text=False`, configurables via CLI, per decidir l'equilibri real entre precisió en català i latència en CPU.

## What Changes

- Ampliar `central/src/mina_central/stt.py` (`CatalanSpeechRecognition`) per:
  - usar per defecte `cpu_threads=4`, `num_workers=1`, `beam_size=1`, `best_of=1`, `condition_on_previous_text=False` i `without_timestamps=True` (manté `device="cpu"`, `compute_type="int8"`, `language="ca"` i `local_files_only=True`);
  - admetre opcionalment `initial_prompt` (català domèstic), `vad_filter` (per defecte `False`) i `vad_parameters`;
  - validar els paràmetres nous a la construcció i mantenir la sanitització d'errors sense filtrar transcripcions ni text del prompt.
- Afegir flags CLI opcionals a `central/src/mina_central/service.py` per experimentar sense tocar codi:
  - `--stt-model-dir` (sobreescriu `MINA_STT_MODEL_DIR` per a aquella execució i es passa també a la comprovació de `preflight`);
  - `--stt-cpu-threads` (enter `>= 1`, per defecte `4`);
  - `--stt-beam-size` (enter `>= 1`, per defecte `1`);
  - `--stt-compute-type` (cadena no buida, per defecte `int8`);
  - `--stt-initial-prompt` (text opcional per al context de decodificació català);
  - `--stt-vad-filter` (flag booleà, per defecte desactivat).
- Registrar a `central/src/mina_central/service.py` la configuració efectiva no sensible de STT en arrencar (sense imprimir el text de `initial_prompt`) i a `central/src/mina_central/pipeline.py` afegir `audio_duration` (en segons, calculat des de `len(utterance.pcm)`) al log INFO de `Voice recognition` per poder comparar fàcilment la ràtio de temps real (RTF) entre `tiny`, `base` i `small`.
- Ampliar `central/download-models.ps1` amb el paràmetre `-WhisperModel` (`tiny`, `base`, `small`, per defecte `tiny` per compatibilitat) i subdirectoris separats (`whisper-tiny`, `whisper-base`, `whisper-small` o el camí que indiqui l'operador), amb revisions fixades de HuggingFace per poder conservar els tres models en paral·lel i alternar-los amb `--stt-model-dir`.
- Actualitzar `central/README.md` amb les instruccions per descarregar `base`/`small`, executar comparatives `tiny` vs `base` vs `small` amb `cpu_threads=4` i `condition_on_previous_text=False`, i registrar les mesures reals de `Voice recognition` (sense incloure transcripcions privades).
- Fora d'abast d'aquest canvi:
  - No tocar `satelit-mina/` (ni els canvis pendents de `audio.py` i `whisper.py`).
  - No corregir encara la segmentació de `200.000` a `pipeline.py` (canvi separat).
  - No canviar models d'Ollama ni Piper.

## Capabilities

### New Capabilities

*(Cap — només s'amplia la capacitat existent de conversa central.)*

### Modified Capabilities

- `central-voice-conversation`: Permetre configurar per CLI el directori local i els paràmetres de decodificació de Whisper (`cpu_threads`, `beam_size`, `compute_type`, `initial_prompt`, `vad_filter`) amb `condition_on_previous_text=False` i execució estrictament local (`local_files_only=True`, `language="ca"`), i registrar la durada de l'àudio processat juntament amb el temps de `Voice recognition` per mesurar l'impacte real de `tiny` vs `base` vs `small`.

## Impact

- Fitxers afectats (tots dins `central/`):
  - `central/src/mina_central/stt.py`
  - `central/src/mina_central/service.py`
  - `central/src/mina_central/pipeline.py` (només afegir `audio_duration` al log INFO de `Voice recognition`)
  - `central/download-models.ps1`
  - `central/README.md`
  - `central/tests/test_stt.py`
  - `central/tests/test_service.py`
  - `central/tests/test_pipeline.py`
- Sense noves dependències Python (`faster-whisper==1.2.1` ja suporta tots els paràmetres verificats).
- Sense impacte en `satelit-mina/` ni en el protocol WebSocket.
