# Design

## Context

La pantalla GC9A01 és de 240 × 240 píxels. El renderitzador actual dibuixa una
lent a partir d'un mateix conjunt de gradients per a tots els estats: el
pensament només desplaça lleument el nucli i la parla en modula la mida i la
brillantor. El treball de renderització i el dispositiu ja estan separats del
processament de veu. Vegeu [la proposta](./proposal.md) per a la motivació.

## Goals / Non-Goals

**Goals:**

- Crear siluetes que es puguin distingir en una pantalla petita sense dependre
  només de variacions subtils de brillantor.
- Conservar la reacció a l'àudio, les transicions i l'aïllament respecte de la veu.

**Non-Goals:**

- Redissenyar el repòs, l'error, la desconnexió o l'escolta.
- Canviar la màquina d'estats, el protocol o afegir dependències gràfiques.

## Decisions

### Patrons dins la lent

En pensar, dibuixar diversos punts difusos que orbitin de manera evident i
suau dins la lent. No representar un percentatge ni una roda de càrrega
convencional. En parlar, dibuixar un únic punt central de vores difuminades que
s'eixampli i es tanqui amb el nivell de sortida, sense anells. Els anells
provats abans es veien tallats a la Pi i l'usuari prefereix una forma més suau.
Com que el nivell RMS de la veu és baix, la parla l'amplifica, i el segueix amb
suavitat. En silenci el punt respira lleument.

Alternativa descartada: limitar-se a canviar la brillantor i l'escala dels
gradients existents, perquè ja resulta difícil de distingir del repòs.

### Transicions i compatibilitat

Incorporar els patrons a la renderització existent i interpolar-ne també
l'aparició i la desaparició quan canvia l'estat, sense fer-los aparèixer de
cop. Conservar el suavitzat del nivell d'àudio, els marges sense llum activa i
les animacions originals dels estats fora d'abast. Actualitzar la
documentació visual, inclòs el límit actual del moviment de pensament, perquè
descrigui el nou comportament.

Alternativa descartada: substituir la lent completa per icones o colors nous,
perquè no conserva el llenguatge visual acordat.

## Risks / Trade-offs

- [Els patrons semblen diferents en captures, però no a la Pi] → Comparar
  diversos moments de cada animació en una pantalla de 240 × 240 i validar-los
  visualment al dispositiu quan estigui disponible.
- [Les noves capes provoquen salts o arriben a la vora] → Provar transicions,
  diverses fases i nivells d'àudio, inclòs el silenci, i mantenir els marges.
- [Més feina gràfica retarda les actualitzacions] → Mesurar la renderització
  i mantenir-la al treballador separat; la veu no ha de quedar bloquejada si
  la pantalla és lenta o falla.
