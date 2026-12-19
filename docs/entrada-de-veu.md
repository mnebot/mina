# Entrada de veu amb Jabra

L'entrada de veu de Mina captura el Jabra SPEAK 510 per ALSA, detecta localment la paraula `mina`, transcriu amb Whisper local i detecció automàtica d'idioma i envia el text al servei Mina pel socket Unix. No necessita Wyoming i no reprodueix la resposta del Core.

## Requisits

- Raspberry Pi amb ALSA, el grup `audio` i el paquet de sistema `libportaudio2`. El bootstrap instal·la PortAudio i les dependències Python.
- Jabra SPEAK 510 connectat per USB. El nom del dispositiu és configurable; no se selecciona cap altre micròfon si no hi ha una coincidència única.
- El servei `mina.service` desplegat i actiu, i la unitat `mina-voice-input.service` instal·lada per `scripts/install_systemd_service.sh`.
- Un fitxer ONNX compatible, entrenat per detectar exactament la paraula `mina`. Cal proporcionar aquest model; el bootstrap no l'entrena ni el substitueix per un altre.
- Accés a Internet durant el bootstrap per descarregar el model Whisper i els recursos ONNX de preprocessament d'openWakeWord.

Els desplegaments de candidat instal·len i habiliten també el servei de veu. L'instal·lador inicial copia `wakeword/mina.onnx` a `/usr/local/lib/mina-deploy/models/mina.onnx`; en cada desplegament, el bootstrap el copia a `/opt/mina/models/mina.onnx` i el valida abans d'habilitar el servei.

> **Limitació del maquinari:** la inferència anterior de `onnx-community/whisper-small` va ser aturada pel kernel per manca de memòria en una Raspberry Pi 3 Model B amb 1 GB de RAM. El nou backend `faster-whisper` amb `tiny` i int8 encara s'ha de validar físicament en aquesta Pi; no es garanteixen la memòria disponible, la latència ni la qualitat de transcripció.

## Model i dependències

El bootstrap instal·la faster-whisper, WebRTC VAD, PortAudio i les dependències ONNX d'openWakeWord. Descarrega els fitxers CTranslate2 de `Systran/faster-whisper-tiny` a `/opt/mina/models/huggingface` i deixa la memòria cau sota `mina:mina`. El bootstrap configura `HF_HOME` al mateix camí de la memòria cau Whisper a `/etc/mina/voice-input.env`; la unitat permet l'escriptura sota `/opt/mina/models`. La inferència carrega el model només des de la memòria cau local, amb CPU, int8 i detecció automàtica d'idioma. Els models ONNX del backend anterior no són compatibles amb faster-whisper.

En Python 3.13 ARM64, no instal·lis l'extra complet `mina-voice-assistant[voice]`: openWakeWord declara `tflite-runtime`, que no té una distribució compatible per a aquesta plataforma. Mina utilitza el backend ONNX; el bootstrap instal·la openWakeWord sense aquesta dependència no utilitzada i instal·la explícitament les seves dependències ONNX.

El model de wake word és `wakeword/mina.onnx` al repositori. L'instal·lador el desa com a còpia root-owned a `/usr/local/lib/mina-deploy/models/mina.onnx`; el bootstrap el copia després a `/opt/mina/models/mina.onnx`, llegible pel compte `mina`. Si falta o no es pot carregar, el bootstrap retorna un error i no habilita el servei. Si es canvia el model al repositori, actualitza la còpia root-owned a cada Pi abans del desplegament següent.

## Configurar i habilitar el servei

El desplegament candidat executa el bootstrap automàticament amb el model `/usr/local/lib/mina-deploy/models/mina.onnx`. Per configurar o recuperar el servei manualment, executa el bootstrap com a root després de desplegar una versió de Mina i indica el camí del model local:

```sh
sudo python3 /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py \
  --wake-word-model /path/to/compatible-mina-model.onnx
```

En actualitzar des del backend ONNX anterior, instal·la primer la nova còpia root-owned de `scripts/bootstrap_voice_input.py` a la Pi, tal com indica el [procés de publicació](./proces-de-publicacio.md). El següent desplegament descarregarà el model CTranslate2 i habilitarà el servei; supervisa'n la memòria perquè encara no s'ha validat a la Pi 3.

El bootstrap deshabilita primer el servei de veu, comprova que Mina estigui desplegat i actiu, instal·la les dependències, descarrega i comprova els fitxers de Whisper, copia i valida el model de wake word, escriu la configuració i finalment executa `systemctl enable --now mina-voice-input.service`. Si falta qualsevol prerequisit o falla una descàrrega/validació, no continua ni habilita el servei; si `systemctl` no el pot deshabilitar, el bootstrap informa l'error i s'atura. Es pot tornar a executar després de corregir el problema.

Els valors per defecte són:

| Variable | Valor |
| --- | --- |
| `MINA_AUDIO_DEVICE_NAME` | `Jabra SPEAK 510` |
| `MINA_WAKE_WORD_MODEL_PATH` | `/opt/mina/models/mina.onnx` |
| `MINA_WHISPER_MODEL_ID` | `Systran/faster-whisper-tiny` |
| `MINA_WHISPER_MODEL_CACHE` | `/opt/mina/models/huggingface` |
| `HF_HOME` | Mateix valor que `MINA_WHISPER_MODEL_CACHE` |
| `MINA_SOCKET_PATH` | `/run/mina/mina.sock` |

Es poden configurar el nom del dispositiu, l'identificador de Whisper, la memòria cau i el socket mitjançant les variables d'entorn o les opcions `--audio-device`, `--whisper-model-id`, `--whisper-cache` i `--socket-path`. El fitxer font del wake word s'indica amb `--wake-word-model` o `MINA_WAKE_WORD_MODEL_SOURCE`; el camí instal·lat del model és fix. La memòria cau ha de quedar sota `/opt/mina/models` i el socket sota `/run/mina`, que són les ubicacions accessibles per la unitat. El bootstrap escriu aquests valors i `HF_HOME` (igual a la memòria cau configurada) a `/etc/mina/voice-input.env`, amb permisos `root:mina` i mode `0640`.

Per exemple, per seleccionar un nom de dispositiu diferent:

```sh
sudo python3 /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py \
  --wake-word-model /path/to/compatible-mina-model.onnx \
  --audio-device "Jabra SPEAK 510"
```

La unitat afegeix el grup suplementari `audio`. La captura és PCM mono, 16 kHz i 16 bits. La lectura d'ALSA funciona contínuament en un fil separat amb latència alta i una cua acotada; si la cua s'omple, es descarten els blocs més antics per mantenir l'àudio recent. Un overflow d'entrada recuperable es registra com a avís i no atura el servei. Després de detectar `mina`, descarta el bloc que contenia la wake word i captura un utterance nou amb WebRTC VAD; s'atura després de 3 segons sense veu o als 25 segons, i retalla el silenci final. La detecció d'idioma automàtica pot ser poc fiable amb frases curtes.

## Verificar la transcripció local

Connecta el Jabra i comprova els serveis i el dispositiu:

```sh
sudo systemctl is-active mina.service
sudo systemctl is-active mina-voice-input.service
arecord -l
```

Observa el registre:

```sh
sudo tail -n 0 -F /var/log/mina/service.log
```

Digues una frase sense «mina» i comprova que no apareix una nova línia `Processed text request`. Després digues «mina», fes una pausa breu i pronuncia una ordre de prova en català. La línia `INFO Processed text request` confirma que el text transcrit ha arribat al servei Mina. Revisa `sudo systemctl status mina-voice-input.service` i el registre si hi ha errors d'ALSA, del model o del socket. No cal configurar cap endpoint Wyoming.

Per detectar manca de memòria durant la prova, consulta `free -h` i `sudo journalctl -k -b --no-pager | grep -Ei 'out of memory|oom|killed process'`. Si el kernel mata el procés repetidament, atura el servei amb `sudo systemctl stop mina-voice-input.service`.

Aquest procés només envia text al servei Mina; no instancia un segon Core, no executa TTS ni reprodueix àudio. La prova física amb el Jabra i el maquinari objectiu és necessària: les proves automatitzades amb adaptadors falsos no validen el micròfon ni la capacitat de memòria del dispositiu.
