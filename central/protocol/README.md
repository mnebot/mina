# Contracte de veu v1

Aquest contracte defineix els missatges entre el satèl·lit i la central. La
connexió WebSocket només pot utilitzar el túnel de Tailscale autoritzat; aquest
contracte no substitueix la verificació dels dispositius ni les regles d'accés.

## Codificació

- Cada missatge de control és un missatge WebSocket de text que conté un únic
  objecte JSON UTF-8 d'un màxim de 4096 bytes, sense claus duplicades.
- Tots els objectes porten `version: 1`, `type` i `interaction_id`, un UUID v4
  canònic en minúscules generat pel satèl·lit per a cada intervenció.
- Els objectes de control compleixen
  [voice.schema.json](../src/mina_central/voice.schema.json).
  Versions, tipus, camps i valors desconeguts són errors, no s'ignoren.
- Un `audio.chunk` va seguit immediatament d'un únic missatge WebSocket binari
  amb exactament `byte_length` bytes PCM. En el mateix sentit no s'intercala
  cap altre missatge entre el control i el seu binari; els missatges del sentit
  oposat poden circular en paral·lel. La mida és parella, entre 2 i 32000 bytes.
- L'entrada és PCM signat de 16 bits little-endian, mono, a 16000 Hz. La
  sortida és PCM signat de 16 bits little-endian i mono; la freqüència es
  comunica a `audio.output.start` i no s'assumeix que sigui 16000 Hz.
  La implementació central actual converteix la veu Ona a 48000 Hz amb soxr.
  El satèl·lit duplica les mostres mono per a dispositius de sortida estèreo.
- Les seqüències comencen a 0 i creixen d'una unitat per cada fragment, de
  manera independent per a cada interacció i sentit. Un salt, una repetició, una
  longitud incorrecta o un binari inesperat és un error de protocol.

## Missatges

| Tipus | Direcció | Funció |
| --- | --- | --- |
| `interaction.start` | Pi → central | Inicia una intervenció després de «mina». |
| `audio.chunk` (`input`) | Pi → central | Anuncia el següent binari d'entrada. |
| `input.end` | Pi → central | Indica que el VAD ha acabat la intervenció. |
| `audio.output.start` | central → Pi | Anuncia el format PCM de la resposta. |
| `audio.chunk` (`output`) | central → Pi | Anuncia el següent binari de resposta. |
| `response.end` | central → Pi | Indica que no hi haurà més àudio de resposta. |
| `interaction.cancel` | Pi → central | Cancel·la la interacció identificada. |
| `interaction.error` | qualsevol sentit | Comunica un codi d'error sense contingut privat. |

Per exemple, un fragment d'entrada:

```json
{"version":1,"type":"audio.chunk","interaction_id":"550e8400-e29b-41d4-a716-446655440000","stream":"input","sequence":0,"byte_length":640}
```

El missatge següent és un binari de 640 bytes, no una cadena base64 ni un
objecte JSON. `audio.output.start` informa de la freqüència abans del primer
fragment de sortida.

## Ordre i interrupció

`interaction.start` precedeix l'àudio d'entrada i `input.end` el tanca. La
central comença la transcripció després d'aquest final; pot enviar
`audio.output.start` i fragments de sortida mentre genera la resposta.
`response.end` només indica èxit quan tots els fragments s'han enviat.
`interaction.error` finalitza la interacció afectada.

En detectar una nova «mina», la Pi atura el playback, descarta l'àudio pendent
de l'interacció anterior i envia `interaction.cancel` amb el seu identificador.
Pot fer-ho fins i tot després de rebre `response.end`, perquè la reproducció
encara pot estar en curs; la central accepta aquesta cancel·lació com a
operació sense efecte si la resposta ja ha acabat. Després inicia una
interacció amb un identificador nou. Els fragments antics
que ja estiguin en trànsit es consumeixen per mantenir l'emmarcament però no
es reprodueixen. La central deixa d'enviar nous fragments d'aquella resposta;
no s'assumeix que una operació d'inferència ja iniciada es pugui interrompre
instantàniament. La pèrdua de connexió cancel·la les interaccions en curs;
no es reprenen ni es tornen a enviar automàticament.

Un error de format, direcció, ordre o límit es comunica amb el codi
`invalid_message` quan es pot identificar la interacció; altrament es tanca
la connexió. Els codis d'error són enumerats a l'esquema i no contenen àudio,
transcripcions, respostes, secrets ni detalls arbitraris de l'excepció.
Els límits d'intervenció, cues i pressió de retorn s'han d'aplicar també a
la gestió de sessions; validar l'esquema JSON no verifica per si sol l'ordre,
el contingut binari, la xarxa ni la identitat del dispositiu.

La sessió central admet fins a 25 segons (800000 bytes) de PCM d'entrada per
intervenció. Si se supera el límit, informa d'`audio_error` i tanca la sessió;
no processa una intervenció truncada. La cua de sortida té com a màxim quatre
elements: quan s'omple, el productor espera que el transport els consumeixi.
Una cancel·lació o desconnexió desbloqueja els productors pendents.
Els identificadors no es poden reutilitzar dins d'una connexió. Per mantenir
acotat aquest registre, després de 4096 interaccions la sessió rebutja un nou
inici amb `overloaded` i es tanca; cal establir una connexió nova.

## Verificació

Les proves de `central/tests/test_voice_protocol_contract.py` comproven
exemples vàlids i invàlids contra l'esquema. Des de l'arrel del repositori:

```powershell
python -m pip install -r central\requirements-dev.txt
python -m pytest central\tests\test_voice_protocol_contract.py
```

Les dependències d'aquestes proves, `jsonschema` i `pytest`, es distribueixen
amb llicència MIT. La verificació de l'estat i dels binaris correspon a la
implementació i a les proves de sessions, no a l'esquema JSON.
