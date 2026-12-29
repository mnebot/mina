# Controlador central

La central Windows ofereix un servei de veu amb Whisper local, Ollama local i
Piper, i emmagatzema l'historial compartit xifrat. El flux s'ha provat amb
components simulats; les proves físiques i les restriccions reals de xarxa
encara estan pendents.

**No habiliteu el servei abans de configurar i verificar les restriccions de
xarxa.** Una IP i identitat Tailscale no demostren per si soles que el trànsit
hagi entrat pel túnel. Tailscale és obligatori també entre dispositius de la
mateixa Wi-Fi.

## Autorització de dispositius

El servei rep la ruta d'un fitxer JSON local amb els
identificadors estables dels dispositius autoritzats, per exemple:

```json
["id-estable-satelit-1", "id-estable-satelit-2"]
```

Són identificadors de dispositiu de Tailscale, no noms d'usuari ni hostnames.
Una persona administradora pot consultar `Node.StableID` a la sortida de
`tailscale whois --json IP_TAILSCALE_DEL_DISPOSITIU`, i ha de restringir els permisos del
fitxer al compte del servei i als administradors. Una llista buida (`[]`)
denega tots els dispositius.

El listener recarrega la llista periòdicament i desconnecta les sessions dels
dispositius retirats; també torna a verificar les identitats amb Tailscale.
Substituïu el fitxer de manera atòmica per evitar lectures parcials. Si falta o
és invàlid, el listener s'atura i tanca les connexions. Les comprovacions s'han
provat en simulació: encara cal validar el tallafoc i l'aïllament reals.

## Historial

El component d'historial xifra els torns i protegeix la clau amb DPAPI del
compte Windows que executa el servei de veu.
Executeu les operacions amb el mateix compte del servei i restringiu
l'accés al directori a aquest compte i als administradors. El context serà
compartit: qualsevol persona amb accés a Mina pot obtenir informació de
converses anteriors. El xifrat no protegeix el text mentre el servei l'utilitza
ni substitueix els permisos del sistema. Les polítiques de registre i retenció
d'Ollama, Windows, altres eines i versions anteriors són independents: cal
revisar i, si escau, netejar els seus registres per separat.

Després d'instal·lar les dependències, des d'una consola del compte del servei:

```powershell
.\.venv\Scripts\mina-central-history.exe --history C:\mina\history.enc export D:\mina-backup.enc
.\.venv\Scripts\mina-central-history.exe --history C:\mina\history.enc restore D:\mina-backup.enc
.\.venv\Scripts\mina-central-history.exe --history C:\mina\history.enc erase
```

La frase de recuperació s'introdueix de manera oculta, no com a argument. Useu
una frase llarga i deseu-la separadament de la còpia, fora del PC. La restauració
verifica la còpia abans de substituir l'historial i protegeix la clau per al
compte actual. Perdre la frase juntament amb l'accés al compte o a la clau pot
fer l'historial irrecuperable. L'esborrament afecta l'historial actiu; cal
eliminar separadament les còpies externes i no garanteix esborrament forense
del disc ni de les seves còpies.

## Preparació

Amb Python 3.12 de 64 bits, des d'aquest directori:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . -r requirements-dev.txt
```

Per analitzar el codi de la central a VS Code, seleccioneu l'intèrpret de
`central\.venv`; les dependències de l'intèrpret global poden ser diferents.

Cal tenir Tailscale connectat i Ollama al mateix PC, escoltant a
`127.0.0.1:11434`, amb el model `catala` instal·lat. Prepareu també un model
local de faster-whisper en format CTranslate2 amb `model.bin`, `config.json` i
`tokenizer.json`, i la veu Piper `ca_ES-upc_ona-medium` amb el fitxer `.onnx`
i el corresponent `.onnx.json`. El model Whisper `tiny` és un punt de partida,
no una garantia de qualitat. Les descàrregues i l'acceptació de les seves
llicències són tasques de l'administrador; aquesta comprovació no baixa models.
Per exemple, descarregueu els fitxers del
[model faster-whisper-tiny](https://huggingface.co/Systran/faster-whisper-tiny/tree/main)
a un directori local i els dos fitxers de
[la veu Ona medium](https://huggingface.co/rhasspy/piper-voices/tree/main/ca/ca_ES/upc_ona/medium)
al mateix directori, conservant els noms originals.

Alternativament, reviseu les llicències i executeu des d'aquest directori el
script següent. Descarrega versions concretes dels dos models a `C:\models` i
configura les variables per a la sessió actual de PowerShell. No comprova ni
sobreescriu fitxers existents; verifiqueu-los abans de reutilitzar-los.

```powershell
.\download-models.ps1
.\.venv\Scripts\mina-central-check.exe
```

En la sessió de PowerShell que executa la comprovació, indiqueu els camins reals:

```powershell
$env:MINA_STT_MODEL_DIR = 'C:\models\whisper'
$env:MINA_PIPER_MODEL = 'C:\models\ca_ES-upc_ona-medium.onnx'
.\.venv\Scripts\mina-central-check.exe
```

Opcionalment, `MINA_OLLAMA_MODEL` canvia el nom local del model, que per defecte
és `catala`. Per a models com Qwen3 que poden esgotar el límit de tokens
pensant abans de respondre, inicia el servei amb `--no-thinking` per demanar a
Ollama que desactivi aquest mode. Sense l'opció s'utilitza el valor predeterminat
del model; el comportament depèn de la compatibilitat de la versió d'Ollama i
del model.

La central demana al model respostes en català d'una o dues frases curtes,
sense llistes ni Markdown. El model pot no seguir aquestes instruccions en
tots els casos.

La comprovació informa de prerequisits absents amb codi de sortida
no zero i només consulta `/api/tags` a Ollama local: no inicia inferència.
La presència dels fitxers no demostra que els models funcionin ni que el
dispositiu estigui autoritzat. Tailscale s'ha d'utilitzar també per Wi-Fi.

## Mesures de latència

Les línies del logging de Python inclouen la data i hora locals amb
mil·lisegons (`AAAA-MM-DD HH:MM:SS.mmm`). Els missatges de biblioteques natives
poden tenir un format diferent.

Per defecte, el servei central registra durades INFO amb `interaction_id`, sense àudio,
transcripcions, respostes ni secrets:

- `Voice input receive`: des de l'inici de la interacció fins que arriba
  `input.end`. Inclou el temps durant el qual la persona parla i no és una
  mesura aïllada de la xarxa.
- `Voice recognition`: temps de la fase STT, inclosa l'espera pel torn del
  reconeixedor.
- `Voice model first fragment`: temps des de l'inici de la petició a Ollama
  fins al primer fragment de text.
- `Voice first synthesizable segment`: temps des de l'inici de la petició a
  Ollama fins que hi ha text suficient per començar a sintetitzar.
- `Voice Piper first PCM`: temps fins al primer bloc PCM sintetitzat,
  inclosa l'espera pel torn del sintetitzador.

Els intervals utilitzen el rellotge monotònic del central. Els dos temps del
model són acumulats des del mateix inici, no trams que s'hagin de sumar. La
latència des del final de veu fins al primer àudio reproduït es mesura al
satèl·lit i inclou el transport i la preparació de la sortida.

Per diagnosticar el reconeixement i les respostes, inicia la central amb
`--log-conversation`. Registra la transcripció i cada segment de resposta amb
el seu `interaction_id` a la sortida de logs de la central. Els textos poden
contenir informació sensible i quedar desats en clar pel terminal o el sistema
de registre; restringeix-hi l'accés i elimina'ls segons la teva política de
retenció. Desactiva l'opció quan acabis.

## Xarxa i arrencada

Una persona administradora instal·la Tailscale al PC i a cada Pi, inicia sessió
i aprova els dispositius a la mateixa tailnet segons la
[guia oficial](https://tailscale.com/kb/1017/install). A cada equip pot
consultar `tailscale status` i `tailscale ip -4` per comprovar l'estat i
l'adreça abans de configurar els identificadors estables. L'ús quotidià de
Mina no requereix que els infants o altres usuaris gestionin credencials;
l'administrador continua sent responsable de les altes, revocacions,
actualitzacions i possibles renovacions d'autenticació de Tailscale.

1. A la [política de la tailnet](https://tailscale.com/kb/1337/acl-syntax),
   permeteu el port escollit únicament dels satèl·lits autoritzats a la
   central. Limiteu també qui pot afegir dispositius o modificar la política.
2. Configureu el [tallafoc de Windows](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/rules)
   perquè aquest port només sigui accessible pel túnel Tailscale. Reviseu les
   altres regles i els perfils actius: una regla permissiva existent pot
   invalidar la restricció desitjada. Comproveu l'accés autoritzat pel túnel
   i la denegació tant d'un dispositiu no autoritzat com de la LAN directa,
   incloent-hi intents que utilitzin l'adreça Tailscale com a destinació.
3. Configureu el fitxer JSON d'autorització i els permisos del directori de
   l'historial. Amb les variables de models de l'apartat anterior i des del
   compte Windows que protegirà l'historial, inicieu:

   ```powershell
   .\.venv\Scripts\mina-central-voice.exe
   ```

La central detecta la seva IPv4 de Tailscale i utilitza el port `8765`,
`C:\mina\authorized-devices.json` i `C:\mina\history.enc`. Es poden substituir
amb `--address`, `--port`, `--authorized-devices` i `--history`. Si no pot
determinar una única IPv4 activa de Tailscale, la central no arrenca.

El programa **no configura ni verifica** el tallafoc o la política Tailscale:
un avís ho recorda a cada arrencada. `--firewall-confirmed` continua acceptant-se
per compatibilitat, però no és necessari i no verifica la configuració.
La comprovació de models i el listener no substitueixen les proves de xarxa
reals. Per revocar un satèl·lit retireu-ne l'ID del JSON amb una substitució
atòmica i revoqueu també
el seu accés a la política Tailscale; el listener tancarà les sessions afectades
en la comprovació periòdica. Per aturar el servei interactiu, premeu Ctrl+C.
Les [instruccions de la Pi](../satelit-mina/docs/entrada-de-veu.md) expliquen
el bootstrap i les proves físiques pendents.

### Benchmark LAN (només xarxa de proves aïllada)

Aquest mode és **sense xifrat i sense autenticació de dispositius**. Qualsevol
equip amb accés a la xarxa pot observar l'àudio o injectar missatges; no hi
enviïs converses sensibles. Utilitza una xarxa de proves dedicada, sense
connexió a Internet ni dispositius aliens, i configura el tallafoc de Windows
per permetre el port només des de la IP de la Pi. El bind a una IP concreta no
demostra que la xarxa estigui aïllada.

Atura primer el servei normal. Des d'una consola del compte del servei, inicia
el central amb la IP privada configurada a la interfície de proves:

```powershell
.\.venv\Scripts\mina-central-voice.exe `
  --mode lan-benchmark --address 192.168.50.1 --port 8765 `
  --history C:\mina\history.enc
```

El mode exigeix una IP literal d'una xarxa privada (10/8, 172.16/12, 192.168/16
o ULA IPv6); rebutja comodins, loopback, hostnames i adreces públiques o
Tailscale. No requereix `--authorized-devices` ni consulta l'estat de
Tailscale. La resta de prerequisits locals, inclosos els models i Ollama,
continuen sent necessaris.

Quan acabi la prova, prem Ctrl+C, elimina la regla temporal del tallafoc i
reinicia explícitament el mode normal. No hi ha canvi automàtic entre transports.

Per executar les proves des d'aquest directori:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Dependències i llicències

- [cryptography 51.0.1](https://pypi.org/project/cryptography/51.0.1/):
  Apache-2.0 o BSD-3-Clause; [filelock 4.7.0](https://pypi.org/project/filelock/4.7.0/):
  MIT; [pywin32 312](https://pypi.org/project/pywin32/312/): PSF.
- [faster-whisper 1.2.1](https://pypi.org/project/faster-whisper/1.2.1/):
  MIT. El model Whisper descarregat té la seva pròpia llicència.
- [Piper 1.9.2](https://pypi.org/project/piper-tts/1.9.2/):
  GPL-3.0-or-later; cal revisar les obligacions aplicables abans de distribuir-lo.
- [soxr 1.2.0](https://pypi.org/project/soxr/1.2.0/): LGPL-2.1-or-later.
- [Fitxa de la veu Ona](https://huggingface.co/rhasspy/piper-voices/blob/main/ca/ca_ES/upc_ona/medium/MODEL_CARD):
  requereix Piper 1.5 o posterior i identifica el conjunt d'entrenament com
  CC BY-SA 3.0 ES. Reviseu també les condicions aplicables al model i la seva
  atribució abans de distribuir-lo; la fitxa no especifica una llicència
  independent per als pesos.
- [websockets 15.0.1](https://pypi.org/project/websockets/15.0.1/):
  BSD-3-Clause; [HTTPX 0.28.1](https://pypi.org/project/httpx/0.28.1/):
  BSD-3-Clause; [jsonschema 4.25.1](https://pypi.org/project/jsonschema/4.25.1/)
  i [pytest 9.2.0](https://pypi.org/project/pytest/9.2.0/): MIT.
- Tailscale, Ollama i les dependències transitives tenen les seves pròpies
  llicències i condicions; reviseu-les abans de distribuir una instal·lació.
