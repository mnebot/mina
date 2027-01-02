# Optimització del model Ollama i benchmarking

Aquesta guia documenta el [Modelfile](../Modelfile) versionat de la central
Mina, els seus paràmetres d'inferència i el procediment per comparar models i
configuracions localment amb `mina-central-benchmark` (inclosa una sonda de
capacitat per a futures accions del satèl·lit).

## Creació del model `catala`

Des de l'arrel del repositori, amb Ollama instal·lat i el model base ja
descarregat:

```powershell
ollama create catala -f central/Modelfile
```

Per comprovar el model i el seu digest/ID actual:

```powershell
ollama list
ollama show catala
```

> **Avís sobre tags mutables i llicència:** `hdnh2006/salamandra-2b-instruct:latest`
> és un tag mutable (no fixa digest) mantingut per la comunitat. Abans de
> distribuir una instal·lació, revisa la llicència i l'atribució del model
> original (Salamandra 2B Instruct, BSC / Projecte Aina) i anota el digest
> concret utilitzat a les proves.

## Precedència del `SYSTEM` prompt

En conversa real, `central/src/mina_central/pipeline.py` envia sempre el seu
propi missatge `{"role": "system", "content": ...}` a `/api/chat`. A Ollama,
aquest missatge **sobreescriu** la directiva `SYSTEM` del `Modelfile`.

La directiva `SYSTEM` de `central/Modelfile` es manté alineada amb la de
`pipeline.py` (català, 1–2 frases curtes, sense llistes, Markdown, emojis ni
emoticones) perquè també sigui coherent si proves el model directament amb
`ollama run catala`.

## Paràmetres del `Modelfile` i de temps d'execució

| Paràmetre | Valor base | Efecte i criteri d'ajust |
| --- | --- | --- |
| `num_ctx` | `1024` | Finestra de context (torn únic sense historial). `512` estalvia KV-cache en conversa pura; si en el futur s'injecten accions/eines al prompt, convé comparar `1024` vs `2048`. |
| `num_thread` | `4` | Fils de CPU per a generació. Pensat per als 4 nuclis físics d'un `i7-8550U`; convé comparar `2`, `3`, `4`, `6` i `8` perquè en CPU l'ample de banda de memòria sovint penalitza l'hyperthreading. |
| `num_batch` | `128` | Mida de lot per processar el prompt (*prefill*). Amb prompts curts de veu, valors baixos/mitjans (`64`, `128`, `256`) mantenen pressió baixa de memòria. |
| `temperature` | `0.3` | Determinisme i naturalitat. Per a benchmarks reproduïbles prova `0.0`; per a assistent domèstic sol anar bé entre `0.0` i `0.3`. |
| `repeat_penalty` | `1.15` | Evita bucles en models petits (2B). Vigila que valors alts no distorsionin articles o preposicions curtes del català; prova `1.0`, `1.05`, `1.10`, `1.15`. |
| `num_predict` | `90` | Límit màxim de tokens generats. Redueix latència màxima, però si una resposta acaba amb `done_reason="length"` s'ha tallat a mitges (crític també en JSON d'accions: compara `90` vs `128`/`160`). |
| `keep_alive` | *(no va al Modelfile)* | Configurat en temps d'execució amb `--ollama-keep-alive` (p. ex. `30m` o `-1`) o `OLLAMA_KEEP_ALIVE`. Evita que Ollama descarregui el model després de 5 minuts inactiu (càrrega en fred). |

## Execució de `mina-central-voice` amb opcions en calent

Sense reconstruir el model pots passar `keep_alive` i un fitxer JSON d'opcions
d'Ollama a `mina-central-voice`:

```powershell
.\.venv\Scripts\mina-central-voice.exe `
  --ollama-keep-alive 30m `
  --ollama-options .\benchmarks\winning-options.json
```

Els logs INFO de `mina-central-voice` registren les mètriques numèriques
d'Ollama (`load_duration_ms`, `prompt_eval_count`, `prompt_eval_duration_ms`,
`eval_count`, `eval_duration_ms`, `total_duration_ms`, `done_reason`)
associades a cada `interaction_id`, sense incloure transcripcions ni respostes.

## Benchmark offline de models i configuracions

El benchmark parla **únicament** amb Ollama local (`http://127.0.0.1:11434`),
no descarrega models automàticament (omet i informa dels que faltin a
`/api/tags`) i només utilitza prompts sintètics en català. No cal la Pi, ni
Whisper ni Piper.

Els fitxers d'exemple són:
- `central/benchmarks/prompts.json`: bateria fixa de prompts de conversa i
  casos de la sonda d'accions futures (llums, ballar, assentir, ràdio, Spotify,
  pregunta pura i acció no disponible).
- `central/benchmarks/configs.example.json`: exemple de matriu amb variants de
  paràmetres i candidats (`salamandra-2b-instruct`, `qwen3` amb `think: false`,
  `gemma3`, `qwen2.5`, etc.). Copia'l i adapta'l als models que tinguis
  instal·lats localment.

Execució des de `central/`:

```powershell
.\.venv\Scripts\mina-central-benchmark.exe `
  --prompts .\benchmarks\prompts.json `
  --configs .\benchmarks\configs.example.json `
  --track all `
  --warmup 1 `
  --repeat 3 `
  --output .\benchmarks\results.json `
  --markdown-output .\benchmarks\results.md
```

Tracks disponibles amb `--track`:
- `conversation`: només conversa en català.
- `actions-json`: sonda d'accions futures usant `format` (JSON Schema).
- `actions-tools`: sonda d'accions futures usant `tools` natius d'Ollama
  (els models incompatibles es marquen com a `unsupported` sense aturar la
  resta de configuracions).
- `all`: executa els tres tracks.

### Com interpretar els resultats

**Pista de conversa:**
- **TTFT (`ttft_ms`)**: temps fins al primer fragment de text retornat per
  Ollama (inclou càrrega en fred si no hi ha `warm-up` o `keep_alive`).
- **TTFSS (`ttfss_ms`)**: temps fins al primer segment sintetitzable passant
  exactament per les regles de segmentació i filtratge d'emoticones de
  `pipeline.py`. És el millor indicador del temps real fins que Piper pot
  començar a parlar.
- **`load_duration_ms` / `prompt_eval_duration_ms` / `eval_duration_ms`**:
  desglossament intern d'Ollama. Si `load_duration_ms` és alt en fred, ajusta
  `keep_alive`; si `prompt_eval_duration_ms` puja amb el catàleg d'accions,
  revisa `num_batch` i la mida del prompt.
- **`tokens_per_second` vs temps total**: no miris només `tok/s`; un model amb
  millor tokenitzador català (com Salamandra) necessita menys tokens per dir la
  mateixa frase.
- **Heurístiques de qualitat**:
  - `truncated`: `done_reason == "length"` (cal pujar `num_predict` o reforçar brevetat).
  - `has_markdown_or_list`: presència de `*`, `` ` ``, `#` o marcadors de llista.
  - `had_emoji_or_emoticon`: si va caldre netejar emojis/emoticones.
  - `empty_after_cleanup`: no queda text parlable.
  - `sentence_count` / `word_count`: verifica que es manté en 1–2 frases curtes.

**Sonda d'accions futures (només per triar model):**
- `schema_valid`: el JSON compleix l'esquema `{speech, actions}` (o crida
  nativa de `tool_calls`).
- `action_match`: l'acció esperada i els seus arguments coincideixen.
- `false_positive`: el model ha disparat una acció davant una pregunta pura o
  una petició fora de catàleg.
- `unsupported`: el model o la versió d'Ollama no admet `tools` natius.
- Revisa sempre les respostes crues de l'informe JSON/Markdown per valorar la
  naturalitat del català i l'absència de castellanismes.

### Traslladar la configuració guanyadora

1. Actualitza `central/Modelfile` amb els paràmetres guanyadors i executa
   `ollama create catala -f central/Modelfile` (anotant el digest exacte).
2. O bé passa `--ollama-options` i `--ollama-keep-alive` a `mina-central-voice`.
3. Valida en conversa real amb la Pi i el Jabra correlacionant els logs per
   `interaction_id`.

## Resultats inicials en local (31/12/2026)

Prova ràpida executada sobre els models locals disponibles (`ollama list`):

- `catala:latest` (`b45ce382ce5d`, 1.5 GB) — basat en `hdnh2006/salamandra-2b-instruct:latest` (`39227831dceb`)
- `llama3.2:3b` (`a80c4f17acd5`, 2.0 GB)
- `gemma3:4b` (`68ceab7e468a`, 3.4 GB)
- `qwen3:4b` (`359d7dd4bcda`, 2.5 GB, amb `think: false`)
- `qwen3.5:4b` (`d8b0f5e9760c`, 3.3 GB, amb `think: false`)

Subconjunt executat (`--track all --warmup 1 --repeat 1`): 3 prompts de conversa
(`conv-cel-blau`, `conv-llista-pluja`, `conv-castella-trampa`) i 4 casos
d'accions (`act-light-on`, `act-spotify`, `act-no-action-question`,
`act-no-action-unsupported`).

```text
Config                   Status       TTFT(ms)  TTFSS(ms)  Total(ms)  tok/s  Trunc  MD  ActJSON  ActTools
-----------------------  -----------  --------  ---------  ---------  -----  -----  --  -------  --------
catala-t4-p90            completed       328.0     1688.0     3453.0  11.63      0   0      1/4     unsup
llama3.2-3b-t4           completed       750.0     4797.0    13562.0   6.72      0   0      2/4       2/4
gemma3-4b-t4             completed      2297.0     6875.0     7906.0   5.07      0   0      1/4     unsup
qwen3-4b-nothink         completed      1125.0     3079.0    24782.0   5.41      3   0      0/4       2/4
qwen3.5-4b-nothink       completed      2890.0     7313.0     9531.0   5.08      0   0      1/4       4/4
```

**Conclusions inicials:**

- **Velocitat i fluïdesa de conversa:** `catala:latest` (Salamandra 2B) guanya
  de lluny en CPU (`11.63 tok/s`, `TTFSS 1688 ms`, `Total 3453 ms`), però no
  suporta `tools` natius, va respondre en castellà amb emojis a la trampa
  en castellà i va fer llista numerada (`1)`, `2)`, `3)`).
- **Capacitat futura d'accions (`actions-tools`):** **`qwen3.5:4b` amb
  `think: false` ha aconseguit `4/4`** sense falsos positius (`set_light`,
  `play_spotify`, pregunta pura -> cap acció, garatge no suportat -> cap
  acció) i bon català, però amb una latència en CPU força més alta
  (`TTFSS 7313 ms`, `5.08 tok/s`).
- **`qwen3:4b`:** tot i enviar `think: false`, ha bolcat raonament en anglès
  dins `content` i ha esgotat `num_predict` en `3/3` prompts de conversa i
  `4/4` de `tools`.
- **`gemma3:4b`:** bon català i sense `tools` natius (`unsup`); va inventar
  accions per al garatge en `actions-json`.
- **`llama3.2:3b`:** suporta `tools` (`2/4`, amb 2 falsos positius) però
  barreja castellà a les respostes en català.
- **Nota sobre `actions-json`:** l'esquema de prova usava `"arguments": {"type": "object"}`
  sense definir les claus esperades de cada acció, fet que explica que models
  com `qwen3.5:4b` i `gemma3:4b` retornin `artist` en lloc de `query` a
  `play_spotify`. Per a una comparativa justa de `actions-json` caldrà afegir
  esquemes d'arguments per acció (o prioritzar `actions-tools`).
- **Pendents:** repetir la prova amb `--prompts central/benchmarks/prompts.json`
  i `--repeat 3`, comparar `num_thread` (`2`/`3`/`4`/`6`) i `num_predict`
  (`90`/`128`/`160`), i validar en hardware real amb la Pi.
