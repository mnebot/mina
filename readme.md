# Mina

Repositori monorepo per als components de Mina.

## Components

- [Satel·lit Mina](satelit-mina/readme.md): aplicació actual per a la Raspberry Pi, amb codi, proves, desplegament i documentació.
- [Controlador central](central/README.md): servei de veu per a Windows.

La infraestructura compartida del repositori és a l'arrel: [GitHub Actions](.github/workflows/) i [OpenSpec](openspec/). Per a l'arquitectura i les instruccions del satèl·lit, consulta [satelit-mina/docs/](satelit-mina/docs/).

## Actualització manual del satèl·lit

Un `git pull` actualitza el repositori, però no el paquet instal·lat a
`/opt/mina/current`. Per instal·lar el codi local a la Pi després del pull:

```sh
cd ~/mina/satelit-mina

sudo systemctl stop mina-voice-input.service mina.service &&
sudo /opt/mina/current/bin/python -m pip install --no-deps --force-reinstall . &&
sudo install -o root -g root -m 0640 scripts/bootstrap_voice_input.py /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py &&
sudo install -o root -g root -m 0640 wakeword/mina.onnx /usr/local/lib/mina-deploy/models/mina.onnx &&
sudo python3 /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py \
  --wake-word-model /usr/local/lib/mina-deploy/models/mina.onnx &&
sudo systemctl start mina.service
```

La instal·lació pressuposa que les dependències de veu i el servei Tailscale
ja estan configurats, i que el bootstrap inicial ja ha creat la configuració
protegida a `/etc/mina/voice-input.env`. El bootstrap reutilitza aquesta
configuració, valida el Jabra i la connexió amb la central, i habilita i inicia
`mina-voice-input.service`. Si falla la instal·lació del paquet, els serveis
queden aturats; si falla el bootstrap, el servei de veu queda deshabilitat.
Revisa l'error abans de tornar-los a iniciar. Comprova l'executable i el servei:

```sh
/opt/mina/current/bin/mina-voice-input --help
sudo systemctl status mina-voice-input.service --no-pager
```

Per al desplegament habitual, utilitza el [procés de candidats](satelit-mina/docs/proces-de-publicacio.md).


### Ús normal amb Tailscale

Amb Tailscale connectat, la central autoritzada i la configuració de xarxa
verificada segons la [guia de la central](central/README.md#xarxa-i-arrencada):

1. Al PC Windows, des del directori `central`, amb Ollama en marxa i les
   variables dels models configurades a la sessió de PowerShell:

   ```powershell
   .\.venv\Scripts\mina-central-voice.exe
   ```

   Sense `--mode`, la central utilitza Tailscale: detecta la seva IPv4 i fa
   servir el port `8765` i `C:\mina\authorized-devices.json` per defecte.
   No conserva historial de conversa. Si Tailscale falla, no canvia
   automàticament a LAN. El programa no comprova el tallafoc ni la política
   de Tailscale.

2. A la Raspberry Pi, amb el servei ja configurat mitjançant el bootstrap:

   ```sh
   sudo systemctl start mina-voice-input.service
   ```

   El bootstrap ja habilita i inicia el servei; aquesta comanda el torna a
   arrencar si s'ha aturat. El servei utilitza la configuració Tailscale
   instal·lada. Consulta la [guia del satèl·lit](satelit-mina/docs/entrada-de-veu.md)
   per als requisits i la verificació.

### Prova LAN aïllada

Aquest mode **no xifra ni autentica** l'àudio. Fes-lo servir només en una xarxa
de proves aïllada i amb el tallafoc configurat tal com indiquen les guies de
[la central](central/README.md#benchmark-lan-només-xarxa-de-proves-aïllada) i
[la Pi](satelit-mina/docs/entrada-de-veu.md#benchmark-lan-només-xarxa-de-proves-aïllada).

1. Atura el servei normal de la Pi:

   ```sh
   sudo systemctl stop mina-voice-input.service
   ```

2. Atura la central normal i inicia la central LAN des del directori `central`
   de Windows, substituint la IP per la IP privada del PC:

   ```powershell
   .\.venv\Scripts\mina-central-voice.exe --mode lan-benchmark --address 192.168.50.1
   ```

3. A la Pi, indica la mateixa IP privada del PC:

   ```sh
   sudo -u mina /opt/mina/current/bin/mina-voice-input --central-host 192.168.50.1
   ```

   Sense una identitat de central configurada a l'entorn, aquesta comanda
   selecciona el mode LAN i utilitza el port `8765` i el model
   `/opt/mina/models/mina.onnx`. Si `MINA_CENTRAL_DEVICE_ID` està definida,
   selecciona Tailscale; per forçar la prova, afegeix `--transport-mode lan-benchmark`.

Per tornar a Tailscale, atura els dos processos LAN amb Ctrl+C, elimina la regla
temporal del tallafoc i torna a iniciar la central i el servei de la Pi.
