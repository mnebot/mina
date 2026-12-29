# Veu amb Jabra i central

La Pi detecta «mina» i el final de veu localment i, en el servei normal, envia
PCM a la central Windows **només per Tailscale**, també si són a la mateixa Wi-Fi. La central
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

La pantalla GC9A01 és opcional i està desactivada per defecte. Consulta la
[guia de pantalla](./pantalla-gc9a01.md) per al cablejat, l'activació, els
permisos i la desactivació. La integració completa encara requereix proves
físiques amb la veu i el Jabra.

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
`--silence-seconds` configura el silenci final, entre 1 i 25 segons
(1 segon per defecte). També es pot configurar amb `MINA_SILENCE_SECONDS`.
L'administrador pot consultar l'identificador estable del PC amb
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

## Benchmark LAN (només xarxa de proves aïllada)

Aquest mode no xifra ni autentica la connexió. Qualsevol equip de la
xarxa pot observar l'àudio o injectar missatges: no l'utilitzis amb dades
sensibles ni en una Wi-Fi compartida. Abans d'iniciar-lo, utilitza una xarxa
dedicada sense Internet ni altres dispositius, configura el tallafoc del PC
per acceptar el port només des de la IP privada de la Pi i verifica
independentment l'aïllament. La IP de bind no prova la topologia de xarxa.

Atura el servei Tailscale de la Pi sense deshabilitar-lo:

```sh
sudo systemctl stop mina-voice-input.service
```

Amb el central ja iniciat en mode LAN, executa el client a la Pi amb la IP
privada concreta del PC:

```sh
sudo -u mina /opt/mina/current/bin/mina-voice-input \
  --central-host 192.168.50.1
```

Amb `--central-host` i sense identitat de central configurada, la comanda
selecciona el mode LAN. El port per defecte és `8765` i el model és
`/opt/mina/models/mina.onnx`; `--central-port` i `--wake-word-model`, o bé
`MINA_CENTRAL_PORT` i `MINA_WAKE_WORD_MODEL_PATH`, permeten canviar-los.
Una identitat `MINA_CENTRAL_DEVICE_ID` configurada selecciona Tailscale;
per forçar un mode es pot indicar `--transport-mode tailscale` o
`--transport-mode lan-benchmark`. Sense `--central-host` explícit, el mode
per defecte continua sent Tailscale. El servei systemd selecciona Tailscale
explícitament.

El client rebutja hostnames, comodins, loopback i adreces fora de les xarxes
privades/ULA; no consulta Tailscale ni usa credencials en aquest mode. Per
tornar al transport segur, prem Ctrl+C, elimina la regla temporal del tallafoc,
atura el central LAN i executa `sudo systemctl start
mina-voice-input.service` a la Pi. El mode normal continuarà requerint
Tailscale i l'autorització individual; no hi ha fallback automàtic.

## Verificació i privacitat

Revisa `sudo systemctl status mina-voice-input.service` i el registre
`/var/log/mina/service.log`. El flux nou no hi ha d'escriure àudio,
transcripcions ni respostes. Els registres d'Ollama, Windows, altres eines i
versions anteriors tenen polítiques independents; revisa'ls per separat.
Les línies de logging de Python de la Pi inclouen la data i hora locals amb
mil·lisegons (`AAAA-MM-DD HH:MM:SS.mmm`); les biblioteques natives poden
utilitzar un altre format.
La central no utilitza historial de conversa; les dades de versions anteriors
no s'eliminen automàticament.

Després de completar les comprovacions de xarxa, prova una conversa en català,
una interrupció amb «mina» mentre parla i els falsos positius d'eco. Mesura el
temps des del final de veu detectat fins al primer àudio reproduït. El registre
escriu a `/var/log/mina/service.log`. Per veure les mesures recents de la Pi:

```sh
sudo grep -E 'Voice (wake detected|speech end|first audio)' \
  /var/log/mina/service.log | tail -n 30
```

Cada línia porta un `interaction_id`; utilitza'l per agrupar l'inici de wake,
el final de veu i el primer àudio reproduït. `Voice speech end` informa
`wake_to_speech_end`; `Voice first audio` informa
`end_of_speech_to_first_audio` i `wake_to_first_audio`, en segons. La mesura
del primer àudio correspon al primer buffer que arriba a la sortida ALSA i,
quan PortAudio ho permet, incorpora la seva marca de temps DAC. És una
estimació, no una mesura acústica verificada; contrasta-la amb el Jabra real.

Correlaciona el mateix `interaction_id` amb els logs de la central, que
informen de la recepció, STT, primer fragment d'Ollama, primer segment
sintetitzable i primer PCM de Piper. Els intervals es calculen amb rellotges
monotònics locals: no restis ni comparis marques de temps entre la Pi i la
central. Desa només els identificadors i les durades, no el contingut de
converses. Comprova també el comportament en desconnectar Tailscale. Els tests
simulats no substitueixen aquestes proves.

Per aturar el nou flux, executa `sudo systemctl disable --now
mina-voice-input.service`. Restaurar una versió anterior és una operació
administrativa explícita, no un fallback automàtic; aquella versió pot tornar a
usar Whisper local i conservar registres de text. La CLI de text és independent.
