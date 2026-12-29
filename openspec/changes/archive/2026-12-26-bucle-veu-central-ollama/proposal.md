# Proposal

## Why

El satèl·lit actual transcriu localment, però no proporciona una conversa de veu completa i Whisper encara no s'ha validat a la Raspberry Pi 3. Cal traslladar el processament de veu al PC Windows on ja funciona Ollama, mantenint la seguretat i la privacitat des del primer increment.

## What Changes

- **BREAKING**: substituir el servei de transcripció local de la Pi per un satèl·lit que detecta «mina» i intercanvia àudio amb el controlador central; no hi haurà retorn automàtic al mode local.
- Incorporar el servei central Windows amb STT en català, Ollama local amb el model `catala` i TTS Piper amb la veu catalana Ona.
- Enviar àudio durant la intervenció, transcriure-la quan acaba i reproduir la resposta progressivament al Jabra; permetre la interrupció amb «mina».
- Utilitzar exclusivament el túnel xifrat de Tailscale per a la connexió WebSocket, també a la mateixa Wi-Fi, i autoritzar individualment els dispositius sense gestionar certificats de l'aplicació.
- Conservar l'historial compartit xifrat al PC fins que l'usuari l'esborri, limitar el context enviat al model i permetre una còpia de recuperació xifrada amb frase secreta.
- Evitar que el nou flux persisteixi àudio o registri transcripcions, respostes o secrets; documentar les limitacions i les configuracions dels components externs.
- Mesurar la latència i validar la interacció física amb el Jabra, sense establir un llindar obligatori en aquest increment.
- Excloure el registre de capacitats i l'execució d'accions sobre dispositius.

## Capabilities

### New Capabilities

- `central-voice-conversation`: processament central de conversa en català, resposta progressiva i cancel·lació.
- `satellite-secure-transport`: canal autenticat i xifrat entre satèl·lit i central, i gestió de les credencials.
- `conversation-history-privacy`: historial persistent xifrat, eliminació, recuperació i privacitat operativa.

### Modified Capabilities

- `audio-and-voice-pipeline`: substituir el camí de transcripció i resposta actual pel bucle remot bidireccional amb interrupció.
- `catalan-audio-transcription`: canviar l'STT local i el lliurament al socket Unix pel reconeixement central i actualitzar la configuració del servei de veu.

## Impact

- `satelit-mina/`: captura i reproducció del Jabra, wake word, transport, configuració, bootstrap, unitat de servei, proves i documentació.
- `central/`: nou servei Windows, integració amb faster-whisper, Ollama i Piper, gestió de sessions, claus i historial.
- Configuració de Tailscale, autorització dels dispositius, restriccions de xarxa i còpies de recuperació; no s'exposa el servei a Internet.
- Les garanties del nou flux no eliminen automàticament els logs antics ni substitueixen la configuració de privacitat d'Ollama i Windows.
