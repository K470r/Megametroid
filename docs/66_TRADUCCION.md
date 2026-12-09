# 66 — Textos en inglés y español: qué se puede traducir hoy

El idioma se elige en OPTION MODE (ENGLISH TEXT / SPANISH TEXT: `g_lang`, `src/front/menu.c`) y desde docs/65 queda
guardado en la SRAM (0x2000: "MM", idioma, cancelar ícono, caminar hacia atrás); al encender se lee
(`menu_load_options`). `g_lang` vive fuera de las variables del juego (`reset_game_vars` no lo toca): el juego puede
leerlo en cualquier momento.

Regla de los textos: el inglés sale de tu ROM al compilar; el español va en `tools/lang/` (en git: es texto nuestro,
no de Nintendo). Las letras con tilde, la Ñ, ¿ y ¡ se dibujan a partir de las letras de la ROM (la tilde en la fila
de arriba, como hace `make_menu_data.py`).

## Inventario

| texto | de dónde sale | ¿traducible? |
|---|---|---|
| Menú de partidas y opciones (SAMUS DATA, NO DATA, TIME, ENERGY, EXIT, OPTION MODE, controles, ajustes especiales, copiar y borrar partidas con sus preguntas) | `tools/lang/menu.txt` (clave \| inglés \| español) | **sí, ya funciona** |
| Mapa de la partida: "PLANET ZEBES" y los nombres de las áreas (sprites), "MAP SCROLL / START / CANCEL" (pie del marco) | spritemaps del menú ($82) y $81:B14B (docs/67) | **no todavía**: los nombres de las áreas no se traducen; "PLANET ZEBES" y el pie, como las cajas de mensaje |
| Intro: "THE LAST METROID IS IN CAPTIVITY..." y las 5 páginas del diario de Samus | el motor dibuja el texto del SNES (objetos de texto $8C, fuente de la ROM: `mkintro.py`) | **sí, ya funciona** (`tools/lang/intro_es.txt`, ver abajo); las voces siguen en inglés |
| Cajas de mensaje (ítems obtenidos, "¿guardar?", MAP DATA, ENERGY RECHARGED, etc.: 28) | mapas de tiles del banco $85 (`kBank85_MsgBox`, msgbox.c) dibujados con la fuente del BG3 | **hecho**: `tools/lang/msgbox_es.txt` (ver abajo) |
| Pausa: MAP / SAMUS / EQUIPMENT, los nombres de los ítems y de las áreas, START/L/R | tiles y mapas de la ROM (`mkpause.py`) | **hecho**: `tools/lang/pause_es.txt` (ver abajo) |
| Fin de juego: GAME OVER, FIND THE METROID LARVA!, TRY AGAIN?, YES (RETURN TO GAME), NO (GO TO TITLE) | mapas de menú de la ROM ($81) | **hecho**: `tools/lang/gameover_es.txt` (ver abajo) |
| Final: la nave (THE OPERATION WAS..., CLEAR TIME), los créditos y la pantalla final (SEE YOU NEXT MISSION, YOUR RATE FOR...) | sprites y filas de la ROM (`mkending.py`) | **hecho**: `tools/lang/ending_es.txt` (ver abajo); los nombres del equipo no se traducen |
| "GENESIS DOES..." (debajo del porcentaje) | `mkending.py` (letras grandes) | **no se traduce** (decidido: es el eslogan del comercial) |
| HUD (energía, misiles: números e íconos) | tiles de la ROM | no tiene palabras |
| Título (© 1994 Nintendo) | imagen de la ROM | no se traduce |

## Cómo seguir (propuesta)

1. Un archivo por pantalla en `tools/lang/` con el mismo formato que `menu.txt` (clave | inglés | español). Para los
   mapas de la ROM, la columna en inglés es solo referencia: el inglés se sigue dibujando con el mapa original y el
   español se arma con las letras de la misma fuente (la tabla letra -> tile se saca de la ROM, como en
   `make_menu_data.py`).
2. Los conversores generan las dos versiones y el motor elige con `g_lang` en el punto donde hoy copia el mapa
   (msgbox.c, la pausa, gameover.c, el final, la intro).
3. Por pantalla, el límite de letras (las cajas de mensaje tienen un ancho fijo; la pausa, recuadros).

Orden acordado: intro (hecha), cajas de mensaje (hechas), pausa (hecha), fin de juego (hecho), final (hecho; todo menos "GENESIS DOES..."), mapa de la
partida.

## El japonés (después)

Decidido: una sola ROM con tres idiomas (ENGLISH / SPANISH / JAPANESE TEXT; `g_lang` 0/1/2), cuando el español esté
completo. El japonés del SNES (`japanese_text_flag`) solo agrega subtítulos: la intro (`CinematicFunction_Intro_DrawInitJpn`,
`CinematicBgInstr_HandleCreateJpnText_Page1-5`: objetos de modo 7 con el texto), letreros de las cinemáticas
(cinematic.c, ceres_ridley.c, la bomba de Mother Brain en sm_a9.c). Lo demás sigue en inglés.

## La intro en español (2026-12)

- **Texto**: `tools/lang/intro_es.txt`, una sección por página (`[captivity]`: hasta 3 líneas de 24 letras; `[page1]` a
  `[page5]`: hasta 10 líneas de 30). Una página vacía sale en inglés. Letras: A-Z, 0-9, `. , ' : ! ¡` y Á É Í Ó Ú Ü Ñ
  (en la primera página, solo A-Z `. ,` y las tildes). `¿` y `?` no están en la fuente de la ROM.
- **El diario** (`mkintro.py`, `intro_es`): con el mismo formato que las listas del SNES ($8C:C383...: cada letra es
  un objeto con su tiempo, posición y forma) se arma una lista por página y los objetos de las letras nuevas, en
  `kIntroEs8C` (página fría 7). En `intro.c` esas direcciones son "virtuales", por debajo de $8000 (`C8W`/`C8B`; en
  el banco no hay nada ahí): `SpawnCinematicBgObject` cambia la lista de cada página por la española si `g_lang`
  (`IntroLangList`). Así el tiempo de cada letra, el sonido, el brillo y el cursor son los del juego.
- **Tildes**: las líneas van en filas alternas: la letra con tilde es un objeto de 1x2 (la marca en la fila libre de
  arriba, pegada a la letra), y brilla junto con ella. La marca son tiles nuevos de BG3 (0x90-0x92: ninguna escena
  los usa) que `mkintro.py` agrega a la VRAM del SNES que convierte y a las tablas del grupo TEXT. Al borrar la página
  el juego limpia las filas 4-23; en español también la 3 (`IntroEsClearRow3`). ¡ es el ! volteado.
- **La primera página** ("EL ÚLTIMO METROID..."): el mapa de BG3 inicial en español (fuente de 8x16), en
  `kIntroEs8C`; `IntroGfx` (md_intro.c) lo copia en vez del de la ROM. Las letras con tilde tienen su propia mitad de
  arriba con la marca en las 2 líneas vacías.
- **"CERES STATION WAS UNDER ATTACK!!"** (después del diario, `[ceres]`): su lista ($8C:D511) tiene el formato de
  las páginas; va en la palabra 7 de `kIntroEs8C` (la 6 es el mapa) y `IntroLangList` la cambia igual. El final de
  la lista (borrar el texto, más instrucciones) se copia tal cual. (2026-12)
- **"SPACE COLONY"** (al llegar a Ceres, `[space]`: COLONIA ESPACIAL): también es una lista de objetos de letra
  ($8C:D629, BG1 de 4bpp con las letras en $6000), pero de una sola fila y con solo las letras de SPACE COLONY. La
  lista española (palabra 8 de `kIntroEs8C`) usa los objetos ingleses y uno nuevo para la I, con el tile 0x1FC (vacío
  en el SNES); en la Genesis `mkintro.py` dibuja ahí la I (solo en el plano A del grupo FLIGHT). Centrada en las
  mismas columnas. (2026-12)
- Las letras que el español usa y el inglés del diario no (la J de "DEJÉ" no se veía) se agregan a las tablas del
  grupo TEXT (solo las que se usan: la página 19 está justa).
- En inglés la intro no cambia (regresión: 0 distintos).

## Las cajas de mensaje en español (2026-12)

- **Texto**: `tools/lang/msgbox_es.txt`, una sección `[n]` por mensaje ($85:869B). Las líneas van en orden a las filas
  del inglés que tienen texto: en MAYÚSCULAS la del nombre (centrada; con `<` empieza donde el inglés), con `~` la de
  las instrucciones en minúsculas, donde `{0}`, `{1}` son los íconos y el botón del inglés en su orden. El 27 (roto en
  el juego) queda en inglés.
- **Los mapas** (`tools/conv/mkmsges.py`, desde `mkmd.py`): mapas completos de cada caja, con los bordes, para poder
  poner la tilde de una mayúscula en la fila de arriba (Í de ENERGÍA, SÍ). Las celdas nuevas (minúsculas, tildes, ¿)
  son palabras del BG3 con tile 0x200 o más (el SNES no tiene esos tiles): `mkmd.py` les da sus píxeles y entran en
  `kMsgCells`/`kMsgTiles` como las demás (163 tiles de 256). Las minúsculas copian el estilo de las palabras del juego
  (tiles 0xB0-0xCB: altura de la x en las filas 1-5, un píxel entre letras); los íconos de dos filas se mueven con su
  parte de arriba y la posición del botón se recalcula.
- **kMsgEs** (página fría 7, 7,8 KB): desplazamiento del mapa de cada mensaje, la posición del botón y las filas 3-4 de
  la confirmación de guardar en sus 3 variantes (SÍ con la tilde, que cambia de color con la palabra). `msgbox.c` (solo
  Genesis, con `g_lang`) copia el mapa español sobre el inglés en `WriteMessageBoxTilemap`, usa su botón
  (`SpecialButtonOffs`: el ícono de disparo o la A de correr van ahí) y en `ToggleSaveConfirmationSelection` copia
  las filas 3-4.
- Probado en el emulador: estación de mapa, guardar (cambio SÍ/NO), la bola, y forzando el número de mensaje: misil,
  acelerador y bombas. En inglés las cajas no cambian.

## La pausa en español (2026-12)

- **Texto**: `tools/lang/pause_es.txt` (INGLÉS = ESPAÑOL por secciones: rayos, equipo, títulos de los recuadros,
  MODE / RESERVE TANK, áreas, botones de abajo). SAMUS, SPAZER, PLASMA, START y los nombres propios de las áreas
  quedan igual; WRECKED SHIP es NAVE HUNDIDA y COLONY (Ceres) COLONIA. Los nombres de las cajas de mensaje se
  igualaron a los de la pausa (BOLA MORFOSIS, BOLA RESORTE, BOTAS SUPERSALTO).
- **Las letras** (`tools/conv/mkpause_es.py`, desde `mkpause.py`): en la pausa las palabras son dibujos enteros, con
  letras de 4x5 (equipo, MODE, RESERVE TANK), 4x6 (títulos), de 8 filas (MAP) o de trazo doble (EXIT) que cruzan los
  tiles. Las letras salen de las palabras inglesas y las que faltan (F y Z; R, V y J de los títulos; S, A, L, R e I de
  SALIR) se dibujaron con el mismo estilo. Los textos se vuelven a dibujar en tiles nuevos, los números 0x300-0x3FF del
  BG (108 tiles), con los mismos colores (el reparto de colores de la pausa no cambia). Los títulos se centran en su
  recuadro con las tapas y el borde corridos. Los nombres de las áreas usan las letras de 8x8 que ya están.
- **El motor**: `kPzEsSrc`/`kPzEsW` (el mapa de texto de $82 que cambia y sus palabras en español) los usan
  `CopyFrom82` (equipo, MODE, RESERVE TANK) y `pz_label` (nombre del área, también en el mapa de la partida);
  `kPzEsPmt` se escribe encima de 7E:3000 después de `LoadPauseScreenBaseTilemaps` (títulos en 7E:3800, botones en
  7E:3640, que `pz_plane_b` también dibuja). Solo con `g_lang` y en la Genesis.
- Probado en el emulador: mapa y equipo con todo, objetos sin equipar (paleta gris), modo AUTO y MANUAL, la nave. En
  inglés no cambia (regresión: intro 0, Ceres 486, Zebes 933).
- **El mapa de la partida** (2026-12): el pie (MAP / SCROLL, START, CANCEL; `[pie]` de `pause_es.txt`: MOVER / MAPA,
  JUGAR, VOLVER) es `kPzEsFsel` (las filas 25-29 de $81:B14B con las palabras cambiadas, letras de 8x8 desde la misma
  columna), que `pz_plane_b` usa con `g_lang`; sus palabras van en la tabla de la pausa. En el planeta, "PLANET ZEBES"
  y "WRECKED SHIP" son sprites de $82 (`mkfilemap.py`): en español (`[areas]`) PLANETA ZEBES con las letras grandes
  (centrado) y NAVE / HUNDIDA con las chicas (escalonado como WRECKED / SHIP); `kFmSprIdx` tiene 28 entradas
  (+14 en español, `fm_spr`).

## Las huidas en español (2026-12)

- **Texto**: `tools/lang/huida_es.txt`: `[ceres]` (EMERGENCIA; AUTODESTRUCCIÓN ACTIVADA / EVACUEN LA COLONIA / DE
  INMEDIATO) y `[zebes]` (¡BOMBA DE TIEMPO ACTIVADA! / ¡ESCAPA DE INMEDIATO!).
- **Sin tocar la lógica**: el juego escribe una letra por vez (la máquina de escribir de $A6:C2A7; "EMERGENCY" de una
  vez, $A6:C15D) en una celda del BG. `tools/conv/mkhuida_es.py` (desde `mkmd.py`) arma por línea qué letras
  españolas salen con cada letra inglesa (la parte proporcional, como el final), y `esc_es` (md_engine.c) las pone en
  vez de la inglesa: en Ceres desde `EscapeTextCell`, en Zebes desde `esc_scan` (md_zebes.c). No guarda estado: sale
  de la celda de la letra inglesa. Las líneas empiezan en la columna de la inglesa (EMERGENCIA, centrada).
- **Letras**: en Ceres las del BG3 (0x3582 / 0x3982 + letra, en `kEscText` de la sala de Ridley); la tilde de la Ó
  va en la fila de arriba (las líneas van en filas alternas) con un tile dibujado por `mkhuida_es.py`. En Zebes la
  fuente de la huida (A-Z y !, `kZebesEscFont`); ¡ es el ! volteado (bit 0x8000 en `esc_q`).
- **"PLANET ZEBES"** en el viaje a Zebes después de la huida de Ceres (`[viaje]`: PLANETA ZEBES): es el spritemap
  $8C:9654 (una letra de 8x8 por pieza; el planeta en modo 1 no tiene texto). `mkmd.py` agrega a la sala C002 la
  clave (9654, chr | 1) con las mismas letras en español (la A que falta es la de PLANET), centrada
  (`mkhuida_es.spr_letters`), y `DrawCinematicSpritemap` la busca primero con `g_lang`, como el final.
- Probado en el emulador: la huida de Ceres (con la tilde) y PLANETA ZEBES (entrada de la regresión `full.s` con
  `g_lang`), COLONIA ESPACIAL (intro), el planeta y el mapa del área de la partida (`partida.sh`). NAVE / HUNDIDA,
  dibujado desde `kFmSprRecs`; la huida de Zebes, simulando `esc_es` con la tabla (llegar a Mother Brain en el
  emulador no es práctico). En inglés no cambia (regresión: intro 0, Ceres 494, Zebes 938).

## El fin de juego en español (2026-12)

- **El texto**: `tools/lang/gameover_es.txt` (clave = texto): FIN DEL JUEGO, ¡ENCUENTRA LA LARVA METROIDE!,
  ¿INTENTAR DE NUEVO?, SÍ (VOLVER AL JUEGO), NO (IR AL TÍTULO). Es el mismo menú al morir en Zebes, al acabarse el
  tiempo en Ceres y en la huida de Zebes (gameover.c, docs/64).
- **Las letras** (`tools/conv/mkgameover_es.py`, desde `mkmd.py`): las grandes (dos tiles de alto) y las chicas son
  las de la fuente del menú que ya está en la VRAM del SNES (F = arriba de la E con su abajo propio, I y T comparten el
  abajo, etc.). Se dibujaron 4 tiles en tiles vacíos de esa VRAM (0x28, 0x29, 0x2A, 0x2E): ¡ y ¿ (el ! y el ? girados,
  con la sombra de la fuente rehecha abajo a la derecha) y la tilde de la Í, chica y grande, en la fila de arriba.
  Cada texto queda centrado donde estaba el inglés; SÍ / NO y sus paréntesis en las mismas columnas.
- **El motor**: en la Genesis el BG1 del menú es la "sala" C0FF (el texto ya puesto). Sus tiles ahora incluyen los del
  español y hay un segundo plano A, `kRoomPlaneA_C0FE`, paginado como los demás bloques de las cinemáticas
  (mkzebes.py). `load_room_vram` y `room_blob_page` lo eligen con `g_lang`; no hay otra sala, porque lo común de la
  ROM no tiene lugar para otra (`kMdRooms`, sus claves y su tabla).
- Probado en el emulador: muerte con la energía a 0 en la sala de guardado, con el cursor en SÍ y en NO; en inglés no
  cambia (regresión: intro 0, Ceres 487, Zebes 934).

## El final en español (2026-12)

- **El texto**: `tools/lang/ending_es.txt`, `INGLÉS = ESPAÑOL` en tres secciones: `[nave]` (LA OPERACIÓN FUE /
  COMPLETADA CON ÉXITO / TIEMPO TOTAL), `[creditos]` (los cargos: PRODUCTOR EJECUTIVO, DISEÑO DE FONDOS,
  PROGRAMACIÓN DEL SISTEMA, AGRADECIMIENTOS ESPECIALES, Y TODO EL EQUIPO DE R&D1...) y `[pantalla]` (HASTA LA PRÓXIMA
  MISIÓN, PORCENTAJE DE / OBJETOS RECOGIDOS). Los nombres del equipo y "GENESIS DOES..." quedan como están.
- **Sin tocar la lógica del juego** (`tools/conv/mkending_es.py`, desde `mkending.py`): el texto del final en la
  Genesis sale de lo que el juego escribe, así que el cambio va en el dibujo.
  - Filas (créditos y última pantalla, letra chica y grande): por grupo, una tabla en la página del final con las
    letras de cada texto inglés y su fila en español. `ed_es_row` (md_ending.c, página 24), al convertir una fila de
    7E:3000: si sus letras son las de un texto (o sus primeras, en los que aparecen letra por letra) pone la fila
    española con la misma parte del texto, y cada letra toma la paleta de la inglesa que le toca (el brillo de la
    letra nueva). Un texto centrado queda centrado; si no ("SOUND PROGRAM / AND SOUND EFFECTS"), en su columna.
  - Sprites (la nave): por cada spritemap con letras, otro en español con la clave (spritemap, chr | 1); `ed_spr` lo
    busca primero si el idioma es el español. Cada cadena de spritemaps (uno con una letra más que el anterior) es un
    texto, y el k-ésimo muestra la misma parte del español. "TIEMPO TOTAL" termina donde terminaba "CLEAR TIME"
    (los números quedan donde estaban).
  - Las tildes y la Ñ: tiles nuevos en tiles que el grupo no usa (en una copia de la VRAM del SNES). En la letra
    grande (dos tiles de alto) la tilde va en las dos filas libres de arriba; en la chica (7 filas) la letra pierde
    una fila repetida y la marca va en la de arriba.
- **Lugar**: la página 24 se pasaba de 512 KB; `mkending.py` ahora deja una sola vez las tablas iguales de grupos
  distintos (las LUT vacías, las de los otros finales...): 106 KB menos. En lo común, `missing` (md_engine.c) va
  `noinline`: gcc la copiaba dentro de `md_post` (4,6 KB menos).
- Probado en el emulador (`final.sh` sin el SNES, con `g_lang` puesto): la nave, los créditos enteros y la última
  pantalla; en inglés no cambia. Regresión: intro 0, Ceres 495, Zebes 939 (unos cuadros más comparados: 1 sin ver en
  vez de 7-9).
