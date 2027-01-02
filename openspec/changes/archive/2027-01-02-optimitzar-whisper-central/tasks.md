# Tasks

## 1. Configuració i decodificació de Whisper a `central`

- [x] 1.1 Ampliar `central/src/mina_central/stt.py` (`CatalanSpeechRecognition`) amb els valors per defecte `cpu_threads=4`, `num_workers=1`, `beam_size=1`, `best_of=1`, `condition_on_previous_text=False`, `without_timestamps=True`, i suport opcional de `initial_prompt`, `vad_filter` i `vad_parameters` (mantenint `language="ca"`, `local_files_only=True` i la sanitització d'errors); actualitzar `central/tests/test_stt.py` per verificar els nous paràmetres, validacions i absència de fuites de transcripcions o prompts en errors.
- [x] 1.2 Afegir `audio_duration=%.3f` (calculat com `len(utterance.pcm) / (16000 * 2)`) a la línia INFO de `Voice recognition` a `central/src/mina_central/pipeline.py` per poder mesurar la ràtio de temps real (RTF) sense registrar text ni àudio; verificar amb `central/tests/test_pipeline.py` que el log inclou `duration` i `audio_duration` correlacionats amb `interaction_id` i sense contingut privat.
- [x] 1.3 Afegir els flags `--stt-model-dir`, `--stt-cpu-threads` (defecte `4`), `--stt-beam-size` (defecte `1`), `--stt-compute-type` (defecte `int8`), `--stt-initial-prompt` (opcional) i `--stt-vad-filter` a `central/src/mina_central/service.py`, validant valors abans d'arrencar, passant `--stt-model-dir` en una còpia de l'entorn per a `preflight.check_prerequisites`, registrant la configuració efectiva no sensible de STT en arrencar (sense imprimir el text de `initial_prompt`), i actualitzar `central/tests/test_service.py` per cobrir tant el pas correcte com el rebuig de valors invàlids.

## 2. Descàrrega de models `base`/`small` i documentació

- [x] 2.1 Verificar les revisions fixades (commit SHA) i fitxers exactes de `Systran/faster-whisper-base` i `Systran/faster-whisper-small` a HuggingFace, i actualitzar `central/download-models.ps1` amb `-WhisperModel` (`tiny`, `base`, `small`; defecte `tiny` a `C:\models\whisper`, i `whisper-base`/`whisper-small` per a la resta); verificar la sintaxi de PowerShell del script (`[System.Management.Automation.Language.Parser]::ParseFile`) i que conserva el comportament no destructiu existent.
- [x] 2.2 Actualitzar `central/README.md` amb les instruccions per descarregar `base` i `small`, els nous flags `--stt-*`, com alternar models sense tocar codi i com comparar `tiny` vs `base` vs `small` registrant `duration` i `audio_duration` (RTF) de `Voice recognition`; verificar que tots els flags i rutes documentades coincideixen amb la implementació real.

## 3. Verificació i mesura comparativa

- [x] 3.1 Executar la suite completa `.\.venv\Scripts\python.exe -m pytest` des de `central/` i `.\.venv\Scripts\mina-central-voice.exe --help`, verificant que tots els tests passen sense regressions i que els nous flags CLI apareixen correctament.
- [x] 3.2 Si l'operador descarrega `base` i/o `small`, executar proves reals amb `mina-central-voice` alternant `--stt-model-dir` (amb `cpu_threads=4` i `condition_on_previous_text=False`) sobre frases catalanes equivalents i anotar a `central/README.md` (sense transcripcions privades) la comparativa de latència `Voice recognition`, RTF i qualitat percebuda de `tiny` vs `base` vs `small`.

## Workflow follow-up

- Arxivar el canvi amb OpenSpec un cop implementat, revisat i validat.
