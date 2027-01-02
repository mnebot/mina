# Proposal

## Why

La qualitat del català i la latència percebuda de Mina en un PC amb CPU (com un `i7-8550U`) depenen sobretot del model Ollama i de la seva configuració (`Modelfile`, `options`, `keep_alive` i `SYSTEM` prompt). Actualment `central` no inclou cap `Modelfile` versionat, no permet ajustar opcions d'inferència ni `keep_alive` sense reconstruir el model, descarta les mètriques internes del chunk final (`done: true`) d'Ollama i no disposa de cap eina reproduïble per comparar models i configuracions — incloent-hi la seva capacitat futura de seleccionar accions del satèl·lit (llums, ballar, assentir, ràdio, Spotify).

## What Changes

- Incorporar `central/Modelfile` basat en `C:\Users\mnebo\Modelfile` (`hdnh2006/salamandra-2b-instruct:latest` i paràmetres ajustats), documentant la decisió que la instrucció de sistema de `central/src/mina_central/pipeline.py` és la font de veritat i sobreescriu el `SYSTEM` del `Modelfile` a temps d'execució.
- Documentar a `central` (nova secció a `central/README.md` o guia `central/docs/optimitzacio-model.md`) el significat de cada paràmetre del `Modelfile`, la creació del model `catala`, l'avís sobre tags no fixats (`:latest`) i llicències, i el procediment per executar i interpretar el benchmark.
- Ampliar `central/src/mina_central/ollama.py` per:
  - acceptar opcionalment `options` (p. ex. `num_ctx`, `num_thread`, `num_batch`, `temperature`, `repeat_penalty`, `num_predict`, `top_p`, `top_k`, `stop`) i `keep_alive` al payload de `/api/chat`;
  - capturar les mètriques del chunk final `done: true` (`load_duration`, `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`, `total_duration`, `done_reason`) i exposar-les sense incloure text ni contingut sensible;
  - mantenir intacta la restricció de connexió local (`http://127.0.0.1:11434`, `trust_env=False`).
- Afegir configuració opcional per CLI a `central/src/mina_central/service.py` per al model Ollama i `keep_alive` (i opcions d'inferència mitjançant fitxer JSON o flags concrets) i registrar les noves mètriques d'Ollama correlacionades amb `interaction_id`.
- Afegir una eina CLI de benchmark offline a `central` (`mina-central-benchmark` / mòdul `mina_central.benchmark`) que:
  - només consulti Ollama local (`127.0.0.1:11434`) i no descarregui models automàticament;
  - suporti una matriu configurable de models i paràmetres (incloent-hi `think`, `options`, `keep_alive` i `system` prompt) amb *warm-up* opcional i repeticions;
  - executi dues pistes sobre prompts sintètics en català:
    1. **Conversa**: mesura TTFT, TTFSS (reutilitzant `_ready_segment()` i `_without_emoticons()` de `pipeline.py`), `load_duration`, `prompt_eval_duration`, `eval_duration`, `tok/s`, `done_reason`, brevetat, truncació i fuites de Markdown/emojis.
    2. **Sonda d'accions futures**: avalua la capacitat del model per escollir accions sintètiques (encendre llums, ballar, assentir, ràdio, Spotify) i extreure'n arguments en català via JSON estructurat (`format` schema) i/o `tools` natius d'Ollama, sense definir ni implementar cap protocol d'accions a producció.
  - generi un resum en taula i un informe estructurat (JSON/Markdown) amb sortides de prova per a revisió qualitativa humana;
  - deixi preparat un punt d'extensió net per afegir mesura opcional de síntesi Piper en una iteració futura (sense implementar-ho en aquest canvi).
- Fora d'abast d'aquest canvi:
  - Netejar o modificar els canvis sense commitejar de `satelit-mina/src/mina/audio.py` i `satelit-mina/src/mina/whisper.py` (se separen en un altre canvi).
  - Optimitzar Whisper/STT o Piper/TTS a `central` (excepte deixar la interfície de benchmark preparada per incorporar Piper més endavant).
  - Definir o implementar el comportament d'accions del satèl·lit a la pipeline de producció.

## Capabilities

### New Capabilities
- `model-benchmarking`: Benchmark local i reproduïble de models i configuracions d'Ollama en català, amb pista de conversa (latències i qualitat per a TTS) i sonda de capacitat d'accions estructurades/`tool calling`, sense descàrregues ni serveis externs.

### Modified Capabilities
- `central-voice-conversation`: Permetre configurar `keep_alive` i `options` d'Ollama per a la conversa central, deixar documentada la precedència del `SYSTEM` prompt de `pipeline.py` sobre el `Modelfile`, i registrar les mètriques internes de durada i `done_reason` d'Ollama correlacionades amb `interaction_id` sense exposar text ni dades sensibles.

## Impact

- Fitxers afectats (tots dins `central/`):
  - Nous: `central/Modelfile`, `central/docs/optimitzacio-model.md` (o documentació equivalent), `central/src/mina_central/benchmark.py`, `central/benchmarks/prompts.json`, `central/benchmarks/configs.example.json`, `central/tests/test_benchmark.py`.
  - Modificats: `central/src/mina_central/ollama.py`, `central/src/mina_central/pipeline.py` (només per registrar mètriques d'Ollama i/o reutilitzar helpers de segmentació), `central/src/mina_central/service.py`, `central/pyproject.toml` (nou entrypoint `mina-central-benchmark` si s'afegeix), `central/README.md`, `central/tests/test_ollama.py`, `central/tests/test_service.py`, `central/tests/test_pipeline.py`.
- Sense noves dependències externes requerides (usa `httpx`, `jsonschema`, `emoji` i biblioteca estàndard ja presents a `central/pyproject.toml`).
- Sense impacte en `satelit-mina/` ni en el protocol de veu WebSocket.
- Privacitat: els logs de producció continuen sense guardar transcripcions ni respostes per defecte; el benchmark només fa servir prompts sintètics.
