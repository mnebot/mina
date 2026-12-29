# Design

## Context

Vegeu `proposal.md` per la motivació. El central ja mesura STT, el primer fragment d'Ollama i el primer fragment Piper; el satèl·lit mesura el temps des del final detectat de veu fins al primer àudio reproduït. Els logs encara no comparteixen un identificador d'interacció. El VAD del satèl·lit espera tres segons de silenci per defecte.

El transport actual és específic de Tailscale: el satèl·lit valida la ruta i la identitat del PC, i el central escolta a una adreça Tailscale i autoritza dispositius. La connexió WebSocket no usa TLS d'aplicació; el xifrat i l'autenticació actuals depenen del túnel i de la identitat Tailscale.

## Goals / Non-Goals

**Goals:**

- Fer que els temps de cada fase es puguin atribuir a una interacció concreta i comparar-se amb el temps percebut fins al primer so.
- Comparar en el mateix equip el mode Tailscale actual amb una connexió directa de LAN per saber si canvia la latència total.
- Mantenir el mode Tailscale com a comportament normal i evitar qualsevol canvi automàtic entre modes.

**Non-Goals:**

- Canviar models, paràmetres d'inferència, segmentació de text, el detector VAD o la síntesi abans de tenir mesures; només canvia el valor per defecte del silenci final.
- Fer servir el mode LAN insegur per a ús normal, dades sensibles o xarxes compartides.
- Afegir autenticació o xifrat alternatiu al mode de prova.

## Decisions

### Correlació i mesura de latència

S'utilitzarà l'identificador UUID existent de cada interacció als missatges de log de la Pi i del central. Cada procés calcularà els seus intervals amb `time.monotonic()` local; no es restaran timestamps absoluts de màquines diferents.

Els punts observables inclouran detecció de «mina», final de veu, recepció de la intervenció completa al central, durada STT, temps fins al primer fragment d'Ollama, espera fins al primer segment sintetitzable, temps fins al primer PCM de Piper, enviament/recepció de la sortida i primer àudio reproduït. El satèl·lit calcularà el temps principal de final de veu a primer àudio, i també podrà registrar detecció de «mina» a primer àudio. Cada interval es registrarà una vegada per interacció i sense contingut d'àudio o text.

La comparació serà A/B amb el mateix satèl·lit, central, models i frase de prova, executant converses equivalents en mode Tailscale i LAN. Els temps centrals per fase explicaran la inferència; el temps total observat al mateix rellotge del satèl·lit permetrà veure si canvia l'experiència sense assumir rellotges sincronitzats. No s'imposarà un llindar de latència en aquest increment.

### Silenci final del VAD

El silenci final local passarà de tres a un segon per defecte per reduir la pausa artificial abans d'enviar la intervenció completa a reconeixement. Es mantindrà el paràmetre existent de configuració explícita, amb valors d'un a 25 segons, perquè l'operador pugui augmentar el llindar si les pauses naturals provoquen talls prematurs. Les proves cobriran tant el nou valor per defecte com l'override.

### Mode LAN de banc de proves

El mode segur actual continuarà sent el valor per defecte. La prova LAN requerirà una selecció explícita i independent; no serà un fallback si Tailscale falla. El central escoltarà només a l'adreça de la interfície de prova configurada, no a totes les interfícies, i el satèl·lit es connectarà a aquesta adreça sense consultar ni requerir Tailscale. El port i el mode de prova han de ser explícits per evitar confondre'ls amb el servei normal.

En aquest mode no hi haurà xifrat ni autenticació del dispositiu. El programa pot comprovar l'adreça d'escolta configurada, però no pot demostrar que la xarxa sigui físicament aïllada; l'administrador haurà de validar la topologia i les regles del tallafoc abans d'iniciar la prova. La documentació advertirà que qualsevol dispositiu amb accés a la LAN pot observar o injectar trànsit. En acabar la comparació, s'aturarà el mode de prova i es tornarà a iniciar explícitament el mode Tailscale.

Una alternativa seria permetre connexions directes dins del mode Tailscale existent, però això no mesuraria una connexió sense Tailscale ni eliminaria la seva dependència. El mode separat permet comparar els dos camins i evita degradar silenciosament el desplegament normal.

## Risks / Trade-offs

- [Logs d'operacions podrien exposar contingut privat] -> Registrar només ID d'interacció, noms de fases i durades; no registrar àudio, transcripcions, respostes ni secrets.
- [Un mode sense xifrat o autenticació pot permetre escolta o injecció] -> Opt-in, adreça de bind específica, advertència visible i prova només en una LAN que l'administrador hagi aïllat i verificat.
- [La xarxa de prova podria no estar realment aïllada] -> No presentar la comprovació d'adreça com a prova d'aïllament; mantenir la verificació de xarxa i tallafoc com a prerequisit operatiu.
- [Resultats A/B poden variar per càrrega o escalfament del model] -> Mantenir constants maquinari i models, repetir les proves en condicions comparables i registrar les condicions sense dades de conversa.
- [Timestamps de la Pi i del PC poden tenir desfasament] -> Calcular cada fase en el seu procés i el total percebut només al rellotge de la Pi; no combinar timestamps monotònics de processos diferents.

## Migration Plan

1. Desplegar els logs correlacionats mantenint Tailscale i obtenir una línia base.
2. Aplicar el nou valor per defecte d'un segon, mantenir disponible l'override i actualitzar-ne la documentació.
3. Preparar una LAN de prova aïllada; verificar interfície, adreces i tallafoc abans d'iniciar els serveis en mode LAN.
4. Executar les mateixes interaccions de prova en els dos modes, comparar primer àudio i fases, i desar només els resultats temporals.
5. Aturar el servei LAN de prova i reiniciar explícitament el mode Tailscale. No hi ha fallback automàtic entre modes.
6. Decidir futures optimitzacions només després d'identificar quines fases dominen.
