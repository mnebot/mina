# Proposal

## Why

La lent de la pantalla de la Raspberry Pi varia massa poc entre el repòs, el
pensament i la parla. Cal que els estats actius es puguin reconèixer més
fàcilment en una pantalla petita.

## What Changes

- Diferenciar el pensament amb diversos punts de llum que orbitin dins la lent.
- Diferenciar la parla amb anells concèntrics que reaccionin a l'àudio i siguin
  recognoscibles també durant les pauses.
- Mantenir intactes les animacions de repòs i d'error, així com les
  transicions suaus i el llenguatge visual de la lent blava.
- Comprovar la distinció entre estats i conservar el funcionament existent de
  veu i pantalla.

## Capabilities

### New Capabilities

Cap.

### Modified Capabilities

- `satellite-voice-display`: fer que el pensament i la parla siguin visualment
  diferenciables entre si i respecte del repòs.

## Impact

- Renderització i proves de la pantalla del satèl·lit.
- Documentació visual de la lent i especificació de la pantalla.
- Sense canvis previstos al protocol de veu ni al maquinari.
