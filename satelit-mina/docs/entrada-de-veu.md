# Veu amb Jabra i central

La Pi detecta «mina» i el final de veu localment i envia PCM a la central
Windows **només per Tailscale**, també si són a la mateixa Wi-Fi. La central
transcriu en català, consulta Ollama local i retorna àudio Piper; la Pi el
reprodueix al Jabra mentre continua detectant «mina». No hi ha fallback a
Whisper local ni enviament de transcripcions al socket de text.

> **Estat:** el flux està provat amb components simulats. Encara cal verificar
> físicament el Jabra, l'eco, la interrupció, la latència, els permisos de la
> interfície Tailscale i l'aïllament real de la xarxa abans d'utilitzar-lo.

## Requisits

- Central preparada segons la [guia de la central](../../central/README.md),
  amb el dispositiu Pi autoritzat individualment, les regles Tailscale i el
  tallafoc Windows verificats.
- Pi inscrita a la mateixa tailnet, Tailscale connectat i el compte de servei
  `mina` amb accés a Tailscale, a la interfície del túnel i al grup `audio`.
- Jabra SPEAK 510 USB visible com a entrada i sortida ALSA amb una coincidència
  única, `libportaudio2` i el model ONNX local de wake word «mina».
- Internet per instal·lar les dependències i els recursos d'openWakeWord.
  La transcripció, l'Ollama i el TTS no s'envien a proveïdors externs.

El bootstrap instal·la openWakeWord amb backend ONNX, WebRTC VAD, PortAudio i
WebSockets. No instal·la ni descarrega Whisper. Les instal·lacions anteriors
poden conservar paquets o models antics; no s'eliminen automàticament.
En Python 3.13 ARM64 el bootstrap instal·la openWakeWord sense la dependència
`tflite-runtime`, que el backend ONNX no utilitza.

## Configuració

Instal·la primer les versions actualitzades de la unitat i del bootstrap
root-owned, tal com indica el [procés de publicació](./proces-de-publicacio.md).
Amb la central ja en funcionament i autoritzada, executa a la Pi:

```sh
sudo python3 /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py \
  --wake-word-model /usr/local/lib/mina-deploy/models/mina.onnx \
  --central-host NOM_O_IP_TAILSCALE_DEL_PC \
  --central-port 8765 \
  --central-device-id ID_ESTABLE_TAILSCALE_DEL_PC
```

Opcionalment, `--audio-device` selecciona el nom del Jabra i
`--silence-seconds` configura el silenci final, entre 1 i 25 segons (3 per
defecte). L'administrador pot consultar l'identificador estable del PC amb
`tailscale whois --json IP_TAILSCALE_DEL_PC` i comprovar el camp `Node.StableID`.
No utilitzis un hostname o una IP com a substitut de l'identificador estable.

El bootstrap deshabilita primer el servei, instal·la les dependències i valida
el model. Executant-se com a `mina`, comprova l'entrada ALSA a 16 kHz i la
sortida a 48 kHz, i obre una connexió Tailscale autenticada a la central; si falla qualsevol
comprovació, informa de l'error i deixa el servei deshabilitat. Si tot és
correcte escriu `/etc/mina/voice-input.env` amb permisos `root:mina` i mode
`0640`, i habilita la unitat. Els desplegaments posteriors reutilitzen aquesta
configuració protegida; comprova-la abans de cada canvi d'endpoint o identitat.

La central envia àudio mono a 48 kHz; el satèl·lit el duplica als dos canals
quan el dispositiu admet estèreo. El Jabra provat reproduïa massa ràpid a
16 kHz tot i anunciar compatibilitat. Actualitza central i satèl·lit conjuntament.

La intervenció posterior a «mina» està limitada a 25 segons; si es perd àudio
durant la captura, s'informa de l'error i es cancel·la en lloc d'enviar una
intervenció truncada. Una nova detecció atura i descarta la resposta anterior.
Si el túnel cau o la central no està autoritzada, el servei informa del
problema i intenta reconnectar sense utilitzar la xarxa directa.

## Verificació i privacitat

Revisa `sudo systemctl status mina-voice-input.service` i el registre
`/var/log/mina/service.log`. El flux nou no hi ha d'escriure àudio,
transcripcions ni respostes. Els registres d'Ollama, Windows, altres eines i
versions anteriors tenen polítiques independents; revisa'ls per separat.
Qualsevol persona que pugui parlar amb Mina pot utilitzar la informació de
l'historial compartit.

Després de completar les comprovacions de xarxa, prova una conversa en català,
una interrupció amb «mina» mentre parla i els falsos positius d'eco. Mesura el
temps des del final de veu detectat fins al primer àudio reproduït. El registre
inclou `Voice response latency to first output`, calculat a partir del primer
buffer d'àudio i, quan PortAudio les facilita, les marques de temps de sortida.
És una estimació de la sortida al dispositiu, no una mesura acústica verificada;
cal contrastar-la amb el Jabra real i registrar el resultat sense contingut
privat. La central també informa de la durada de STT, fins al primer fragment
del model i fins al primer bloc TTS. Comprova també el comportament en
desconnectar Tailscale. Els tests simulats no substitueixen aquestes proves.

Per aturar el nou flux, executa `sudo systemctl disable --now
mina-voice-input.service`. Restaurar una versió anterior és una operació
administrativa explícita, no un fallback automàtic; aquella versió pot tornar a
usar Whisper local i conservar registres de text. La CLI de text és independent.
