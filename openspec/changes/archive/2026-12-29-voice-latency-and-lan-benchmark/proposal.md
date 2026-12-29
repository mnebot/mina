# Proposal

## Why

Les interaccions de veu poden trigar 30 segons o més a començar a respondre, però els logs actuals no correlacionen totes les fases d'una interacció. Abans d'optimitzar els models, cal identificar on s'acumula el retard i comprovar si una connexió LAN directa canvia significativament el temps.

## What Changes

- Afegir logs de latència correlacionats per interacció, sense registrar àudio, transcripcions ni respostes: des de la detecció de «mina» i el final de veu fins al primer àudio reproduït, amb durades de captura/enviament, STT, Ollama, Piper i reproducció.
- Reduir de 3 a 1 segon el silenci final local per defecte abans de tancar una intervenció, mantenint la configuració explícita entre 1 i 25 segons.
- Afegir un mode experimental explícit per provar WebSocket directe per LAN, sense Tailscale, xifrat ni autenticació. Només es podrà habilitar deliberadament en una xarxa de proves aïllada; no serà el mode normal ni un fallback automàtic.
- Comparar els temps del mode segur actual amb els de la prova LAN per determinar si el transport és un coll d'ampolla abans de canviar STT, Ollama o TTS.

## Capabilities

### New Capabilities

### Modified Capabilities

- `central-voice-conversation`: ampliar la mesura perquè les durades de cada fase i el temps fins al primer àudio es puguin correlacionar per interacció.
- `audio-and-voice-pipeline`: establir un segon de silenci final per defecte, mantenint el valor configurable.
- `satellite-secure-transport`: definir l'excepció de prova LAN directa, opt-in i aïllada, mantenint el transport autenticat per Tailscale com a mode normal.

## Impact

- `central/` i `satelit-mina/`: logs de fases, correlació d'interaccions i mesura del primer àudio.
- Listener central, transport del satèl·lit, configuració, proves i documentació per al mode LAN de banc de proves.
- L'experiment transmetrà àudio i ordres sense xifrat ni autenticació; qualsevol dispositiu amb accés a la LAN de prova podria observar o injectar trànsit. No s'hi han d'enviar dades sensibles.
