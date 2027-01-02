# Tasks

## 1. Modelfile i documentació base del model

- [x] 1.1 Incorporar `central/Modelfile` a partir de `C:\Users\mnebo\Modelfile` (`FROM hdnh2006/salamandra-2b-instruct:latest` i paràmetres `num_ctx`, `num_thread`, `num_batch`, `temperature`, `repeat_penalty`, `num_predict`), afegint un comentari explícit que el `SYSTEM` de `central/src/mina_central/pipeline.py` té precedència a `/api/chat` i mantenint la directiva `SYSTEM` alineada amb la prohibició de Markdown/emojis/emoticones; verificar que el fitxer existeix i documenta tots els paràmetres.
- [x] 1.2 Crear `central/docs/optimitzacio-model.md` explicant cada paràmetre del `Modelfile`, `keep_alive`, la comanda `ollama create catala -f central/Modelfile`, la nota sobre tags `:latest` no fixats i llicència de Salamandra 2B, i enllaçar-lo des de `central/README.md`; verificar que la guia coincideix amb els noms de fitxers i flags reals.

## 2. Configuració runtime i telemetria d'Ollama a `central`

- [x] 2.1 Ampliar `central/src/mina_central/ollama.py` per acceptar opcionalment `options` (validat com a `dict[str, object]` amb claus no buides) i `keep_alive` (`str | int`), incloure'ls al payload de `/api/chat`, afegir `OllamaStats` i el callback opcional `on_stats` amb les mètriques del chunk `done: true` (`load_duration`, `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`, `total_duration`, `done_reason`), i actualitzar `central/tests/test_ollama.py` per verificar enviament, validació d'opcions, extracció de mètriques i compatibilitat retroactiva.
- [x] 2.2 Afegir a `central/src/mina_central/pipeline.py` el registre INFO de les mètriques d'`OllamaStats` correlacionades amb `interaction_id` (sense registrar text, transcripcions ni respostes), exposant o mantenint reutilitzables les regles de `_ready_segment()` i `_without_emoticons()` per al benchmark, i verificar amb `central/tests/test_pipeline.py` que les mètriques apareixen al log i que no s'hi filtra contingut privat.
- [x] 2.3 Afegir els flags `--ollama-keep-alive` i `--ollama-options` (ruta a fitxer JSON local) a `central/src/mina_central/service.py` amb validació estricta d'errors a l'arrencada, documentar-los breument a `central/README.md` i verificar amb `central/tests/test_service.py` tant el pas correcte a `LocalOllama` com el rebuig de fitxers JSON invàlids.

## 3. Runner de benchmark offline i suites de prova

- [x] 3.1 Crear `central/benchmarks/prompts.json` (bateria fixa de prompts sintètics en català per a conversa i per a la sonda d'accions futures: llums, ballar, assentir, ràdio, Spotify, pregunta pura i petició no suportada) i `central/benchmarks/configs.example.json` (exemple amb `salamandra-2b`, `qwen3` amb `think: false`, `gemma3`, variants de `num_thread`, `num_ctx`, `num_predict`, `temperature` i `repeat_penalty`), i verificar que tots dos JSON són vàlids i coherents amb l'esquema del runner.
- [x] 3.2 Implementar `central/src/mina_central/benchmark.py` (només Ollama local `127.0.0.1:11434`, `trust_env=False`, comprovació prèvia a `/api/tags` sense descàrregues) amb: suport de `--prompts`, `--configs`, `--track` (`conversation`, `actions-json`, `actions-tools`, `all`), `--warmup`, `--repeat` i `--output` (JSON/Markdown); pista de conversa amb TTFT, TTFSS reutilitzant `_ready_segment()` i `_without_emoticons()`, mètriques d'Ollama, `tok/s`, mediana/p95 i heurístiques de Markdown/llistes/emojis/truncació; pista d'accions en mode `format` JSON schema (validat amb `jsonschema`) i mode `tools` natius (tractant models no compatibles com a `unsupported` i mesurant falsos positius); i punt d'extensió opcional per a un futur `first_pcm_ms` de Piper sense carregar Piper per defecte. Afegir l'entrypoint `mina-central-benchmark` a `central/pyproject.toml`.
- [x] 3.3 Afegir `central/tests/test_benchmark.py` cobrint amb transports `httpx.MockTransport` simulats: omissió de models absents a `/api/tags`, exclusió del `warm-up` de les agregacions, càlcul de TTFT/TTFSS i heurístiques de conversa (incloent `done_reason="length"`), validació d'accions JSON i detecció de falsos positius, mode `tools` suportat i no suportat (HTTP 400), i generació d'informe JSON/Markdown sense requerir Piper.
- [x] 3.4 Documentar a `central/docs/optimitzacio-model.md` com executar `mina-central-benchmark`, interpretar TTFT vs TTFSS vs `done_reason` i puntuar la sonda d'accions futures, i verificar que les comandes documentades coincideixen amb la CLI implementada.

## 4. Verificació final i integració

- [x] 4.1 Reinstal·lar el paquet editable (`.\.venv\Scripts\python.exe -m pip install -e .` des de `central/`) i executar la suite completa `.\.venv\Scripts\python.exe -m pytest` des de `central/`, verificant que tots els tests passen sense errors ni regressions i que `mina-central-benchmark --help` funciona.
- [x] 4.2 Si Ollama local està disponible a la màquina de proves, executar un benchmark real amb els models locals disponibles (p. ex. `catala` / `salamandra-2b-instruct` i qualsevol alternativa instal·lada), anotant la comanda, el digest/versió (`ollama list`) i les conclusions inicials a `central/docs/optimitzacio-model.md` (si no hi ha models alternatius instal·lats, documentar el resultat del model actual i els passos pendents).

## Workflow follow-up

- Treballar l'apply en una branca nova creada a partir de `master`, mantenint separats els canvis pendents de `satelit-mina`.
- Arxivar el canvi amb OpenSpec quan estigui implementat i revisat.
