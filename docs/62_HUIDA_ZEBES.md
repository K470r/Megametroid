# 62 — La huida de Zebes

Pruebas: `tools/compare/huida.sh` (sala por sala, con salto: `SALA=DE4D|DE7A|DEA7|DEDE|96BA|92FD|91F8`) y
`tools/compare/despegue.sh` (la nave).

## El camino

Mother Brain (DD58) → DE4D → DE7A → DEA7 → DEDE (Tourian, salas solo de la huida) → Climb (96BA) → Parlor (92FD) →
aterrizaje (91F8). En Crateria la huida es otro estado de sala (evento 0x0E: 91F8 9261, 92FD 9348, 96BA 9705, 9804
984F, 9879 98C4). El contador lo pone Mother Brain al morir (`timer_status = 2`, `CallSomeSamusCode(0xF)`:
`frame_handler_gamma = Samus_Func3`, que lo baja y lo dibuja); las pruebas lo ponen con pokes.

## Lo arreglado (2026-11-18)

- **Las explosiones al azar** (`RoomCode_GenRandomExplodes` $8F:C1A9: objetos de sprite de las listas 3, 9, 12, 18,
  21 de $B4:BDA8) no se dibujaban: sus spritemaps no estaban en el registro de dibujo (nadie jugó la huida en el PC).
  `mkzobj.explode_keys` las agrega en los estados cuyo código principal las genera (`EXPLODE_CODES`: C120, C124,
  C131, C183, E57C, E5A0, E5A4).
- **El despegue** (`GunshipTop_17-21`, gunship.c): faltaba. Al entrar a la nave con la bomba puesta: los tiles de la
  nave encendida (`$94:C800` → 7600-7FFF del SNES, cinco cuadros: `nt_enemy_vram_copy`, convertidos en el PC con
  `mkzobj.ROOM_VRAM_OPS` del estado 9261, sin copia al cargar), el temblor, el polvo (`stru_86A379`), la subida, la
  aceleración y el estado 38 (`GameState_38_SamusEscapesFromZebes`, game.c: el fundido y el 39).
- **Claves de un estado** (`res/snes_ref/zdraw_estados.log`, `mkzobj.read_state_logs`): las del despegue (el polvo,
  las explosiones) van solo en 9261. En todo 91F8 cambiaban la fusión de colores y las piezas de la nave al llegar de
  Ceres (la regresión daba 867 cuadros distintos).
- `host/check` y `MD_TEST_SETXY_SCROLL` (md_main.c): como `HL_SETXY_SCROLL` de hlref (la cámara sigue a Samus).

En el PC (`host/check` con la grabación del SNES) el despegue da igual al SNES cuadro a cuadro (3 cuadros distintos,
al final, al pasar al 39).

## Los colores que cambian (2026-11-25)

El cielo del aterrizaje en la huida salía de un solo color (el SNES: franjas y nubes moradas) y en Tourian la alarma
ponía azules partes que en el SNES son rojas. La causa era la misma: `mkzebes` junta en un lugar de la paleta de la
Genesis los índices del SNES que al cargar dan el mismo color, y el motor copia a ese lugar el color de uno solo de
ellos; pero los efectos de paleta del estado (palfx) cambian unos y no otros. En Tourian la alarma pone rojos los
índices 56-59 (paleta 3) y no los 5-7 (paleta 0), del mismo azul al cargar; en el aterrizaje la huida cambia 65-71 y
81-91 (el cielo).

`mkzebes.palfx_traj` hace lo del SNES con los datos de la ROM: los bits `palette_fx_bitset` de los efectos del estado
(`FxDef`, byte 13 de cada entrada de `$83`; `LoadFXHeader` $89:AB82) eligen objetos de la lista del área
(`kAreaPalFxListPointers` $83:AC46), y de cada uno se sigue su lista de instrucciones de `$8D` como
`PalFx_ProcessOne` ($8D:C54A): el temporizador, los colores seguidos desde su índice, los saltos de índice
(`ColorPlus`), `Goto`, `DecTimerGoto`, `SetColorIndex`... (1200 cuadros; las preinstrucciones no se siguen: alcanza con
saber qué índices cambian y a qué colores). Cada índice que cambia va con su trayectoria en colores de la Genesis
(`IdxCol`): comparte lugar solo con otro del mismo color que cambie igual. La trayectoria va en la clave del estado
(los estados con efectos distintos no comparten la conversión: 91F8 tiene ahora 9261, 9247 y 922D, el de la lluvia).

Solo separa un índice si en la Genesis cambia de verdad (un efecto que no sale del nivel del DAC del color de la
carga no separa: si no, se agregaban tiles sin nada que ganar). Al juntar colores (con 2 líneas, `MM_MAX_PALS=2` como
en `make`), la distancia entre dos colores es el promedio en el tiempo (`tdist`: un índice negro al cargar que la
lluvia pone gris no se junta con el negro fijo) y los que cambian se juntan primero entre ellos (`side`: juntado con
uno fijo, el lugar sigue al que cambia; el negro de las rocas de la cueva de la huida salía morado).

## El cielo de la superficie (2026-11-25)

En la llegada con lluvia (91F8, estados 9213 y 922D) y en la huida, el cielo (`RoomMainAsm_ScrollingSky`, las filas de
`$8A`) son franjas lisas de grises o morados muy cercanos: en el SNES van de 8 en 8 y en la Genesis, con un nivel del
DAC cada ~30 en lo oscuro, caían casi todos en el mismo color y el cielo salía liso. Tres cosas:

- **La bruma de la lluvia** (fx 0x0A): en el SNES el BG3 de la lluvia se suma a todo (G+1 B+2 de 5 bits en el
  aterrizaje), justo lo que separa las franjas. Estaba apagada (rehacer las tablas del líquido cada cuadro atrasaba
  el juego); ahora va en el tinte (`tint_on`, md_engine.c, como la niebla), que se rehace solo cuando cambia.
- **Los colores del cielo pesan al juntar**: en las salas con cielo `convert` cuenta los píxeles del nivel y del cielo
  (`usage`, `sky`), así las franjas no se juntan antes que colores que casi no se ven.
- **`kCramFine`** (página 7, `mkzebes.cram_fine_table`): para los lugares que usan los tiles del cielo
  (`ZebesGfx.skym`), cuánto sube o baja cada canal respecto del más cercano. Los casi neutros eligen entre gris,
  gris azulado y marrón/oliva por brillo (probados: con verdes las montañas del fondo salían verdes; con lila, rosada
  la franja de arriba); los demás, el brillo más parecido sin torcer el matiz (los morados de la huida). Lo que da
  negro queda negro. `fine_fix` (md_engine.c) rehace esos lugares después de convertir la paleta (con el tinte),
  recordando el último color de cada uno (la tabla solo se lee cuando cambia).

Costo: en la bajada de la nave (el fundido de la llegada, la paleta cambia cada cuadro) el motor tarda unos 16 cuadros
más en ~220; con Samus en la sala, igual que antes.

Prueba: `huida.sh` con `SALA=91F8` y `SALA=DE4D`; la llegada, con la ROM de la regresión (escena zebes, cuadros del
motor 10083-11017) contra hlref con la entrada del bot (`in_z2.txt`, cuadro del SNES = 10757 + cuadro del motor).

## El despegue, cuadro a cuadro con el SNES (2026-12-24)

Comparación con el TAS en los dos sistemas desde que Samus se para sobre la nave hasta el porcentaje (las capturas y
la tabla quedan fuera del repositorio). Lo arreglado:

- **El polvo del despegue** (stru_86A379, lo larga `GunshipTop_18` $A2:AC1B) usa los tiles 0x160-0x1FF que
  `GunshipTop_17` $A2:ABC7 sube de $94:C800. En el estado 9261 sus claves van al juego común, y `mkzobj` las convertía
  con la VRAM de la carga (las copias de `ROOM_VRAM_OPS_NOLOAD` no se hacen al cargar): salían trozos de la nave con
  otros colores debajo de ella. Ahora, en esos estados, lo común se convierte con la VRAM ya copiada (conversor:
  `make full`).
- **Proyectiles del juego común fuera de las salas por cuadro:** `md_draw_eprojs_asm` iba a `zfrz_put`, que lee
  `frz_hc`, `frz_pend` y los registros de la zona del jefe, que solo se llevan con `frz_stream`. En 91F8 dibujaba un
  cuadrado de sprites basura; sin `frz_stream` va directo a `zebes_ep_draw`.
- **La nave encendida:** ~44 tiles por cuadro con las copias de VRAM del enemigo; `vcp_vblank` los escribía con el
  68000 y el vblank pasaba a la imagen, así que la interrupción de la línea 31 llegaba tarde y la parte de arriba de
  la nave salía con los colores del HUD. Ahora un DMA por tile.
- **El fundido de `GameState_38`** ($82:84BD, `HandleFadeOut` hasta INIDISP 0x80): `md_post` usa el brillo también en
  los estados 38 y 39; `zebes_obj_colors` arma la línea 3 ya con el brillo (la interrupción la lee en medio de la
  lógica) y el vblank pone el HUD con `cram_out`.

Lo que queda: el polvo tiene 6 proyectiles y solo se ven 4 (la sala llena los tiles de sprites y el depósito del juego
común tiene 3 lugares); los morados del cielo, las montañas del fondo y las luces oscuras de debajo de la nave son
límites de color (8 niveles por canal). Los relámpagos caen en los mismos cuadros que en el SNES.

## Lo que falta

- **El estado 39** (el final y los créditos, $8B:D443): `nt_unimpl` (docs/46, siguiente bloque).
- **Se acaba el tiempo** en la huida de Zebes (`GameState_36` con el evento 0x0E): `nt_unimpl`.
- Las pruebas con salto no sirven para puertas que se entran desde abajo (Climb → Parlor): sin el impulso hacia arriba,
  Samus cae también en el SNES. Para probar el camino entero hace falta una grabación de la huida jugada.

## Tabla: el despegue y el final contra el SNES, cuadro a cuadro (2026-12-24)

Cuadros de la Genesis con la ROM TAS de main (beta_094, `gdE`); cuadros del SNES por el contador de la lógica
(md_test_done). Las imágenes (capturas, fuera del repositorio) eran: SNES a la izquierda, después la Genesis de main ("antes") y la de la rama
(después de los arreglos). Rojo = diferencia, verde = arreglada, amarillo = queda una parte, azul = límite de la Genesis.

| # | Cuadro Genesis (main) | Cuadro SNES | Qué difiere | Causa probable | Estado | Imagen |
|---|---|---|---|---|---|---|
| 1 | 263330-263600 (despegue) | 245700-245880 | Debajo de la nave, al entrar Samus y despegar, trozos de la nave con otros colores en lugar del polvo gris | El polvo (stru_86A379, lo larga GunshipTop_18 $A2:AC1B) usa los tiles 0x160-0x1FF que GunshipTop_17 $A2:ABC7 sube de $94:C800; en el estado 9261 sus claves van al juego común y mkzobj las convertía con la VRAM de la carga, sin esa copia | Arreglado (13dd991, conversor: hace falta `make full`) | 01_polvo.png |
| 2 | 263500 (con el 1 arreglado) | 245872 | Un cuadrado de 4 sprites basura (tile 736) en una de las nubes | md_draw_eprojs_asm mandaba las entradas del depósito a zfrz_put, que solo vale con los objetos por cuadro (frz_stream); en 91F8 leía frz_hc/frz_pend/zona del jefe sin armar | Arreglado (6dec5fc) | 02_cuadro.png |
| 3 | 263424, 263528, 263544 | 245774, 245861, 245873 | La parte de arriba de la nave (y el cielo) con los colores del HUD (magenta, verde) | GunshipTop sube ~44 tiles por cuadro con las copias de VRAM del enemigo; vcp_vblank los escribía palabra por palabra y el vblank pasaba a la imagen: md_hint_obj (línea 31) llegaba tarde | Arreglado (8697005, DMA por tile) | 03_hud.png |
| 4 | 263790-263830 | 246090-246110 | El SNES funde a negro (nave, cielo y HUD); la Genesis seguía a pleno y el final arrancaba de golpe | GameState_38 $82:84BD funde con HandleFadeOut (INIDISP); md_post solo usaba el brillo en Ceres, cinemáticas y fin de juego; la línea 3 y el HUD de Zebes no lo llevaban | Arreglado (0347b02, f09ea4a) | 04_fundido.png |
| 5 | 263380-263800 | 245600-246000 | Relámpagos: parecía que la Genesis destellaba más | Medido cuadro a cuadro: los 12 destellos caen en los mismos cuadros del SNES (a veces uno más en la Genesis por el desfase de la lógica) | Sin diferencia | - |
| 6 | 263540-263600 | 245850-245880 | Menos nubes de polvo y más chicas que en el SNES | 6 proyectiles del polvo; la sala ya llena los tiles de sprites (393 desde el 880) y el depósito del juego común tiene 3 lugares de 18 tiles (1802-1855, hasta la lista de sprites en 0xE800): 2 de 6 no se dibujan | Pendiente (límite de VRAM; haría falta llevar el polvo por cuadro) | 01_polvo.png (amarillo) |
| 7 | toda la sala | toda la sala | El cielo morado (65,0,65) contra (64,32,72), las montañas del fondo casi no se ven, las luces rojas/azules oscuras de debajo de la nave son negras | Colores oscuros con 8 niveles por canal: (16,16,40), (24,0,8), (8,0,0) caen a negro; el cielo es la elección de kCramFine (docs/62: sin torcer el matiz) | Límite de color de la Genesis | 05_color.png |
| 8 | 264326-264342 | 246679-246682 | Al pasar del modo 7 al espacio: pantalla negra y un cuadrado magenta donde está el planeta durante ~13 cuadros | md_ending_frame cargaba el grupo nuevo después de que el motor dibujara los sprites con el viejo y armaba las pantallas sin interrupciones (~15 cuadros): lista vieja con tiles nuevos | Arreglado (12e0b2f); queda 1 cuadro negro (la carga con la pantalla apagada) | 06_final_cambio.png |
| 9 | 264000-265450 | 246350-247700 | Zebes, las nubes y la nave a bloques; la nave chica no se ve en el destello | Modo 7 a bloques de 8x4 (docs/63) | Conocido (límite) | 07_modo7.png, 10_nave_sale.png |
| 10 | 264700 | 247032 | Elipse negra alrededor del rayo de la explosión (el SNES: gris liso) | El SNES suma la pantalla secundaria (BG2) al BG1 (CGWSEL 0x02, CGADSUB 0x11): lo negro del BG1 sale gris. La Genesis no tiene color math entre capas | Límite de la Genesis | 08_elipse.png |
| 11 | 264850-265000 | 247150-247300 | La cúpula del planeta se ve donde el SNES la tapa de blanco | Igual que el 10 (CGADSUB 0x33, BG2 y sprites en la secundaria) | Límite de la Genesis | 09_cupula.png |
| 12 | 265000-277300 | 247700-249997 | Créditos y pantalla final: iguales salvo el tiempo; "GENESIS DOES..." a propósito | - | Sin diferencia (el final va ahora 24 cuadros antes, más cerca del SNES) | - |
