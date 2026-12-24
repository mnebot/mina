# Versionat i publicació

La distribució de PyPI es diu `mina-voice-assistant`; el nom d'import Python continua sent `mina`.

## Preparar el cicle de versió

1. A la primera PR del pròxim cicle de publicació, actualitza `project.version` a `satelit-mina/pyproject.toml` amb la versió estable que es vol publicar, per exemple `0.1.2`.
2. No incrementis aquesta versió base per cada merge. Mantingues-la fins que la versió estable s'aprovi i es publiqui.
3. La CI valida cada PR i n'analitza el codi amb SonarCloud. Després d'una PR de la mateixa repo validada, la pipeline publica un prerelease únic per provar-lo a les Pi de prova. Després del merge, la CI de `master` genera un altre prerelease únic i el desplega als dispositius configurats. També es poden executar manualment `CI` o `Candidate and deploy` des de `master`; el candidat manual construeix el commit vigent de `master` i el desplega a les Pi de `MINA_TARGETS_JSON`. Per exemple, `0.1.2.dev42` identifica el run 42 del workflow `Candidate and deploy`.

Les PR de forks no publiquen candidats ni despleguen; l'anàlisi SonarCloud també s'omet perquè GitHub no concedeix permisos OIDC als workflows de forks. El workflow pot aparèixer a Actions amb els jobs privilegiats omesos. La primera PR que introdueix el workflow no el pot activar abans del merge: GitHub només permet que `workflow_run` escolti quan el workflow ja existeix a la branca per defecte. Després del merge, les PRs següents sí que poden executar el flux de candidat.

## Anàlisi de qualitat amb SonarCloud

La CI utilitza OIDC secretless per autenticar-se a SonarCloud; no cal desar cap token a GitHub. El projecte ha d'estar vinculat a `mnebot/mina` i l'organització SonarCloud ha de tenir activada l'anàlisi secretless per a GitHub Actions. SonarCloud determina automàticament l'abast de l'anàlisi; les sortides generades de `build/` i `dist/` queden excloses. Les proves generen `coverage.xml`, que SonarCloud importa durant l'anàlisi.

Els resultats es poden consultar al [projecte de Mina a SonarCloud](https://sonarcloud.io/project/overview?id=mnebot_mina). Cada GitHub Release estable enllaça l'anàlisi i el commit provat; les metadades publicades a PyPI també inclouen l'enllaç de qualitat.

## Reintents i prereleases

- Un reintent del mateix run torna a generar el mateix número de versió.
- Si la mateixa versió i el mateix wheel ja existeixen a PyPI, es pot reutilitzar l'artefacte verificat pel seu SHA-256; no es torna a pujar.
- Si la versió existeix amb contingut diferent, la pipeline falla. Les versions de PyPI no es poden sobreescriure.
- Durant el desplegament, si la versió encara no és instal·lable des de PyPI, el helper ho reintenta cada 15 segons durant un màxim de 2 minuts abans de fallar.
- Un prerelease concret es pot instal·lar així:

  ```sh
  python -m pip install --pre mina-voice-assistant==0.1.2.dev42
  ```

El workflow combinat de candidat i desplegament instal·la exactament el prerelease creat per aquell run, no `latest`.

## Configurar la publicació de prereleases

Abans del primer merge que hagi de publicar un candidat:

1. Confirma que `mina-voice-assistant` està sota el control del propietari correcte a PyPI. El nom de projecte de PyPI no queda reservat només per configurar un publicador.
2. A la configuració de Trusted Publishers del projecte PyPI, registra GitHub Actions amb:
   - Owner: `mnebot`
   - Repository: `mina`
   - Workflow: `candidate.yml`
   - Environment: buit (el workflow no utilitza un GitHub Environment).
3. Registra un segon Trusted Publisher amb el mateix owner i repositori, el workflow `stable.yml` i l'environment `pypi`. Aquest publicador només s'utilitza en la promoció manual d'un candidat que hagi passat la validació a totes les Pi.
4. Comprova que GitHub Actions està habilitat per al repositori i que el workflow `CI` és obligatori per als canvis a `master`. Els candidats només es publiquen després d'una CI correcta per a una PR de la mateixa repo o un `push` a `master`; les PRs de forks no tenen accés al flux privilegiat.
5. Mantén activada la protecció de `master`; els workflows recuperen i construeixen exactament el commit validat per `CI`.

La publicació utilitza OIDC (`id-token: write`) i PyPI Trusted Publishing. No cal crear ni emmagatzemar un token d'API de PyPI a GitHub Secrets. Els workflows consulten PyPI abans de pujar: un reintent només s'omet si el wheel publicat té el mateix SHA-256; si el contingut difereix, la publicació falla sense sobreescriure la versió.

## Configurar la creació de tags i GitHub Releases

El workflow estable utilitza una GitHub App per crear el tag i la GitHub Release amb un token d'instal·lació de curta durada:

1. Crea una GitHub App i concedeix-li només el permís de repositori `Contents: Read and write` (el permís `Metadata: read` és obligatori per defecte).
2. Instal·la l'App únicament al repositori `mnebot/mina` i genera una clau privada.
3. A **Settings → Environments → pypi**, desa l'App ID com a variable `RELEASE_APP_ID` i la clau privada PEM com a secret `RELEASE_APP_PRIVATE_KEY`.

El workflow limita el token d'instal·lació a `mnebot/mina` i l'utilitza només per crear el tag i el release. No desis la clau privada al repositori ni als logs.

## Configurar les Raspberry Pi

Desa aquestes dades com a secrets protegits del repositori GitHub; no les afegeixis al repositori ni als logs:

- `MINA_PR_TARGETS_JSON`: inventari separat, no buit, de les Pi de prova per als candidats de PR. Cada dispositiu té un `alias` únic en minúscules, `host` (nom DNS del tailnet o IP) i `user` (compte Linux no-root).
- `MINA_TARGETS_JSON`: inventari no buit dels dispositius de desplegament per als candidats de `master`, amb el mateix format:

  ```json
  {"devices":[{"alias":"pi-cuina","host":"mina-cuina.<tailnet>.ts.net","user":"mina-deploy"}]}
  ```

- `TS_OAUTH_CLIENT_ID` i `TS_OAUTH_SECRET`: credencials d'un client OAuth de Tailscale que connecta el runner amb `tag:ci`, tal com declara el workflow. Limita la política a aquesta etiqueta d'origen i a les etiquetes de les Pi; no habilitis accés general a dispositius o ports.

### Configuració inicial única a cada Pi

Abans del primer desplegament, prepara cada Raspberry Pi manualment com a administrador. Mantén separat el compte d'accés/desplegament `mina-deploy` del compte de servei systemd `mina`; no donis sudo general, no habilitis SSH com a root i no afegeixis `mina-deploy` al grup `mina`.

Els exemples que fan servir camins relatius s'executen des del directori `satelit-mina/` del checkout. Si ets a l'arrel del monorepo, executa `cd satelit-mina` abans d'aquests exemples.

1. Crea el compte Linux `mina-deploy` sense privilegis administratius, activa Tailscale SSH al dispositiu amb `sudo tailscale set --ssh` i assigna a la Pi una etiqueta de destinació, per exemple `tag:mina-pi`, des de la consola Tailscale.
2. Des del checkout del repositori a la Pi, executa una vegada com a administrador el bootstrap del servei existent:

   ```sh
   sudo bash scripts/install_systemd_service.sh mina-deploy
   ```

   Aquest pas crea el compte runtime `mina`, instal·la i habilita només `mina.service`, i instal·la `mina-voice-input.service` sense habilitar-la. Desa còpies root-owned de totes dues unitats a `/usr/local/lib/mina-deploy/systemd/`, el helper `bootstrap_voice_input.py` a `/usr/local/lib/mina-deploy/scripts/` i el model `wakeword/mina.onnx` a `/usr/local/lib/mina-deploy/models/mina.onnx`; també prepara `/opt/mina/versions`, els logs i l'enllaç CLI. Durant cada desplegament candidat, el bootstrap copia aquest model a `/opt/mina/models/mina.onnx` i el valida abans d'habilitar el servei de veu.
3. Instal·la el helper de desplegament com a fitxer root-owned i no modificable per `mina-deploy`:

   ```sh
   sudo install -d -o root -g root -m 0755 /usr/local/lib/mina-deploy/scripts
   sudo install -o root -g root -m 0750 scripts/deploy_remote.sh /usr/local/lib/mina-deploy/scripts/deploy_remote.sh
   sudo install -o root -g root -m 0640 scripts/pypi_install_retry.py /usr/local/lib/mina-deploy/scripts/pypi_install_retry.py
   sudo install -o root -g root -m 0640 scripts/bootstrap_voice_input.py /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py
   sudo ln -sfn /usr/local/lib/mina-deploy/scripts/deploy_remote.sh /usr/local/sbin/mina-deploy-candidate
   ```

   Actualitza manualment aquests fitxers root-owned quan canviïn els helpers.
   El helper és una còpia root-owned independent del checkout. Quan canviï `deploy_remote.sh`, torna a executar la comanda `sudo install ...` a cada Pi abans del següent desplegament.

   Per actualitzar una Pi existent, instal·la una vegada les versions revisades dels helpers i prepara les còpies root-owned de totes dues unitats:

   ```sh
   sudo install -o root -g root -m 0750 scripts/deploy_remote.sh /usr/local/lib/mina-deploy/scripts/deploy_remote.sh
   sudo install -o root -g root -m 0640 scripts/bootstrap_voice_input.py /usr/local/lib/mina-deploy/scripts/bootstrap_voice_input.py
   sudo install -d -o root -g root -m 0755 /usr/local/lib/mina-deploy/systemd
   sudo install -d -o root -g root -m 0755 /usr/local/lib/mina-deploy/models
   sudo install -o root -g root -m 0644 systemd/mina.service /usr/local/lib/mina-deploy/systemd/mina.service
   sudo install -o root -g root -m 0644 systemd/mina-voice-input.service /etc/systemd/system/mina-voice-input.service
   sudo install -o root -g root -m 0644 systemd/mina-voice-input.service /usr/local/lib/mina-deploy/systemd/mina-voice-input.service
   sudo install -o root -g root -m 0640 wakeword/mina.onnx /usr/local/lib/mina-deploy/models/mina.onnx
   sudo systemctl daemon-reload
   ```

   Des d'aleshores, cada desplegament sincronitza les dues unitats des de les còpies root-owned, prepara `/var/log/mina/output`, executa `systemctl daemon-reload` i reinicia `mina.service`. Tot seguit executa el bootstrap amb el model root-owned `/usr/local/lib/mina-deploy/models/mina.onnx`. El bootstrap reutilitza la configuració protegida de la central i comprova, com a `mina`, el Jabra i la connexió Tailscale autoritzada abans d'habilitar la veu. Si canvia qualsevol fitxer `systemd/*.service`, el helper de bootstrap o el model, actualitza les còpies root-owned abans del desplegament següent. Les unitats, el bootstrap i el model provenen de còpies confiables i no del wheel candidat.

   **Abans del primer desplegament d'aquesta versió**, prepara la central segons la seva [guia](../../central/README.md), atura explícitament la veu anterior amb `sudo systemctl disable --now mina-voice-input.service` i crea `/etc/mina/voice-input.env` amb propietari `root:mina` i mode `0640`. Amb `sudoedit`, afegeix-hi els valors reals:

   ```text
   MINA_CENTRAL_HOST="NOM_O_IP_TAILSCALE_DEL_PC"
   MINA_CENTRAL_PORT="8765"
   MINA_CENTRAL_DEVICE_ID="ID_ESTABLE_TAILSCALE_DEL_PC"
   ```

   L'instal·lador inicial crea el grup `mina`. Prepara el directori amb `sudo install -d -o root -g mina -m 0750 /etc/mina` i fixa els permisos amb `sudo chown root:mina /etc/mina/voice-input.env` i `sudo chmod 0640 /etc/mina/voice-input.env`. El desplegament falla i deixa la veu deshabilitada si falta la configuració o la central no és accessible i autoritzada. Després de desplegar el candidat, es pot repetir el bootstrap manualment com descriu la [guia de veu](./entrada-de-veu.md).
4. Crea la regla sudoers amb `sudo visudo -f /etc/sudoers.d/mina-deploy`:

   ```sudoers
   mina-deploy ALL=(root) NOPASSWD: /usr/local/sbin/mina-deploy-candidate *
   ```

   Després valida-la i fixa'n els permisos:

   ```sh
   sudo chmod 0440 /etc/sudoers.d/mina-deploy
   sudo visudo -cf /etc/sudoers.d/mina-deploy
   sudo -l -U mina-deploy
   ```

   L'única ordre sudo autoritzada és aquest helper. El helper només accepta un argument amb format de versió candidata; no hi ha sudo general ni accés SSH com a root.
5. A la política Tailscale, limita tant l'accés SSH com els dispositius destinació. Per exemple, adapta aquest fragment a les etiquetes reals de les Pi:

   ```json
   {
     "ssh": [
       {
         "action": "accept",
         "src": ["tag:ci"],
         "dst": ["tag:mina-pi"],
         "users": ["mina-deploy"]
       }
     ]
   }
   ```

   El `src` ha de ser `tag:ci` (no `tag:github-actions`); el `dst` només ha d'incloure les Pi de desplegament i `users` només `mina-deploy`. Assigna `tag:mina-pi` exclusivament a les Pi destinació. No substitueixis aquesta regla per accés a `*`, a tots els dispositius o a tots els ports.

En cada desplegament, el workflow selecciona `MINA_PR_TARGETS_JSON` per a una PR i `MINA_TARGETS_JSON` per a un push o una execució manual a `master`. Tots els inventaris han d'identificar l'usuari `mina-deploy`. El helper root-owned comprova que existeixin el compte i `mina.service`, que la unitat executi com a `mina:mina` des de `/opt/mina/current` i que els directoris de desplegament siguin vàlids; si falta un prerequisit, falla amb un error clar en lloc d'instal·lar o configurar el servei.

El helper crea `/opt/mina/versions/mina` només si el venv encara no existeix; si ja hi és, el reutilitza i no el recrea. Instal·la `mina-voice-assistant==<versió candidata>` des de PyPI, reintentant cada 15 segons durant un màxim de 2 minuts. Després sincronitza les dues unitats des de les còpies root-owned, prepara el directori dels logs de sortida i executa `systemctl daemon-reload` abans de reiniciar `mina.service`. A continuació, el bootstrap copia i valida el model root-owned del repositori, instal·la les dependències i només habilita `mina-voice-input.service` després de validar la central. Si falla la instal·lació del candidat o el bootstrap, el desplegament s'atura amb error; si la instal·lació del candidat falla, no canvia l'enllaç ni reinicia els serveis. El helper no crea comptes a cada run. Cada Pi necessita accés sortint HTTPS a PyPI i als recursos d'openWakeWord durant el bootstrap. Els logs són a `/var/log/mina/deploy.log` i `/var/log/mina/service.log`.

Les respostes de la CLI de text i del Core antic també s'escriuen a `/var/log/mina/output/mina.log`. La unitat systemd configura `MINA_OUTPUT_LOG_PATH` i l'instal·lador crea `/var/log/mina/output` com a `mina:mina` amb mode `0750`; això permet la rotació sense fer escrivible per `mina` el directori pare. El log de respostes és UTF-8, rotat als 5 MiB amb tres còpies, i els fitxers nous tenen mode `0600`. L'`stdout` del servei continua a `/var/log/mina/service.log`. El nou flux de veu central no utilitza aquest log, però les dades anteriors no s'eliminen automàticament. En execucions fora de systemd, el valor per defecte és `logs/mina.log`; es pot canviar amb `MINA_OUTPUT_LOG_PATH`.

El workflow valida l'inventari abans de connectar-se; un inventari absent, buit o invàlid falla sense iniciar cap connexió. La connexió usa Tailscale SSH i no necessita cap clau SSH privada ni `known_hosts` a GitHub Secrets. Els artefactes públics només identifiquen dispositius pel seu àlies, mai pel nom DNS ni per l'adreça real. Protegeix `master` i limita qui pot executar workflows perquè els secrets només s'utilitzin amb codi revisat.

## Promoció estable

Un candidat desplegat des d'una PR només valida el canvi en les Pi de prova i no es pot promocionar a stable. Després del merge, el workflow publica un nou candidat de `master` i el desplega a tots els dispositius de `MINA_TARGETS_JSON`. Quan aquests dispositius l'hagin validat, inicia manualment la pipeline de promoció per al commit provat. Aquesta publica la versió estable base (per exemple `0.1.2`), afegeix a la descripció de PyPI un enllaç a la GitHub Release del tag `v0.1.2` i crea un tag anotat i una GitHub Release amb les notes de canvis generades respecte del tag anterior.

Per iniciar la promoció, executa manualment `Promote stable release` a la branca `master` i indica l'ID del run de `Candidate and deploy` corresponent al candidat de `master`. Només és elegible un candidat originat en un `push` a `master`; un candidat creat per `workflow_dispatch` no és elegible, encara que desplegui amb èxit. El workflow rebutja candidats de PR, candidats manuals, runs fallits/desconeguts o sense un resultat de desplegament exitós per a tots els dispositius. La creació del tag només publica la release estable; no inicia un altre desplegament a les Pi.

Instal·lació d'una versió estable concreta:

```sh
python -m pip install mina-voice-assistant==0.1.2
```

Després de la promoció, la primera PR del cicle següent incrementa la versió base de `satelit-mina/pyproject.toml` una vegada més.
