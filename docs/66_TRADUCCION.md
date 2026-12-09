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
| Pausa: MAP / SAMUS / EQUIPMENT, los nombres de los ítems y de las áreas, START/L/R | tiles y mapas de la ROM (`mkpause.py`) | **no todavía**: mismo caso; los nombres son letras de la fuente de la pausa, así que se pueden armar |
| Fin de juego: GAME OVER, FIND THE METROID LARVA!, TRY AGAIN?, YES (RETURN TO GAME), NO (GO TO TITLE) | mapas de menú de la ROM ($81) | **no todavía**: mismo caso (fuente del menú: la misma de `menu.txt`, con tildes) |
| Créditos y pantalla final (SEE YOU NEXT MISSION, CLEAR TIME) | mapas de la ROM (`mkending.py`) | nombres del equipo: no se traducen; las frases sí, con la fuente del final |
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

Orden acordado: intro (hecha), cajas de mensaje (hechas), pausa, fin de juego, final (todo menos "GENESIS DOES..."), mapa de la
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

