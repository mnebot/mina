# Especificacions de Disseny i Implementació: Assistent Virtual Circular (Estil Lent Blava HAL)

## 1. Visió General i Context
* **Dispositiu:** Altaveu intel·ligent tipus Echo amb una pantalla circular integrada de mida reduïda (diàmetre equivalent a l'esfera d'un rellotge convencional, aprox. $38\text{ mm} - 44\text{ mm}$).
* **Personalitat i To:** Confiança, tranquil·litat, pausa i presència serena. El dispositiu acompanya l'espai sense competir per l'atenció visual.
* **Concepte Visual:** Evolució de l'òptica circular tipus HAL 9000, reinterpretada en tonalitats blaves profundes i orgàniques. S'elimina qualsevol sensació de vigilància o fredor mecànica mitjançant degradats amplis, saturació moderada i moviments amb inèrcia lenta.

---

## 2. Arquitectura Visual (Anatomia de la Lent)

La interfície es compon d'un únic element central renderitzat sobre un llenç circular amb relació d'aspecte `1:1` (`border-radius: 50%`), estructurat en 4 capes concèntriques (de fons a primer pla):

1. **Fons Base (Capa 0):**
   * Negre profund o blau abissal (`#030712` o `#050A14`) amb una textura de gra molt subtil (opacitat $< 3\%$) per aportar calidesa material i evitar l'aspecte de pantalla digital plana.
2. **Iris Radial / Profunditat Òptica (Capa 1):**
   * Gradient radial ampli que ocupa el $85\%$ del diàmetre de la pantalla.
   * Transició suau des d'un blau marí profund fins al fons base, generant sensació de volum i concavitat òptica.
3. **Nucli Lluminós Central (Capa 2):**
   * Punt de llum difús al centre exacte de l'esfera (`blur` alt o gradient radial sense talls durs).
   * Representa l'estat actiu de l'assistent i és l'element principal que modula la seva mida, opacitat i posició.
4. **Bisell i Reflexos Òptics (Capa 3):**
   * **Anell exterior:** Contorn circular molt fi ($1\text{ px}$ equivalent) amb opacitat baixa ($10\% - 15\%$) prop de la vora per emmarcar la lent.
   * **Reflexos de vidre:** Un o dos reflexos arquejats molt tènues (opacitat $4\% - 8\%$) en posició fixa superior-esquerra, simulants la curvatura d'una lent física.

---

## 3. Paleta de Colors (Tokens)

La paleta evita els blaus elèctrics o neons agressius i aposta per blaus minerals i profunds:

| Token | Valor Hex | Ús |
| :--- | :--- | :--- |
| `--bg-abyss` | `#040812` | Fons base de la pantalla. |
| `--iris-deep` | `#0B1E3B` | Zona exterior de l'iris òptic. |
| `--iris-mid` | `#163E73` | Zona intermèdia de l'iris. |
| `--core-calm` | `#3B82F6` | Resplendor principal del nucli en repòs/escolta. |
| `--core-highlight` | `#93C5FD` | Punt central de màxima lluminositat (suavitzat). |
| `--glass-rim` | `rgba(147, 197, 253, 0.12)` | Bisell exterior i reflexos òptics. |

### Adaptació Circadiana (Mode Dia / Nit)
* **Dia:** Brillantor general al $80\% - 100\%$, to blau safir/glaç (`--core-calm` actiu).
* **Vespre / Nit:** Reducció progressiva de la brillantor global fins al $15\% - 25\%$. Es desplaça el to cap a blaus més foscos (`#1E3A8A`) i s'elimina el `--core-highlight` per no emetre llum intrusiva a les fosques.

---

## 4. Màquina d'Estats i Animacions

Totes les transicions entre estats han d'utilitzar corbes d'acceleració suaus (`cubic-bezier(0.4, 0.0, 0.2, 1)` o `ease-in-out`) amb una durada mínima de **$500\text{ ms}$ a $800\text{ ms}$** per evitar salts bruscos.

### Estat 1: `IDLE` (Repòs / Presència)
* **Comportament:** Respiració lenta i contínua.
* **Paràmetres:**
  * El nucli central escala suavament entre $0.92$ i $1.05$ del seu radi base.
  * L'opacitat de la resplendor oscil·la entre $0.45$ i $0.65$.
  * **Durada del cicle:** $7\text{ segons}$ ($3.5\text{ s}$ inhalació, $3.5\text{ s}$ exhalació).

### Estat 2: `LISTENING` (Escoltant l'usuari)
* **Comportament:** Obertura receptiva i reactivitat esmorteïda a l'àudio d'entrada.
* **Paràmetres:**
  * Transició inicial ($600\text{ ms}$): El nucli augmenta lleugerament de brillantor (opacitat $0.85$) i l'iris s'expandeix un $10\%$.
  * **Modulació per veu (RMS/Volum):** L'amplitud del micròfon controla l'escala del nucli dins d'un rang acotat ($1.0$ a $1.22$). Cal aplicar un filtre de suavitzat (*low-pass filter* / *lerp* amb factor $\alpha \approx 0.12$) perquè el moviment sigui fluid com un líquid dens, mai tremolós.

### Estat 3: `THINKING` (Processant / Reflexionant)
* **Comportament:** Tres punts de llum difusa orbiten dins la lent, sense mostrar una roda de càrrega ni un percentatge.
* **Paràmetres:**
  * Els punts segueixen una òrbita el·líptica visible, amb semieixos del $18\%$ i el $13.5\%$ del diàmetre de pantalla.
  * El nucli pulsa lentament i l'òrbita completa un cicle cada $4\text{ s}$.

### Estat 4: `SPEAKING` (Parlant / Responent)
* **Comportament:** Tres anells concèntrics de llum neixen al centre i viatgen cap enfora, com ones de so, i es modulen amb l'àudio de sortida.
* **Paràmetres:**
  * Cada anell recorre la lent en $1.2\text{ s}$ (un anell cada $0.4\text{ s}$), apareixent i esvaint-se suaument.
  * El nivell de veu s'amplifica ($\sqrt{4 \cdot \text{RMS}}$, fins a $1$) i se segueix amb un atac de $80\text{ ms}$ i una caiguda de $220\text{ ms}$; fa créixer l'abast, el gruix i la brillantor dels anells, l'iris i el nucli.
  * Els anells continuen movent-se durant les pauses, amb l'abast i la intensitat de silenci.
  * El moviment queda contingut dins del $70\%$ central de l'esfera.

### Estat 5: `CONFIRMATION` (Pausa / Tancament d'acció)
* **Comportament:** Condensació breu i retorn a la calma.
* **Paràmetres:**
  * El nucli es contreu suaument fins al $0.85$ amb un breu augment de nitidesa ($300\text{ ms}$) i s'expandeix lentament ($700\text{ ms}$) fins a recuperar el ritme de `IDLE`.

---

## 5. Regles d'Implementació i Restriccions (Guardrails)

Per garantir la coherència del producte en qualsevol entorn (Web/Canvas, Shader GLSL, LVGL o Flutter), la implementació ha de respectar aquestes normes:

1. **Zero text ni iconografia complexa:** No s'han de mostrar textos, percentatges ni icones detallades sobre la lent; tota la comunicació visual recau en la llum i el moviment.
2. **Prohibició de moviments bruscos:** Cap propietat (`scale`, `opacity`, `position`) pot canviar de manera instantània ni amb freqüències superiors a $3\text{ Hz}$.
3. **Marge de seguretat perimetral:** La llum activa no ha de tocar mai el límit físic de la pantalla; ha de difuminar-se cap al negre abans d'arribar al bisell exterior.
4. **Suavitzat de senyal obligatori:** Qualsevol entrada reactiva (micròfon o veu de l'assistent) s'ha d'interpolar en el temps (*damping*) per garantir sensació de pes i tranquil·litat.