# 63 — El final y los créditos (hecho: los tres finales, dibujo y lógica)

Referencia del SNES: `tools/compare/final_snes.sh` (el despegue de docs/62 y 16000 cuadros: capturas en
`work/final/snes`; con `REF=archivo`, la RAM por cuadro para `host/check`).

## Lo que hace el SNES (estado 39, `GameState_39_EndingAndCredits_` $8B:D443)

Cada cuadro: la función de la cinemática (`cinematic_function`, desde `CinematicFunctionEscapeFromCebes` $8B:D480),
los objetos-sprite y los objetos de BG de la cinemática, los objetos de los créditos (`CreditsObject_Process`), los
efectos de paleta, los sprites del final (`DrawCinematicSpriteObjects_Ending`), `CinematicFunction_Intro_Func149` y
la matriz del modo 7. Las escenas:

1. La nave entre las nubes y al espacio; Zebes pequeño.
2. Zebes explota (anillo del modo 7 y destello blanco); la nave viene hacia la pantalla.
3. "THE OPERATION WAS COMPLETED SUCCESSFULLY" y el tiempo, sobre el casco de Samus agrandado.
4. Los créditos suben (texto de colores; terminan en "1994 NINTENDO").
5. Samus (el traje según el tiempo), el destello, el símbolo que gira, "SEE YOU NEXT MISSION" y el porcentaje de
   objetos.

## Decisión de Edwin (2026-11-18)

En la última pantalla, debajo del porcentaje de objetos, mientras gira el símbolo: el texto **"GENESIS DOES..."**
(solo eso), con la letra y los colores de esa pantalla. Lo demás, igual que el SNES.

## Plan

1. La lógica en `src/core` (las funciones del banco $8B del final, los objetos de los créditos), comprobada en el PC
   con `host/check` contra la grabación del SNES, como la intro y Ceres (docs/35, docs/38).
2. El dibujo en la Genesis con lo que ya usan las cinemáticas: imágenes del modo 7 preparadas en el PC (`mkm7.py`),
   salas solo de sprites (`mkmd.py`), el texto de los créditos en un plano.
3. El slogan.

## La lógica: hecha y comprobada

- **Traducida del decomp** (tools/port, docs/42): `XLATE_BANKS` suma $8B y $8C; en `roots.txt`, antes de la sección
  de los jefes (si no, iba a la página de los jefes), las funciones de $8B:D480 en adelante, los objetos de los
  créditos (`CreditsObject_*`), `DrawCinematicSpriteObjects_Ending` y lo que llaman las escritas a mano. `xlate.py`:
  `ram3000.pause_menu_map_tilemap` es `cinematic_text_tilemap` (7E:3000). `port.py`: $8B y $8C se leen con `B8BW` /
  `B8CW` (nmath.h: bancos fríos de la página 7, `COLD_BANKS` de mkdata.py), no van a `banks.txt`.
- **Despachos** (`tools/port/ending_disp.py` → `src/core/ending_disp.c`): los casos del final de los switch del decomp
  (objetos sprite: 26 inicios, 20 pre-instrucciones, 20 instrucciones; objetos de BG: 3 instrucciones). `cinematic.c`
  e `intro.c` los llaman cuando el caso no es de la intro.
- **A mano** (`src/core/ending.c`): el cuadro del estado 39 (`GameState_39_EndingAndCredits`, game.c), lo que carga
  gráficos o toca el hardware del SNES (las escenas: `CinematicFunctionEscapeFromCebes`, `Func112`, `Func115`,
  `Func118`, `Func126`; `SetupPpu_7_Mode1`, `CinematicUpdateSomeBg`), que en la Genesis son avisos a la capa de
  dibujo (`EndingGfx`, `EndingTextUpload`, `EndingM7Queue`: todavía vacíos), los créditos (`CreditsObject_Func1`: las
  filas de `kCreditsRows`, descomprimidas de $97:EEFF por mkdata.py), el porcentaje de objetos
  (`CalcItemPercentageCount`), el efecto del texto del tiempo (`Func133`), las 40 estrellas (`Func127`, `Func149`: en
  `enemy_data`, que en el final no se usa) y los spritemaps (`DrawSpritemap*` → `DrawCinematicSpritemap`).
  `CopySuperMetroidString` (la marca de juego terminado en la partida guardada) espera al guardado.
- **Comprobación:** `host/check` modo 2 con la grabación del SNES (`REF=work/final/ref.bin sh
  tools/compare/final_snes.sh`, 2,1 GB) del cuadro 899 al 16250 (todo el final): **0 cuadros distintos**.
  Corrección: una primera versión de esta nota decía que ya coincidía, pero la prueba era falsa (el modo 0 se paraba
  en el cuadro 903, las variables de la cinemática se cargaban del SNES porque el estado 39 no contaba como
  cinemática, y la función de la escena no se despachaba: el final no arrancaba). Arreglos: el despacho de las
  funciones de la cinemática (`EndingCinematicFunction`, ending_disp.c); en `host/check`, el estado 39 cuenta como
  cinemática, las estrellas (en `enemy_data`) se comparan con las del SNES en 7E:0E0C y el texto de 7E:3000 se compara
  desde que se arma; los alias de la RAM del SNES (`cinematic_var21-26` = `cinematic_glow_ptr[0-5]`; en el banco $8B
  `eproj_pre_instr[0/1]` = `cinematic_glow_ptr[6/7]`); y la onda del texto del tiempo (objeto de HDMA $88:EC8A:
  instrucción $88:EC9F y pre-instrucción $88:ECB6, hdmaobj.c).
- Regresión: 0 distintos. Código nuevo: ~12 KB a mano (ending.o, ending_disp.o) y ~1500 líneas traducidas.

## El dibujo (2026-11-19)

Escenas del final (cuadro grabado k = cuadro 23500 + k del SNES; el motor de la Genesis va por los mismos cuadros):

| cuadros | escena | SNES | Genesis | grupo |
|---|---|---|---|---|
| 900-1107 | Zebes de cerca y las nubes que se abren | modo 7 + sprites de 32x32 | modo 7 a bloques + sprites | D0A |
| 1108-1222 | las nubes grises | modo 7 + sprites | ídem | D0B |
| 1223-1302 | Zebes se aleja | modo 7 + sprites | ídem | D0C |
| 1303-2246 | el espacio, Zebes chico y su explosión | modo 1 (BG1/BG2 fijos, color math) | planos A/B | D0S |
| 2247-3456 | la nave se acerca; "THE OPERATION WAS..." y el tiempo | modo 7 + sprites (letras) | modo 7 a bloques + sprites | D0T |
| 3457-12566 | créditos; Samus (con traje o sin él según el tiempo) | modo 1: BG1 texto, BG2 Samus | planos A/B | D1 |
| 12567-13303 | Samus chica y el símbolo que gira | sprites; el símbolo en modo 7 | sprites + modo 7 a bloques | D2, D2B |
| 13304- | "SEE YOU NEXT MISSION", el porcentaje y **"GENESIS DOES..."** | modo 1 | planos A/B | D3 |

Cómo (como la pausa, docs/53):
- **Datos** (`tools/conv/mkending.py` → `md_ending_data.c`, página 24 del SSF2: ~390 KB con el código): por grupo de
  escenas que comparten la VRAM del SNES, desde una captura de la VRAM del SNES con tu ROM (`snes_ref/END_*.bin`,
  `make_inputs.sh`) y lo que el juego dibuja (`snes_ref/ending_draw.log`: palabras de mapa y spritemaps, solo
  números; lo arma `tools/snes_ref/ending_log.py` desde `MM_ENDLOG` de `host/check`): tiles de la Genesis, tabla
  palabra del SNES → celda (por tile y paleta), las pantallas fijas de cada BG, los sprites (de 8x8 a 64x64 del SNES:
  los de 64 se parten en cuatro de 32; los vecinos de la misma fila se juntan en sprites de hasta 32 de ancho, porque
  la Genesis en H32 muestra 16 por línea) y los colores por índice de `palette_buffer` (los fundidos y brillos del
  final cambian los colores: la Genesis los copia en cada cuadro).
- **Modo 7** (`md_ending.c`): la Genesis no gira ni escala un plano. El 68000 calcula la imagen a bloques de 8x4
  píxeles en el plano B (un tile por par de colores, arriba y abajo: 256 tiles fijos) desde la textura del SNES
  (256x256 texels: la superficie se repite cada 256 y las nubes cada 128; la nave y el símbolo, acotadas: fuera no hay
  nada), con la misma matriz del motor (M7A-D, M7X/Y, el scroll). Cada índice de la paleta de la textura tiene su
  color (hasta 15). Solo se arma una imagen nueva si cambian los registros (las escenas fijas no cuestan nada) y solo
  con el tiempo que le sobra al cuadro (hasta la línea 206): en las escenas pesadas la imagen cambia menos veces por
  segundo pero el final no se atrasa. Costo medido: ~10 líneas de la consola por fila de celdas (28 por imagen). Con
  bloques de 4x4 en los dos planos se veía mejor pero cada imagen costaba ~600 líneas: ~8 imágenes por segundo y el
  final se atrasaba.
- **El brillo del SNES:** cuando el SNES suma el BG1 a sí mismo (color math), los colores de la textura van al doble.
- **Genesis** (`src/platform/md_ending.c`, incluido al final de md_engine.c; `md_post` lo llama en el estado 39; el
  código pesado va en la página 24, `ED_CODE`, porque lo común de la ROM está lleno): plano A = BG1 (pantallas fijas o
  las filas de 7E:3000 que el juego sube: `EndingTextUpload` y `UpdateCinematicBgTilemap`; solo las filas que
  cambiaron, por suma), plano B = BG2 fijo; las capas apagadas (TM) se esconden con el scroll (columnas 32-63
  vacías); los sprites, con `DrawCinematicSpritemap` y las estrellas (`EndingStar`, aviso nuevo de
  `CinematicFunction_Intro_Func149`); sin sprites si TM/TS no los tienen; los que el SNES solo suma por el color math
  van detrás del BG2.
- **Velocidad:** los fundidos de paleta del final (`FadeIn/OutYColorsFromIndexX`, `ComposeFadingPalettes`...) usan
  ahora las versiones nativas de la intro (intro.c, componen solo los colores que cambiaron; `host/check` sigue en 0
  distintos). Medido con `MD_BUSYLOG` y `MD_EDPROF` (md_ending.c): el final va a 0,89-1,0 de la velocidad del SNES
  (antes de este trabajo, partes al 0,5).
- **El slogan:** "GENESIS DOES..." con la letra grande blanca de "SEE YOU NEXT MISSION", en las filas 16-17 (justo
  debajo del porcentaje), desde que aparece el porcentaje.
- **Comparación** lado a lado: `tools/compare/final.sh` (como despegue.sh).

### Los tres finales (el tiempo de juego, 7E:09E0)

Menos de 3 horas (Samus sin traje), de 3 a 9 (se quita el casco) y 10 o más (con casco): cambian los sprites y las
paletas de Samus desde los créditos (`CinematicFunction_Intro_Func126/134-145`). Grabaciones del SNES con el tiempo
puesto (`HL_POKE=...,9E0:5` y `9E0:C`; `final.sh` con `HORAS=5` o `12`): `host/check` da 0 cuadros distintos en los
tres. Grupos propios D1/D2/D2B `_5` y `_12` (`END_*_5.bin`, `END_*_12.bin` en `make_inputs.sh`); `ending_log.py`
elige el grupo por el estado (escena, modo, OBSEL, BG1SC, que `host/check` escribe en la línea "f" de `MM_ENDLOG`),
como `ed_want` en la Genesis, que además mira `game_time_hours`.

### El color math del SNES en la Genesis (md_ending.c, en los colores de cada cuadro)

- Color fijo sumado (CGWSEL sin la pantalla secundaria, COLDATA): los destellos blancos que se apagan (la nave, la
  pantalla final) se suman a los colores de las capas que el SNES marca (el fondo, el BG1 del modo 7, los sprites).
- El BG1 sumado a sí mismo (la superficie y las nubes): colores al doble.
- El BG3 azul sumado al traje de Samus (créditos): su azul se suma a los colores del BG.
- Las dos Samus que se cruzan (una se apaga y la otra se enciende, sumadas): se ve la más brillante; las estrellas
  quedan.

Lo que queda: la nave al principio de su escena es tan chica que en bloques de 8x4 casi no se ve (en el SNES son
~10 píxeles); las rayas del BG3 sobre el traje no están (solo su azul); destellos de uno o dos cuadros.

### El cambio de escena del modo 7 al espacio (2026-12-24)

Cuando `CinematicFunction_Intro_Func118` pone BGMODE 1, `md_ending_frame` cargaba el grupo nuevo después de que el
motor dibujara los sprites con los registros del viejo, y armaba las pantallas fijas sin interrupciones durante ~15
cuadros: la Genesis mostraba la lista de sprites vieja con los tiles nuevos (un cuadrado magenta donde el SNES tiene
el planeta). Ahora los sprites (`ed_spr`, `EndingStar`) y los colores del cuadro se arman con el grupo que se va a
cargar (`ed_want`), `ed_load` sube con los tiles la lista de sprites y la CRAM de ese cuadro, y `ed_put_static` no
vuelve a buscar la celda igual a la anterior: el cambio tarda 9 cuadros menos y el final llega 24 cuadros antes. Queda
un cuadro negro (la carga con la pantalla apagada). La elipse negra alrededor del rayo de la explosión y la cúpula del
planeta que el SNES tapa de blanco son la pantalla secundaria sumada (CGWSEL 0x02, CGADSUB 0x11 / 0x33): sin color math
entre capas en la Genesis.
