# Tasks

## 1. Contracte i servei central

- [X]  1.1 Definir el contracte versionat de missatges, formats PCM, identificadors d'interacció, final, cancel·lació i errors; verificar-lo amb exemples vàlids i invàlids i documentar-lo.
- [X]  1.2 Preparar el servei central Windows i la configuració local dels models, amb dependències i llicències documentades; verificar instal·lació i errors de prerequisits sense iniciar inferència remota.
- [X]  1.3 Implementar la gestió de sessions, límits de mida i cues acotades; verificar ordre, pressió de retorn, desconnexió i errors explícits amb proves automatitzades.

## 2. Transport i autorització

- [ ]  2.1 Implementar WebSocket exclusivament a través de Tailscale amb validació de les identitats dels dispositius, accés restringit i sense exposició directa; provar connexions autoritzades, no autoritzades i directes fora del túnel.
- [X]  2.2 Configurar autorització individual i desactivació de dispositius, incloses sessions actives; provar que un satèl·lit desautoritzat és desconnectat sense afectar els altres.
- [ ]  2.3 Documentar i verificar l'alta administrativa a Tailscale, les regles d'accés, el tallafoc i la retirada de dispositius; explicar que l'ús quotidià no requereix gestionar credencials.
- [x]  2.4 Implementar al satèl·lit connexió pel túnel, recuperació de connexions i errors sense fallback directe o STT local; provar pèrdua de Tailscale, canvi d'interfície, reconexió i identitats no autoritzades.

## 3. Historial i privacitat

- [x]  3.1 Implementar historial compartit persistent xifrat amb clau protegida per DPAPI del compte del servei i context acotat; provar ús compartit, reinici, absència de clau, alteracions i absència de text en clar als fitxers gestionats.
- [x]  3.2 Implementar l'eliminació explícita de l'historial; provar que els torns eliminats no tornen al context i documentar que les còpies externes s'eliminen separadament.
- [x]  3.3 Implementar exportació i restauració autenticada de còpies xifrades amb frase secreta sense exposar-la als arguments o logs; provar restauració en un altre compte, frase incorrecta i còpia alterada sense sobreescriure dades.
- [x]  3.4 Evitar l'escriptura d'àudio, transcripcions, respostes i secrets als logs del nou flux; provar camins d'èxit i error, i documentar els límits dels logs d'Ollama, Windows i versions anteriors.

## 4. Inferència i resposta progressiva

- [x]  4.1 Integrar faster-whisper al PC amb idioma `ca` després del final de la intervenció; provar àudio fragmentat, transcripció buida i errors sense requerir el model real a les proves unitàries.
- [x]  4.2 Integrar Ollama local amb el model `catala` i la finestra d'historial; provar fragments de resposta, indisponibilitat, cancel·lació i absència de connexions a proveïdors externs.
- [x]  4.3 Integrar Piper amb la veu Ona i transmissió progressiva de l'àudio; provar ordre, formats i resposta curta, i documentar la instal·lació dels models i les seves llicències.
- [x]  4.4 Coordinar la cancel·lació entre generació, síntesi i transport amb identificadors d'interacció; provar que els resultats tardans no arriben a la resposta següent.

## 5. Satèl·lit i migració

- [x]  5.1 Adaptar la captura posterior a «mina» i el VAD perquè transmetin fragments al servei central; provar que no s'envia àudio abans del wake word i que el final i els errors es comuniquen.
- [x]  5.2 Implementar reproducció progressiva al Jabra sense bloquejar la detecció i aturada immediata en una nova «mina»; provar ordre, interrupció, cues i descart de fragments obsolets.
- [x]  5.3 Substituir el bootstrap i la configuració de veu local per un endpoint de Tailscale autoritzat, sense instal·lar Whisper a la Pi; provar prerequisits absents, permisos i absència de fallback.
- [x]  5.4 Actualitzar les guies de la central i del satèl·lit, incloent-hi Windows, Tailscale també per Wi-Fi, context compartit, recuperació, privacitat i rollback explícit; verificar els camins i les instruccions de configuració.
- [x]  5.5 Actualitzar els `Purpose` principals d'`audio-and-voice-pipeline` i `catalan-audio-transcription` quan s'hagi implementat el nou comportament, i comprovar que la CLI i les especificacions de text local continuen vigents.

## 6. Validació integrada

- [x]  6.1 Executar una prova d'extrem a extrem amb Pi i central simulades que cobreixi conversa, persistència, cancel·lació, fallades, privacitat i comunicació autenticada.
- [ ]  6.2 Validar físicament amb la Pi i el Jabra la conversa en català, la interrupció amb «mina» i els falsos positius d'eco; registrar el resultat sense incloure contingut privat.
- [ ]  6.3 Mesurar al maquinari real el temps des del final detectat de veu fins al primer àudio reproduït i documentar el resultat sense aplicar un llindar obligatori.
