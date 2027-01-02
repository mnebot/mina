# Design

## Context

Vegeu `proposal.md` per a la motivació i les mesures reals de `2026-12-31`. Estat actual a `central/`:

- `central/src/mina_central/stt.py`: `CatalanSpeechRecognition` rep `model_directory`, `device="cpu"`, `compute_type="int8"`, `cpu_threads=2`. Fa `self._model.transcribe(samples, language="ca", beam_size=1, vad_filter=False)`. No exposa `num_workers`, `condition_on_previous_text`, `best_of`, `without_timestamps` ni `initial_prompt`.
- `central/src/mina_central/service.py`: llegeix només `os.environ["MINA_STT_MODEL_DIR"]` després de `preflight.check_prerequisites(dict(os.environ), ...)`.
- `central/src/mina_central/pipeline.py`: registra `Voice recognition interaction_id=%s duration=%.3f` sense `audio_duration`.
- `central/download-models.ps1`: descarrega sempre `Systran/faster-whisper-tiny` (revisió fixada `d90ca5fe260221311c53c58e660288d3deb8d356`) a `C:\models\whisper`.
- `faster-whisper==1.2.1` instal·lat a `central/.venv` ja suporta (verificat per inspecció de signatura): `cpu_threads`, `num_workers`, `compute_type`, `local_files_only`, `beam_size`, `best_of`, `condition_on_previous_text`, `initial_prompt`, `without_timestamps`, `vad_filter`, `vad_parameters`.

## Goals / Non-Goals

**Goals:**
- Permetre comparar `tiny`, `base` i `small` a `central` només canviant `--stt-model-dir` (i altres flags CLI opcionals) sense editar codi.
- Aplicar `cpu_threads=4`, `num_workers=1`, `best_of=1`, `condition_on_previous_text=False` i `without_timestamps=True` per defecte a `central/src/mina_central/stt.py`.
- Permetre calcular la ràtio de temps real (`RTF = duration / audio_duration`) directament des dels logs INFO sense activar `--log-conversation`.
- Mantenir la descàrrega de models explícita i amb revisions fixades a `download-models.ps1` sense descarregar res en temps d'execució del servei.

**Non-Goals:**
- No modificar `satelit-mina/` (ni `whisper.py` ni `audio.py`).
- No corregir encara el tall de xifres amb punt (`200.000`) a `pipeline.py`.
- No afegir descàrregues automàtiques des de Python ni fallbacks cap a serveis externs.
- No canviar `tiny` com a model per defecte de `download-models.ps1` per no sorprendre instal·lacions existents (es tria `base` o `small` amb `-WhisperModel`).

## Decisions

### 1. Valors per defecte a `CatalanSpeechRecognition`
- **Decisió:**
  - `cpu_threads: int = 4` (alineat amb els 4 nuclis físics de l'`i7-8550U` i la sol·licitud explícita).
  - `num_workers: int = 1`.
  - `beam_size: int = 1` i `best_of: int = 1`.
  - `condition_on_previous_text: bool = False` (cada interacció és independent i curta; evita al·lucinacions/repeticions en cascada).
  - `without_timestamps: bool = True` (la central només concatena el text dels segments, no necessita marques temporals per segment).
  - `initial_prompt: str | None = None` (opcional; no imposar un prompt fix sense mesurar-ne primer l'efecte en frases molt curtes o silenci).
  - `vad_filter: bool = False` (opcional via `--stt-vad-filter`; quan s'activa, passar `vad_parameters` raonables com `{"min_silence_duration_ms": 400, "speech_pad_ms": 150}` o deixar configurable).
- **Alternativa descartada:** activar `vad_filter=True` i `initial_prompt` fix per defecte. Poden alterar latència i tallar ordres monosil·làbiques («sí», «no», «para») abans de tenir una comparativa neta de `tiny` vs `base` vs `small`.

### 2. Flags CLI a `service.py` i interacció amb `preflight.py`
- **Decisió:** afegir flags opcionals:
  - `--stt-model-dir` (`Path | None`): si s'indica, s'utilitza en comptes de `MINA_STT_MODEL_DIR` i es posa a una còpia `check_env["MINA_STT_MODEL_DIR"]` passada a `preflight.check_prerequisites(check_env, ...)` per no modificar `os.environ` global.
  - `--stt-cpu-threads` (`int`, defecte `4`).
  - `--stt-beam-size` (`int`, defecte `1`).
  - `--stt-compute-type` (`str`, defecte `"int8"`).
  - `--stt-initial-prompt` (`str | None`, defecte `None`; si arriba cadena buida o només espais, es normalitza a `None`).
  - `--stt-vad-filter` (`store_true`, defecte `False`).
- **Validació:** errors explícits abans d'iniciar el listener si `cpu_threads < 1`, `beam_size < 1` o `compute_type` és buit.
- **Compatibilitat amb tests existents:** a `test_service.py`, els dobles de `CatalanSpeechRecognition` que només accepten `(path)` s'actualitzaran per verificar explícitament els nous paràmetres passats per CLI i per defecte.

### 3. Mètrica `audio_duration` al log de `pipeline.py`
- **Decisió:** calcular `audio_duration = len(utterance.pcm) / (16000 * 2)` (mono, 16 kHz, `pcm_s16le`) i afegir `audio_duration=%.3f` a la línia INFO existent:
  `Voice recognition interaction_id=%s duration=%.3f audio_duration=%.3f`
- **Per què:** no trenca parsers que busquin `Voice recognition interaction_id=... duration=` i permet calcular RTF instantàniament (`duration / audio_duration`) sense activar `--log-conversation`.

### 4. `central/download-models.ps1` amb `-WhisperModel`
- **Decisió:** afegir `[ValidateSet('tiny', 'base', 'small')][string]$WhisperModel = 'tiny'`.
  - Per a `tiny`, conservar la carpeta per defecte `C:\models\whisper` (compatibilitat total amb instruccions i entorn existents).
  - Per a `base` i `small`, usar `C:\models\whisper-base` i `C:\models\whisper-small` per defecte (així no sobreescriu `tiny` i l'operador pot alternar models instantàniament amb `--stt-model-dir`).
  - Fixar el commit SHA exacte de HuggingFace per a `Systran/faster-whisper-base` i `Systran/faster-whisper-small` durant l'apply (consultant l'API pública o metadades de HuggingFace; no inventar hashes!).

## Risks / Trade-offs

- **`faster-whisper-small` en CPU `i7-8550U` pot superar 2–3 s per frase** → Precisament per això deixem `tiny`, `base` i `small` coexistint en carpetes separades i registrarem `duration` + `audio_duration` (RTF) per decidir amb dades reals.
- **Col·lisió de fils CPU si Ollama i STT s'executen a la vegada durant una interrupció (*barge-in*)** → Normalment són seqüencials (`STT -> Ollama -> TTS`); en cas de cancel·lació concurrent, es pot baixar `--stt-cpu-threads` a `2` o `3` via CLI sense tocar codi.
- **Faltar `vocabulary.txt` o canviar noms de fitxer entre versions de `faster-whisper`** → Verificar durant l'apply la llista exacta de fitxers i revisions de `Systran/faster-whisper-base` i `small` abans d'editar `download-models.ps1`.
- **`initial_prompt` pot induir al·lucinacions en silencis o frases molt curtes** → Per defecte és `None`; s'activa explícitament per CLI per comparar-lo en A/B.
