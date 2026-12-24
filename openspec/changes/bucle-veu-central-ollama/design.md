# Design

## Context

Vegeu la motivació a `proposal.md`. El satèl·lit actual ja captura PCM mono a 16 kHz, detecta «mina» i delimita la intervenció amb VAD; després carrega Whisper a la Pi i envia la transcripció al socket local. Els ports de veu existents inclouen una sortida en cua, però el servei desplegat no disposa d'una implementació de TTS ni de reproducció. `central/` encara no té servei.

## Goals / Non-Goals

**Goals:**

- Separar el maquinari del satèl·lit del processament central, preservant verificació explícita de fallades i límits de recursos.
- Fer que la privacitat, l'autenticació, la recuperació de claus i la cancel·lació siguin part del primer flux funcional, no passos opcionals posteriors.
- Permetre provar els dos extrems amb adaptadors simulats i validar després el Jabra i la latència reals.

**Non-Goals:**

- Registre de capacitats, accions, robots o integracions domèstiques.
- STT parcial en temps real, inferència al núvol o retorn automàtic al STT local.
- Exposició pública del servei, garanties de latència numèriques o esborrament automàtic dels logs antics.

## Decisions

### Flux i concurrència

```text
Pi: Jabra -> wake word -> VAD -> PCM --Tailscale--> PC Windows
                                                       |
                                        faster-whisper ca -> Ollama catala
                                                       |
Pi: Jabra <- audio progressiu <------- Piper Ona <- text per fragments
       |                                               ^
       +----------- nova deteccio: cancel.lacio --------+
```

La Pi manté la detecció local i transmet només l'àudio posterior a «mina». Delimita el final de la intervenció amb VAD i el comunica a la central, que fa la transcripció completa amb faster-whisper; l'enviament en streaming no pressuposa STT parcial. El model i la configuració d'inferència del STT són configurables; el model existent `tiny` és un punt de partida, no una garantia de qualitat.

Ollama funciona al mateix PC, accessible per loopback, amb el model `catala`. El text generat es segmenta de manera incremental i alimenta Piper amb la veu `ca_ES-upc_ona`. S'envia cada fragment d'àudio tan aviat com es pot sintetitzar, sense esperar expressament el final de la resposta; una resposta molt curta o sense una divisió útil pot haver-se completat abans de començar a parlar. El format d'àudio de sortida i la conversió necessària per al Jabra s'han de pactar explícitament, sense assumir que la freqüència de Piper és la de l'entrada.

Un identificador únic per interacció associa inici, fragments, final, errors i cancel·lació. Una detecció de «mina» durant playback atura immediatament l'altaveu, descarta els fragments antics pendents, notifica la central i inicia una nova intervenció. La central cancel·la el treball quan el proveïdor ho permet i no envia resultats obsolets encara que una operació ja iniciada no es pugui interrompre. Les cues són acotades i el protocol defineix pressió de retorn i error explícit, sense descartar silenciosament intervencions.

La captura i la detecció continuen durant la reproducció. La cancel·lació d'eco del Jabra és una ajuda, no una garantia: cal provar activacions falses, capacitat full-duplex i interrupció amb maquinari real. El silenci VAD és configurable i la mesura de latència inclou el temps fins al primer àudio realment reproduït.

### Transport i identitat

Una connexió WebSocket transporta missatges de control tipats i blocs d'àudio binari exclusivament a través de Tailscale, també quan els dispositius comparteixen Wi-Fi. El túnel aporta xifrat i autenticació entre dispositius; no es gestionen certificats TLS de l'aplicació. El servei escolta només a la interfície o adreça de Tailscale, amb tallafoc i regles d'accés que permeten únicament els satèl·lits autoritzats. La Pi només connecta al PC autoritzat a la mateixa tailnet. Cal verificar l'aïllament també quan Tailscale cau, canvia d'adreça o es reinicia: cap connexió directa per Wi-Fi o Internet no és un fallback.

Una persona administradora incorpora cada dispositiu a Tailscale i configura els permisos; l'usuari quotidià només parla amb Mina. Cal documentar com revisar i retirar l'accés individual, incloent-hi les connexions actives, i provar que un dispositiu revocat no pot continuar la sessió. No es proposa una interfície pròpia d'alta en aquest increment.

Tailscale autentica dispositius, no persones ni aplicacions concretes: un procés compromès en un dispositiu autoritzat pot tenir accés al servei. Cal protegir els comptes i els dispositius i documentar aquesta limitació. També depèn de la infraestructura de coordinació de Tailscale; no es garanteix l'alta o la reconnexió sense Internet.

Alternatives descartades per a aquest increment: CA privada i certificats de client, pel manteniment; WireGuard administrat manualment, perquè requeriria gestionar directament les claus i la configuració.

### Historial i privacitat

El controlador conserva els torns persistents xifrats i envia a Ollama només una finestra acotada de context. Aquest context és compartit: qualsevol persona amb accés físic a Mina pot utilitzar informació de les converses guardades. L'alta d'un dispositiu no identifica la persona que parla. Ofereix una operació explícita per eliminar l'historial; els backups fora del sistema s'han de gestionar separadament. La implementació usa una biblioteca o format auditat de xifrat autenticat, no criptografia pròpia, incloent fitxers auxiliars i temporals que puguin contenir historial.

La clau de dades es protegeix amb DPAPI vinculada al compte Windows del servei, no amb l'opció que permet desxifrar a qualsevol usuari del mateix equip. El procés autoritzat ha de poder-la desbloquejar després d'un reinici. Una exportació protegida per frase secreta permet recuperar historial i clau en un altre equip i tornar a protegir-los per al compte nou; la frase no es passa per arguments ni es registra. La còpia s'emmagatzema fora del PC i es restaura amb verificació d'integritat abans de substituir dades existents. Cal explicar que perdre la frase i el compte o la clau pot fer irrecuperable l'historial.

El flux nou no desa àudio i no registra transcripcions, respostes ni secrets, tampoc en errors. No fa servir el `TeeTextOutput` del Core local, que pot registrar text repetit; la CLI local conserva el seu comportament. El servei no pot garantir què enregistren Ollama, el sistema operatiu o altres eines: la guia ha d'explicar-ne la configuració i les limitacions. El xifrat en repòs no protegeix el text en ús davant d'un compte o equip compromès.

### Desplegament i verificació

La central s'instal·la al PC Windows existent i utilitza Ollama local i Piper amb Ona. A la Pi el servei de veu es reconfigura amb l'endpoint de Tailscale i el model de wake word; el bootstrap ja no instal·la ni descarrega Whisper per a aquest flux. S'ha de comprovar la disponibilitat de models, compatibilitat de Windows, llicències de dependències i veu, permisos i autorització dels dispositius abans d'habilitar el nou servei.

Les proves cobreixen flux i privacitat amb adaptadors falsos, dispositius autoritzats i no autoritzats, aïllament de la xarxa, revocació, cues, reconexió, cancel·lació, persistència, esborrament i recuperació. Una prova física independent confirma Jabra, eco i latència; no es declara aquest maquinari validat per haver superat només proves simulades.

## Risks / Trade-offs

- [Reproducció captada pel micròfon] -> Prova física d'eco i wake word; no prometre que la cancel·lació del dispositiu sigui suficient en tots els entorns.
- [Dispositiu perdut o compte de Tailscale compromès] -> Retirar-ne l'accés, protegir els comptes administradors i comprovar que les sessions revocades es tanquen.
- [Dependència de Tailscale] -> Informar si no està disponible i no connectar per un canal alternatiu sense protecció.
- [Context compartit] -> Informar les persones usuàries que qui parla amb Mina pot utilitzar informació de converses anteriors.
- [Accés al compte del servei o al PC compromès] -> Compte dedicat i permisos mínims; aclarir que el text ha d'existir en memòria durant la inferència.
- [Latència o model inadequats] -> Mesurar cada fase i el primer àudio reproduït, sense registrar contingut ni garantir un llindar.
- [Logs previs o de tercers] -> Documentar-los i revisar-ne la configuració; la migració no elimina dades antigues sense consentiment.

## Migration Plan

1. Preparar i provar central, models, Tailscale, autoritzacions, còpia de recuperació i restriccions de xarxa abans d'activar el satèl·lit.
2. Actualitzar la configuració i el bootstrap de la Pi; desactivar el camí de transcripció local i habilitar el nou servei només amb els prerequisits de Tailscale vàlids.
3. Executar proves automatitzades i després verificació física de veu, interrupció, privacitat i latència. Mantenir operativa la CLI de text local.
4. Si el desplegament falla, aturar o deshabilitar el nou servei i informar l'error; qualsevol restauració d'una versió anterior és una operació explícita, no un fallback automàtic.
5. Actualitzar documentació i els `Purpose` de les especificacions principals afectades quan el comportament nou estigui implementat, ja que els deltes no modifiquen aquestes seccions.
