# Design

## Context

Vegeu `proposal.md` per a la motivació. Estat actual rellevant a `central/`:

- `central/src/mina_central/ollama.py`: `LocalOllama.stream(messages)` fa `POST /api/chat` a `http://127.0.0.1:11434` (`trust_env=False`), amb `stream=True` i `think=False` opcional. La funció `_read_line()` descarta tots els camps excepte `message.content` i `done`. No admet `options`, `keep_alive`, `format` ni `tools`.
- `central/src/mina_central/pipeline.py`: defineix `_SYSTEM`, `_ready_segment()` i `_without_emoticons()`. Envia sempre `{"role": "system", "content": _SYSTEM}` dins `messages`, de manera que sobreescriu qualsevol directiva `SYSTEM` del `Modelfile` d'Ollama.
- `central/src/mina_central/service.py`: crea `LocalOllama(os.environ.get("MINA_OLLAMA_MODEL", "catala").strip(), disable_thinking=arguments.no_thinking)`.
- `central/src/mina_central/preflight.py`: consulta `GET /api/tags` a `127.0.0.1:11434` per comprovar la disponibilitat del model sense iniciar inferència.
- `C:\Users\mnebo\Modelfile`: parteix de `hdnh2006/salamandra-2b-instruct:latest` amb `num_ctx 1024`, `num_thread 4`, `num_batch 128`, `temperature 0.3`, `repeat_penalty 1.15`, `num_predict 90`.
- `central/pyproject.toml`: ja inclou `httpx`, `jsonschema` i `emoji` (no calen noves dependències).

## Goals / Non-Goals

**Goals:**
- Versionar `central/Modelfile` i documentar-ne els paràmetres, la creació del model `catala`, la precedència del `SYSTEM` de `pipeline.py`, el tag `:latest` no fixat i la llicència.
- Ampliar `LocalOllama` de forma retrocompatible per acceptar `options` i `keep_alive` i exposar les mètriques del chunk final (`done: true`) d'Ollama.
- Afegir un runner CLI offline (`mina-central-benchmark`) amb dues pistes sobre prompts sintètics:
  1. Conversa en català (TTFT, TTFSS reutilitzant els helpers reals de `pipeline.py`, durades internes d'Ollama, heurístiques de veu).
  2. Sonda de capacitat d'accions futures del satèl·lit (`format` JSON schema i `tools` natius d'Ollama).
- Mantenir un punt d'extensió clar per afegir mesura opcional de Piper en el futur sense acoblar-lo al benchmark actual.

**Non-Goals:**
- No definir ni implementar el protocol/comportament d'accions a la pipeline de producció.
- No integrar ni executar Piper durant aquest benchmark (només deixar la frontera de disseny preparada).
- No modificar `satelit-mina/` ni netejar els canvis sense commitejar de `audio.py`/`whisper.py` (es farà en un canvi separat).
- No descarregar models automàticament ni permetre endpoints remots.

## Decisions

### 1. Precedència de `SYSTEM` prompt i `central/Modelfile`
- **Decisió:** mantenir `pipeline.py` com a única font de veritat del `SYSTEM` prompt en temps d'execució. `central/Modelfile` conserva els paràmetres base (`FROM`, `num_ctx`, `num_thread`, `num_batch`, `temperature`, `repeat_penalty`, `num_predict`) i un `SYSTEM` equivalent (incloent la prohibició de Markdown/emojis/emoticones) amb un comentari explícit indicant que només actua quan es consulta el model directament (p. ex. `ollama run catala`) i que `pipeline.py` el sobreescriu a `/api/chat`.
- **Alternativa descartada:** eliminar el missatge `system` de `pipeline.py` i dependre només del `Modelfile`. Descartada per decisió explícita (`pipeline.py` mana) i perquè facilita versionar i provar el prompt conjuntament amb la lògica de síntesi.

### 2. Mètriques d'Ollama i compatibilitat retroactiva a `ollama.py`
- **Decisió:** definir un dataclass congelat `OllamaStats` amb els camps opcionals del chunk `done: true` (`load_duration_ns`, `prompt_eval_count`, `prompt_eval_duration_ns`, `eval_count`, `eval_duration_ns`, `total_duration_ns`, `done_reason`). `LocalOllama.stream(...)` continua retornant `AsyncIterator[str]` per no trencar callers ni tests existents, i accepta un callback opcional `on_stats: Callable[[OllamaStats], None] | None = None` (o un mètode auxiliar `stream_raw(...)` per al benchmark que també llegeixi `tool_calls` i metadades de resposta).
- **Alternativa descartada:** canviar la signatura de retorn de `stream()` a un tipus envolcallat (`StreamEvent`). Més invasiu i trencaria tots els dobles de prova de `test_pipeline.py` i `test_ollama.py`.
- **Privacitat:** `VoicePipeline` passa un `on_stats` que només registra enters, floats i `done_reason` (mai text) associats a `interaction_id`.

### 3. Configuració d'Ollama al servei central (`service.py`)
- **Decisió:** afegir flags opcionals a `mina-central-voice`:
  - `--ollama-keep-alive`: string o enter (p. ex. `30m`, `0`, `-1`), validat com a no buit / enter si és numèric.
  - `--ollama-options`: camí a un fitxer JSON local amb un objecte d'opcions d'Ollama (`dict[str, object]`).
  - `MINA_OLLAMA_MODEL` continua seleccionant el nom del model per defecte (`catala`).
- **Per què fitxer JSON per a `--ollama-options`:** evita multiplicar 8–10 flags individuals a `service.py` i permet reutilitzar directament un preset guanyador del benchmark.
- **Validació estricta:** si el JSON no existeix, no és un objecte JSON, té claus no-string o valors no JSON-vàlids (o booleans inesperats en camps numèrics), el servei falla explícitament en arrencar.

### 4. Disseny del benchmark offline (`mina_central.benchmark`)
- **Entrada:**
  - `--prompts`: camí a JSON (per defecte `central/benchmarks/prompts.json`) amb seccions `conversation` i `actions` (incloent catàleg sintètic d'accions i esquemes JSON/tool definitions).
  - `--configs`: camí a JSON (exemple a `central/benchmarks/configs.example.json`) amb llista de configuracions: `name`, `model`, `think` (opcional), `keep_alive` (opcional), `options` (opcional), `system` (opcional; per defecte el `_SYSTEM` de `pipeline.py`).
  - `--track`: `conversation`, `actions-json`, `actions-tools` o `all` (per defecte `all`).
  - `--warmup`: enter >= 0 (per defecte `1`).
  - `--repeat`: enter >= 1 (per defecte `1`).
  - `--output`: camí opcional per desar l'informe JSON (i opcionalment Markdown resum si `--markdown-output` o mateixa extensió `.md`).
- **Seguretat / localitat:** usa sempre `http://127.0.0.1:11434` i `trust_env=False`; abans d'executar cada configuració comprova la presència del model a `GET /api/tags` (mateixa lògica que `preflight.py`, sense fer `pull`).
- **Reutilització real de la pipeline:** la pista `conversation` reutilitza directament `pipeline._ready_segment()` i `pipeline._without_emoticons()` (exposats o importats des de `pipeline.py`) perquè el càlcul de TTFSS reflecteixi exactament quan Piper començaria a sintetitzar.
- **Sonda d'accions futures:**
  - `actions-json`: envia `format` (JSON Schema d'objecte `{speech: string, actions: [{name: enum, arguments: object}]}`) i `stream: false` (o `true` per mesurar també temps total). Valida JSON + `jsonschema` (ja és dependència!) + comparació amb `expected_actions` (nom i subconjunt d'arguments esperats) + `false_positive` en prompts purament conversacionals.
  - `actions-tools`: envia `tools` natius d'Ollama i captura `message.tool_calls` (i errors HTTP 400 quan un model no suporta *tools*, registrant `status: "unsupported"` sense avortar tota la matriu).
  - Els casos d'exemple inclouen: encendre llums, ballar, assentir, posar emissora de ràdio, posar Manel a Spotify, pregunta pura (cap acció) i petició no suportada (cap acció).
- **Heurístiques de qualitat de conversa:** `truncated` (`done_reason == "length"`), `sentence_count`, `word_count`, `char_count`, `has_markdown_or_list` (regex per `*`, `` ` ``, `#`, `^- `, `^\d+\. `), `had_emoji_or_emoticon`, `empty_after_cleanup`.
- **Frontera futura per a Piper:** estructurar l'execució com `run_conversation_case(...) -> CaseResult` amb el camp opcional `first_pcm_ms: float | None = None` i un hook/protocol opcional de postprocessat de text/àudio (`SpeechTimer`), de manera que una futura opció `--with-tts` només hagi de connectar `CatalanSpeechSynthesis` sense canviar el format d'informe ni carregar Piper quan no s'utilitzi.

### 5. Documentació d'optimització
- Nou document `central/docs/optimitzacio-model.md` enllaçat des de `central/README.md`:
  - Taula de paràmetres del `Modelfile` (`num_ctx`, `num_thread`, `num_batch`, `temperature`, `repeat_penalty`, `num_predict`, i `keep_alive` via runtime/entorn).
  - Comanda `ollama create catala -f central/Modelfile`.
  - Avís sobre `hdnh2006/salamandra-2b-instruct:latest` (tag mutable sense digest fixat) i verificació de llicència / font oficial (BSC / Projecte Aina).
  - Precedència de `SYSTEM` (`pipeline.py` mana).
  - Guia d'ús de `mina-central-benchmark` per comparar models (`salamandra-2b-instruct`, `qwen3:1.7b`/`4b` amb `think: false`, `gemma3:1b`/`4b`, `qwen2.5:3b`, `llama3.2:3b`), tant en conversa com en la sonda d'accions futures, i com traslladar els resultats guanyadors al `Modelfile` o a `--ollama-options`.

## Risks / Trade-offs

- **Tags `:latest` no reproduïbles** → Documentar explícitament el risc a `central/Modelfile` i `central/docs/optimitzacio-model.md` i recomanar registrar `ollama list` / digest del model al costat de cada informe de benchmark.
- **Models que no suporten `tools` o `format` JSON schema a Ollama** → El runner ha de capturar errors HTTP/400 i sortides invàlides com a resultats registrats (`unsupported` / `invalid_json` / `schema_error`) en lloc de trencar tota l'execució.
- **`num_predict` curt pot truncar JSON estructurat a la pista d'accions** → Això és precisament un senyal útil del benchmark (`truncated=true`); es recomanarà provar valors diferenciats (p. ex. `90` vs `160`) a `configs.example.json`.
- **Variància de latència en CPU (thermal throttling / processos en segon pla)** → Suportar `--warmup` i `--repeat`, i agregar amb mediana i p95 en lloc de mitjana simple.
- **Mètriques absents en versions antigues d'Ollama o tests simulats** → Tots els camps d'`OllamaStats` són opcionals; si no venen al payload, simplement no s'informen sense llançar error.
- **Reutilització d'un `httpx.AsyncClient`:** es manté la creació per petició o client injectat via `transport` per no introduir gestió de tancament/cicle de vida extra en aquest canvi (l'overhead local a `127.0.0.1` és mínim enfront de la inferència CPU).
