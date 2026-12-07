# Entrada de veu amb Jabra

L'entrada de veu de Mina utilitza el micròfon del Jabra SPEAK 510 a través d'ALSA. No selecciona un altre micròfon si el Jabra no és disponible o si la coincidència del nom és ambigua.

## Requisits d'àudio

- Connecta el Jabra SPEAK 510 per USB abans d'iniciar la captura.
- El sistema Linux ha de tenir ALSA i PortAudio amb suport per a l'API host ALSA, i el compte de servei ha de poder accedir al dispositiu d'àudio.
- Instal·la les dependències opcionals de veu:

  ```sh
  python -m pip install 'mina-voice-assistant[voice]'
  ```

- `AlsaAudioDeviceBackend` només considera entrades publicades per ALSA. `JabraAudioCapture` selecciona el dispositiu que coincideix amb `Jabra SPEAK 510`; si no el troba, no pot obrir-lo o hi ha més d'una coincidència, informa un `AudioDeviceError` i no fa fallback.
- La captura és PCM mono, 16 kHz i 16 bits. El compte del servei ha de tenir els permisos d'àudio necessaris al sistema.

## Model local de wake word

La detecció és local i requereix un model ONNX compatible amb openWakeWord, entrenat per reconèixer exactament la paraula `mina`. El model s'ha de proporcionar explícitament a `OpenWakeWordDetector`; Mina no inclou ni descarrega un model alternatiu i no substitueix `mina` per cap wake word integrada.

Si el fitxer del model no existeix, l'adaptador genera un `VoiceAdapterError` amb la ruta esperada. Si falten les dependències d'openWakeWord, el missatge indica que cal instal·lar l'extra `voice`. No iniciïs el servei de veu fins que hi hagi un model local compatible.

Després de detectar `mina`, el bloc d'àudio que contenia la wake word no s'envia a reconeixement. Es captura un utterance nou; la captura acaba després de 2 segons de silenci (RMS de fins a 500) o quan arriba als 25 segons. El silenci final es retalla. Si no hi ha veu després de l'activació, no es produeix cap utterance per transcriure.

## Configurar i habilitar el servei

`mina-voice-input.service` s'instal·la com a unitat opcional, però el bootstrap no l'habilita. Abans d'engegar-la, cal instal·lar l'extra `voice` al mateix prerelease que ja executa Mina:

```sh
version=$(/opt/mina/current/bin/python -c 'from importlib.metadata import version; print(version("mina-voice-assistant"))')
sudo /opt/mina/current/bin/python -m pip install --pre "mina-voice-assistant[voice]==${version}"
```

Desa el model en una ubicació llegible pel compte `mina`:

```sh
sudo install -d -o root -g mina -m 0750 /opt/mina/models
sudo install -o root -g mina -m 0640 /path/to/compatible-mina-model.onnx /opt/mina/models/mina.onnx
```

Crea `/etc/mina/voice-input.env` com a administrador:

```sh
sudo install -d -o root -g root -m 0750 /etc/mina
sudoedit /etc/mina/voice-input.env
```

Configura-hi el model i l'adreça del servei Wyoming. El nom del dispositiu, el port Wyoming i el socket Mina són opcionals i mostren els valors per defecte:

```ini
MINA_WAKE_WORD_MODEL_PATH=/opt/mina/models/mina.onnx
MINA_WYOMING_HOST=wyoming.example.local
MINA_AUDIO_DEVICE_NAME="Jabra SPEAK 510"
MINA_WYOMING_PORT=10300
MINA_SOCKET_PATH=/run/mina/mina.sock
```

El compte `mina` necessita accés al dispositiu ALSA; la unitat afegeix el grup suplementari `audio`. Un cop el model, les dependències, el dispositiu i l'endpoint Wyoming estiguin preparats, habilita el companion:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now mina-voice-input.service
```

La unitat depèn de `mina.service`, però no l'habilita durant el bootstrap. Per verificar el flux, comprova que `mina-voice-input.service` estigui actiu, parla dient «mina» i després una ordre en català, i consulta:

```sh
sudo tail -f /var/log/mina/service.log
```

`INFO Processed text request` confirma que el servei Mina ha rebut i processat la transcripció. El registre del servei de veu comparteix aquest fitxer i mostra errors operatius; no s'hi desen ni l'àudio ni el text transcrit.

## Comprovació d'acceptació en una Raspberry Pi

Fes aquesta prova amb el Jabra connectat, el servei Wyoming disponible i el model configurat:

1. Confirma que el servei de text està actiu i que el sistema veu el Jabra:

   ```sh
   sudo systemctl is-active mina.service
   arecord -l
   ```

2. En un terminal, observa el registre:

   ```sh
   sudo tail -n 0 -F /var/log/mina/service.log
   ```

3. Digues una frase sense la paraula «mina» i comprova que no apareix una nova línia `Processed text request`.
4. Digues «mina», fes una pausa breu i pronuncia una ordre de prova en català. Ha d'aparèixer una línia `Processed text request`; la sortida del Core, si es configura, es desa a `/var/log/mina/output/mina.log`.
5. Comprova que no hi ha reproducció de veu al Jabra: aquest procés només transcriu i envia text al servei Mina.

Si no apareix la línia de processament, revisa `sudo systemctl status mina-voice-input.service` i el registre per trobar errors del model, ALSA, Wyoming o del socket. Aquesta comprovació física s'ha d'executar a la Pi; les proves automatitzades amb adaptadors falsos no validen el maquinari ni el model real.
