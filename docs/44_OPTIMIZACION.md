# 44 — Optimización del motor en las salas con enemigos

Objetivo: el mismo juego que el SNES sin perder cuadros en la Genesis. Se mide en cada sala con enemigos (34 de
Crateria + 7 de Brinstar) con la ROM de prueba (entrada grabada `zebes_shoot`) y el visor de salas.

## Herramientas (`tools/perf/salas/`, rutas de esta máquina: ajustar)

- `run.sh [índices]`: compila la ROM de prueba y mide en cada sala (índice de `kViewerRooms`) los cuadros perdidos en
  600 cuadros disparando (300 `X`, 300 `LX`), 400 cuadros después de entrar (la transición de puerta no cuenta).
  También muestra si se llamó algo sin portar (`md_unimpl_count`, mensaje).
- `prof.sh idx [n]`: perfil del 68000 (Genesis Plus GX con `MM_PROF`) en esa sala, por función.
- `hot.py perfil símbolos función rom.out`: dentro de una función, los tramos de 32 bytes que más ciclos llevan, con
  el desensamblado.
- `tl.sh idx`: cuadros perdidos cada 10 cuadros (para ver si es parejo o un pico).

Ojo: el perfil cuenta los ciclos en que el 68000 está parado por una DMA dentro de la instrucción que la arranca.

### Los jefes en su pelea: `tools/perf/jefes/` (2026-12-03)

Para decidir entre dos versiones con un número que no cambie de una corrida a otra. Los cuadros perdidos de
`todas.sh` saltan con cualquier cambio en la disposición del código (Draygon 557 / 30 sin que su dibujo cambiara);
los ciclos de trabajo por cuadro del motor no: la entrada de prueba se lee por cuadro del motor, así que con la misma
grabación la pelea es la misma aunque una versión pierda más cuadros. Dos corridas iguales dan los mismos números.
- `jefes.sh nombre [jefes]`: por jefe compila la ROM de prueba (in_z2.txt + su entrada de `tools/compare`, el salto
  y la posición como `lado_a_lado.sh`; Spore Spawn, Kraid y Crocomire con un patrón sencillo) y mide una ventana de
  la pelea con el perfil (dos corridas restadas). `VAR_FL=-D...` para medir una variante; `RESUMEN=1` rehace el
  resumen. Resultado en `work/perf/jefes/<nombre>/`: `resumen.txt` y un `.rep` por jefe. Unos 10 minutos los diez.
- `cmp.py a b`: trabajo y dibujo de enemigos por cuadro del motor de las dos, con la diferencia; `cmp.py a b jefe`:
  las funciones que más cambian.
- Columnas: cuadros del motor en la ventana, perdidos, trabajo por cuadro del motor (ciclos de la CPU, sin la espera
  del cuadro; el perfil cuenta ciclos del reloj maestro, 7 por ciclo de la CPU), dibujo de enemigos (zebes_obj*,
  zfrz_put, DrawEnemy*, md_putrecs*, WriteEnemyOams) y el trabajo como % de un cuadro (127841 ciclos).

Línea base (después del punto B):

| jefe | % de un cuadro | trabajo/cuadro | dibujo de enemigos | perdidos en la ventana |
|---|---|---|---|---|
| Draygon | 161 % | 206075 | 35337 | 2398 de 6000 |
| Botwoon | 157 % | 200988 | 23461 | 2265 de 6000 |
| Mother Brain | 148 % | 189343 | 45154 | 2740 de 8000 |
| Ridley | 143 % | 182660 | 27033 | 2629 de 8000 |
| Golden Torizo | 128 % | 163805 | 23655 | 1256 de 5000 |
| Kraid | 123 % | 157719 | 27001 | 317 de 1500 |
| Crocomire | 120 % | 153417 | 19201 | 730 de 4000 |
| Phantoon | 113 % | 144951 | 21189 | 898 de 6000 |
| Torizo | 97 % | 123334 | 11360 | 374 de 6000 |
| Spore Spawn | 93 % | 118455 | 13054 | 8 de 5000 |

Lo que más pesa (perfil de la ventana): Draygon `md_post` (12,6 %), `md_hint_lq` (agua), `zebes_obj_draw_slow`;
Botwoon los proyectiles (`md_draw_eprojs_asm`, `ep_preinstr_c`) y su propia lógica (`Botwoon_Func_25/23`); Mother
Brain `md_rbeam_post` (el rayo arco iris), `EnemyMain`, el dibujo pieza por pieza. Ojo: la entrada de Crocomire es
solo esperar (a media ventana no se ve el jefe en la pantalla); falta una pelea grabada.

## Lo que se hizo (2026-10-20)

Cuadros perdidos en las 11 peores salas: 143 → 58 (la peor, 990D: 41 → 5).

1. **Proyectiles del caballo de mar sin portar** (`EprojInit/PreInstr_WalkingLavaSeahorseFireball`): el decomp nombra
   su cabecera `addr_loc_A89E90` (otro banco), el traductor no la reconocía. Las bolas de fuego quedaban quietas en
   (0, 0) para siempre y cada cuadro pasaba por el aviso de "sin portar". Ahora `port.py` toma como cabecera de
   proyectil cualquier dirección que se pase a `SpawnEproj*`. (93AA: 30 → 0 perdidos.)
2. **Tiles de Samus**: el SNES los copia a la VRAM cada cuadro; aquí solo si cambiaron (la DMA para al 68000).
3. **Bloques cambiados** (`lvl_find`): búsqueda directa en su casilla, en línea (antes: llamada + recorrido).
4. **Multiplicaciones y divisiones de 16 bits**: en C, `uint16 * uint16` es una multiplicación de 32 bits por software
   (`__mulsi3`); `Mul16` / `DivMod16` (nt.h) usan `mulu.w` / `divu.w`. También en lo traducido (xlate.py).
5. **Despachos de lo traducido**: tabla ordenada + búsqueda con las últimas recordadas; los proyectiles recuerdan su
   función por casilla y las funciones vacías (nullsub) no se llaman. Las IA de enemigos, igual.
6. `enemy_def` en línea con su caché; colores de los objetos con sus orígenes calculados una vez por sala; el HUD
   convierte solo las celdas que cambiaron; las claves de los proyectiles enemigos usan la misma caché que los
   enemigos.
7. El banco $8C (solo la intro) pasó a bytes: la parte fija de la ROM no entraba en 4 MB.

## Comprobación

- Todas las grabaciones del SNES siguen en 0 diferencias (Crateria, Brinstar, Ceres, ascensor).
- Grabaciones nuevas con `HL_GOD=1` (hlref y check): Samus no muere, 1500 cuadros por sala; antes Samus moría en
  algunas salas a los pocos cuadros y lo de esa sala casi no se probaba (así se escapó el caballo de mar).

## Lo que queda (en orden de peso, sala 92B3 con 4 Yapping Maw y 16 proyectiles de cuerpo)

- Recorrido de los 18 proyectiles (`EprojRunAll`), su dibujo (`md_draw_eprojs_asm`, `md_putrecs`).
- Colisión de enemigos con bloques (`Enemy_MoveRight/MoveDown`, reacciones por tipo de bloque).
- `HdmaObjectHandler`, `md_vblank` (DMA de la lista de sprites), conversión del HUD.

## Lecturas de palabra en direcciones impares (crateria6)

GCC (13, m68k) junta dos lecturas de byte como `p[1] | p[2] << 8` en una lectura de palabra y un `ror.w #8` (paso
"bswap"), aunque la dirección pueda ser impar: en el 68000 eso es un ADDRESS ERROR (pasaba al hacerse bola:
`Samus_AnimDelayFunc_9/12`, tabla de bytes $91:B010). `-mstrict-align` no lo evita; se compila con
`-fdisable-tree-bswap` (`Makefile`). Costo medido: 58 → 61 cuadros perdidos en las 9 salas más pesadas.
Para buscar casos: en el desensamblado, `move.w/move.l (aN)` seguido de `ror.w #8`.

## Las 255 salas (2026-11-25, punto 9)

`tools/perf/salas/todas.sh` (rutas del proyecto; antes `run.sh` con las de otra máquina): compila la ROM de prueba con
`zebes_shoot`, entra a cada sala del visor y cuenta los cuadros perdidos en 300 cuadros disparando quieta y 300
caminando a la izquierda (si cruza una puerta, la transición no cuenta). `perfil.sh índice` da el perfil por función;
`linea.sh índice`, los perdidos cada 20 cuadros. El visor abría la pausa después de cambiar de sala (el START ya usado
llegaba al soltarlo): arreglado (`viewer.c`).

Línea base: **8256 cuadros perdidos** (3599 con Samus quieta) en las 255 salas; 184 pierden alguno; mediana 17 de 600.
Las peores: DC65 (el Torizo muerto que se pudre: `md_corpse_upload` 37 %) 393, Crocomire A98D 293 (`DrawEnemyQueue`
27 %), Mother Brain DD58 230, las de lava de Norfair (~180). En las pesadas la sobrecarga es pareja (15-35 % del
cuadro, también quieta) y el perfil de las 40 peores está repartido: lo que más pesa es `EnemyMain` 5,7 %, `md_post`
4,5 %, el líquido (`lq_prepare` + `md_hint_lq`) 6 %, `HdmaObjectHandler` 3,4 %, `game_frame` 3,3 %, `md_vblank` 3,3 %.
Por archivo: md_engine 26 %, enemy_main 10 %, md_zebes 9 %, port_gen 7,5 %, samus_move 6 %; la espera ociosa ~1 %.

Hecho en esta tanda: `lq_tables` copia los canales de tablas ya recortadas (`kLqExt`, mkmd.py) en vez de recortar y
leer `kCram555` (la lava cambia de color casi en cada cuadro): unos 10 cuadros menos por sala de lava. Total 8199.
Ideas medidas para seguir: `sfx_play` busca el efecto en una lista lineal (~900 ciclos por cuadro); el HUD compara su
mapa entero cada cuadro; `md_hint_lq` escribe 64 colores a mitad de la imagen (el 68000 espera a la VDP).

Segunda tanda (2026-11-26): **8029** (quieta 3524).
- El cadáver que se pudre (DC65: 393 -> 246): la conversión de los tiles en ensamblador (`cp_conv_asm`, igual byte a
  byte que el C: `MD_CP_CHECK`), una suma de cada tile del SNES al convertirlo (3 de cada 4 tiles marcados no cambiaban:
  el pudrirse marca columnas enteras), las entradas ordenadas por tabla (búsqueda binaria) y `md_corpse_dirty` por bytes.
- Crocomire (A98D: 293 -> 214): `ProcessExtendedTilemap` con la copia del banco una vez (lectura de palabra y vuelta de
  bytes) y la suma por fila del cuerpo en el BG2 (`nt_enemy_bg2_transfer`) con Fletcher sobre palabras largas.
- Los índices de la paleta que cambiaron también por bits (`nt_pal_bits`, `nt_pal_dirty`): Mother Brain cambia colores
  lejos entre sí y el rango entero obligaba a rehacer toda la CRAM y el líquido en cada cuadro.
- `sfx_play`: los últimos 4 efectos buscados (la lista tiene ~60 por página).
- Ojo al medir: el visor necesita START mantenido 10 cuadros (con 3, en las salas que van atrasadas no llegaba a verlo
  antes de la derecha y no cambiaba de sala).

## Medición del 2026-12-03 y plan para los cuerpos de los jefes

Las 255 salas (`todas.sh`): **8291 cuadros perdidos** (quieta 3620), 162 salas pierden alguno, mediana 2 de 600.
Desde la segunda tanda (8029) subió ~260: lo agregado después (rayos X, huida, final, jefes) pesa algo. Las peores:
DC65 249, DD58 Mother Brain 222, A98D Crocomire 216, D408 194, B37A 185, D898 179, AC5A 173, A59F Kraid 166,
AEB4 166, A8B9 163, B32E Ridley 146, CD13 Phantoon 111, 92B3 118.

Perfil de las salas de jefes (600 cuadros disparando):
- Crocomire (A98D): `DrawEnemyQueue` 15 % (ahí está `ProcessExtendedTilemap`, inlineada: copia ~1000 palabras del
  cuerpo al BG2 en cada cuadro), `nt_enemy_bg2_transfer` 4,7 %, `nt_ram_set_w` 1,9 %: ~22 % del cuadro.
- Ridley (B32E): `zebes_obj_draw` 4,9 %, `md_putrecs_t` 4,6 %, `DrawA6Spritemap` 2,3 %: ~12 % en dibujar el cuerpo
  pieza por pieza (spritemaps extendidos).
- Phantoon (CD13): `phantoon_wave` 14 % (la onda: otra cosa). Kraid (A59F): `EnemyMain` 10 %, proyectiles.
- Mother Brain (DD58): repartido (`EnemyMain` 7 %, colores 4 %, líquido 4 %).

### Punto A: no volver a copiar el BG2 del jefe si no cambió

Hoy `ProcessExtendedTilemap` ($A0:96CA) copia el trozo de tilemap a `tilemap_stuff` en cada cuadro, aunque sea el
mismo; después `nt_enemy_bg2_transfer` suma cada fila y solo sube las que cambiaron. Se gasta en la copia.
1. Anotar por cuadro la secuencia de trozos copiados (banco, spritemap). Si es igual a la del cuadro anterior, no
   copiar.
2. Seguridad: otro código puede escribir en `tilemap_stuff` entre medio (Crocomire_Func_57; Ridley lo usa como
   variables). `nt_enemy_bg2_transfer` ya suma las filas: si con la copia saltada alguna fila no coincide con la suma
   guardada, rehacer la copia de la secuencia y volver a sumar. Entre el dibujo y la NMI no corre lógica del juego,
   así que el resultado es el del SNES.
3. Medir el trozo de `DrawEnemyQueue` que es copia (Crocomire, Draygon, Phantoon) y comparar lado a lado
   (`lado_a_lado.sh`) y con `host/check` (estado igual al del SNES).
Esperado: la mayor parte del 15 % de Crocomire en los cuadros en que la boca no se mueve.

**Hecho (2026-12-03)**: `ProcessExtendedTilemap` anota la secuencia del cuadro (hasta 4 trozos de un banco; Crocomire
llega a 4) en 12 bytes (la RAM de la partida está justa: la ROM de prueba no entraba con más). Si coincide con la del
cuadro anterior, no copia; `ext_tilemap_frame_end` (en `QueueEnemyBG2TilemapTransfers`) pregunta a la plataforma si
las filas que se suman son las subidas (`nt_enemy_bg2_unchanged`): si sí, no hay nada que subir; si no, rehace la
secuencia en orden y sube como siempre. En el PC no se sabe lo subido: salta y rehace siempre (así se prueba el rehacer).
- PC: `zcover` en las 8 salas de jefes, 3000 cuadros cada una: registro idéntico byte a byte al de antes.
- Genesis: la pelea con Crocomire (entrada de work/croco), imagen por cuadro del motor contra la versión anterior:
  igual salvo 27 cuadros con 1-17 líneas del borde de la lava (líneas 190-222, la interrupción horizontal: depende del
  momento exacto, docs/41) al empezar; del cuadro 13041 al 18490, idéntica.
- Cuadros perdidos: Crocomire 216 -> 165, Kraid 166 -> 153; el resto igual (Phantoon cambia los trozos casi en cada
  cuadro). La sala 235 del visor (DA60) se rompe a los ~420 cuadros también en la versión anterior: su cifra no sirve.

### Punto B: cuerpos de varias piezas preparados de antemano en Zebes

En Ceres (`mkmd.py`, claves de tipo 7) el cuerpo de Ridley se dibuja de una vez. En Zebes `DrawEnemyExtSpritemap`
devuelve 0 y cada pieza busca su clave (`zebes_obj_draw`) y arma sus sprites. Spritemaps extendidos dibujados
(zcover): Phantoon 15, Crocomire 5, Ridley 9, Torizo dorado 46, Spore Spawn 11, Draygon 22, Kraid 22, piratas
(B2, de 1 a 38 por sala).
1. `mkzobj.py`: una clave "enemyext" por (banco, spritemap extendido, paleta, tiles) con los registros de todas sus
   piezas juntos y los desplazamientos sumados (como `key_pieces` de mkmd.py; sin los trozos 0xFFFE). Los mismos
   tiles: no ocupa VRAM. El congelado y el destello, derivados como hoy.
2. `DrawEnemyExtSpritemap` en Zebes: buscar esa clave y dibujarla de una vez (un `md_putrecs`); si no está, como hoy.
3. Primero Ridley (B32E) y Crocomire; después el resto según lo que dé la medición. Juntar piezas en sprites más
   grandes (como Ceres) solo si hace falta por el límite de sprites por línea: necesita tiles nuevos.
4. Verificación: zcover + `zmiss.py` (ninguna clave nueva sin convertir), lado a lado en B32E, A98D, CD13.
Esperado: la mayor parte del ~12 % de Ridley, y algo en Phantoon, Draygon y el Torizo dorado.

**Hecho (2026-12-03)**: `mkzobj.py` lee las líneas `enemyext` del registro de dibujo (sin el destello 0000 ni el
congelado 0C00; `zmiss.py` las saca de zcover: 174 nuevas en `zdraw.log`) y, después de convertir las piezas, arma
cada spritemap extendido con los registros de sus piezas desplazados (sin los trozos 0xFFFE); si falta alguna pieza o
la clave choca, no va. No en las salas por cuadro (`STREAM_ROOMS`: Kraid, Draygon, Mother Brain; base 0), y
`zebes_obj_whole()` evita buscarlos allí (no llenan la zcache). Resultado: 174 de 181 armados (Spore Spawn 4 de 11).
`WriteEnemyOams` dibuja el entero cuando está y, si el enemigo no usa trozos del BG2 (0x8000), termina; si no, pieza
por pieza como antes. Ojo: `make_data.sh` manda la salida de error de `mkzebes.py` a /dev/null; el aviso
"spritemaps extendidos enteros: n de m" se ve corriéndolo a mano sobre una copia de `res/gen/engine`.
- **Solo donde ganan** (`mkzobj.WHOLE_ROOMS`: Spore Spawn 9DC7, Crocomire A98D, Ridley B32E). El conversor marca el
  objeto de la sala (`stream` bit 1, 2) y `zebes_has_whole` (frz_setup) evita buscarlos en las demás: en Phantoon el
  cuerpo se buscaba escondido y cada fallo, aunque estuviera en la zcache, iba al camino lento en C; en B62B los
  piratas dibujan cuadros que el registro no vio (siempre se buscan sin estar; recordar el último fallo por enemigo
  no alcanzó). A521 no los arma (faltan piezas de sus piratas). Además el ensamblador de `zebes_obj_draw` devuelve 0
  con un fallo ya buscado (antes saltaba a `zebes_obj_draw_slow`): eso también acelera el dibujo pieza por pieza.
- **Corrección (Spore Spawn)**: la clave del entero era la misma que la de un spritemap normal de la misma dirección
  (A5:EE6F y otras seis: `zdraw.log` las trae de las dos clases; también en A521, por eso "faltaban piezas"). El entero
  no se armaba y `DrawEnemyExtSpritemap` dibujaba la normal: la vaina casi no se veía, y parte del -21,7 % de 9DC7 era
  eso. Ahora la clave del entero lleva `tiles | 0x2000`. Con la vaina dibujada (jefes.sh, pelea de Spore Spawn):
  dibujo de enemigos 12963 -> 15367 por cuadro (+18,5 %), trabajo 114130 -> 116095 (+1,7 %), sin cuadros perdidos;
  pieza por pieza sería 17289 (los enteros siguen ganando: -11,1 %). Las explosiones de su muerte (y las de Draygon)
  no estaban en ningún registro: `mkzkeys.py` agrega lo que crean las instrucciones recorridas (CreateSpriteAtPos,
  SpawnEprojWithRoomGfx con la lista elegida por el parámetro).
- **Cómo se mide**: los cuadros perdidos de `todas.sh` cambian con cualquier cambio en la disposición del código
  (Draygon 557 / 30 sin que su dibujo cambie): para decidir, los ciclos de dibujo de enemigos (`perfil.sh`: zebes_obj*,
  DrawEnemy*, putrecs, WriteEnemyOams) en la sala y en la pelea grabada (`in_z2.txt` + `tools/compare/X_in.txt`, la
  entrada se lee por cuadro del motor: la pelea es la misma aunque una versión pierda más cuadros).
- Ciclos de dibujo de enemigos, antes (sin enteros, con el ensamblador viejo) / ahora: 9DC7 -21,7 %, A521 -2,3 %,
  A98D -12,4 %, B32E -28,6 %, B62B -13,2 %, CD13 -3,4 %, D913 -5,6 %, DE7A/DEA7/DEDE -1 a -2 %. En la pelea (16 mil
  cuadros): Ridley 680,7 M / 545,5 M (-19,9 %), Phantoon 595,1 M / 542,7 M (-8,8 %).
- Imagen: las peleas de Ridley y Phantoon con y sin enteros, iguales salvo líneas sueltas por el tiempo del barrido
  (1 a 3 por cuadro) y el borde del círculo de la explosión de Ceres (ya en la regresión).
- Regresión: las mismas diferencias que main desde el cuadro 10083 (Ceres 463, Zebes 910).
- `perfil.sh` entraba a la sala antes de tiempo (11700 en vez de 11800 de `todas.sh`): medía siempre lo mismo.

## Punto 7, tanda del 2026-12-03 (`jefes.sh`, ciclos de trabajo por cuadro del motor)

Tres cambios, medidos con `tools/perf/jefes/jefes.sh` (base `base1203b` / después `wc1`):
1. **Draygon, la tabla de alturas del BG2** (`draygon_bg2`, md_engine.c): la tabla `rot_h` se rellenaba entera en
   cada cuadro y se subía por DMA aunque fuera la misma. Ahora se compara con la tabla misma (el valor de arriba, el
   del tramo y sus bordes; un byte de banderas `rot_hf`, la RAM de la partida no da para más) y, si es igual y ya se
   mostró, ni se rellena ni se sube. Lo demás que usa `rot_h` (círculo de la bomba, cielo, onda de Phantoon, giro)
   borra la marca.
2. **Spritemaps extendidos** (`WriteEnemyOams`): las entradas (x, y, spritemap) se leen por palabras con el giro de
   bytes (`nt_le16_al`); si la tabla está en dirección impar (Draygon, Phantoon), cuatro palabras alineadas dan las
   tres. Comprobado con un modo de prueba que lee de las dos formas: 0 diferencias (Mother Brain 27298 piezas pares,
   Draygon 23725 impares, Phantoon 28712 impares, Crocomire 37977 pares).
3. **`WriteColorsToPalette` / `WriteColorsToTargetPalette`** escritas a mano en enemy_main.c (salen de port_gen.c):
   leen el banco directo y solo marcan la paleta sucia si el color cambió. Es lo que más ayuda a Mother Brain.

| jefe | antes | después | | cuadros perdidos |
|---|---|---|---|---|
| Torizo | 122289 | 122090 | -0,2 % | |
| Spore Spawn | 116095 | 116128 | 0 | |
| Kraid | 150924 | 150400 | -0,3 % | |
| Crocomire | 156911 | 155598 | -0,8 % | 943 -> 909 |
| Phantoon | 142819 | 142412 | -0,3 % | |
| Botwoon | 165062 | 165102 | 0 | |
| Draygon | 191690 | 187976 | -1,9 % | 2999 -> 2825 |
| Torizo dorado | 152055 | 151701 | -0,2 % | |
| Ridley | 184741 | 184735 | 0 | |
| Mother Brain | 196343 | 182108 | -7,3 % | 4278 -> 3389 |

Imagen: las peleas comparadas cuadro a cuadro, solo diferencias de tiempo (paridad del destello, el cuerpo que se
sube por partes, la línea 33 del marcador). Regresión: Ceres 460, Zebes 907 desde el cuadro 10083, como antes.
Descartado: recortar las escrituras de color del líquido (`md_hint_lq`, ~127 por cuadro en Ridley): solo ~10 % se
repiten.

4. **Lecturas de banco del código traducido siempre en línea** (`port.py`: `BW_XX`/`BB_XX` con
   `always_inline`). port_gen.c va con -Os y gcc dejaba `BW_A9`, `BW_A4`, `BW_A7`... como funciones: una llamada por
   palabra (1,8 % del cuadro en Mother Brain, 1,9 % en Crocomire, 1,2 % en Kraid). Medido (`wc1` / `bw1`): Mother
   Brain 182108 -> 178847 (-1,8 %), Crocomire 155598 -> 153458 (-1,4 %), Kraid -0,8 %, Ridley -0,4 %, Botwoon
   -0,4 %, el resto -0,1 a -0,2 %; ninguno peor. Regresión: Ceres 459, Zebes 906 desde el cuadro 10083.

5. **`EnemyMain`**: la caché de la IA se indexa con el enemigo del bucle (un desplazamiento y una máscara) y la
   comprobación de pantalla y la cola de dibujo leen `cur_enemy_index` una sola vez (el original la vuelve a leer
   ahí: se respeta). Medido (`bw1` / `em1`): Kraid y Mother Brain -0,3 %, Phantoon -0,2 %, el resto -0,0 a -0,1 %.
   `host/check` con la pelea de Crocomire: las mismas 6 diferencias de antes (cambios de sala).
   Lo que queda en `EnemyMain` es repartido (choques de los enemigos de varias cajas, instrucciones): poco más que
   sacar sin rehacerlo entero.

6. **`HdmaObjectHandler`**: lo pesado es la onda de la lava y el ácido (`HdmaobjPreInstr_LavaAcidBG2YScroll`, funciones 2
   y 3): 16 palabras por cuadro leídas del banco 88 una a una. Ahora es un bucle de 16 (`LavaWave16`) que lee la tabla
   directo cuando está alineada. Medido (`em1` / `hd1`): Golden Torizo -0,8 % (perdidos 974 -> 930), Ridley -0,8 %
   (3508 -> 3420); el resto igual (Mother Brain +0,3 %, ruido del reparto de cuadros). Regresión y `host/check`
   iguales que antes. Lo demás del manejador (despacho por cuadro, bucle de los seis canales) pesa poco.

7. **Estelas de los rayos** (`DrawPlayerExplosions2` → `HandleProjectileTrails`, ~5 mil ciclos por cuadro en Ridley):
   se probó recorrer los 18 lugares de a dos con lecturas de 32 bits; no cambia nada (en las peleas el rayo dispara
   todo el tiempo y los lugares casi nunca están vacíos). Descartado: el costo es dibujar las estelas.
8. **Proyectiles de los enemigos**: el recorrido de los 18 lugares vacíos cuesta ~1,3 mil ciclos en `EprojRunAll` y
   ~1,4 mil en `md_draw_eprojs_asm` (dos llamadas por cuadro, una por prioridad). La lectura de a dos (`tst.l`) en los
   dos empeora donde hay muchos proyectiles (Spore Spawn +0,9 %, Botwoon +0,3 %): descartada. Lo que queda:
   `EprojRunAll` ya no escribe `eproj_index` en los lugares vacíos (nadie lo lee hasta el próximo; al terminar en un
   lugar vacío queda en 0 como en el original). Medido (`hd1` / `ep2`): todos -0,0 a -0,1 %, Mother Brain -0,3 %;
   ninguno peor.
9. **Espacio de la ROM**: el código y los datos fijos (debajo de 0x300000, donde empieza la página de sonido) ya casi
   no entran: a la ROM normal le quedan ~12 KB y a la de prueba de Mother Brain (`jefes.sh`: entrada de 8000 cuadros y
   el visor de salas) le quedaban menos de 50 bytes. La entrada de prueba (`tools/conv/rle_test_input.py`) lleva ahora
   el largo del tramo en los 4 bits bajos de los botones (que el SNES no usa): una palabra por tramo de hasta 15
   cuadros en lugar de dos (`kTestRle` de Mother Brain 8,6 -> 5,3 KB).

Lo que sigue (por peso): `EnemyMain` (en Kraid 13,8 mil ciclos por cuadro con ~8 enemigos: casi todo es el bucle
mismo, ~775 ciclos por enemigo, y las instrucciones de los enemigos), `HdmaObjectHandler`, proyectiles (`md_draw_eprojs_asm`,
`EprojRunAll`), estelas de las explosiones de Samus (`DrawPlayerExplosions2`, ~6,7 mil ciclos en Botwoon), la onda de
Phantoon y el choque de enemigos con bloques. Y, aparte, el parpadeo de las garras de Crocomire (docs/59): la subida
atómica de la caché del cuerpo se pasa del vblank.
10. **HUD** (`hud_prepare`, md_engine.c): comparaba las 96 celdas de `hud_tilemap` con las mostradas en cada cuadro
   (48 `cmpm.l`, ~1,4 mil ciclos). Ahora cada escritura pone `hud_tm_dirty` (hud.c, la pausa, el minimapa, Ceres y los
   caminos por dirección de nt_ram.c: `nt_clear_ram` y `nt_ram_set_b` cuando la variable es `hud_tilemap`) y solo
   entonces se mira; cada 16 cuadros (`md_frame_count & 15`) se compara igual, como red de seguridad. Comprobado con
   `-DMD_HUD_VERIFY` (cuenta los cambios sin marcar, `hud_verify_miss`): 0 en intro, Ceres, Zebes y las 10 peleas de
   `jefes.sh`; el control (sin las marcas de los dígitos) llega a 255. Medido (`im3` / `hd2`): -0,3 % (Golden Torizo)
   a -1,4 % (Mother Brain), menos cuadros perdidos en todos. Regresión: las mismas diferencias. La RAM está justa al
   byte: con un contador propio para la red de seguridad las ROM de prueba de `jefes.sh` ya no entraban (`.gamehi`).
