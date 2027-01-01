# 55 — Música y efectos del cartucho (XGM2)

Fecha: 2026-10-28 (de la intro a Zebes, rama `intro-audio`); 2026-11-03 (todo el juego, rama `musica-juego`: ver
"Todo el juego" abajo). Opción elegida por Edwin: **XGM2 de SGDK** (la A de la propuesta). 2026-12-25: dos estilos de
música para elegir a oído, al compilar (`make snd MM_SND_ESTILO=a|b`): ver "Estilos". **2027-01-01: el sonido por defecto es el
B3** ("El sonido por defecto es el B3"); el de antes, `make snd MM_SND_ESTILO=anterior`.

Qué suena:
- **Las 37 canciones del juego** (`musica.txt`) y las voces de la intro, en los mismos cuadros que el SNES (los pide la
  misma cola del motor): hoy suenan las que pide el código ya portado (intro, Ceres, las salas de Zebes por su
  cabecera, el título, el menú, el fin de juego); las de los jefes y del final, cuando se porte su código.
- **Todos los efectos que pide el decomp** (202): están convertidos y repartidos; suenan los que pide el código portado.

## Qué pide el SNES (decomp y grabaciones)

El motor ya tiene las colas del SNES: `HandleMusicQueue` ($80:8F0C, `src/core/door.c`) llama a
`music_upload(conjunto)` y `music_play(pista)`; `HandleSoundEffects` ($82:89EF, `src/core/sfx.c`) a
`sfx_play(biblioteca, efecto)`. Lo que pide cada parte se sacó corriendo el motor del PC sobre las grabaciones del
SNES de `make_inputs.sh` con `MM_SNDLOG` (nuevo en `host/pc_stubs.c`: cuadro del SNES, estado, pedido):

    MM_SNDLOG=work/snd/log_intro.txt host/check work/inputs/ref_intro.bin sm/sm.smc 0 99999
    MM_SNDLOG=work/snd/log_full.txt  host/check work/inputs/ref_full.bin  sm/sm.smc 97 99999

| Cuadro SNES | Estado | Pedido | Qué es (función del decomp) |
|---|---|---|---|
| título 363 | 1 | $03, 5 | el título (`CinematicFunctionOpening` $8B:9B68; `src/front/title.c`, ver abajo) |
| al salir del título | 1 | $03, 6 | el menú de partidas (`HandleCinematicsTransitions_1` $8B:9A83) |
| 2068 / 2167 | 30 | conjunto $3F, pista 5 | "The last Metroid is in captivity" (`CinematicFunction_Intro_Initial` $8B:A395) |
| 2375 / 2390 | 30 | $42, 5 | "The galaxy is at peace" (`CinematicFunc_Intro_QueueGalaxyIsAtPeace` $8B:A613) |
| 2678 / 2693 | 30 | $36, 5 | la intro: diario y recuerdos (`CinematicFunc_Intro_SetupTextPage2` $8B:A66F) |
| 9459 | 30 | pista 0 | silencio (`CinematicFunction_Intro_Func15b` $8B:B207) |
| 9774 / 9789 | 30 | $2D, 5 | el vuelo a Ceres (`CinematicFunction_Intro_Func54` $8B:BCA0) |
| 10617 | 8 | $2D, 6 | Ceres (sala) |
| 12413 / 13057 | 11 / 8 | $24, 5 | la pelea con Ridley |
| 15759 | 8 | $24, 7 | la huida |
| 18831 / 18846 | 34 | $2D, 7 | Ceres explota y el viaje a Zebes (`cinematic.c`) |
| 20649 | 6 | $06 | llegada a Zebes: desde aquí, sin música |

Efectos en la intro: biblioteca 3 $0D (el tecleo del diario, 337 veces), 3 $23 (la larva), 2 $0B (el huevo),
1 $32 (Samus en el recuerdo de Mother Brain). En Ceres: 28 distintos (lista en `tools/snd/efectos.txt`).

## Cómo se hace (todo en el PC, desde tu ROM)

El decomp trae el motor de sonido del SPC700 en C (`sm/src/spc_player.c`, N-SPC, con el DSP de `snes/dsp.c`).
`tools/snd/spcrun.c` lo compila y lo corre con la ROM de cada quien: sube el motor y los efectos (`$CF:8000`) y los
conjuntos de música (`$8F:E7E1`), escribe en los puertos como `RtlApuWrite` y genera 534 muestras por cuadro (como
`RtlRenderAudio`). Por cuadro anota cada voz del DSP (muestra, pitch, volumen, envolvente, KON/KOF), la lista de
patrones (`music_ptr_toplevel`), el efecto de cada biblioteca y su prioridad; y graba el audio.

`tools/snd/mksnd.py` (lo llama `make data`, en lugar del viejo `mkvoice.py`) arma `res/gen/md/md_snd_data.s` y
`md_voice.s`:

- **Música** (`tools/snd/musica.txt`: qué pistas): cada voz del SPC, cuadro a cuadro, pasa a un canal de la Genesis:
  5 FM (el 6 es el DAC del PCM), 3 tonos del PSG y el ruido. Cada nota nueva toma un canal libre de su clase (el que
  usó antes esa voz, si está libre; si no, se le quita a la más baja). La altura sale del pitch del DSP y de la altura
  medida de la muestra BRR (`tools/snd/brr.py`: autocorrelación, ajustada a un número entero de ciclos en el lazo);
  el volumen y la envolvente, del volumen y la ganancia del DSP (TL de los portadores, de a 0,75 dB); el paneo de
  VOLL/VOLR (izquierda, derecha o centro). El lazo: cuando la lista de patrones vuelve atrás o, si no cambia (un
  patrón que se repite), el período de las notas. Sale un VGM y `xgm2tool` lo pasa a XGM2.
- **Instrumentos** (`tools/snd/instrumentos.txt`, en git: es nuestra). Por defecto, **FM aditiva**: las 4 armónicas
  más fuertes de la muestra, una por operador (algoritmo 7); sin altura clara (percusión, ruido), el ruido del PSG.
  La tabla corrige a mano cualquier muestra: parche FM completo, PSG, ruido, octava, altura, volumen. Hoy tiene una
  corrección: el ambiente de Ceres (muestra 24 de $2D), que la autocorrelación medía tres octavas arriba.
- **Voces** (pistas "pcm"): la pista tal cual sale del N-SPC (con su eco), PCM de 8 bits a 13 300 Hz.
- **Efectos** (`tools/snd/efectos.txt` + `tools/snd/sfxlist.py`): cada efecto se graba solo, sin eco, como PCM de
  8 bits a 13 300 Hz (o a 6 650 Hz si casi no tiene agudos: menos del 2 % de la energía arriba de 3 kHz). Los bordes
  que quedan 40 dB debajo del pico no se guardan. Los que no terminan (el SPC los repite con $FB) se guardan en dos
  partes, la entrada y el lazo, encontrado en el estado de los canales de efectos (`sfxst`); si sus canales tienen
  lazos de distinto largo, el del más largo. Los que usan instrumentos del conjunto cargado (Ridley 2/$59, la larva
  3/$23, 3/$24) se graban con ese conjunto. La prioridad de cada uno sale de `kSfxNConf` del decomp.
- **Qué suena en Zebes** (`tools/snd/sfxlist.py`): los efectos que pide el código de Samus, de los proyectiles, del
  HUD y de las puertas (`src/core/samus_*.c`, `proj.c`, `hud.c`, `door.c`, con las tablas que leen: los disparos de
  cada rayo) y los de las listas de instrucciones de los PLM de puertas (cabeceras con `PlmSetup_Door_*` y
  `PlmSetup_C794_GreyDoor`, y las de `kDoorClosingPlmIds` $8F:E68A, recorridas con `plmscan.py`): 3/$07 y 3/$08.

Tamaños (con la ROM de Japón / EE. UU.): música XGM2 40 KB (las 6 pistas FM: 0,8-13 KB cada una); voces 69 KB;
efectos 71 (51 distintos) 285 KB.

## En la Genesis (`src/platform/md_snd.c`)

- `md_snd_init`: carga el XGM2 (en lugar del controlador PCM de antes).
- `music_upload` / `music_play`: como `Music_HandleCmdFromSnes` (la misma pista no vuelve a empezar; la 0 calla).
  Las pistas FM con `XGM2_play`; las voces con `XGM2_playPCMEx` en el canal 1. Si el conjunto no tiene música
  convertida (Zebes), silencio. El conjunto se toma también de `music_data_index` (una partida que empieza de un
  estado guardado, como las ROM de prueba, ya lo trae puesto).
- `sfx_play`: un canal PCM por biblioteca (1, 2, 3), con las reglas de `Sfx1/2/3_HandleCmdFromSnes`: un efecto con
  prioridad no se corta salvo con los de silencio (1/2 en la 1; $71 y $7E en la 2; 1 en la 3), y en la 3
  `some_value == 2` bloquea todo salvo el 1. Si el efecto tiene lazo, `md_snd_frame` (desde `md_logic`, solo si hay
  uno pendiente) empieza el lazo cuando termina la entrada.
- **Bus del Z80**: el vblank ya no le pide el bus al Z80; le avisa con la bandera del XGM2 (`XGM2_IN_DMA`, como
  `Z80_setBusProtection` de SGDK, sin tocar las interrupciones: `md_snd_protect`) antes y después de sus DMA. El Z80
  sigue tocando desde su búfer y no lee la ROM durante las DMA.
- **Dónde está** (desde la rama `musica-juego`; antes todo iba en la parte fija): lo que suena en todas partes en lo
  fijo (debajo de 0x300000) y cada conjunto de música, con sus efectos, en una página que se ve en la ventana 6. Ver
  "Todo el juego".
- **Mega CD** (docs/48): `music_play` le pasa primero la pista a `snd_cd_play(conjunto, pista)`; hoy devuelve 0.
  Cuando esté el programa del Mega CD, si devuelve 1 la pista sale del CD y el XGM2 no toca música (los efectos
  siguen en el cartucho).
- `EXPFL=-DMD_SND_MUTE`: la ROM con el XGM2 cargado pero sin pedir nada (para medir).

## Lo medido

Audio: `RR_WAV=archivo.wav` en `tools/bin/retrorun` (nuevo: graba lo que suena) sobre las ROM de prueba de
`regress.sh`, contra el SNES: `tools/snd/snesref.py` toca con el N-SPC del decomp los pedidos de `MM_SNDLOG`.

| | resultado |
|---|---|
| altura (croma de 12 notas, Genesis contra SNES) | intro 0,63, Ridley 0,48, huida 0,37: el máximo siempre sin transponer |
| envolvente de volumen (Ceres, cada 0,1 s) | correlación 0,69 |
| mezcla | voces y música en la misma proporción que el SNES (la música se subió 5 dB: `MM_MUS_DB`, hoy -4) |
| el ambiente de Ceres | 0-50 Hz: 174,8 dB contra 177,1 del SNES (antes de la corrección de la tabla, 160,7) |
| Zebes | la música del viaje hasta la órbita; después silencio y solo los efectos de Samus |

Cuadros perdidos (cuadros de la consola que repiten el cuadro del motor, en las grabaciones de `regress.sh`; docs/54):

| | referencia aprobada | con sonido |
|---|---|---|
| intro | 42 | 46 |
| Ceres hasta 7000 / huida y cinemática / Zebes | 70 / 110 / 30 | 66 / 84 / 18 |
| Zebes (escena zebes) | 70 / 110 / 69 | 66 / 83 / 48 |

El vblank pierde menos que antes porque ya no espera el bus del Z80.

### Regresión de imagen

    intro: 8453 cuadros comparados, 0 distintos
    ceres: 10677 cuadros comparados, 0 distintos
    zebes: 11145 cuadros comparados, 0 distintos

Con el sonido, el Z80 lee la ROM por el bus del 68000 y le roba ciclos: dos partes de Ceres que dependían de cuánto
tardaba el 68000 dejaron de coincidir con la referencia (50 y 48 cuadros). Lo que se hizo (decidido por Edwin):

1. **La huida de Ridley, determinista** (`ga_post` / `ga_vblank` en `md_engine.c`, como el modo 7 y la nave de
   docs/54). Antes cargaba los tiles de cada cuadro con lo que sobraba del vblank y cambiaba las celdas cuando
   estaban y cabían: con el Z80 sonando terminaba un cuadro más tarde (5126-5128). Ahora lo decide la lógica en
   `md_post`: los tiles cuestan 16 palabras cada uno y cada cuadro del motor después del pedido cuenta `GA_STEP` =
   1920 (los 120 tiles que entraban en un vblank); sin tiles, el cambio va en el mismo cuadro. Las filas del cambio
   van enteras si caben en un vblank (`GA_FULL_VBLANK`) o de a partes fijas por cuadro del motor. Los tiles se siguen
   cargando con lo que sobra del vblank (van a la mitad que no se ve); si al cambiar faltara alguno, el vblank los
   termina (`EXPFL=-DMD_GAWAIT` cuenta esas esperas en `md_ga_wait`: 0, también con 50 y 300 `nop` en el vblank).
   Un cuadro que trae filas del cambio solo se toma con el vblank empezado si quedan las líneas que piden
   (`ga_job_lines` en `md_publish`).
   Con sonido, mudo (`MD_SND_MUTE`) y con 50 `nop` la huida sale igual cuadro a cuadro. Contra la referencia vieja
   cambió solo el 5127: el cuadro en que Ridley se va salía con los colores de Ridley en la línea 1 (rayas rojas en
   las paredes durante un cuadro); ahora la paleta cambia en el mismo cuadro que las celdas. Edwin aprobó la
   referencia nueva (`UPDATE=1 ... ceres zebes`).
2. **El borde derecho del círculo de la explosión** (8628-8701, docs/54): la interrupción horizontal escribe el scroll
   de cada línea y, según qué instrucción corre el 68000, llega antes o después del dibujo de la línea; el ancho de esa
   línea sale con el de la vecina. Comparadas con `main` en el mismo cuadro del motor, solo cambian los escalones del
   borde derecho; `main` sin sonido con 7 o 50 `nop` en el vblank también cambia ahí (11 y 21 cuadros). Se probó
   esperar el borrado horizontal en la interrupción (en todas las líneas o solo en las del borde): no lo vuelve
   determinista (Genesis Plus GX dibuja la línea entera de una vez) y cuesta 44-144 cuadros. Arreglarlo de raíz sería
   dibujar el círculo con tiles armados en cada cuadro (como el haz del ojo, sin interrupción por línea), pero en los
   polos el borde cambia mucho en 8 líneas: más de 100 tiles por cuadro en el vblank más cargado. Por ahora
   `regress.sh` cuenta los cuadros 8620-8705 de ceres y zebes aparte ("N en el borde del círculo de la explosión
   (no falla)"); fuera de esa ventana todo sigue contando.

Cuadros perdidos con todo esto (misma medida de arriba): intro 42 (referencia 42); Ceres 68 / 84 / 18 (70 / 110 / 30);
Zebes 68 / 86 / 48 (70 / 110 / 69).

## Herramientas

| | |
|---|---|
| `tools/snd/spcrun.c` | el N-SPC del decomp en el PC (guion: `up`, `p`, `f`, `ram`, `noecho`, `sfxst`) |
| `tools/snd/mksnd.py sm.smc res/gen/md [trabajo] [--analizar]` | todo el sonido; `--analizar` lista cada muestra (altura, armónicas, voces) |
| `tools/snd/brr.py` | muestras BRR: decodificar, altura, armónicas |
| `tools/snd/sfxlist.py sm.smc` | los efectos de Samus y de las puertas |
| `tools/snd/snesref.py sm.smc registro.txt salida.wav [desde hasta]` | el audio del SNES de referencia |
| `MM_SNDLOG=archivo host/check ...` | los pedidos al SPC por cuadro |
| `RR_WAV=archivo.wav tools/bin/retrorun ...` | graba lo que suena en la Genesis |
| `tools/snd/fui2parche.py instrumento.fui [CONJ SRCN] [--escribir] [--envolvente-snes]` | un instrumento FM de Furnace (.fui) a una línea de `instrumentos.txt` |
| `make fur` (`tools/snd/mkfur.py sm.smc [carpeta] [CONJ PISTA...]`) | las canciones del juego como proyectos de Furnace (`work/furnace/*.fur`) |
| `tools/snd/fur2tabla.py proyecto.fur [--escribir] [--envolvente-snes] [--revisar]` | los instrumentos FM de un proyecto de Furnace a `instrumentos.txt` |
| `make snd` | rehace solo el sonido (`mksnd.py`) y la ROM (~1 min) |
| `EXPFL=-DMD_GAWAIT` | cuenta en `md_ga_wait` los cambios de la huida que tuvieron que terminar de cargar tiles |
| `EXPFL=-DGA_STEP=n` | presupuesto de la huida por cuadro del motor (1920) |
| `MM_MUS_DB`, `MM_SFX_GAIN` | (entorno de `mksnd.py`) volumen de la música FM y de los efectos |

## Ajustar los instrumentos a oído con Furnace

1. Elegir el instrumento: `python3 tools/snd/mksnd.py sm/sm.smc res/gen/md work/snd --analizar` lista cada muestra
   (`# CONJ SRCN: tipo f0=... notas=... voces=[...] armónicas=[...]`) y la pista donde suena, y guarda cada muestra
   del SNES sola en `work/snd/muestras/CONJ_SRCN.wav` (en hexadecimal sin `0x`: `03_25.wav`): 2 s a su altura
   natural, con su lazo. Es lo que hay que imitar.
2. En Furnace, un instrumento **FM (OPN)** (YM2612): armarlo escuchando el original (esa muestra, o la pista entera
   del SNES: `tools/snd/snesref.py`). Guardarlo con "Save instrument" (.fui, el formato nuevo o el viejo).
3. `python3 tools/snd/fui2parche.py coro.fui 0x36 24 --escribir` escribe en `tools/snd/instrumentos.txt` la línea
   `0x36 24 tipo=fm parche=...` (reemplaza la de ese conjunto y muestra, o la agrega). Se le pueden sumar claves
   (`oct=-1 vol=-3`). Avisa lo que la tabla no usa: operadores apagados (van con TL 127), AM, SSG-EG, LFO.
4. `make snd` y escuchar `out/rom.bin`.

Detalles:
- Furnace guarda los operadores en el mismo orden que la tabla (los registros: S1, S3, S2, S4) y el detune de 0 a 7
  con el centro en 3: `fui2parche.py` lo pasa al registro con la tabla de Furnace (`dtTable`, 7 6 5 0 1 2 3 4).
- La envolvente: el SNES manda el volumen de cada nota y `mksnd.py` lo pone en el TL de los **portadores**. La
  envolvente propia de un portador (ar, d1r, sl, d2r, rr) se suma a esa: si se quiere solo la del SNES, con
  `--envolvente-snes` los portadores van con ar=31 d1r=0 sl=0 d2r=0 rr=15. Los **moduladores** llevan su TL y su
  envolvente tal cual (son el timbre).
- Arreglado al hacer esto: al cambiar de parche, `mksnd.py` ponía TL=127 en los cuatro operadores y después solo
  subía el de los portadores, así que en un parche con algoritmo 0-6 los moduladores quedaban mudos (no se notaba:
  los instrumentos automáticos son de algoritmo 7, todos portadores). Ahora el 127 va solo en los portadores. Con la
  tabla de hoy el sonido es el mismo byte a byte; con un parche de algoritmo 0 los moduladores llevan su TL.
- `ONLY_SND=1 sh tools/conv/make_data.sh` solo hace el sonido si falta (lo usa el `Makefile`): para rehacerlo después
  de cambiar la tabla, `make snd`.

## Las canciones enteras en Furnace (`make fur`)

Para elegir los instrumentos escuchando la canción completa: `make fur` escribe en `work/furnace/` un proyecto de
Furnace por canción del juego (37: las de las áreas, los jefes, las cinemáticas, el título, los créditos y las cuatro
del motor; sin las voces PCM ni las pistas que en el SPC son silencio). Salen de tu ROM: no van a git.

Qué tiene cada proyecto (`tools/snd/mkfur.py`):
- El sistema Genesis (YM2612 + PSG), 60 filas por segundo (velocidad 1: una fila por cuadro del SNES), patrones de
  256 filas y el lazo de la canción (`0Bxx` al final; `0D00` donde termina la parte que no se repite).
- Las notas **tal como las arma la ROM**: `convert_track` (`mksnd.py`) anota lo que suena en cada canal de la Genesis
  (su parámetro `trace`) y `mkfur.py` lo pasa a filas: nota e instrumento al tocar, `OFF` al soltar, el volumen del
  SNES en la columna de volumen (FM: 127 menos la atenuación en pasos del TL; PSG: 15 menos la atenuación), la altura
  fina con `E5xx` (1/128 de semitono: el vibrato y los deslizamientos), `EAFF`/`EA00` (nota ligada) cuando la altura
  se va más de un semitono sin volver a tocar, `08xy` el paneo y `2001` en el ruido (blanco, con sus 3 velocidades:
  C, C# y D).
- Un instrumento por muestra del SNES: `03_25` (conjunto $03, muestra 25), con el parche de hoy de
  `instrumentos.txt`. Los del PSG y el ruido se llaman `03_25 psg` / `03_24 ruido`.
- El formato de Furnace 0.6.8.1 (versión 228, bloque `INFO`): lo abren esa versión y las siguientes.
- Además, en `work/furnace/`: `instrumentos_por_cancion.txt` (los instrumentos de cada canción, su tipo y cuántas
  notas tocan) y `muestras/CONJ_MUESTRA.wav` (cada muestra del SNES sola, como `--analizar`).

Cómo se usa:
1. `make fur` y abrir en Furnace, por ejemplo, `work/furnace/03_5_titulo.fur`. Play: suena la canción entera.
2. Cambiar los instrumentos FM (los que se llaman `CONJ_MUESTRA`) escuchando. Las notas del proyecto no se usan
   para la ROM (salen del SPC): lo que se cambia ahí no llega al juego.
3. Guardar el proyecto (con cualquier nombre) y pasar los instrumentos a la tabla, todos de una vez:
   `python3 tools/snd/fur2tabla.py work/furnace/03_5_titulo.fur --envolvente-snes --escribir`.
4. `make snd` y escuchar `out/rom.bin`. Un `make fur` después rehace los proyectos con los instrumentos nuevos (y
   las otras canciones del mismo conjunto ya los traen).

`fur2tabla.py` lee el `.fur` comprimido o no, del formato viejo (`INFO`) o del nuevo (`INF2`, Furnace en
desarrollo), y pasa cada instrumento FM con `fui2parche.to_parche`: la misma línea que guardarlo como `.fui`.

Comprobado (2026-10-28), sin Furnace en el contenedor (compilarlo no se permitió: código de afuera):
- `fur2tabla.py --revisar` lee los proyectos campo por campo como el cargador de Furnace
  (`src/engine/fileOps/fur.cpp`, rama `INFO`): versión 228, YM2612 + PSG, 10 canales, punteros, carpetas, patrones.
- Desde los patrones, siguiendo órdenes y saltos, la nota + `E5xx`, el volumen y las notas encendidas de cada canal
  en cada cuadro dan lo mismo que la traza de la ROM: las 37 canciones, 0 distintos.
- Los parches: proyecto → `fur2tabla.py` → la misma línea que el instrumento de la tabla (detune incluido).
- `mksnd.py` con la traza: la música de la ROM sale igual byte a byte.
- Oído en Furnace por Edwin: suena como en la ROM.

## La percusión (2026-10-29)

Las muestras que van al ruido del PSG (platillos, golpes) son grabaciones que se apagan solas y no tienen lazo: el
DSP corta la voz cuando la muestra termina. Antes la Genesis tomaba solo la envolvente ADSR de la voz (que se queda
arriba mientras la tecla sigue apretada) y el ruido sonaba parejo ("lluvia"). Ahora (`convert_track`, `amp`):
- cada voz lleva su posición en la muestra (`vpos`: `pitch` × 32000 / 4096 por segundo, desde la nota) y el volumen
  se multiplica por el de la grabación en ese punto (RMS cada 64 muestras, `Instr.senv`); al terminar la muestra
  (sin lazo) la voz se suelta, como en el DSP;
- la velocidad del ruido (`noise_rate`) es la de las 3 del PSG cuyo brillo (centroide del espectro de |sinc| hasta
  16 kHz) se parece más al de la muestra tocada a esa altura. `ruido=0..2` en la tabla la fija (antes `ruido=0` no
  se podía pedir).
- En el proyecto de Furnace cada golpe es una nota nueva (las notas del PSG y del ruido no llevaban la marca de nota
  nueva y los golpes seguidos se juntaban en uno).

Cambian las pistas con percusión: título y menú ($03), la intro ($36), Ridley y la huida ($24), el vuelo a Ceres y el
viaje a Zebes ($2D). El `03_24` del título no era percusión: es un teclado grave de 100 Hz (`instrumentos.txt`).

## Arreglos al unir todo (2026-10-29)

- **El título no arrancaba** (empezaba en el menú, con la pantalla de 320): su memoria de trabajo (`TitleMem`, 3,9 KB)
  se pedía al montón de SGDK, que es lo que queda entre las variables (`_bend`) y la pila. Con los 240 bytes de
  variables que sumó el hielo (docs/58) ya no alcanzaba y `title_run` se salía. Ahora usa `tilemap_stuff` (RAM del
  juego, 4 KB, libre mientras se ve el título; `reset_game_vars` la pone en cero al empezar la partida), como los
  búferes de LZ4W en `enemy_ram7800`. `regress.sh` no lo veía: sus ROM de prueba empiezan sin el título. Hay que
  probar el arranque normal (`out/rom.bin` sin `TEST=1`) cada vez que crezcan las variables.
- **Ceres explota con Samus dentro** (no escapar a tiempo): el SNES pide la pista 8 del conjunto $2D
  (`CinematicFunctionBlackoutFromCeres` $8B:C11B, `kGameState_37`), que no estaba en `musica.txt`. Agregada (768 bytes).

## Lo que falta

- Escuchar y ajustar la tabla de instrumentos a oído (la FM aditiva es un punto de partida medido, no un arreglo).
- El eco del SNES (la música lo usa mucho) no está: la Genesis no tiene eco.
- Que suene lo que pide el código que todavía no está portado (ver "Todo el juego", "Lo que todavía no pide nadie").
- El programa del Mega CD (`snd_cd_play`).

## El título y el menú de partidas (2026-10-28)

El título no corre el motor (es `src/front/title.c`, con la línea de tiempo grabada del SNES), así que pide la
música él mismo, como el SNES:
- **Pista 5 del conjunto $03** desde el cuadro de la línea de tiempo en que el SNES la escribe en el puerto del SPC
  (`g_title_music_frame`, 363). Lo calcula `make_title_data.py` (`music_frame`) desde `title.rec`:
  `CinematicFunctionOpening` pide `QueueMusic_Delayed8(0xFF03)` y `(5)`; `HandleMusicQueue` sube el conjunto 8
  cuadros después (el contador de cuadros se detiene los 39 que tarda `APU_UploadBank`) y escribe la pista 8 más tarde.
  El logo de arranque va sin música, como en el SNES. Si se salta al título antes de ese cuadro, la música empieza al
  llegar a la pantalla de título; al volver a empezar la secuencia, vuelve a empezar la música.
- **Pista 6** (el menú de partidas) al terminar el fundido a negro de START. La intro la corta al pedir el $3F.

`find_loop` (`mksnd.py`) busca ahora el período de las notas también desde el último patrón: la pista del título es una
entrada que no se repite (cuadros 0-1511) y un patrón que repite solo (4909 cuadros). Sin eso la grababa entera hasta
`MAX_FRAMES`. Las otras pistas salen iguales. Tamaño: título 8,5 KB, menú 4,5 KB.

Comprobado: en Genesis Plus GX (`RR_WAV`), la música se oye desde el cuadro 369 del título (el 363 más la primera
nota); `regress.sh` 0 distintos; lo común termina en 0x341FCC.


### Los chillidos del bebé metroide (2026-10-29, rama `titulo-bebe`)

En el SNES son **efectos de sonido**, no música. El bebé del título es un objeto de modo 7
(`addr_kMode7ObjBabyMetroidInTitle` $8B:A355, lo crea `CinematicFunctionOpening`); su lista de instrucciones
($8B:A12B) da vueltas a 4 cuadros de animación de 10 cuadros cada uno y, al terminar las vueltas que pide
`Mode7Instr_SetTimer`, ejecuta un chillido y un destello de paleta (`CinematicSetPal2/3/4`):

| instrucción | efecto | cuándo |
|---|---|---|
| `PlayBabyMetroidCry1` $8B:A25B | `QueueSfx3_Max6(0x23)` | después de 2 vueltas ($8B:A145) |
| `PlayBabyMetroidCry2` $8B:A263 | `QueueSfx3_Max6(0x26)` | después de 4 vueltas ($8B:A1A9) |
| `PlayBabyMetroidCry3` $8B:A26B | `QueueSfx3_Max6(0x27)` | después de 3 vueltas ($8B:A20D); `Goto` $8B:A12B |

Un ciclo dura 546 cuadros (de Cry1 a Cry2 222, a Cry3 182, a Cry1 142). `HandleSoundEffects` ($82:89EF) corre en el
mismo cuadro del bucle principal que `HandleMode7Objects`, y la cola de la biblioteca 3 está vacía: el efecto se
escribe en el puerto del SPC en el mismo cuadro en que se ejecuta la instrucción. Comprobado con snes9x grabando
`sfx_readpos`/`sfx_cur`/`sfx3_queue` ($645, $64F, $676): 13 chillidos en `title.rec`, en los cuadros 425, 647, 829,
971, 1193, 1375, 1517, 1739, 1921, 2063, 2285, 2467 y 2609.

Cómo se hace:
- `make_title_data.py` (`cry_frames`): no hace falta grabar nada nuevo. Con los punteros de instrucciones del objeto
  (`m7obj` de la grabación) y la lista de la ROM, cada vez que el puntero pasa de `a` a `b` se recorre la lista desde
  `a` (con los dos caminos de `Mode7Instr_DecTimerAndGoto`) hasta la espera que lo deja en `b`; los
  `PlayBabyMetroidCry` del camino son los chillidos de ese cuadro. Da exactamente los 13 cuadros de arriba.
- Los cuadros pasan a la línea de tiempo ya remapeada (`Rec.src`: el cuadro original de cada lugar después de
  `hold_boot_logo` y `speed_up_zoom`): el primer lugar que muestra ese cuadro o uno posterior. Los del alejamiento se
  adelantan con él: 1517, 1739, 1921... pasan a 1495, 1653, 1813... Salen en `g_title_cry_frame` / `g_title_cry_sfx`
  (`title_data.c`).
- `title.c` (`title_cries`): en cada cuadro de la línea de tiempo, los chillidos de ese cuadro van a
  `sfx_play(2, efecto)` (`md_snd.c`: la biblioteca 3, con sus reglas de prioridad), como los del juego.
- `tools/snd/efectos.txt`: 3/$23, $26 y $27 grabados con el conjunto del título ($03). El $23 sale igual byte a byte
  que el de la intro (conjunto $36) y se comparte; $26 y $27 son nuevos (11 456 y 9 920 bytes).
- **Saltar la intro** (`MaybeSkipCinematics` $8B:9A48) y **salir con START** (`CinematicFunc_Func10` $8B:9F52) no tocan
  el objeto ni cortan el efecto que suena. En la Genesis los chillidos siguen la línea de tiempo: después del salto,
  los del cuadro del título en adelante (con la animación del bebé que se ve); durante el fundido de salida siguen
  sonando como en el SNES. Diferencia: en el SNES el bebé sigue su propia cuenta durante el fundido del salto (unos
  15 cuadros) y después del salto su fase no es la de la línea de tiempo; en la Genesis la animación del bebé ya salta
  con la línea de tiempo, y los chillidos van con ella.
- **Al volver a empezar la secuencia** (el SNES se va a las demos y, al volver, `CinematicFunctionOpening` crea otra
  vez el objeto): los chillidos vuelven a empezar desde el primero.

Comprobado (Genesis Plus GX con `RR_WAV`, contra snes9x con `RR_WAV`, buscando cada chillido por correlación con su
muestra PCM):
- SNES: cada chillido empieza 3,2-4,2 cuadros después de escribirse en el puerto. Genesis: 2,2-2,7 cuadros después
  de su cuadro de la línea de tiempo (1 cuadro antes, como la música: 369 contra 370). En la ROM sin chillidos la
  correlación en esos lugares es 0,01-0,04; con chillidos, 0,1-0,6 (la música del título tapa en parte los últimos).
- Con START en el cuadro 661 (salta al 1742): siguen los de 1813, 1955... Sin tocar nada, dos vueltas enteras de la
  secuencia: los 13 en cada vuelta, en los mismos cuadros.
- La música de la ROM no cambia (md5 de `res/gen/md/snd/*.xgc` iguales); lo común termina en 0x347414 (antes
  0x341FCC); `_bend` 0xE0FFE210 (igual); `regress.sh` 0 distintos.


## Todo el juego (2026-11-03, rama `musica-juego`)

Tarea 1 de Edwin: la música y los efectos de todo el juego. El plan (aprobado por Edwin, con tope de 16 MB de ROM):

### Dónde va cada cosa

El Z80 lee la música y las muestras por el bus del 68000 y no sabe qué página del SSF2 está puesta. Lo medido:
37 pistas FM ≈ 400 KB, las voces 65 KB y los 202 efectos que pide el decomp ≈ 1,4 MB. No entran en lo fijo.

| | dónde | qué |
|---|---|---|
| lo fijo (debajo de 0x300000) | `.late_rodata` y el lugar de las voces de antes (`md_voice.s`) | los efectos globales (104, 502 KB con lo de abajo), las pistas 1-4 del motor (la fanfarria, las del jefe y el fin de juego: el SPC las tiene siempre), `kSndSetPage` |
| ventana 6 (0x300000-0x37FFFF) | páginas 6, 26-31 (`md_ssf2.ld`: `.snd6`, `.snd26`...; hasta 2026-11-05 eran 6 y 24-28) | la música de uno o más conjuntos y los efectos que se piden con ellos; las tablas de la página al principio (0x300000) |
| ventana 7, página 7 | `.page7` | Ceres: sus niveles (`mkdata.py`), los tiles y planos de sus salas (`mkmd.py`) y el estado inicial (`make_data.sh`): 340 KB que salieron de lo común |
| ventana 7, página 22 | `.bank22` | el título (`.rodata_title`, 380 KB): `front_screens` pone la ventana 7 en 22 |

Para hacer lugar, lo que estaba debajo de 0x380000 y no es de siempre se fue a páginas de la ventana 7, con el mismo
mecanismo que ya usaban Zebes y las cinemáticas: Ceres corre con la ventana 7 en 7 (sus salas tienen página 0 →
`nt_map_level_page` pone 7) y `md_init` lee el estado inicial después de `reset_game_vars`, que también pone 7.

Resultado: lo común termina en 0x2F6640 (antes 0x34C020: quedan **38 KB** debajo de 0x300000); `_bend` 0xE0FFE2C0; la
ROM pasa de 11 392 KB a 14 592 KB (páginas hasta la 28).

**Ojo para la tarea 2:** con 38 KB libres no entra el código de los enemigos de las otras áreas, los jefes y el final
(≈ 300 KB, docs/48). Hay que liberar lo común antes: recortar las copias de bancos (`kBankXXB`, 782 KB, de los que
≈ 430 KB son código del SNES que el port no lee como dato) es lo que más da (docs/48, "Lo que sigue").

### Quién pide cada efecto (`tools/snd/sfxscan.py`, `tools/snd/sndmap.py`)

`sfxscan.py` recorre el decomp entero (`sm/src/sm_*.c`) y la ROM y saca cada pedido de efecto con la función que lo
pide: con número fijo, con `(NextRandom() & 1) ? a : b`, con tablas (`kXxx[]` del decomp, `g_word_BBAAAA` de la ROM:
`ROM_TABLES` dice cuántas entradas lee cada una), con variables de la función (`v2 = 0x24`, `v1 = tabla[...]`), con
`EnemyDef.hurt_sfx` de cada enemigo, y las instrucciones que llevan el número detrás en la lista (`PlmInstr_QueueSfx*`,
`EprojInstr_QueueSfx*`, `AnimtilesInstr_QueueSfx*`, `PalInstr_QueueSfx*`, `MotherBrain_Instr_QueueSfx2/3`, las de
Draygon, Kago, la cucaracha, los piratas...: se busca la dirección de la instrucción en su banco y se lee el número que
sigue, de 1 o 2 bytes según el decomp). 204 pedidos distintos; los que pasan del último efecto de su biblioteca se
descartan (son palabras de datos iguales a la dirección).

`sndmap.py` decide qué efectos se pueden pedir con cada conjunto cargado:
- **globales**: los que pide el código de Samus, los proyectiles, el HUD, la pausa, los menús, el código común de los
  enemigos ($A0: golpes, muerte), las cajas de mensaje, los objetos que sueltan los enemigos y las puertas
  (`sfxlist.py`). Van en lo fijo.
- **los de cada sala**: desde cada estado de sala (`RoomDefRoomstate`), lo que alcanzan sus enemigos (los punteros de IA
  de su `EnemyDef`), sus PLM (inicio y listas, con las instrucciones de `src/core/plm.c`), su código (`main_code_ptr`,
  `room_setup_code`) y su capa 3 (lava y ácido): las funciones que llaman o nombran, los datos que nombran (`addr_...`,
  `RomPtr`), las listas de instrucciones (de un dato que el decomp nombra al siguiente), los enemigos que crea el
  código (`SpawnEnemy`: el bebé del Mother Brain, los tubos). No se sigue por los despachadores ni por los bancos
  globales ni el de las cinemáticas ($8B: los cambios de estado del juego llevan a todo).
- **qué conjuntos se escuchan en cada estado**: el de su cabecera y los que carga su código (los jefes:
  `QueueMusic_Delayed8(0xFFxx)`); si la cabecera dice 0 (sin cambio), los de los estados de las salas vecinas con la
  misma condición (el mismo evento o jefe muerto) o el de siempre. Las cinemáticas y menús: sus efectos van con los
  conjuntos que cargan ellas.

Puede dar de más (ocupa lugar); de menos solo si el decomp no nombra algo. `efectos.txt` sigue sirviendo para agregar a
mano (con conjunto: a la página de ese conjunto; sin: a lo fijo).

### Las páginas (`tools/snd/mksnd.py`)

- Cada efecto de una página se graba con su conjunto cargado (50 de los 240 suenan distinto según el conjunto: usan
  instrumentos del conjunto); si con todos los conjuntos de la página suena igual, va una vez (`song` 0xFF). Los
  globales se graban sin conjunto: los únicos globales que cambian con el conjunto son los chillidos del bebé (3/$23,
  $26, $27), y con los conjuntos en que se piden (título y fin de juego $03, intro $36/$42) suenan igual que sin conjunto.
- Los conjuntos se reparten en páginas uno por uno, cada uno en la que menos suma (lo que ya está no se repite).
  Hasta 2026-11-05: página 6 (24 2A 30 33 39), 24 (18 27 3C), 25 (03 09 0F 15), 26 (1E 42 48), 27 (06 0C 12 1B 21), 28 (2D 36 3F 45).
  Ahora las mismas 6 páginas van en 6 y 26-31 (`mksnd.py`, PAGES).
- Las grabaciones van en paralelo y quedan en `work/snd/sfxcache/<clave>` (la clave cambia si cambian la ROM,
  `spcrun.c` o el código de grabación): la primera vez ~2 min, después segundos.
- Arreglo: `lowpass_resample` con menos muestras que el filtro (129) devolvía el largo del filtro.

### En la Genesis (`md_snd.c`)

- `music_upload(conjunto)`: calla la música (`XGM2_stop`: el controlador suelta las voces FM y calla el PSG; en Genesis
  Plus GX 2 cuadros, el SNES 4), los efectos de la página y el canal 1 (voces y biblioteca 1) y cambia `$A130FD` 2
  cuadros después (`md_snd_frame`), cuando el Z80 ya tomó esos pedidos (los toma una vez por cuadro) y no lee la página
  vieja; con el bus del Z80 tomado. Si antes llega un pedido que necesita la página, se cambia ahí (`snd_page_now`).
  Como en el SNES, la página no cambia mientras suena algo de ella. El vblank no lee la ventana 6.
- `music_play` y `sfx_play` buscan primero en la página (el efecto grabado con el conjunto cargado, o el de cualquiera)
  y después en lo fijo. Las pistas 1-4 siempre en lo fijo.
- Al empezar una partida, `reset_game_vars` vuelve las variables de `md_snd.c` a las de encender, pero el Z80 y el
  registro de la ventana 6 siguen como los dejó el menú: `md_snd_reset` calla todo y deja la página como "no sé", así
  el primer conjunto la pone. (Sacar `md_snd.o` de las variables del juego en `md_ssf2.ld` también lo arreglaba, pero
  corre las direcciones de la RAM y un cuadro de la escena zebes de `regress.sh` salía tarde: el 8058.)
- ROM de prueba (`TEST=1`): `md_snd_ev` guarda el último pedido (para medir). `EXPFL=-DMD_SND_NOSFX`: solo la música.

### El menú de partidas y las opciones

`snd_request` (`src/front/sound.c`) no llegaba a ningún lado (`play_sfx` vacío): el menú de partidas no sonaba. Ahora va
a `sfx_play`. Las opciones piden 1/$37 al moverse y 1/$38 al elegir, como `GameOptionsMenu_3_OptionsScreen` y
`GameOptionsMenu_8_SpecialSettings` ($82).

### Notas que se tomaban como ruido

Revisadas todas las muestras que salían "ruido" en las 37 canciones: altura con YIN (diferencia normalizada) en tres
tramos, picos del espectro y cuántas alturas distintas les pide el SNES. Son notas (`instrumentos.txt`): 39_38 (un pico
de 1216 Hz, melodía en 6 alturas), 33_24 (campana, 1437 Hz), la muestra 8 de base (236 Hz, 10 alturas en la explosión de
Ceres), 1E_26 (823 Hz), 0F_24 (golpe con altura, 540 Hz) y dos ruidos de banda angosta que el SNES toca a una sola
altura y se oyen como un zumbido o un silbido: 30_25 (Wrecked Ship, ~1067 Hz) y 09_31 (~5100 Hz). La percusión de
verdad (18_24, 24_30, 06_26...) sigue en el ruido del PSG. Cambian 8 pistas (09/6, 0F/5, 1E/5, 2D/7, 2D/8, 30/6, 33/5,
39/5); las demás salen iguales byte a byte.

Además 1E_24 (el zumbido de Tourian): la autocorrelación da 43 ciclos en su lazo de 1424 muestras (966 Hz) y el
espectro 44 (988,8 Hz); estaba 0,4 semitonos abajo. Se probó corregir el detector (elegir n-1, n o n+1 ciclos por la
energía de las armónicas) pero cambia muchas muestras de base que están bien: va en la tabla. `instrcheck.py` compara el
croma de cada muestra con el de su FM (sirve de guía; con las inarmónicas, campanas y golpes, no dice mucho).
Sin tocar (para mirar con Furnace): la muestra 14 de base (704 muestras, energía en 2,2-3,1 kHz, más golpe que nota).

### Comprobado

- `regress.sh`: intro 0 distintos, ceres 0, zebes 0. `make full` desde cero: 9,5 min.
- Contra el SNES en el PC: `beams.sh`, `sba.sh`, `powerbomb.sh`, `chargebeam.sh`: 0 diferencias.
- Arranque normal (`out/rom.bin` sin `TEST=1`): el título corre desde la página 22 con su música, el menú suena.
- `make fur`: los 37 proyectos.
- Que cada pedido tenga qué tocar (`sndcheck.py` con las tablas de `md_snd_data.s`): intro 151 de 151, Ceres-Zebes 392
  de 392, y una sala de cada área (abajo).
- El audio contra el SNES (`tools/snd/salas.sh`, `tools/snd/escenas.sh`; Genesis con `MD_SND_NOSFX`, SNES con
  `snesref.py`; desde el cuadro del pedido de cada pista en cada uno):

| | pedidos con sonido | desfase de la Genesis | envolvente | croma 20 s |
|---|---|---|---|---|
| intro: las dos voces y el diario | 151 / 151 | −2, −2, +2 cuadros | 0,97-0,98 | 0,91-0,94 |
| Ceres: Ridley / viaje a Zebes | 392 / 392 | +2 / +3 | 0,82 / 0,94 | 0,41 / 0,84 |
| Crateria (sala 93FE, conjunto $0C) | 120 / 120 | +2 | 0,98 | 0,97 |
| Brinstar (9D19, $0F) | 149 / 149 | +2 | 0,74 | 0,49 |
| Norfair (A7DE, $15) | 81 / 81 | +2 | 0,80 | 0,98 |
| Wrecked Ship (CA08, $30) | 105 / 105 | +2 | 0,96 | 0,71 |
| Maridia (CFC9, $1B pista 6) | 156 / 156 | 0 | 0,72 | 0,89 |
| Tourian (DAAE, $1E) | 77 / 77 | +1 | 0,93 | 0,53 |

  Cuidado al medir: Genesis Plus GX genera el audio a 59,92 cuadros por segundo (NTSC), no a 60; con 60 la Genesis
  parece 17 cuadros corrida a los 13 000 cuadros. Y el croma necesita ventanas del mismo largo en segundos: el SNES graba
  a 32 040 Hz y la Genesis a 44 100. La huida de Ceres (24/7) tiene la envolvente pareja y la correlación no marca un
  desfase claro (croma 0,71); el ambiente de Ceres (2D/6) es un retumbo de 20-40 Hz y el croma no dice nada.

### Herramientas nuevas

| | |
|---|---|
| `tools/snd/sfxscan.py sm.smc` | cada pedido de efecto del decomp y quién lo pide |
| `tools/snd/sndmap.py sm.smc [--salas]` | los globales, los efectos de cada conjunto, los conjuntos de cada estado de sala |
| `tools/snd/sndcheck.py md_snd_data.s registro.txt [conjunto]` | los pedidos de una corrida (`MM_SNDLOG`) que no tendrían sonido |
| `tools/snd/salas.sh [nombre:puerta ...]` | una sala de cada área contra el SNES (hlref + check + ROM de prueba con `MD_TEST_WARP_AT`) |
| `tools/snd/escenas.sh [intro] [ceres]` | la intro y Ceres-Zebes contra el SNES (las entradas de `regress.sh`) |
| `tools/snd/sndcmp.py`, `sndtrans.py` | la comparación (desfase, envolvente, croma; ¿corrida de altura?) |
| `tools/snd/instrcheck.py sm.smc` | el croma de cada muestra contra el de su FM |
| `tools/snd/mkinput.py` | una entrada del bot a `test_input.s` |
| `MM_SNDLOG` | ahora con una columna más: el cuadro de la grabación |

### Lo que todavía no pide nadie

Todo está convertido y repartido; suena cuando el código que lo pide esté portado. Revisado contra el decomp (cada
función con `QueueMusic_*`/`QueueSfx*` contra la del port con el mismo nombre):
- **Música**: los jefes (Kraid, Phantoon, Crocomire, Draygon, Ridley en Zebes, Botwoon, Torizo), Mother Brain ($21,
  $24 de la huida, $48 del bebé) y el final ($33, $3C): tareas 2-5. La muerte de Samus (estados 19-24, conjunto $39) no
  está portada (el motor dice `game_frame (estado de juego sin portar)`).
- **Efectos**: los de los enemigos y jefes de las otras áreas (tarea 2), y los de las listas de los objetos de modo 7 y
  cinemáticas del final.
- Lo que corre fuera del motor ya pide lo suyo: el título (música y chillidos), el menú de partidas y las opciones
  (arreglado aquí), el fin de juego (`gameover.c`: conjunto $03 y pista 4).

## Estilos: "al estilo Sega con la identidad de Samus" (2026-12-25, rama `tas-partida-completa`)

Prueba pedida por Edwin: que la música suene como un buen juego de la Genesis sin perder la identidad de Super Metroid.
Decisión: **las notas, el ritmo y los lazos se quedan exactos** (salen del N-SPC como siempre) y **cambia la
orquestación**. Dos estilos para que Edwin elija escuchando; él no diseña los instrumentos.

Referencias (de la escuela; no se copió ningún sonido, parche ni muestra: todo se diseñó aquí):
- **A, "Bloodlines"**: Castlevania: Bloodlines (oscuro, bajos FM agresivos con golpe, metales, órgano, batería con
  fuerza) y, desde el 2026-12-25, también **The Adventures of Batman & Robin**, que a Edwin le parece genial: FM
  densa e industrial, bajos y leads muy agresivos, golpes metálicos, batería con mucho peso. Se tomó sobre todo para
  A y para la pelea con Ridley.
- **B, "Gauntlet IV"**: más atmosférico y "de aventura": pads amplios, leads melódicos claros, colores de orquesta.

Canciones de la prueba (solo estas; las otras 29 suenan como hoy en los dos estilos): el título ($03/5), la intro con
el diario ($36/5), el vuelo a Ceres ($2D/5), la sala con su ambiente ($2D/6), la pelea con Ridley ($24/5), la huida
($24/7), la explosión y el viaje ($2D/7) y la explosión con Samus dentro ($2D/8).
- Las frases del principio ($3F/5 "The last Metroid is in captivity" y $42/5 "The galaxy is at peace") van antes del
  prólogo y no se tocan: son una sola voz cada una (2 muestras de voz en la voz 0, 2,9 y 2,3 s), no música con
  instrumentos; siguen como PCM con el eco del SNES. Terminan antes de que empiece $36 (cuadros 2390 y 2678).
- "Los sonidos de Ceres" son el ambiente y la música (lo confirmó Edwin): los efectos (disparos, explosiones de
  misiles y similares) no se tocan, siguen siendo las grabaciones del SNES.

### Cómo se elige al compilar

    make snd MM_SND_ESTILO=a        (o b; también MM_SND_ESTILO=a make snd)
    make snd MM_SND_ESTILO=anterior vuelve a la música de antes (sin la variable, desde el 2027-01-01, el B3)

`mksnd.py` lee `MM_SND_ESTILO`: las pistas que nombra `tools/snd/arreglos.txt` para ese estilo se convierten con su
paleta (`tools/snd/estilo_a.txt`, `estilo_b.txt`, encima de `instrumentos.txt`, que no cambió), sus reglas y su
batería (`tools/snd/bateria.py`). Con `anterior` sale todo como antes: los VGM de las 37 pistas comparados con los de
antes del cambio, iguales byte a byte. Un `make rom` después usa el sonido que quedó en `res/gen`.

### La paleta

Parches FM de verdad (algoritmos 0, 2, 4, 5, 6 y 7 con moduladores, realimentación, desafinado, LFO y AM), en vez de
la FM aditiva de hoy. Formato (`estilo_a.txt`): `@nombre parche=alg,fb,S1,S3,S2,S4 [lfo=fms:ams] [am=...]` y
`CONJ SRCN usa=nombre`. Los portadores siguen llevando la envolvente del SNES en el TL; su RR es la cola al soltar.

Estilo A (13 parches):

| parche | qué es | muestras del SNES (conjunto muestra) |
|---|---|---|
| `a_bajo_golpe` | sierra con realimentación + chasquido que decae (mul 3) | 24 25 (el bajo de Ridley y la huida) |
| `a_bajo_sub` | bajo muy grave con la octava de arriba para que se oiga | 36 24 (los pulsos de la intro, 34-61 Hz) |
| `a_sierra` | dos sierras desafinadas, la segunda una octava arriba | 24 29 (el lead/arpegio en sierra) |
| `a_metal` | metales: los moduladores entran despacio | 24 26, 24 27 |
| `a_organo` | 8', 4', 2' y 8' desafinado, vibrato | 03 24 (el teclado grave del título), 36 25 |
| `a_cuerdas` | dos sierras suaves desafinadas que crecen | 24 28, 36 27 |
| `a_coro` | un modulador para tres portadores, entrada lenta | 03 29, 03 31, 36 11, 2D 11 |
| `a_campana` | campana oscura (mul 7 contra 2) | 03 30 (la nota que repite en el título) |
| `a_lead` | lead hueco "de cristal" con vibrato | 03 25, 03 26, 36 36 |
| `a_timbal` | golpe grave con altura | la capa FM de 36 31 y de la muestra 8 en 2D |
| `a_chispa` | chispa metálica | 2D 12 (los destellos agudos de Ceres) |
| `a_ambiente` | realimentación 7 en serie, el portador late con el LFO | 2D 24 (el retumbo de la sala) |
| `a_aire` | siseo de arriba del ambiente | doblando 2D 24 (arreglos) |

Estilo B (14 parches):

| parche | qué es | muestras |
|---|---|---|
| `b_bajo` | bajo redondo | 24 25 |
| `b_pizz` | pizzicato de contrabajo | 36 24 |
| `b_trompeta` | metal claro, lead | 24 29 |
| `b_trompas` | metal suave y ancho | 24 26, 24 27 |
| `b_cuerdas` | cuerdas de orquesta (desafinadas + octava), entrada lenta | 24 28, 36 27 |
| `b_pad` | senos desafinados que crecen, brillo del LFO | 36 11, 2D 11 |
| `b_catedral` | órgano de catedral suave (8', 4', 2 2/3', 2') | 03 24, 36 25 |
| `b_coro` | "aah": mul 3 sobre tres portadores | 03 29, 03 31 |
| `b_flauta` | soplo al empezar y la octava de aire, vibrato | 03 25, 03 26, 36 36 |
| `b_celesta` | golpe brillante y cuerpo | 03 30, 2D 12 |
| `b_timbal` | timbal de orquesta | 36 31, la capa FM de la muestra 8 en 2D |
| `b_viento` | viento: realimentación 7 que sube y baja | 2D 24 |
| `b_brisa` | el aire de arriba del viento | doblando 2D 24 |
| `b_arpa` | arpa | (en la paleta para las demás canciones; no la usa la prueba) |

### La percusión y los canales PCM

Hoy los platillos y golpes van al ruido del PSG y suenan flojos. Con estilo hay tres caminos, según el golpe:
- **Golpes sin altura con cuerpo** (los platillos graves del título 03 28, el golpe grande del vuelo 2D 25, los acentos
  de la caja en Ridley 24 24): una **muestra PCM** en el DAC, sintetizada en `tools/snd/bateria.py` (senos, barridos de
  altura y ruido filtrado, semilla fija; nada del SNES ni de otros juegos). A: `bombo_a`, `caja_a`, `metal_a`,
  `impacto_a`; B: `bombo_b`, `caja_b`, `gong_b`, `golpe_b`. Además sigue la **capa de ruido del PSG** con la envolvente
  de la grabación (la cola del platillo y los hi-hats), así el ritmo no se pierde si un efecto ocupa el canal PCM.
  `golpes=muestra:umbral`: solo los golpes que no están más de `umbral` dB debajo del más fuerte de la pista (en Ridley,
  la caja va solo en los acentos: 18 de 190 golpes en A).
- **Golpes con altura** (los timbales de la intro 36 31, la muestra 8 de la explosión de Ceres): una nota **FM**
  (`a_timbal`, `b_timbal`) a la altura del SNES; en A además el bombo PCM en los golpes más fuertes (`capa=@parche`).
- **Hi-hats y ruidos agudos** (24 24, 36 34, 24 30): el ruido del PSG como hoy (es más brillante que una muestra a
  13 kHz).

Cómo conviven con los efectos: el VGM lleva las muestras en un bloque de datos y las toca con un flujo al DAC (0x67,
0x90-0x93); `xgm2tool` las pasa a muestras de la pista XGM2, que **siempre van al canal PCM 1 con la prioridad baja de
la música** (`XGMFMCommand.createPCMCommand`, canal 0, sin el bit de prioridad). Los efectos de la biblioteca 1 van
también al canal 1 pero con `XGM2_playPCMEx(..., 15, ...)`: el controlador solo cambia la muestra si la nueva tiene
prioridad mayor o igual, así un efecto le gana a un golpe. **Corrección (2026-12-30):** esa comparación la hace solo el
68000; el Z80, al tocar un golpe de la pista, cambia la muestra sin mirarla, y **el golpe siguiente sí corta el
efecto** (la superbomba de la explosión de Ceres: abajo, "La nave del modo 7 en el juego y la superbomba"). Desde
entonces, con una pista con golpes, los efectos de la biblioteca 1 van a un canal libre de las otras dos. Los canales 2 y 3 (las
bibliotecas 2 y 3: Ridley, los chillidos, el tecleo del diario) no se tocan. Las voces de la intro ($3F y $42) usan el
canal 1, pero suenan sin música. La percusión FM "cuando no hay canal" se descartó: los 5 FM ya van llenos en Ridley y la
huida (5-7 voces del SNES) y un bombo FM le quitaría el canal a una nota.

### Los arreglos (`tools/snd/arreglos.txt`)

Solo números y reglas; los aplica `apply_rules` (mksnd.py) sobre las voces del SPC antes de repartir los canales:

| regla | qué hace |
|---|---|
| `eco voz=V cuadros=N db=X [clase=psg] [pan=opuesto]` | eco falso: una voz "de mentira" con la voz V N cuadros después, X dB más suave, en un canal libre |
| `doblar voz=V oct=N db=X [usa=parche]` | la voz doblada N octavas o con otro parche, a la vez |
| `arpegio voces=A,B,C cuadros=2 minimo=12` | un acorde sostenido pasa a un arpegio en el PSG y libera canales FM (lista; la prueba no la usa) |
| `cola voces=eco psg=N` | al soltar la nota (KOF) la FM sigue con el RR del parche y el PSG baja N pasos por cuadro (las voces con eco del SNES: EON, que ahora anota `spcrun.c`) |
| `lfo hz=0..7` | el LFO del YM2612 para el vibrato y el trémolo de los parches |
| `vol`, `pan`, `peso`, `clase`, `quitar` | volumen, paneo, prioridad para quedarse con un canal, FM o PSG a la fuerza, simplificar un pasaje |

Las voces de mentira (eco, doblado, arpegio) nunca le quitan el canal a una voz del SNES y son las primeras en perderlo.
Con estilo, además, una nota más grave que 110 Hz no va al PSG (no baja de 109 Hz): hoy esas notas suenan fuera de
altura (249 en la intro y 103 en Ridley); con estilo van a FM o, si no hay, no suenan.

El eco del SNES en estas canciones (`MM_ECO_LOG`): EDL 2 (32 ms) en todas; EFB 120 en el título (cola larga), 50 en la
intro, 70 en Ridley y la huida, 10 en Ceres (casi sin realimentación).

| canción | A | B |
|---|---|---|
| título | LFO; cola de las voces con eco; los leads (voces 0, 1) con peso 2; eco de la voz 0 en el PSG (12 cuadros, -10 dB) | igual, eco de las voces 0 y 1 (10 cuadros, -9 dB) |
| intro | LFO; cola; el bajo (voz 0) doblado una octava arriba en el PSG (-9 dB) | LFO; cola; eco de los leads (voces 4-6) en el PSG (9 cuadros, -10 dB) |
| vuelo y explosión-viaje | LFO; eco de los destellos (voces 4, 5) en el PSG (6 cuadros, -9 dB) | igual, 8 cuadros, -8 dB |
| sala de Ceres | el ambiente doblado con `a_aire` (-26 dB, izquierda y derecha); LFO lento | igual con `b_brisa` |
| explosión con Samus | solo la paleta | solo la paleta |
| Ridley | LFO; el bajo (voces 0, 1) con peso 1,5; eco del lead (voz 6) en el PSG (5 cuadros, -10 dB) | igual, 8 cuadros, -9 dB |
| huida | LFO; el bajo (voz 1) con peso 1,5; eco del lead en sierra (voz 3) en el PSG | igual, 8 cuadros |

Qué se simplifica en los pasajes densos: en el título el acorde grave son 4 voces (2, 3, 5, 6) y los leads 2: no entran
en 5 FM; la voz 6 del acorde se queda sin canal (como hoy: suena el 6 % de lo que suena en el SNES). En la huida las
dos voces del ruido sostenido comparten el canal de ruido (la voz 0 casi no suena, como hoy).

### Cómo se escucha y se mide (`tools/snd/estilos.py`)

    EXPFL=-DMD_SND_ROCOLA make rom          después de `make snd [MM_SND_ESTILO=a|b]`
    python3 tools/snd/estilos.py sm/sm.smc out/entrega/musica_prueba hoy=hoy.bin a=a.bin b=b.bin
    python3 tools/snd/estilos.py sm/sm.smc --notas a

La **rocola** (`EXPFL=-DMD_SND_ROCOLA`, `md_main.c`) es una ROM sin el juego que toca el conjunto y la pista que se
escriben en `md_rocola` (`poke` de retrorun). `estilos.py` graba cada canción en la Genesis (Genesis Plus GX, RR_WAV) y en
el SNES (el N-SPC del decomp con eco), las corta en el mismo tramo desde que empieza a sonar, las iguala de volumen y
las guarda en MP3; `--notas` compara la altura de cada nota de cada voz del SNES con estilo contra la de hoy.

### Lo medido (2026-12-25)

Las notas (`estilos.py --notas`): cada nota de cada voz del SNES que suena en la Genesis tiene la misma altura con A,
con B y hoy, en las 8 pistas (título 268, intro 794, vuelo 33, sala 2, Ridley 765, huida 623, explosión-viaje 184,
explosión con Samus 88). Las notas fuera de altura (una nota grave que hoy va al PSG, que no baja de 109 Hz): hoy 249 en
la intro y 103 en Ridley; con A y con B, 0.

Contra el SNES (`medidas.txt`; croma = las 12 notas, 1 igual; "+0" = el mejor acuerdo sin correr las notas):

| canción | croma hoy / A / B (cada 0,1 s) | en el tramo | envolvente hoy / A / B | agudos (SNES) hoy / A / B |
|---|---|---|---|---|
| título | 0,85 / 0,73 / 0,80 | 0,95 / 0,91 / 0,97, +0 | 0,81 / 0,81 / 0,80 | -30: -22 / -19 / -15 dB |
| intro | 0,81 / 0,74 / 0,72 | 0,97 / 0,96 / 0,93, +0 | 0,94 / 0,94 / 0,95 | -32: -27 / -20 / -29 |
| vuelo | 0,60 / 0,63 / 0,53 | 0,88 / 0,94 / 0,91, +0 | 0,71 / 0,63 / 0,60 | -22: -25 / -24 / -17 |
| sala (ambiente) | sin notas: el croma no dice nada | | 0,82 / 0,73 / 0,52 | -50: -34 / -16 / -23 |
| Ridley | 0,67 / 0,63 / 0,63 | 0,45 / 0,40 / 0,39 | 0,76 / 0,81 / 0,88 | -22: -22 / -11 / -18 |
| huida | 0,75 / 0,66 / 0,72 | 0,73 / 0,63 / 0,70, +0 | 0,47 / 0,25 / 0,47 | -20: -25 / -21 / -22 |
| explosión-viaje | 0,62 / 0,60 / 0,48 | 0,90 / 0,91 / 0,90, +0 | 0,96 / 0,90 / 0,88 | -30: -28 / -23 / -23 |
| explosión con Samus | casi todo ruido | | 0,99 / 0,99 / 0,94 | -45: -37 / -23 / -30 |

El croma baja un poco con los estilos porque los parches tienen armónicos de verdad (la FM de hoy es casi un seno por
voz): las notas son las mismas (lo dice `--notas`); cambia el timbre. En Ridley el croma de todo el tramo es bajo en los
tres (la batería y el ruido llenan el espectro). A es más brillante a propósito (Batman & Robin); en Ridley queda 11 dB
más brillante que el SNES. La envolvente de la huida en A baja (0,25) porque el bajo con golpe marca cada nota; es
lo que se busca en ese estilo, pero si a Edwin le parece demasiado se le sube el `ar` al modulador de `a_bajo_golpe`.

Cuadros perdidos (cuadros de la consola que repiten el cuadro del motor en las grabaciones de `regress.sh`, ROM con
`TEST=1`, contados por el cuadro del motor; la referencia aprobada contada igual):

| | referencia | hoy | A | B |
|---|---|---|---|---|
| intro | 61 | 62 | 63 | 62 |
| Ceres hasta 7000 / 7000-9900 / Zebes | 35 / 7 / 18 | 35 / 8 / 19 | 36 / 8 / 21 | 35 / 8 / 19 |
| Zebes (escena zebes) | 37 / 7 / 18 | 37 / 8 / 19 | 38 / 8 / 21 | 37 / 8 / 19 |

(Con esta cuenta la referencia da otros números que la tabla de 2026-11: aquellos se contaron con otra referencia.)
La regresión de imagen con A y con B: intro 0 distintos; Ceres y Zebes 34-39 distintos en 5101-5357 y 9998-10074, lo
normal (rc=1).

Tamaño: las pistas de la prueba (con sus golpes PCM) ocupan con A 97 KB (hoy 54 KB) y con B 91 KB. El sonido sigue con su parte fija de
502 KB; las páginas: hoy 5 (6, 14, 15, 16, 17), B 5 (las mismas), A 6 (6, 14-17 y la 26, con 213 KB: la ROM con A pasa
de 12,6 a 13,25 MB). `.data` + 0x16a = 0x2FFCAA, debajo de 0x300000 (la música va en las páginas, no en la parte fija).

Las ROM y audios de la prueba (no van a git): `out/entrega/musica_prueba/` (4 audios por canción, `LEEME.txt`,
`medidas.txt`), `out/entrega/Megametroid_beta_097_dev_MUSICA_A.zip` y `_MUSICA_B.zip` (arrancan en la intro: el
laboratorio en el cuadro 900, con sonido).

### Para llevar el estilo elegido a las 37 canciones

1. Asignar en `estilo_<x>.txt` las muestras de las otras canciones (`CONJ SRCN usa=parche`, o `tipo=bateria`); la
   paleta ya está y cubre bajos, leads, metales, cuerdas, pads, coro, campanas, timbales y ambientes. `mksnd.py`
   escribe en su registro las muestras que usa cada pista.
2. Poner una línea por pista en `arreglos.txt` (`x CONJ PISTA estilo` basta para usar la paleta sin más reglas).
3. Escucharlas con la rocola y `estilos.py` (sumar las canciones a `CANCIONES`) y medir las notas con `--notas`.
4. Ver las páginas: A ya pide una página más solo con la prueba; con todo el juego quizá 2-3 más (hay libres).
5. Cuando Edwin elija, que el estilo sea el de siempre (que `make snd` sin la variable lo use) y volver a aprobar.
`make fur` (`mkfur.py`) todavía no conoce los estilos: hace los proyectos de Furnace con los instrumentos de hoy.

### La percusión del estilo B, segunda vuelta (2026-12-25)

Edwin eligió **el estilo B**. A queda en el repo como estaba, sin trabajarlo más. Su crítica de B: "a veces el
redoblante suena muy fuerte y a veces suena fuera de lugar". En Ridley de Ceres el SNES no tiene redoblante: tiene un
**hi-hat cerrado**, corto y suave, en corcheas (del segundo 0 al 19 y desde el 27).

**Qué estaba mal.** La muestra 24 de Ridley es un hi-hat cerrado (77 ms, ataque de 7 ms, centroide de 9,5 kHz,
tocada cada 8 cuadros), y B la tocaba como caja: la caja PCM sonaba solo en los golpes fuertes (`golpes=caja_b:-1.5`,
6 de 190) y el ruido en todos. Por eso la caja aparecía "a veces sí, a veces no", siempre al nivel máximo (el PCM del
XGM2 no tiene volumen). En el título, la muestra 28 no es un golpe: es un ruido sostenido de 2 s, sin ataque, en
300-3000 Hz (un soplo que crece y se apaga), y B le ponía un tam-tam PCM encima, con un ruido que se cortaba antes
(`decae`). En el resto, el umbral en dB y el nivel fijo del PCM hacían que los golpes no siguieran al volumen del SNES.

**Cada muestra de percusión, una por una** (medida con `brr.py` a la altura en que la toca el SNES; las muestras solas
se escriben en `work/snd/muestras/`):

| canción | muestra | qué es en el SNES | medida | en B ahora |
|---|---|---|---|---|
| título $03 | 28 | ruido sostenido (soplo) | 2 s sin lazo, sube en 0,35 s, 300-3000 Hz; 31 golpes | ruido del PSG, velocidad 1, con la envolvente de la muestra |
| intro $36 | 31 | timbal / tom grave con altura | 0,96 s, ataque 10 ms, casi todo < 300 Hz; 333 golpes cada 9 cuadros | FM `b_timbal` a la altura del SNES, con la envolvente de la muestra |
| intro $36 | 34 | hi-hat cerrado | 57 ms, ataque 5 ms, 12,9 kHz; 16 golpes | ruido brillante del PSG (abajo) |
| Ceres $2D | 8 | explosión grave (bombo) | 0,5 s, ataque 7 ms, < 150 Hz; 88 golpes cada 5 cuadros | PCM `bombo_b` en cada golpe, a su nivel, + FM `b_timbal` |
| Ceres $2D | 25 | golpe grande (estruendo) | 2,3 s, ataque 70 ms, 100-1000 Hz; en 6 voces a la vez | PCM `golpe_b` (nuevo: estruendo de 1,8 s, nada agudo) a su nivel -4 dB (`pcm_db`) + ruido del PSG, velocidad 2 |
| Ceres $2D | 24 | ambiente (el retumbo de la sala) | lazo, 20-40 Hz | FM `b_viento` (no es percusión) |
| Ridley $24/5 | 24 | **hi-hat cerrado** (no una caja) | 77 ms, ataque 7 ms, 9,5 kHz; 190 golpes cada 8 cuadros, de -33 a -10 dB | ruido brillante del PSG (abajo) |
| huida $24/7 | 30 | ambiente (ruido sostenido con lazo) | 0,84 s en lazo, 1,3 kHz | el ruido del PSG, como hoy (no es percusión) |

Las demás muestras de estas canciones son instrumentos con altura (las 12 y 29 son ondas de 1-12 ms en lazo).

**Las reglas nuevas** (`perc=` en `estilo_b.txt`; mksnd.py):
- Cada golpe del SNES suena en el mismo cuadro y con un instrumento del mismo tipo. No se agrega ningún golpe: solo no
  suenan los que en el SNES tienen volumen 0. Si dos voces tocan el mismo golpe en el mismo cuadro, suena uno.
- Un tipo de golpe va siempre por el mismo camino. **No hay más umbral** (`golpes=` queda solo para A).
- `pcm=muestra`: el PCM suena en **cada** golpe, al nivel del golpe del SNES. Como el XGM2 no tiene volumen para el
  PCM, mksnd.py arma una copia de la muestra por cada nivel que se usa, cada 4 dB y hasta -24 dB (`pcm_level`). Las
  copias son pocas: en Ceres los golpes van todos a 0 dB.
- El ruido de la percusión sigue la envolvente de la grabación. Toma lo más fuerte de lo que suena en cada cuadro, así
  el ataque no se pierde entre dos cuadros. Mientras suena la muestra, no baja de la atenuación 14: el PSG no baja de
  -28 dB, y los hi-hats suaves se perdían, o se cortaban en un cuadro.
- **El hi-hat**: el ruido de velocidad 0 se corre a reloj/32/16 = 7 kHz. Suena como un "shhh" oscuro: centroide de
  1,6 kHz contra los 4 kHz del SNES. Con `ruido=3 ruido_n=5`, el registro se corre al ritmo del cuadrado 3 del PSG con
  período 5 (22 kHz), y el brillo queda como el del SNES (centroide 3,8 kHz). Ese cuadrado queda para eso, en
  silencio, en las pistas que lo usan (Ridley y la intro). Ninguna voz del SNES pierde canal: la cobertura de las
  voces es la misma que con la velocidad 0. Se probó un hi-hat PCM: el XGM2 lo toca a 13,3 kHz, que no pasa de
  6,6 kHz (más oscuro que el ruido brillante), y lo cortaría cada disparo de Samus.
- **Si un efecto ocupa el canal PCM** (le gana siempre a la música), el golpe sigue en su capa: la FM `b_timbal` en la
  explosión y el ruido grave en el golpe grande. El carácter no cambia: se pierde el cuerpo de ese golpe y el siguiente
  vuelve al DAC.

**Medido** (`estilos.py --percusion b`; la rocola con `MM_SND_SOLO=percusion`, y el SNES con la orden `solo` de
spcrun.c, que deja sonar solo esas muestras). Nivel de la percusión contra la mezcla entera, y duración de cada golpe
(ms desde su pico hasta 20 dB menos; mediana de los golpes con 100 ms libres después):

| canción | percusión contra la mezcla, SNES / B | duración de cada golpe (ms), SNES / B |
|---|---|---|
| título | -16,5 / -17,1 dB | ruido sostenido 185 / 285 |
| intro | -5,0 / -5,2 dB | hi-hat 50 / 50; timbal 130 / 130 |
| vuelo a Ceres | -3,7 / -2,6 dB | golpe grande 370 / 415 |
| Ridley | -25,2 / -24,8 dB | hi-hat 70 / 50 |
| explosión y viaje | -1,6 / -2,3 dB | explosión 75 / 80; golpe grande 565 / 505 |
| explosión con Samus | (solo hay golpes) | explosión 75 / 80 |

En Ridley, el hi-hat de B suena del segundo 0,2 al 19,7 y del 27,1 en adelante, como el del SNES (la tabla
`percusion_24_5_ceres_ridley.txt` tiene los 173 golpes de los primeros 30 s). Su brillo: el centroide da 3,8 kHz en B
y 4,1 kHz en el SNES (antes 1,6 kHz). Es 20 ms más corto que el del SNES porque el PSG cambia el volumen una vez por
cuadro. El ruido del título dura un poco más que en el SNES por el piso de -28 dB. La sala y la huida no tienen golpes.

`estilos.py --coherencia b [tabla]` revisa sin grabar por qué camino va cada golpe del SNES. Con la tabla del 25/12
(`git show 5bdbd36:tools/snd/estilo_b.txt`) encuentra el problema de Edwin: "Ridley, muestra 24: 190 golpes, ruido 184,
PCM caja_b + ruido 6: fuera de lugar". Con la tabla de hoy da 0. Que el tipo sea el correcto (que el golpe del título
no es un tam-tam) no lo puede ver: eso lo dice la clasificación `perc=` de arriba.

Las notas siguen iguales al SNES (`--notas b`, las 8 pistas). La regresión de imagen con B: intro 0 distintos; Ceres y
Zebes 33 distintos en 5297-5305 y 9998-10073 (lo normal, rc=1). Cuadros perdidos con B: intro 62; Ceres 37 / 8 / 21;
Zebes 39 / 8 / 21 (hoy 62; 35 / 8 / 19; 37 / 8 / 19). Con B, el sonido usa 6 páginas (la 26 lleva 2D, 3F y 45), y la
ROM pasa a 13,25 MB.

Ideas tomadas del análisis de ChronoTriggerGenesis (licencia MIT; solo las ideas, no el código):
- la de medir los golpes fuera de lugar y probar la medida contra la versión que tenía el problema (`--coherencia`).
- No hicieron falta: el hi-hat híbrido (el PCM hasta 6 kHz y el ruido arriba), la envolvente del ruido sacada de lo
  agudo de la muestra y el realce del PCM. El hi-hat de ruido brillante ya da el brillo, el nivel y la duración del
  SNES, y los golpes PCM de B son graves.

Los archivos: `out/entrega/musica_prueba/*_5_percusion_snes.mp3`, `*_6_percusion_b.mp3` y
`*_7_percusion_snes_izq_b_der.mp3` (el SNES a la izquierda y B a la derecha, a la vez). Cada `percusion_<canción>.txt`
lleva la tabla de los golpes (segundo, voz, muestra, qué es en el SNES, nivel, qué suena en B), y
`percusion_medidas.txt` las medidas.

## Timbres: el comparador de instrumentos y su ajuste (2026-12-29, rama `tas-partida-completa`)

Edwin escuchó el estilo B y dijo que "los sonidos de algunos instrumentos van distintos al SNES" y que "el sonido de
la nave en las escenas modo 7 está muy alto". Para eso está `tools/snd/timbres.py`. Compara cada instrumento del SNES
(cada muestra BRR, `CONJ SRCN`) con lo que toca la Genesis, lo mide y busca un parche FM que se le parezca más. También
mide y arregla el nivel de cada instrumento dentro de su canción.

### Qué se instaló y qué se armó

- `pip install scipy cma`: scipy 1.18 (filtros, remuestreo) y cma 4.6 (CMA-ES, la búsqueda).
- `tools/snd/genrender/` (`genrender.c` y un `shared.h` mínimo): una biblioteca para ctypes con el YM2612 (MAME, en
  modo DISCRETE como retrorun; o Nuked), el PSG, el DAC y `blip_buf` de `third_party/gpgx`. Toca un VGM de mksnd.py
  igual que Genesis Plus GX en retrorun: preamp 100 / 150, 44 100 Hz y la batería PCM al DAC. Contra la rocola en
  retrorun, el RMS da dentro de 0,4 dB, las bandas dentro de 0,7 dB y la envolvente con correlación 0,98-0,99
  (2D/5, 2D/7). Va a más de 100 veces el tiempo real. Se compila sola en `work/snd/timbres/genrender.so`.
  Arreglo: `blip_read_samples` con 0 muestras lee una de más (sin BLIP_ASSERT), así que no se llama con 0.
- `spcrun.c`: la orden `voces MÁSCARA` (desde ese cuadro solo suenan esas voces). Sirve para grabar una nota sola
  del SNES con su ADSR/GAIN, su altura, su vibrato, su paneo y, si se quiere, su eco.
- `mksnd.py`: `MM_SND_VARIANTE=fiel|media|sega|eleccion` (`tools/snd/variantes_b.txt` y `eleccion_b.txt`) y la clave
  `nivelN=dB` (el nivel de un instrumento solo en la pista N, también el `pcm_db` de un golpe PCM). Sin la variable,
  la salida es la de siempre.
- `estilos.py --notas` y `--coherencia` también leen `MM_SND_VARIANTE`.

### Qué mide (`--medir`)

Por cada instrumento de cada canción elige 6 notas que el SNES toca de verdad: la más grave, la más aguda, la del
medio, la más larga, la más corta, la más fuerte y una suave. No toma las de un fundido (menos del 12 % de la más
fuerte). Graba cada nota sola en el SNES, seca y con eco, y en la Genesis con lo que escribe `convert_track`, con el
LFO y la cola del estilo. Después mide:

- **volumen**: RMS, pico y sonoridad K (BS.1770). Se compara contra el desfase de la mezcla de esa canción, porque
  lo que importa es cuánto suena el instrumento dentro de su canción;
- **envolvente**: ataque (-20 a -3 dB), caída a -6 dB, sostén, suelta, duración (-30 dB) y la cola contra el SNES
  con su eco;
- **afinación**: YIN, en cents. Una octava corrida da 1200;
- **timbre**: 40 bandas mel, MFCC, brillo (centroide), armónicas y la distancia de las bandas en el tiempo. Lleva un
  piso de -30 dB, porque el ruido del DAC de 9 bits del YM2612 (-35 a -45 dB) inflaba el brillo;
- **vibrato y trémolo**: la parte de 3-9 Hz de la altura y del volumen.

Cada diferencia se cuenta en unidades de "se nota claro" y se eleva al cuadrado, con tope 9 por término. La nota es
`100·exp(-c·ln2/6)`, de 0 a 100. La tabla va de peor a mejor. La percusión (`tipo=bateria`, ya aprobada) no entra en
la tabla.

### El ajuste (`--ajustar`)

CMA-ES sobre 39 números: realimentación y, por operador, MUL, DT, TL, KS, AR, D1R, SL, D2R y RR, más FMS/AMS.
Empieza desde el parche B. Se prueban el algoritmo del B y los que tienen un portador más o uno menos. Se buscan 600
parches por instrumento, con 4 procesos, y cada instrumento queda guardado en `work/snd/timbres/ajuste/*.pkl` (se
retoma desde ahí). El carácter Sega se cuida con la distancia de timbre contra el sonido B, con un peso λ:

- **fiel** (λ 0,1): lo más parecido al SNES;
- **media** (λ 0,45);
- **sega** (λ 0,8): el timbre B. Los moduladores, el algoritmo y la realimentación casi no se mueven; la envolvente
  de los portadores sí, porque es la de la nota y no el carácter.

Ninguna variante puede quedar peor que el parche B con su misma medida. La afinación se corrige con la mediana de los
cents, en octavas y `f0`. Cada nota queda tan fuerte como con el parche B. Como la búsqueda es al azar, `--unir` junta
dos corridas y se queda con la mejor de cada variante, y fiel nunca queda debajo de media. `--elegir` escribe
`eleccion_b.txt`: la variante de nota más alta, pero si una con más carácter Sega queda a menos de 5 puntos, esa; y la
B si ninguna le gana por 5. `--revisar-croma` mira la canción entera: si con otra variante la armonía (croma cada
0,1 s, `sndcmp.chroma`) se parece más al SNES, cambia la elección. Así volvieron a B el órgano del título (03 24: su
variante aditiva tenía la 3ª y la 5ª armónicas fuertes y ensuciaba los acordes; croma 0,69 contra 0,88) y las cuerdas
de Ridley (24 28; 0,67 contra 0,70).

### La mezcla (`--mezcla`, `--equilibrar`)

Mide cuánto suena cada muestra dentro de su canción: la sonoridad K de esa muestra sola (orden `solo` de spcrun; en la
Genesis, las otras voces calladas en los estados) contra la canción entera. En el SNES va con eco; en la Genesis, con
los arreglos, la cola y la batería PCM. `--equilibrar` pone `nivelN=` en cada instrumento para que suene como en el
SNES, y lleva todas las canciones al mismo desfase contra el SNES (-3,9 dB, la mediana de B). Así las canciones
quedan entre sí como en el SNES. La percusión aprobada solo se toca si se aleja más de 3 dB.

### Lo medido (2026-12-30, las 8 canciones de la prueba)

Nota de parecido de cada instrumento (0-100), del peor al mejor según el B de hoy. En la columna "elegida" va la
variante de `eleccion_b.txt`.

| canción | instrumento | B | fiel | media | sega | elegida |
|---|---|---|---|---|---|---|
| título | 03 29 b_coro | 2 | 39 | 35 | 25 | 33 (media) |
| título | 03 30 b_celesta | 3 | 19 | 18 | 11 | 18 (media) |
| prólogo | 36 11 b_pad | 4 | 20 | 14 | 6 | 25 (fiel) |
| prólogo | 36 24 b_pizz | 6 | 48 | 44 | 45 | 50 (media) |
| vuelo | 2D 12 b_celesta | 6 | 49 | 49 | 26 | 49 (media) |
| huida / Ridley | 24 28 b_cuerdas | 9-10 | 49-51 | 42-51 | 11-38 | 8-9 (B, por el croma) |
| explosión y viaje | 2D 11 b_pad | 9 | 42 | 31 | 9 | 42 (fiel) |
| huida / Ridley | 24 26 b_trompas | 11-16 | 53-65 | 53-65 | 46-66 | 44-65 (sega) |
| prólogo | 36 27 b_cuerdas | 12 | 50 | 49 | 10 | 54 (media) |
| título | 03 31 b_coro | 14 | 32 | 26 | 14 | 32 (fiel) |
| prólogo | 36 25 b_catedral | 15 | 47 | 47 | 22 | 47 (media) |
| huida / Ridley | 24 27 b_trompas | 15-18 | 80-83 | 80-83 | 65-66 | 80-83 (media) |
| sala | 2D 24 b_viento | 22 | 50 | 50 | 50 | 50 (sega) |
| huida / Ridley | 24 25 b_bajo | 28-29 | 29-30 | 29-30 | 28-29 | 29-30 (B) |
| título | 03 26 b_flauta | 37 | 63 | 63 | 49 | 62 (media) |
| huida / Ridley | 24 29 b_trompeta | 38-47 | 54-69 | 54-69 | 38-47 | 54-69 (media) |
| título | 03 25 b_flauta | 41 | 77 | 77 | 65 | 77 (media) |
| título | 03 24 b_catedral | 42 | 69 | 69 | 72 | 42 (B, por el croma) |
| prólogo | 36 36 b_flauta | 49 | 72 | 72 | 75 | 75 (sega) |

Medianas: B 14,8; fiel 50,0; media 48,8; sega 33,5; elegida 47,9. Lo que más cambió, en la elegida contra B:

- **coros del título** (03 29, 03 31): el brillo pasa de +0,7 octavas a +0,04/+0,3, la envolvente de 23 a 5 dB
  y la duración de +1,8 a +0,1 octavas.
- **celestas** (03 30, 2D 12): el brillo pasa de +1,06/+0,88 octavas a +0,21/+0,25, la envolvente de 14-17 a 7-9 dB
  y la duración de -1,0/+0,9 a -0,3/+0,04 octavas.
- **cuerdas del prólogo y pizz** (36 27, 36 24): la envolvente pasa de 27/20 a 6/5 dB y la duración de +1,9/+1,6 a
  +0,3/-0,1 octavas. Era la cola del RR 7 del parche.
- **trompas** (24 26): la afinación pasa de -9/-10 cents a +1/+2 (`f0`).
- **viento de la sala** (2D 24): la afinación pasa de -40 a -29 cents y el brillo de -0,95 a -0,69 octavas.

La columna `son` de las tablas es la nota sola, sin `nivelN`. Lo que se oye en la mezcla está en `mezcla_*.txt`.

**La mezcla**, con la elegida y sus niveles (`timbres.py --mezcla --variante eleccion`):

| canción | contra el SNES, B → elegida | instrumento más corrido dentro de la mezcla, B → elegida |
|---|---|---|
| título | -7,6 → -3,6 dB | coros +10,5/+10,0 → -0,2/0 dB; celesta +7,9 → +1,3 dB |
| prólogo | -3,8 → -3,9 dB | b_pad -4,7 → +0,3 dB; hi-hat -5,8 → -0,3 dB |
| vuelo a Ceres | -1,4 → -3,7 dB | **la nave (2D 25, estruendo): +2,5 → +0,9 dB**; b_pad -4,2 → -0,9 dB |
| sala | -3,4 → -4,0 dB | (una sola muestra) |
| Ridley | -7,1 → -4,0 dB | trompas -2,6 → +0,2 dB |
| huida | -6,0 → -4,0 dB | ambiente (30) -10,4 → -0,4 dB; trompas y cuerdas -3 → -0,5 dB |
| explosión y viaje | -3,1 → -3,9 dB | **la nave (2D 25): +7,2 → +0,5 dB**; b_pad -3,9 → +0,3 dB |
| explosión con Samus | -4,0 → -4,0 dB | (solo la explosión) |

**La nave del modo 7.** Es el golpe grande de Ceres (muestra 2D 25), que en B va como PCM `golpe_b` más ruido. No
hay efectos de sonido en esas escenas (`sm_8b.c` no pide ninguno): la nave es parte de la música 2D/5 y 2D/7. Estaba
alta por dos razones:

- dentro de la mezcla sonaba +2,5 dB (vuelo) y +7,2 dB (explosión) más fuerte que en el SNES;
- la canción del vuelo era 2,3-6 dB más fuerte, contra el SNES, que las demás.

Con la elegida baja 4,5 y 7 dB (`nivel5=-4,5 nivel7=-7` sobre el `pcm_db`, es decir, en las copias del PCM cada
4 dB). La canción del vuelo queda como las otras. Dentro de la mezcla, el resto de la percusión de B sigue igual:
solo sube o baja con su canción. Se corrigieron solo los golpes que se alejaban más de 3 dB: la nave y el hi-hat del
prólogo, que estaba 5,8 dB por debajo y quedaba tapado.

**Las 8 canciones en la rocola** (`estilos.py`; croma por cuadro, envolvente y volumen contra el SNES, B → B2):

| canción | croma | envolvente | volumen |
|---|---|---|---|
| título | 0,86 → 0,87 | 0,80 → 0,90 | -10,1 → -4,4 dB |
| prólogo | 0,72 → 0,78 | 0,95 → 0,96 | -2,8 → -2,9 dB |
| vuelo | 0,55 → 0,59 | 0,74 → 0,85 | -2,3 → -3,6 dB |
| sala | -0,24 → -0,06 | 0,52 → 0,41 | -5,3 → -4,8 dB |
| Ridley | 0,63 → 0,64 | 0,89 → 0,90 | -7,6 → -3,9 dB |
| huida | 0,72 → 0,72 | 0,47 → 0,54 | -6,9 → -4,3 dB |
| explosión y viaje | 0,51 → 0,61 | 0,88 → 0,98 | -4,5 → -4,3 dB |
| explosión con Samus | 0,24 → 0,24 | 0,94 → 0,94 | -6,3 → -6,3 dB |

Hay que tener en cuenta dos cosas:

- La sala es un retumbo de 20-40 Hz, sin notas: su croma no dice nada.
- La explosión con Samus es solo percusión: queda igual.

`estilos.py --notas b` con la elegida da las mismas notas que el SNES en las 8 pistas. En Ridley y la huida 125 y 48
notas quedan a menos de medio semitono: es la afinación corregida de las trompas. `--coherencia b` da 0 golpes fuera
de lugar. La ROM B2 usa 6 páginas, como B, y `.data` + 0x16e = 0x2FFAAE (debajo de 0x300000).

### Cómo se usa

```
python3 tools/snd/timbres.py sm/sm.smc --medir --audio carpeta [--variante b|fiel|media|sega|eleccion]
python3 tools/snd/timbres.py sm/sm.smc --ajustar --procesos 4        # (unos 70 min las 8 canciones; se retoma)
python3 tools/snd/timbres.py sm/sm.smc --revisar-croma
python3 tools/snd/timbres.py sm/sm.smc --equilibrar --variante eleccion --umbral-perc 3
python3 tools/snd/timbres.py sm/sm.smc --entrega out/entrega/instrumentos
make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion                   # la ROM con lo elegido (B2)
```

`--canciones todas` toma las 37 canciones (las que tengan estilo en `arreglos.txt`; sin estilo, compara los
instrumentos de hoy). Para otra canción alcanza con asignarle instrumentos en `estilo_b.txt` y correr lo mismo.

### Lo que queda (actualizado el 2026-12-30, después de B3)

- Las cuerdas, el bajo de Ridley y el croma en el ajuste: hechos en B3 (abajo).
- **La nota del prólogo que sigue sonando suave.** En la rocola, la pista 0 (lo que pide la intro al terminar el
  prólogo, `QueueMusic_Delayed8(0)`) calla todo en menos de 0,25 s: no se repite así. Hay que grabarlo en el juego.
- `make fur` todavía no conoce las variantes.

Los archivos (no van a git):

- `out/entrega/instrumentos/`: el índice `LEEME.txt`, `tabla_*.txt`, `mezcla_*.txt` y los audios de cada instrumento
  y variante, `*_1_snes_luego_genesis.mp3` y `*_2_snes_izq_genesis_der.mp3`;
- `out/entrega/musica_prueba_b2/`: las 8 canciones en SNES, B y B2;
- `out/entrega/Megametroid_beta_097_dev_INSTRUMENTOS.zip`: las dos carpetas anteriores;
- `out/entrega/Megametroid_beta_097_dev_MUSICA_B2.zip`: la ROM. Arranca en la intro: el laboratorio en el cuadro
  900, con sonido.

### B3: la armonía dentro del ajuste y los instrumentos flojos (2026-12-30)

Edwin escuchó B2 y le gustó mucho más que B. Faltaban tres instrumentos: las cuerdas de Ridley y de la huida, el
bajo de Ridley y el órgano del título. Además, la búsqueda solo veía el croma al final (`--revisar-croma`): podía
elegir un sonido que suena bien solo pero ensucia los acordes. B3 es la variante `eleccion` de hoy; el estilo B por
defecto y B2 (git 8e626d5) no cambian.

**Qué cambió en `timbres.py`:**

- **El croma de cada nota** (`croma_espectro`, `PESOS["croma_nota"]`): las 12 notas de 80 a 4000 Hz (como
  `sndcmp.chroma`), del espectro de alta resolución de la nota sola, contra el del SNES (variación total; unidad
  0,15). Cuenta como defecto: el peso del carácter Sega (λ) no lo rebaja. La 3ª armónica es la quinta y la 5ª la
  tercera: un timbre con esas armónicas más fuertes que el SNES las suma al acorde.
- **La armonía de la canción entera** (`Armonia`): el croma cada 0,1 s de la canción de la Genesis, con el resto de
  los instrumentos como en la elección de hoy y sus niveles, contra el del SNES, en los tramos en que suena el
  instrumento. El resto se toca una vez; en cada prueba se toca solo ese instrumento (sus voces, con los arreglos),
  con la sonoridad que tiene con el parche de hoy, y se suma. Da lo mismo que la canción entera (título 0,873 contra
  0,880, huida 0,756 contra 0,756) y tarda 0,4-1 s por prueba. Entra en el costo como (1 - r)/0,15 al cuadrado, con
  tope 16 (`PESO_ARMONIA`); no cuenta si con el parche de hoy r < 0,3 (la sala de Ceres, sin notas).
- **La envolvente de la canción entera** (log RMS cada 0,1 s, como `estilos.py`; `PESO_ENV_CANCION`): solo cuenta
  lo que baja contra el parche B aprobado, en unidades de 0,05. Se agregó porque el primer bajo de B3 dejaba la
  envolvente de la huida en 0,34 (B2 0,53).
- `--ajustar --croma`: variantes nuevas, con otros nombres para no tocar las de B2 (`fiel_croma`, `media_croma`,
  `sega_croma`) y **`b_env`**: el parche B tal cual (algoritmo, realimentación, MUL, DT, KS y la envolvente de los
  moduladores: el carácter) con otra envolvente de los portadores (AR D1R SL D2R RR) y otro brillo (el TL de los
  moduladores). Parte del B y de él con la envolvente de los portadores de fiel, media y sega de B2. Un trabajo por
  instrumento y variante; cada uno se guarda en `work/snd/timbres/ajuste_croma/CONJ_SRCN_variante.pkl` apenas
  termina (si se corta, el mismo comando sigue desde ahí).
- `tools/snd/semillas_b.txt`: parches pensados a mano (FM nuestros) desde donde también busca, para cuando el B
  está lejos: el bajo (un modulador MUL 6 da las impares de arriba que tiene el SNES) y las cuerdas.
- `--comparar-croma`: cada instrumento con cada variante, con la armonía en la nota, y las propuestas.
- `--escuchar`: SNES / antes / después nota por nota, SNES a la izquierda y después a la derecha, y las medidas.
- `--equilibrar --solo CONJ:SRCN` (solo el nivel de esos) y `--nivel-cancion` (la canción entera al objetivo).
- Cada proceso usa su carpeta de spcrun: antes, dos `timbres.py` a la vez se pisaban las grabaciones del SNES.

**Lo que se eligió** (`eleccion_b.txt`): `b_env` en los tres. Antes → después (B2 → B3; nota con la armonía, 0-100;
crC el croma de la canción en los tramos del instrumento; envC la envolvente de la canción):

| instrumento | nota | envolvente | duración | brillo | espectro | croma nota | crC | envC |
|---|---|---|---|---|---|---|---|---|
| órgano del título (03 24) | 35 → 72 | 12,2 → 3,5 dB | +0,44 → +0,03 oct | +0,05 → +0,12 | 4,0 → 3,2 dB | 0,17 → 0,09 | 0,872 → 0,870 | 0,57 → 0,71 |
| bajo de Ridley (24 25, 24/5) | 10 → 18 | 5,5 → 5,4 dB | +0,12 → +0,13 | -0,58 → +0,41 | 9,3 → 5,3 dB | 0,29 → 0,27 | 0,644 → 0,648 | 0,77 → 0,77 |
| bajo de la huida (24 25, 24/7) | 15 → 27 | 5,8 → 6,1 dB | +0,17 → +0,18 | -0,59 → +0,41 | 9,6 → 5,4 dB | 0,29 → 0,26 | 0,765 → 0,759 | 0,52 → 0,53 |
| cuerdas de Ridley (24 28, 24/5) | 5 → 27 | 22,6 → 7,7 dB | +1,34 → -0,45 | +0,53 → +0,09 | 4,9 → 3,1 dB | 0,09 → 0,04 | 0,666 → 0,666 | 0,80 → 0,76 |
| cuerdas de la huida (24 28, 24/7) | 7 → 55 | 30,7 → 6,3 dB | +2,23 → +0,20 | +0,42 → +0,09 | 4,7 → 2,9 dB | 0,11 → 0,05 | 0,787 → 0,789 | 0,51 → 0,51 |

- **El órgano** queda con los cuatro tubos del B; cambia cómo entra y cómo se apaga cada uno. La armonía del título
  no baja (las variantes de B2 la llevaban de 0,88 a 0,69-0,72).
- **Las cuerdas** pierden la cola de 1 s (RR 5 → 8-14) y tienen menos modulación (S1 TL 30 → 42): en el cuerpo de
  la nota el B era +0,5 octavas más brillante que el SNES. En Ridley quedan algo cortas (-0,45 octavas contra el
  SNES con su eco).
- **El bajo**: el modulador del segundo portador modula más (S3 TL 40 → 16: la 2ª y las armónicas de arriba del
  SNES) y otra envolvente. La búsqueda daba S1 TL 27 (`b_env_brillante`, nota 26-33, croma 0,68/0,77), pero la
  envolvente de la huida bajaba a 0,45; con S1 en TL 33 (a mano) queda en 0,53 y la nota en 18-27.
- Los niveles de Ridley, la huida y el título, otra vez como en el SNES (`--equilibrar --umbral-perc 3`): cada
  instrumento dentro de ±0,5 dB (la celesta del título +1,8) y las tres canciones a -3,9/-4,1 dB.

**Las 8 canciones en la rocola** (`estilos.py`, B2 → B3): título croma 0,87 → 0,88, envolvente 0,90 → 0,91;
Ridley croma 0,64 → 0,62 (en el tramo 0,33 → 0,36), envolvente 0,90 → 0,89; huida croma 0,72 → 0,72 (tramo 0,65 →
0,66), envolvente 0,54 → 0,53. Las otras cinco, iguales. El volumen RMS de Ridley y la huida baja 0,4-0,6 dB (la
sonoridad K, la que se iguala, queda como el SNES: el bajo nuevo tiene más agudos). `--notas b` con la elección: las
mismas notas que B2; `--coherencia b`: 0 golpes fuera de lugar. La ROM B3 usa 6 páginas y `.data` + 0x16e =
0x2FFAAE.

**Para elegir** (`variantes_b.txt` tiene `b_env` de los 19 instrumentos; `--comparar-croma` con B3,
`out/entrega/instrumentos_b3/comparar_croma_B3.txt`). Le ganan a la elegida por 5 puntos o más sin bajar el croma:

- 36 25, órgano del prólogo: media → `b_env`, nota 22 → 29, croma 0,84 → 0,92 (la más clara);
- 03 31, coro del título: fiel → `b_env`, nota 28 → 34, croma 0,89 → 0,92;
- 24 26, trompas: sega → `b_env`, nota 29 → 36, croma igual.

No se cambiaron: están en `out/entrega/instrumentos_b3/propuestas/` para oírlas. Para probar una, se cambia su línea
en `eleccion_b.txt` (por ejemplo `0x36 25 b_env`) y se corre `--equilibrar --variante eleccion --umbral-perc 3` en
su canción. Las demás variantes de B2 no mejoran con el croma (03 29 fiel queda 3 puntos arriba y baja el croma).

```
python3 tools/snd/timbres.py sm/sm.smc --ajustar --croma --solo 03:24,24:25,24:28 --canciones 03/5,24/5,24/7 --procesos 4
python3 tools/snd/timbres.py sm/sm.smc --comparar-croma --variantes b,eleccion,fiel,media,sega,b_env
python3 tools/snd/timbres.py sm/sm.smc --escuchar carpeta --solo 03:24,24:25,24:28 --canciones 03/5,24/5,24/7 \
    --antes b --despues eleccion --nombres B2,B3
python3 tools/snd/timbres.py sm/sm.smc --equilibrar --variante eleccion --umbral-perc 3 --canciones 03/5,24/5,24/7
make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion                   # la ROM B3
```

Los archivos (no van a git): `out/entrega/instrumentos_b3/` (los tres instrumentos: SNES, B2 y B3 seguidos; SNES a
la izquierda y B3 a la derecha; `medidas_instrumentos.txt`; las propuestas), `out/entrega/musica_prueba_b3/` (las 8
canciones en SNES, B2 y B3), `Megametroid_beta_097_dev_INSTRUMENTOS_B3.zip` y `Megametroid_beta_097_dev_MUSICA_B3.zip`
(la ROM; arranca hasta la intro: el laboratorio en el cuadro 900, con sonido).

### El plato del título (2026-12-30)

Edwin, escuchando la canción del título ($03/5): "en el SNES, a los 8 y pico segundos suena un plato grande, se repite
a los 17 y pico y así por toda la canción; en la Genesis ese sonido se cambió por solo ruido, y con algo más de
volumen". Es la muestra 28, que la segunda vuelta de la percusión había tomado por un "ruido sostenido" (arriba). Ahora
`perc=plato_suspendido`.

**Qué es.** La muestra 28 del conjunto $03 (la 27 apunta a los mismos datos, $CE9C): 7776 muestras, 0,24 s a 32 kHz,
sin lazo. Es un plato (un crash) grabado brillante, con el centroide en 9 kHz. El SNES lo toca 3 octavas más grave
(alturas $1EE y $2ED del DSP, 0,121 y 0,183), con el ADSR al máximo y sin eco (EON apagado). Así suena como un **plato
suspendido grande tocado con maza**:
- no tiene golpe de palillo: entra en 10-20 ms, crece hasta los 0,3 s y se sostiene hasta 1 s;
- después se apaga (-20 dB a los 1,7 s) y el DSP lo corta al final de la muestra: a los 2,0 s el grave y a los 1,33 s
  el agudo;
- todo cae entre 0,5 y 2,5 kHz (el grave tiene el cuerpo en 630-1270 Hz y el agudo en 1-2 kHz); arriba de 2,5 kHz
  no hay nada;
- muchos parciales inarmónicos juntos: un lavado metálico, ni ride (no tiene "ping"), ni gong (no tiene altura).

**Dónde suena** (segundos desde que empieza la canción):
- 8,43 y 17,37: la voz 3, agudo, -5,3 dB;
- 24,62: tres voces a la vez, a -33 dB (casi no se oyen);
- desde 25,20 (el lazo) cada 4,09 s: la voz 4, grave, a 0 dB;
- en 25,20, 57,93 y 90,65 (el empiece de cada vuelta) se suma la voz 6, aguda;
- la canción vuelve al 25,20 cada 81,8 s.

Lo usa también el menú de partidas ($03/6, 29 golpes), que no tiene estilo: no se tocó. Ningún otro conjunto tiene
esa muestra.

**Las variantes** (`variantes_b.txt`, líneas `0x03 28`; se elige con `eleccion_b.txt`). Ninguna pide un canal nuevo:
- **a, `plato_fm`**: plato FM metálico, `@b_plato` en `estilo_b.txt`: algoritmo 4, realimentación 7, MUL 11/12/8/11
  con desafinado, sobre una altura de 5 Hz (f0=38.98). Las bandas laterales quedan tan juntas que suenan como el
  lavado del plato. Se buscó con CMA-ES contra los golpes del SNES.
- **b, `plato_mixto`**: el roce en PCM (`plato_roce`, 0,4 s de ruido con la forma del plato) y el cuerpo FM
  `@b_plato_cuerpo`: algoritmo 5, más metálico, con anillo.
- **c, `plato_snes`**: la muestra del SNES en el canal PCM 1 de la música (el de la percusión B, libre en el título),
  a la altura de cada golpe. Se saca de tu ROM al compilar y va a `res/gen`: nunca a git.
- **d, `plato_pcm`**: un plato nuestro, `plato_b` en `bateria.py`: ruido con la forma de un plato grande y 36 parciales
  inarmónicos que baten despacio, con la envolvente de arriba. Va por el canal PCM 1, a la altura de cada golpe.

**Qué cambió en las herramientas.**
- `mksnd.py`, `pcm=snes` y `pcm=NOMBRE pcm_altura=P` (`pcm_alto_plan`):
  - la copia de cada golpe va a su altura, a su nivel (cada 4 dB contra el más fuerte) y dura lo que la nota del SNES;
  - si dos voces tocan el plato en el mismo cuadro, se mezclan en una copia (el canal PCM de la música toca una
    muestra a la vez);
  - la ganancia (`pcm_db`, exacta) va sobre el pico `pcm_pico`;
  - `pcm_min`: los golpes de -33 dB del 24,62 quedarían debajo del piso de 8 bits (pico de 1 sobre 127), así que no
    suenan y `--coherencia` los cuenta aparte.
- `mksnd.py`, `peso=` por instrumento: para quedarse con un canal FM.
- `mksnd.py`, `convert_track(oir=)`: para medir, solo suenan esas muestras, pero los canales se reparten como con
  todas.
- `tools/snd/plato.py`: el plato solo y la canción con cada variante contra el SNES (las medidas de `timbres.py`) y la
  entrega.
- Sin las claves nuevas, la salida es la de antes: B y B3 dan los mismos VGM de las 8 pistas, byte a byte, y el sonido
  por defecto las mismas páginas y la misma ROM.

**Lo medido** (`plato.py --medir`, salida en `medidas.txt` de la entrega). Las columnas:
- **mezcla**: la sonoridad K del plato solo contra la canción entera; el SNES da -12,7 dB;
- **nota**: de 0 a 100, la de `timbres.py`, con la sonoridad dentro de la mezcla;
- **envolvente**: la de cada golpe (diferencia media);
- **brillo**: el centroide; el SNES da 1106 Hz;
- **espectro**: las bandas mel;
- **canal**: la parte del tiempo en que el plato tiene canal;
- **croma**: la armonía de la canción entera contra el SNES.

| variante | mezcla | nota | envolvente | brillo | espectro | canal | croma | lo que cuesta |
|---|---|---|---|---|---|---|---|---|
| B3 (ruido del PSG) | -12,5 dB | 20 | 6,1 dB | 1264 Hz (+0,21 oct) | 12,3 dB | 96 % | 0,878 | - |
| a, plato FM | -12,3 dB | 65 | 4,4 dB | 1138 Hz (+0,04) | 3,7 dB | 100 % | 0,860 | la voz 5 del acorde (el órgano) calla 4900 de 4933 cuadros |
| b, mixto | -12,9 dB | 52 | 4,1 dB | 1142 Hz (+0,04) | 4,7 dB | 100 % | 0,861 | igual que a; 14 KB de PCM |
| c, la muestra del SNES | -12,7 dB | 59 | 4,0 dB | 1389 Hz (+0,33) | 4,7 dB | 100 % | 0,871 | 71 KB de PCM |
| **d, plato nuestro (la elegida)** | -12,9 dB | 64 | 3,6 dB | 1192 Hz (+0,11) | 4,6 dB | 100 % | 0,876 | 71 KB de PCM |

- **El ruido de B3** sonaba más fuerte de lo que mide: queda a la misma sonoridad K, pero es siseo de banda ancha, sin el
  cuerpo de 0,5-2,5 kHz (espectro a 12,3 dB), y el piso de -28 dB del PSG lo deja sonar más.
- **Las FM**: los 5 canales FM del título van llenos. Sin `peso`, el plato FM suena solo el 41 % (a) o el 49 % (b) del
  tiempo y se corta; con `peso=10` suena entero, pero se lleva el canal de la voz 5 del acorde.
- **c y d** van por el canal PCM 1, que en el título está libre: no le quitan nada a nadie. Si un efecto lo pisa, ese
  golpe se pierde.
- **Por qué c y d son algo más brillantes**: el PCM del XGM2 va a 13,3 kHz y 8 bits, y sus imágenes (11-13 kHz,
  -19 dB) les suben el brillo. c, además, está a 5-6 bits, porque el DAC a pleno es 15 dB más fuerte de lo que pide
  el plato.
- **Lo que se probó y no ayudó**: a 6650 Hz la nota de c baja de 59 a 33 (imágenes a 4,6-6,6 kHz); el ruido del
  redondeo pasado a lo grave (`pcm_forma`) no cambia nada.
- **Se eligió d**: es la de mejor nota sin quitarle canales a nadie, la que deja la armonía más cerca del SNES (0,876;
  B3 0,878) y la del brillo más parecido. Es un sonido nuestro, sin datos del SNES.
- **En la rocola** (el XGM2 de verdad), el título con d da lo mismo que `genrender`: la sonoridad igual (0,0 dB) y
  cada banda dentro de 0,5 dB.

**Comprobado** con la elección (d):
- `--notas b`: las mismas notas que B3;
- `--coherencia b`: 0 golpes fuera de lugar (el plato: 28 golpes por el PCM, y 3 debajo de `pcm_min`);
- el título pasa de 11,5 a 81 KB y la página 26, de 251 a 320 KB: las páginas siguen siendo 6;
- `.data` + 0x16e = 0x2FFAAE; la ROM B3 pasa de 13,89 a 14,02 MB;
- compilan la ROM B3 y la de la rocola; la ROM arranca hasta la intro (en el cuadro 900 se ve el laboratorio);
- `res/gen` quedó con el sonido por defecto (`make snd`), con las mismas páginas que antes;
- la regresión de imagen: intro 0 distintos, Ceres y Zebes 40 (lo normal, rc=1).

```
python3 tools/snd/plato.py sm/sm.smc --medir [--variantes b,plato_fm,plato_mixto,plato_snes,plato_pcm]
python3 tools/snd/plato.py sm/sm.smc --entrega out/entrega/plato
make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion     # la ROM B3 con el plato elegido (0x03 28 en eleccion_b.txt)
```

Los archivos (no van a git):
- `out/entrega/plato/`: la canción del título y el plato solo, en el SNES y con B3 y cada variante, y cada uno con el
  SNES a la izquierda y la variante a la derecha; `LEEME.txt` con los tiempos y `medidas.txt`;
- `Megametroid_beta_097_dev_PLATO.zip`: esa carpeta;
- `Megametroid_beta_097_dev_MUSICA_B3_PLATO.zip`: la ROM.

### La nave del modo 7 en el juego y la superbomba (2026-12-30)

Edwin, con B3: "en los vuelos de la nave, el vuelo 1 y la explosión-viaje, la música suena bien pero el sonido de la
nave está muy fuerte, algo más fuerte que en el SNES". Y: "se ve una animación de superbomba que creo recordar que
sonaba su efecto después de la explosión, pero ahora no se escucha".

**Cómo se midió, en el juego** (no en la rocola):
- **SNES**: el motor del PC sobre las grabaciones del SNES, cuadro a cuadro con la RAM del SNES (`host/check` en modo 1,
  con `MM_SNDLOG`), y esos pedidos tocados con el N-SPC del decomp (`tools/snd/snesref.py`), música y efectos.
- **Genesis**: el vuelo ($2D/5) con la ROM de prueba de la intro (`tests/regress/inputs/intro.s`); la explosión y el
  viaje ($2D/7) con la ROM del TAS (`tools/tas/gen_cmp.py build`), en Genesis Plus GX con `RR_WAV`, desde el pedido de
  la pista. La ROM de prueba de Ceres (`full.s`) no sirve para esto: llega al tiempo agotado (estado 37) y toca $2D/8.
- **La medida**: la sonoridad K del tramo donde suena la nave contra la del resto de la canción, en cada uno (así no
  cuenta que la Genesis entera suena unos 4 dB más baja que el SNES). La de `timbres.py --mezcla` (la nave sola contra
  la canción entera) aquí engaña: en el vuelo la nave es casi toda la canción.

**Qué es "la nave".** Es música, no un efecto: la muestra 25 del conjunto $2D (SRCN $19), el estruendo de 2,3 s, en
6 voces. En el vuelo suena de 0 a 3,9 s (solo ella hasta los 3 s); en la explosión, de 6,0 a 8,4 s (con la explosión,
muestra 8, y la superbomba) y de 18,3 a 20,4 s (cuando la nave pasa hacia Zebes). En B es el PCM `golpe_b` más el ruido
del PSG (`estilo_b.txt`), con los niveles `nivel5`/`nivel7` de la variante `eleccion` (`variantes_b.txt`).

| escena | tramo de la nave | contra el resto: SNES | B3 antes | B3 ahora |
|---|---|---|---|---|
| vuelo a Ceres | 0-3 s | +3,0 dB | +5,1 (**+2,1**) | +1,4 (-1,6) |
| vuelo a Ceres | 0-1,5 s | +3,9 dB | +7,4 (**+3,5**) | +3,7 (-0,2) |
| vuelo a Ceres | el máximo de 0,4 s | +5,3 dB | +8,2 (**+2,9**) | +4,5 (-0,9) |
| explosión y viaje | 18,3-20,5 s | -1,5 dB | +0,8 (**+2,3**) | -1,1 (+0,4) |
| explosión y viaje | 6,0-8,4 s (con la superbomba) | +6,5 dB | +1,5 (-5,0: sin superbomba) | +7,6 (+1,1) |

**El arreglo de la nave**: `0x2D 25 eleccion nivel5=-6.5 nivel7=-10.0` (antes -4,5 y -7). El PCM va en copias cada
4 dB (`PCM_PASO`): baja un paso en cada canción (de -8 a -12 dB en el vuelo, de -12 a -16 en la explosión) y el ruido
del PSG lo mismo que el nivel. Con un paso menos (nivel5 = -5,5) el vuelo queda igual que antes (+2,1 / +3,5): es el
más cercano. La canción del vuelo entera baja 1,7 dB (la nave es casi toda ella); el resto de la música no cambia. Las
variantes `fiel`, `media`, `sega` y el B de siempre no cambian.

**La superbomba.** El SNES pide el efecto 1/$01 (la explosión de la bomba de poder) en `SpawnPowerBombExplosion`
($88:8AA4), con el círculo de la explosión de Ceres, 385 cuadros después de pedir $2D/7 (SNES 19231, grabación 8722).
La Genesis lo pide en el mismo cuadro (`md_snd_ev`), y el efecto está convertido (`efectos.txt`, `kSndPcm0`), pero no
se oía:
- en beta_097 (main, `git worktree` en 66e1f63, el sonido de entonces sin estilos) **sí suena**: la correlación con
  su muestra da 0,74 y la sonoridad sube de -31 a -21 dB en 6,0-7,2 s, como en el SNES (de -21 a -18);
- en B, B2 y B3 no: 0,15, y nada sube. Se cortaba a los 0,1 s;
- **por qué**: B toca los golpes de $2D/7 (2D 8, la explosión, 88 golpes; 2D 25) en el canal PCM 1, el mismo de la
  biblioteca 1. La prioridad del XGM2 solo la mira el 68000 (`XGM2_playPCMEx`); el Z80, al tocar un golpe de la música
  (`FM_playPCM`), cambia la muestra sin mirar la prioridad. El golpe siguiente cortaba la superbomba. Pasa con todo
  efecto de la biblioteca 1 durante una pista con golpes en el DAC.
- **el arreglo** (`md_snd.c`, `sfx_ch`; `mksnd.py`): `kSndMusic` marca las pistas XGM2 con golpes en el DAC (el cuarto
  byte, `SndMusic.pcm`; hoy 03/5, 2D/5, 2D/7 y 2D/8 en B3; el sonido por defecto no tiene ninguna, sale igual byte a
  byte). Con una de ellas sonando, el efecto de la biblioteca 1 va al canal 2 o al 3, el de una biblioteca que no está
  sonando; si suenan las dos, al 1, como antes. Si después la biblioteca dueña de ese canal pide un efecto, se queda
  con su canal y el de la 1 se corta (en el SNES cada efecto también le quita la voz a otro). Como en el SNES, el efecto
  le gana a la música.
- Con el arreglo la correlación da 0,67 y la sonoridad de 6,4-8,4 s sube como en el SNES y en beta_097.

**Comprobado**: `--notas b` y `--coherencia b` con `eleccion` igual que antes (0 golpes fuera de lugar); la ROM B3 y la
rocola compilan; la ROM arranca hasta la intro (el laboratorio en el cuadro 900); `.data` + 0x16e = 0x2FFAAE.
`res/gen` quedó con el sonido por defecto (`make snd` y `make full`): `md_snd_data.s` y las pistas, iguales byte a byte
a las de beta_097. La regresión de imagen: intro 0 distintos, Ceres y Zebes 32 (lo normal, rc=1).

Los archivos (no van a git): `out/entrega/nave/` (las dos escenas en el SNES, beta_097, B3 antes y B3 ahora, cada una
también con el SNES a la izquierda y la Genesis a la derecha; la Genesis subida para que el resto de la música suene
como en el SNES), `Megametroid_beta_097_dev_NAVE.zip` y `Megametroid_beta_097_dev_MUSICA_B3_NAVE.zip` (la ROM).

### El paneo de la nave (2026-12-30)

Edwin, con la ROM B3_NAVE en la MiSTer: el volumen de la nave ya está bien, pero falta el paneo. "En el vuelo, el
sonido de la nave viaja de izquierda a derecha, me imagino que como se mueve la nave; en la explosión y el viaje, de
derecha a izquierda cuando escapa, y creería que otro de izquierda a derecha cuando llega a Zebes".

**Cómo lo hace el SNES.** El paneo es de la música: el juego no pide efectos con paneo en esas escenas (en el vuelo no
pide ninguno; en la explosión solo la superbomba, 1/$01, que suena al centro). La nave son 6 voces de la muestra 25, cada
una con su volumen izquierdo y derecho del DSP; las que entran después lo hacen con un fundido de volumen:
- **vuelo ($2D/5)**: cuadro 4, una voz a la izquierda (73/13); 11 y 38, dos a la derecha (13/73); 55, 67 y 78, tres
  que suben desde 0 en unos 40 cuadros (51/9 izquierda, 7/41 derecha, 21/3 izquierda). La nave sola: empieza a la
  izquierda (-15 dB, 0-0,2 s), pasa al centro, va a la derecha (+5 a +8 dB a los 0,6-1,0 s), sigue un poco a la
  derecha (+2 a +4 dB, con un +7 a los 2,2 s) y la cola se va a la derecha (+10 a +15 dB, de 3,1 a 4 s, ya muy suave);
- **explosión ($2D/7, 5,9-8,9 s)**: entra a la izquierda (59/29, -6 dB) y se va a la derecha (+3 a +17 dB), pero
  ahí suenan las explosiones (muestra 8: la voz 0 a la izquierda y la 1 a la derecha, alternadas) y la superbomba: en la
  mezcla del SNES queda al centro (±3 dB);
- **viaje a Zebes (18,2-20,4 s)**: una voz a la izquierda (59/29, -6 dB) que se apaga; después la música (las muestras
  11 y 12) se inclina un poco a la derecha (+2 a +4 dB). Es el "izquierda a derecha" de la llegada.

**Qué puede la Genesis.** La nave en B es el PCM `golpe_b` y el ruido del PSG. El PSG no tiene paneo. El PCM sale por el
DAC, el canal 6 del YM2612, que solo puede ir a la izquierda, al centro o a la derecha (el registro $B6), y es uno
para todo el PCM: los golpes de la música y los efectos de los tres canales del XGM2 a la vez. El XGM2 sí lleva ese
paneo desde la pista: xgm2tool pasa la escritura de $B6 al comando de paneo del canal 2 del puerto 1, y el Z80 la
escribe (`FMCom_setPan1_CH2_*`). El controlador pone todo al centro al cargarse, pero no al parar ni al cambiar de
pista. Lo estudiado:
- **pasos I-C-D del DAC con el paneo del SNES**: sirve en las dos canciones; lo elegido;
- **dos canales FM cruzados, o el cuerpo de la nave en FM**: en el vuelo hay FM libres (0 a 2 ocupados), pero en el viaje
  a Zebes la música ocupa 3 a 5 canales. Habría que quitarle notas a la música, y la nave sonaría de otra forma;
- **el DAC solo cuando no suenan efectos**: es parte de lo elegido. En la explosión el DAC se queda al centro: las
  explosiones (bombo_b) y la superbomba sonarían movidas con la nave.

**Lo hecho** (`mksnd.py`; claves de la tabla, como `nivelN`):
- `panN=U`, en un golpe PCM: en la pista N, el DAC sigue a las voces del SNES de ese golpe. Por cuadro, cada voz pesa lo
  que suena (su envolvente, su volumen y la muestra) en cada lado. Si un lado supera al otro en U dB, el DAC va a ese
  lado; si no, al centro;
- el plan se hace mirando la pista entera: un lado que dura menos de 6 cuadros (`PAN_MIN`) queda al centro, y un
  centro corto entre dos veces el mismo lado toma ese lado. Así el cambio cae en el cuadro en que el SNES cambia, sin
  esperar;
- queda al centro si suena otro golpe PCM de la pista (en $2D/7, las explosiones, cuadros 101-485), en los cuadros de
  `pansinN=a-b` (la superbomba: el SNES la pide 385 cuadros después de la pista; `pansin7=380-560`) y al terminar la
  pista;
- variantes de `0x2D 25`: `paneo` (U = 4 dB) y `paneo_vivo` (U = 2,5 dB). En `eleccion_b.txt` va `paneo_vivo`; con
  `b`, al centro como B3. Sin `panN`, la salida no cambia: el sonido por defecto da los mismos archivos.

| cambios del DAC (cuadros de la pista) | |
|---|---|
| vuelo, `paneo_vivo` | I 4-10, C 11-37, D 38-69, C 70-103, D 104-109, C 110-125, D 126-143, C 144-187, D 188-254, C desde 255 |
| vuelo, `paneo` | I 4-10, C 11-37, D 38-63, C 64-189, D 190-254, C desde 255 |
| explosión y viaje, las dos | C hasta 1090, I 1091-1226 (18,2-20,4 s), C desde 1227 |

**Medido en el juego** (como en "La nave del modo 7": el vuelo con la ROM de prueba de la intro y la explosión con la
del TAS, en Genesis Plus GX). La diferencia derecha-izquierda va cada 0,1 s. "Del mismo lado" cuenta las ventanas en
que el SNES se inclina 3 dB o más y la Genesis también, hacia el mismo lado.

| escena | | del mismo lado | correlación con el SNES | diferencia media |
|---|---|---|---|---|
| vuelo, 0-3 s | B3_NAVE | 2 de 15 | 0,32 | 3,7 dB |
| | `paneo` | 7 de 15 | 0,67 | 4,0 dB |
| | **`paneo_vivo`** | **12 de 15** | **0,73** | 4,0 dB |
| viaje a Zebes, 18-20,6 s | B3_NAVE | 3 de 15 | 0,44 | 3,4 dB |
| | con paneo | 8 de 15 | 0,72 | 2,3 dB |
| explosión, 5,8-8,8 s | las tres | - | - | 1,7 dB (al centro, como la mezcla del SNES) |

- En el juego, la Genesis cambia de lado 1 o 2 cuadros después que el SNES, lo mismo que tarda en empezar la nave
  misma: va con la nave en pantalla. Se pide la pista en el mismo cuadro (cuadro 7842 de la consola en el vuelo, 4380
  en la explosión) y la superbomba sigue en el 4766.
- Lo que no se iguala: un lado del DAC es todo a ese lado. Donde el SNES se inclina 7 dB, la Genesis se inclina 18 dB;
  por eso la diferencia media del vuelo no baja, aunque la nave vaya hacia el mismo lado. Con `genrender`, la canción
  entera contra el SNES da en el vuelo 6,3 dB con B3, 5,9 con `paneo` y 6,1 con `paneo_vivo`; en la llegada, de 3,8
  baja a 2,2.
- La sonoridad K de los dos canales (la nave contra el resto de la canción):
  - vuelo, 0-1,5 s: SNES +4,2, B3 +1,3, `paneo` +0,3, `paneo_vivo` +0,1;
  - viaje, 18,3-20,5 s: SNES -1,9, B3 -1,3, con paneo -2,0;
  - explosión: sin cambio (+6,2; SNES +6,3).
  
  Con un solo altavoz el vuelo pierde 1 dB. No se compensó porque el PCM va en pasos de 4 dB.
- Fuera de esto: el PCM de la nave del vuelo termina a los 2,7 s y en el SNES la cola sigue hasta los 4 s (-25 a
  -37 dB, tapada por la música); el `b_pad` (2D 11) del final del vuelo va del todo a un lado como cada nota FM (`pan`
  de las voces, con el umbral de 0,4).
- Riesgo: si una pista con paneo se corta en mitad de un lado, el DAC (y con él los efectos) queda en ese lado hasta
  que otra pista lo escriba, porque el XGM2 no lo repone al parar. Dentro de la pista, el DAC vuelve al centro al
  terminar cada tramo (cuadros 255 y 1227).

**Comprobado**:
- `--notas b` y `--coherencia b` con `eleccion`: igual que antes (0 golpes fuera de lugar);
- compilan la ROM B3 y la rocola; la ROM arranca hasta la intro (el laboratorio en el cuadro 900);
- `.data` + 0x16e = 0x2FFAAE;
- `res/gen` quedó con el sonido por defecto (`make snd`, `make full`), sin escrituras de $B6;
- la regresión de imagen: intro 0 distintos, Ceres y Zebes 32 (lo normal, rc=1).

Los archivos (no van a git):
- `out/entrega/paneo/`: las dos escenas en el SNES, B3_NAVE y cada opción, en estéreo; la curva (`curva_izq_der.png`
  y `.txt`); `LEEME.txt`;
- `Megametroid_beta_097_dev_PANEO.zip`: esa carpeta;
- `Megametroid_beta_097_dev_MUSICA_B3_PANEO.zip`: la ROM, con `paneo_vivo`.

Las medidas son `work/snd/nave/paneo/` (`curvas.py`, `son.py`, `grafico.py` y, con `genrender`, `prueba.py` y
`medir.py`).

### El prólogo (2026-12-30)

Edwin, escuchando el prólogo ($36/5, el diario de la intro): "desde el cero inicia un bajo que parece cuerdas, pero es
piano; en el segundo 5 y algo entra además un golpe de tambor penetrante; entre el 7 y el 8 entran las voces; entre
el 23 y 24 entra otra vez un piano y al mismo tiempo tambores haciendo pum puru pum pum, pero en la Genesis es como un
bajo de cuerdas". Y antes: "una especie de timbales grandes, de esos que suenan bajo en el SNES".

**Qué tiene el SNES** (`tools/snd/prologo.py --inventario`; segundos desde que empieza la canción, que se pide en el
cuadro 703 de la consola; 6498 cuadros, 108,4 s, y vuelve al 23,53 s):

| muestra | qué es | cuándo suena | voces | eco | B3 lo tocaba con |
|---|---|---|---|---|---|
| 24 | piano grave, el ostinato (320 notas de 0,23 s) | 1,18-23,41 y 50,35-72,56 | 0, 1 | 100 % | `b_pizz` (un bajo de cuerdas) |
| 25 | el mismo piano (los mismos datos que la 24), sostenido 4,6 s: los golpes grandes | 5,47, 14,40, 54,62, 63,56 | 2, 3, 4 | 45 % | `b_catedral` (un órgano) |
| 31 | timbal (modos 1 : 1,5 : 2, como un timbal de orquesta) | el golpe de 5,47 y 14,40 (dos voces, $3E1, 0,52 s); redobles cada 8-9 cuadros 23,53-50,36 y 72,67-108,30 (2-3 voces a la vez, $1F4-$3EE) | 0-2, 4-6 | 91 % | `b_timbal` FM (40-80 Hz: sonaba a bajo) |
| 36 | voces, un "uh" de coro (3,3 s, con fundidos) | 7,61, 9,85, 16,55, 18,79, 32,47, 35,81-40,30, 56,77... 84,97-89,46 | 4-6 | 0 % | `b_flauta` |
| 27 | piano, acordes cortos (0,10 s) | 23,53-40,30 y 72,67-89,46 | 2, 3 | 59 % | `b_cuerdas` |
| 11 | pad | 23,53, 28,00, 32,47-39,18, 72,67... | 5, 6 | 0 % | `b_pad` |
| 34 | hi-hat cerrado | 6,49, 8,73, 15,44, 17,67, 55,65... | 4 | 0 % | ruido del PSG |

Lo que oye Edwin: a los 0 s la 24; a los 5,47 s el "golpe penetrante" es el timbal agudo ($3E1, dos voces) junto con
el piano sostenido (25); a los 7,61 s las voces (36); a los 23,53 s los acordes de piano (27) y los redobles del timbal
(31). Los efectos del diario (el tecleo y los de la intro) no se tocaron.

**Las variantes** (`variantes_b.txt`, líneas `0x36 24/25/27/31/36`; se elige con `eleccion_b.txt`):
- piano: `@b_piano` en `estilo_b.txt` (algoritmo 4, el golpe del macillo en el modulador y la caída en los
  portadores) ajustado con `timbres.py --ajustar --croma` para cada muestra: `piano` (b_env) y `piano_fiel`
  (fiel_croma);
- voces: `coro` y `coro_fiel` sobre `b_coro` (entran despacio, como el SNES: 450 ms; `b_flauta` en 100);
- la propuesta del órgano con `b_env` para la 25 se probó: nota 31 contra 73 del piano;
- timbal (ninguna pide un canal nuevo):
  - **`timbal_snes`**: la muestra del SNES en el canal PCM 1, a la altura de cada golpe; se saca de tu ROM al compilar
    y va a `res/gen`, nunca a git;
  - `timbal_pcm`: un timbal nuestro, `timbal_b` en `bateria.py` (7 modos con sus caídas, el roce del macillo y un poco
    de caída de altura al golpe), por el mismo camino;
  - `timbal_fm`: `@b_timbal_golpe` con `caida=2:1` (el primer cuadro 2 semitonos más agudo: el golpe).

**Los redobles en el PCM** (lo que costó). En el SNES cada golpe sigue sonando mientras entra el siguiente: dos o tres
voces de timbal a la vez. El canal PCM de la música toca una muestra a la vez:
- con una copia por golpe, cada golpe cortaba al anterior y quedaban huecos de 0,2-0,3 s en los tramos de timbal
  solo (la envolvente de 40-50 s, contra el SNES, 0,17; B3 0,75);
- `pcm_cola=K` (`mksnd.py`): cada copia lleva el golpe nuevo y lo que les queda a los K más recientes que siguen
  sonando, desde donde van, hasta el golpe siguiente; desde dónde y cuánto, en pasos de 2 cuadros;
- `pcm_largo=N`: el golpe que se monta con el siguiente suena N cuadros como mucho (14: casi todos los del SNES duran
  14-15); los que acaban antes del siguiente (los de 31 cuadros, el de 5,47 s) suenan enteros;
- el XGM2 lleva 123 muestras por pista como mucho: con más, xgm2tool avisa y **pierde golpes** (en el juego, silencios
  de 250 ms). Con K=2 y N=14 son 96 copias, 271 KB. `mksnd.py` ahora para si xgm2tool da ese aviso;
- a 6650 Hz (`pcm_hz=6650`, la media velocidad del XGM2) la rocola y el juego también perdían golpes: va a 13 300 Hz;
- `pcm_corte=1` (la copia hasta el golpe siguiente, sin las colas) quedó como opción: 51 copias, 180 KB, pero con los
  huecos.

**Lo medido** (`prologo.py --medir`; mezcla: la sonoridad K del instrumento solo contra la canción, Genesis (SNES);
nota: de 0 a 100, la de `timbres.py`; armonía: la de la canción entera contra el SNES con esa variante; de peor a
mejor según B3):

| muestra | B3 | nota B3 | elegida | nota | mezcla (SNES) | brillo (SNES 192/151/179/469/552 Hz) | espectro B3 → elegida | otras |
|---|---|---|---|---|---|---|---|---|
| 25 piano sostenido | `b_catedral` | 27 | **`piano`** | 73 | -11,9 (-12,2); B3 -12,6 | 146 → 208 Hz | 8,9 → 2,9 dB | piano_fiel 45, b_env 31 |
| 31 timbal | `b_timbal` | 29 | **`timbal_snes`** | 66 | -4,0 (-4,1); B3 -3,5 | 111 → 161 Hz | 7,8 → 2,8 dB | timbal_pcm 52, timbal_fm 39 |
| 24 piano grave | `b_pizz` | 31 | **`piano`** | 38 | -8,3 (-8,3); B3 -8,5 | 136 → 198 Hz | 8,3 → 4,9 dB | piano_fiel 36 |
| 34 hi-hat | ruido | 34 | (igual) | | | | | |
| 27 piano acordes | `b_cuerdas` | 52 | **`piano`** | 59 | -11,7 (-11,7); B3 -12,4 | 374 → 466 Hz | 6,1 → 5,0 dB | piano_fiel 43 |
| 36 voces | `b_flauta` | 55 | **`coro`** | 59 | -5,6 (-5,7); B3 -6,3 | 517 → 543 Hz | 4,0 → 3,1 dB | coro_fiel 57 |
| 11 pad | `b_pad` | 58 | (igual) | | | | | |

El paneo no cambia (FM a L/C/R por canal, como B3; el timbal PCM al centro: el SNES lo abre ±6 dB). El eco tampoco:
la Genesis no tiene; las colas del timbal suplen un poco el 91 % del SNES.

**En el juego** (la ROM de prueba de la intro, Genesis Plus GX, contra el SNES del motor del PC; la armonía y la
envolvente cada 0,1 s por bloques de 10 s con el mejor desfase de 0,6 s):

| | sonoridad | armonía | envolvente | el golpe grande, 5,4-7,5 s (contra la canción) |
|---|---|---|---|---|
| B3 | -3,6 dB | 0,783 | 0,743 | -2,2 dB |
| **nueva (`timbal_snes`)** | -3,1 dB | **0,799** | 0,723 | -1,1 dB |
| con `timbal_pcm` | -3,1 dB | 0,788 | 0,714 | -1,3 dB |
| con `timbal_fm` | -3,7 dB | 0,791 | 0,744 | -2,6 dB |

- En los tramos de timbal solo (40-50 s y 90-110 s), el SNES tiene entre golpe y golpe la cola con eco; la Genesis,
  con el PCM, un hueco corto donde el SNES suelta la nota (KOF). Por eso la envolvente baja un poco con el PCM aunque
  el redoble suene a timbal; con el FM la suelta es más larga.
- La nota del final del diario sigue cortada: en el juego se para en el cuadro 7510-7520 de la consola, como B3.

**Comprobado**:
- `--notas b` y `--coherencia b` con `eleccion`: el prólogo da 464 notas en las dos (el timbal ya no cuenta como
  nota: va por el PCM, 333 golpes), otra nota 0; 0 golpes fuera de lugar;
- la ROM B3 usa 6 páginas (14 155 776 bytes), compila la rocola; la ROM arranca hasta la intro (el laboratorio en el
  cuadro 900);
- `res/gen` quedó con el sonido por defecto; sin las claves nuevas (`pcm_cola`, `pcm_largo`, `pcm_corte`, `caida`)
  `mksnd.py` da lo de antes;
- `make full` y la regresión de imagen: intro 0 distintos, Ceres y Zebes 32 (lo normal, rc=1).

**Las herramientas** (en `tools/snd/`, para cualquier canción; todo lo que miden o graban sale de la ROM y no va a
git):
- `prologo.py`: el inventario del prólogo, cada instrumento contra el SNES con sus variantes (la tabla y los audios
  solos) y el prólogo grabado en el juego;
- `probar.py sm.smc 0xSS/T`: la canción en `genrender` con variantes y claves cambiadas (`31=timbal_snes:pcm_cola=2`)
  contra el SNES, con las muestras PCM de la pista y sus KB, sin compilar; `--golpes N`: cada nota de una muestra
  (voz, altura, volumen, duración, eco) y cada cuánto entra; `--curva N`: esa muestra sola en el SNES, nivel y
  derecha-izquierda; `--canales`: los canales FM y PSG ocupados;
- `juego.py --comparar`: grabaciones del juego contra el SNES (sonoridad, armonía y envolvente por bloques, paneo,
  silencios: los golpes PCM perdidos), con los audios a la misma sonoridad y SNES izquierda / Genesis derecha;
  `--pistas`: en qué cuadro de la consola se pide cada pista (la traza); `--nivel`: si una nota se corta donde debe;
  `--paneo`: la curva derecha-izquierda contra la del SNES (la de la nave);
- `grabar_juego.sh CARPETA [intro|ceres]`: la ROM de prueba con el sonido de `res/gen`, jugada en Genesis Plus GX: el
  WAV y la traza;
- `variantes_juego.sh 0xSS N CARPETA ESCENA v1 v2...`: compila y graba cada variante de una línea de
  `eleccion_b.txt` y la repone.

Los archivos (no van a git): `out/entrega/prologo/` (el prólogo grabado en el juego, los instrumentos solos, las
tablas, `LEEME.txt`), `Megametroid_<v>_PROLOGO.zip` y `Megametroid_<v>_MUSICA_B3_PROLOGO.zip` (la ROM). Las medidas
están en `work/snd/prologo/`.

### El timbal del prólogo, segundo repaso (2026-12-31)

Edwin, escuchando `31_2_timbal_pcm` (el timbal solo): en 5,47 s y 14,40 s suena "tu tun ti zi zi" y debería ser
"tuuun ti zi" (`31_0_snes`: un solo golpe claro); "ti zi zi" son los hi-hats, que en el SNES son dos (6,48 y 6,63 s;
8,72 y 8,85 s...), secos, y en la Genesis tres; y nuestro timbal se oía de más.

**Las causas** (las tres en la conversión, ninguna en la muestra):
- **El eco falso del estilo**: `arreglos.txt` tiene `b 0x36 5 eco voz=4,5,6 cuadros=9 db=-10 clase=psg` (para las
  voces del coro: una copia de cada nota 9 cuadros después). Las voces 5 y 6 son también las del golpe grande del
  timbal (5,47, 14,40, 54,62, 63,56 s) y la 4 la del hi-hat. La copia del timbal era otro golpe PCM 0,15 s después
  (-8 dB): con `pcm_cola`, como dejaba de ser un golpe "suelto", `pcm_largo=14` cortaba el primero a los 0,23 s y el
  segundo sonaba entero hasta 0,67 s: "tu tun" y una cola más larga que la del SNES (0,52 s). La copia del hi-hat
  de 6,63 s daba el tercero en 6,78 s. En el SNES esos golpes no llevan eco (EON apagado).
  Arreglo (`mksnd.py`, para cualquier canción): una voz de mentira (eco o doblado) no dispara un golpe PCM
  (`pcm_alto_plan`, el bucle de notas y las copias por nivel), y el eco falso (`_add_voice(..., eco=True)`) de un
  instrumento de percusión (`perc=` o `tipo=bateria`) no suena: el eco del SNES es difuso, no un ataque nuevo. En las
  demás pistas con estilo no cambia nada (sus ecos no caen en percusión): solo cambia `36/5`. El prólogo pasa de 96
  copias PCM a 84 (247 KB).
- **El hi-hat en el timbal solo**: al medir un instrumento solo (`convert_track(oir=)`) los demás quedan con
  atenuación máxima, pero el ruido de percusión nunca baja de 14 (-28 dB: "un golpe del SNES se oye entero"), así que
  el hi-hat se colaba en los audios `31_*`. Ahora callado de verdad (solo para medir).
- **`timbal_b` sonaba de más**: sus 7 modos eran de libro (0,5, 1, 1,5, 1,98, 2,44, 2,9, 3,4), con la quinta 11 dB
  sobre el SNES, nada entre 350 y 1000 Hz (el SNES tiene ahí los modos 3,05, 3,4-4,6) y la principal cayendo a 1/e en
  0,54 s contra 0,2 s del SNES: la nota seguía sonando. Ahora los modos y sus caídas son los medidos en el golpe del
  SNES de 14,40 s (picos de la FFT de los primeros 0,12 s y lo que bajan en 0,2 s: 1 / 1,51 / 3,05 / 3,38-4,62 / 7,15),
  `tau=1,29` (la muestra suena 0x3E1/0x300 veces más rápida) y un final que se apaga más rápido (`fin`), como la
  muestra del SNES.

**El fundido del principio** (Edwin: "la intro hace un fade in que no estamos haciendo bien"; es el prólogo): el N-SPC
sube su volumen maestro de 100 a ~200 entre los cuadros 6 y 300 (el volumen de las voces del piano grave, de 13 a 55
y a 65 en 8 s); `mksnd` ya lo seguía (el TL de cada cuadro). Pero el YM2612 sale por un DAC de 9 bits y una nota FM
suave no baja lo que pide el TL: medido con genrender (MAME y Nuked dan lo mismo), un operador solo baja 27 dB con TL
36 (pide 27), 30 con TL 48 (pide 36) y desde TL 64 se queda en -34 dB. Las notas del principio del prólogo (TL 38-50)
sonaban 3-6 dB de más y el fundido quedaba con la mitad de la subida. `DAC9`/`dac9_tl` en `mksnd.py` (solo con estilo;
`MM_SND_DAC9=0` lo quita): el TL que hace sonar lo pedido, por la curva medida (lo que pide menos de -34 dB queda en
TL 64, que suena igual). Vale para cualquier fundido o nota suave. El sonido por defecto no cambia (sin estilo no se
aplica). Con estilo cambian las 8 pistas: lo suave baja; en genrender `03/5` croma 0,877 → 0,870, envolvente 0,686 →
0,675; `24/5` 0,626 → 0,618 y 0,538 → 0,571; `24/7` 0,763 → 0,761 y 0,528 → 0,568; `2D/7` igual. En el prólogo la
mezcla de cada instrumento bajó 0,3-1,1 dB y se volvió a poner al nivel del SNES (`24 piano vol=-2.9`, `27 piano
vol=+2.5`, `36 coro vol=-2.3`, `11 eleccion nivel5=-2.4`).

**Medido** (`prologo.py --medir`, el timbal solo contra el SNES; golpe a golpe con los scripts de la carpeta de
trabajo):

| | antes | ahora | SNES |
|---|---|---|---|
| golpes PCM en 5,47 s | 2 (5,47 y 5,62 s) | 1 | 1 (dos voces juntas) |
| hi-hats en 6,5 s / 8,7 s / 15,4 s (VGM y audio solo) | 3 / 3 / 3 | 2 / 2 / 2 | 2 / 2 / 2 |
| `timbal_pcm`: lo grave (0-500 Hz) 0,45 s después del golpe de 14,40 | -10 dB | -25 dB | -30 dB |
| `timbal_pcm`: bandas 180-250 / 250-350 / 500-700 Hz contra la principal | -9 / -14 / -31 | -20 / -29 / -15 | -17 / -25 / -14 |
| mezcla `timbal_pcm` / `timbal_snes` (SNES -4,1) | -3,9 / -4,0 | -4,2 / -4,1 | |
| nota `timbal_pcm` / `timbal_snes` | 52 / 66 | 54 / 65 | |
| redobles (299 golpes), nivel Genesis-SNES, mediana | +0,2 / +0,2 | -0,3 / +0,1 | |

**En el juego** (Genesis Plus GX; la canción entera contra el SNES; `out/entrega/prologo/juego/`): `timbal_snes`
sonoridad -3,1 → -3,5 dB, croma 0,799 → 0,790, envolvente 0,723 → 0,731; `timbal_pcm` 0,788 → 0,757 y 0,714 → 0,717;
`timbal_fm` 0,791 → 0,790 y 0,744 → 0,747. El golpe de 5,47 s, lo grave (145-170 Hz) cada 25 ms: antes bajaba y
volvía a subir en 5,70 s (114 → 125: el segundo golpe); ahora baja de corrido. El fundido de los primeros 5 s, en la
mezcla con el tecleo del diario, apenas cambia (+2 dB al principio, como antes); con el piano solo, ahora empieza al
nivel del SNES (el pico de la primera nota 56 dB contra 56; antes 59).

Lo que queda: el PCM de 8 bits tiene su ruido (lo de arriba de 2,5 kHz, -28 dB contra -50 del SNES, en todos los
golpes PCM), y lo que el SNES pide por debajo de -34 dB el FM no lo puede dar.

**El "pownn" de los golpes grandes (2026-12-31, después).** Edwin: con `timbal_snes` y `timbal_pcm`, en 5,5 y 14,4 s
el golpe suena "pownn", como una cuerda de bajo desafinada; los redobles suenan bien. No era el timbal: su altura es
la del SNES (156,0-156,2 Hz contra 156,3) y en 90-108 s toca a casi la misma altura ($3E8/$3EE) sin el piano 25, y
suena bien. Era el piano sostenido 25 (FM `piano`): la fundamental de 38,7 Hz bien, pero las impares (116 y 194 Hz)
12-18 dB sobre el SNES y casi nada de 500-1400 Hz, con un modulador desafinado (DT 3) que batía. `piano2`: el mismo
algoritmo 4 con las bandas del golpe ajustadas contra el SNES (un render del acorde de las voces 2/3/4 con el volumen
del SNES cuadro a cuadro, tres ventanas: 0-0,4, 0,4-1,2 y 1,2-3 s), sin DT; elegido en `eleccion_b.txt`. En el juego,
la mezcla del golpe (0,6 s, las cuatro veces), 100-140 Hz contra todo el golpe: SNES -22 dB, `piano` -7, `piano2` -15;
250-500 Hz: -13,6 / -13 / -11. Los redobles no cambian (no llevan la 25); la canción entera: croma 0,790 → 0,784,
envolvente 0,731 → 0,729.

Después Edwin prefirió el timbal de `timbal_pcm` en el golpe grande: `eleccion_b.txt` pasa la 31 a `timbal_pcm` (con
`piano2` en la 25). En el juego la canción entera da croma 0,760 y envolvente 0,722 (con `timbal_snes` 0,784 / 0,729);
los redobles quedan al nivel del SNES (+0,5 y -0,2 dB), pero el timbal solo se parece algo menos en armonía (croma
0,76 / 0,78 contra 0,84 / 0,85), porque es sintetizado; 84 copias PCM.

### El título, repaso completo (2026-12-31)

El título ($03/5) con las lecciones del prólogo: la familia de cada muestra, los ecos falsos, los operadores
desafinados que baten, los fundidos y el nivel de cada instrumento, medido en `genrender` y en el juego.

**En el juego** la canción suena 0-39 s por vuelta: la línea de tiempo del título dura 2704 cuadros, la música entra en
el 363 y la secuencia vuelve a empezar (`title.c`). La pista se pide en el cuadro 407 de la consola (el título no pasa
por `md_snd_ev`: `prologo.py --alinear` lo busca por la envolvente). El SNES de referencia, con los chillidos del bebé
en los cuadros de la línea de tiempo (sfx de la biblioteca 3, de `title_data.c`): `prologo.py --snes-titulo`. Los
chillidos pesan: suben 2-4 dB los tramos de 0-20 s del SNES.

**Qué tiene el SNES** (`prologo.py --cancion 0x03/5 --inventario`; segundos desde que empieza la canción; 6421
cuadros, 107,2 s, vuelve al 25,23 s):

| muestra | qué es | cuándo suena | voces | eco | B3 |
|---|---|---|---|---|---|
| 30 | el "sonar": la nota $533 a la izquierda (voz 0) y 8 cuadros después a la derecha (voz 1), 0,7 s | cada 1,12 s, 0,07-20,3 s; crece (vol 15 → 31) hasta 11,2 s y se apaga a 3 en 17,9 s | 0, 1 | 100 % | `b_celesta` (media) |
| 31 | la misma muestra, acordes con fundidos | 2,87-4,0, 6,78-7,9, 11,8-12,9, 20,7-23,8 | 0-2, 4 | 12 % | `b_coro` (fiel) |
| 29 | la misma muestra, arpegio de 4 notas | 14,6-15,4 | 2, 4 | 0 % | `b_coro` (media) |
| 24 | acorde sostenido (1,6 s) | desde 24,65 cada 2,05 s | 1-6 | 0 % | `b_catedral` (b_env) |
| 25 / 26 | el lead: una nota corta (0,3 s) y 0,39 s después una larga (26) | desde 25,23 cada 2,05 s | 0, 1 | 100 % | `b_flauta` (media) |
| 28 | plato suspendido (aprobado) | 8,43, 17,37; desde 25,2 cada 4,09 s | 0, 2-4, 6 | 2 % | `plato_pcm` |

La muestra de 29/30/31 (6560 muestras, lazo en 3456; la gemela de 30/24 del Wrecked Ship) no tiene golpe: entra en
~30 ms y su volumen ondula (74, 73, 71, 68, 66, 67, 69 dB cada 256 muestras); armónicas 0 / -13 / -22 / -27 / -35 /
-45 dB: un tono oscuro y redondo, como un "uh" de voz. El clasificador la llama piano "a escuchar"; no es un piano (B3
ya le daba voz y campana; no se agregó a `familias_confirmadas.txt`: falta el oído).

**Los defectos** (de peor a mejor, `prologo.py --medir`):
- **El piso del DAC de 9 bits** (el sonar y los acordes, 0-25 s). En el YM2612 de la Genesis (`YM2612_DISCRETE`, como
  retrorun y MiSTer) cada portador se trunca a 9 bits y cada canal suma ±4 (en 9 bits) según el signo de su salida:
  el escalón ("ladder effect"). Una nota suave queda debajo: un seno puro a la altura del sonar da 3ª -11 dB, 5ª -15
  (una onda casi cuadrada; 25 dB más fuerte, -25 y -30). El sonar del SNES está a -26 dB de la canción y la entrada
  entera 14 dB debajo del lazo: el sonar sale 6 dB más brillante en 2-4 kHz y 30 dB en 4-8 kHz, y lo que el SNES
  baja en el decrescendo (15,7-18 s: -6,6 → -13,9 dB) en la Genesis queda parejo (-0,2 / -0,3). En el juego, la entrada
  suena 2-3 dB más fuerte que el SNES contra el lazo y la canción entera tiene +11,5 dB de agudos (arriba de 4 kHz).
  El escalón de un canal sale por los dos lados aunque esté paneado: el ping de la izquierda suena también a la
  derecha (paneo 5,8 dB de diferencia).
- **DAC9 lo empeoraba**: `dac9_tl` sube a TL 64 lo que pide menos de -34 dB, justo donde el sonido es solo el
  escalón. Sin DAC9 el título vuelve a croma 0,877 y envolvente 0,686 (con DAC9 0,870 / 0,675; en 0-39 s 0,880 / 0,652
  contra 0,861 / 0,633). Ahora `dac9=0` por instrumento (`mksnd.py`), en las variantes del título.
- **Operadores desafinados que baten** (lo del "pownn"): 31 `fiel` (algoritmo 6: dos portadores MUL 2 con DT +2 y -2),
  29/31 `b_env` (algoritmo 5: dos portadores MUL 1 con DT +3 y -3), 25 `media` (dos MUL 1 con DT 2 y 1). Sin DT, la
  primera armónica de los acordes deja de latir (1,4 dB de ondulación contra 2,6-2,9) y las de arriba bajan 5-8 dB.
- **El brillo**: los parches de B3 tenían las armónicas 5-12 a -19/-34 dB y el SNES a -32/-80; la celesta del sonar
  (moduladores MUL 14-15) da la 3ª a -11 dB y la 2ª a -29 (el SNES -22 y -13): impares de más.
- **El eco falso** (`arreglos.txt`, `b 0x03 5 eco voz=0` y `voz=1`, 10 cuadros, -9 dB, en el PSG): no da ataques de más.
  En el sonar la copia queda en el PSG a atenuación 15 (callada: 64-69 dB debajo); en el lead, a -17 dB de la nota, y
  los ataques contados (subidas de 6 dB cada 5 ms) son los del SNES. Se dejó; `eco=0` (`mksnd.py`, por instrumento)
  lo quita si hace falta. En el plato ya no sonaba (el arreglo del prólogo).
- **El balance**: el lead (25/26) estaba 0,6-1,4 dB debajo del SNES (-8,5 contra -7,4; -13,6 contra -12,1) con el
  acorde (24) a su nivel: al revés de lo que Edwin prefirió en el prólogo.
- `--notas b` y `--coherencia b` con la elección: las mismas 268 notas que el SNES, 0 golpes fuera de lugar.

**Las variantes** (`variantes_b.txt`, líneas `0x03`): `_s` = el parche sin DT y con `dac9=0`; `_d` = el parche con
`dac9=0`; `suave` = cuatro senos con las armónicas del SNES (en el piso suena 0 / -0 / -3 / -8: no sirve); `psg` = el
sonar en el PSG; `b_env_d_bajo` = el acorde 0,5 dB más suave. También se probaron (y se quitaron) el sonar 3 y 6 dB
más fuerte: `fiel` +6 dB llega a nota 28, pero 3,8 dB sobre el SNES.

**Lo medido** (`prologo.py --cancion 0x03/5 --medir`; mezcla: el instrumento solo contra la canción, Genesis (SNES)):

| muestra | B3 | nota | mezcla | elegida | nota | mezcla (SNES) | brillo B3 → elegida | espectro | otras |
|---|---|---|---|---|---|---|---|---|---|
| 30 sonar | `media` | 17 | -24,9 | **`media_d`** | 22 | -24,4 (-26,0) | +0,62 → +0,48 oct | 6,3 → 5,7 dB | fiel_s 20, fiel 19, psg 11, b_env 9, sega 6, suave 5, b 4 |
| 31 acordes | `fiel` | 23 | -19,9 | **`b_env_s`** | 48 | -18,4 (-18,9) | +0,74 → +0,22 | 7,9 → 4,4 | b_env 46, media 36, suave 24 |
| 25 lead corta | `media` | 46 | -8,5 | **`media_s`** | 44 | -7,5 (-7,4) | -0,18 → -0,19 | 6,0 → 6,2 | sega 44, b_env 42 |
| 26 lead larga | `media` | 56 | -13,6 | **`media_s`** | 55 | -12,1 (-12,1) | -0,12 → -0,14 | 5,6 → 5,7 | sega 53, b_env 52 |
| 28 plato | `plato_pcm` | 64 | -13,0 (-12,7) | (igual) | | | | | |
| 29 arpegio | `media` | 68 | -30,6 | **`b_env_s`** | 81 | -29,2 (-29,1) | +0,34 → +0,02 | 4,9 → 1,7 | b_env 78, fiel 64, suave 47 |
| 24 acorde | `b_env` | 75 | -2,0 | **`b_env_d`** | 75 | -1,8 (-1,7) | -0,12 | 4,2 | b_env_d_bajo 75, b 69, fiel 44, sega 36 |

La canción sola (107 s, `genrender`): croma 0,870 → 0,883, envolvente 0,675 → 0,685, sonoridad -4,8 → -4,0 dB,
agudos +14,0 → +11,9 dB; en los primeros 39 s 0,861 → 0,896 y 0,633 → 0,653.

**En el juego** (Genesis Plus GX, 0-39 s con los chillidos, contra `--snes-titulo`; `out/entrega/titulo/juego/`):

| | sonoridad | croma | envolvente | agudos | tramos 0-2,8 / 2,8-8,4 / 8,4-14,5 / 14,5-20,3 / 20,3-25,2 / 25,2-39 s |
|---|---|---|---|---|---|
| B3 | -4,8 dB | 0,845 | 0,634 | +11,5 dB | +3,0 / +1,9 / +1,9 / +2,7 / -0,2 / -0,2 |
| **nueva** | -4,1 dB | 0,848 | 0,647 | +10,0 dB | +2,6 / +1,5 / +1,7 / +2,3 / -0,7 / -0,1 |
| nueva, el acorde 0,5 dB más suave | -4,4 dB | 0,848 | 0,647 | +10,4 dB | +2,8 / +1,8 / +2,0 / +2,5 / -0,6 / -0,1 |

En el juego mejora menos que en `genrender` porque los chillidos del bebé (efectos, iguales en las dos) pesan en la
entrada. Los mismos 5 huecos en las dos (entre pings del sonar, donde el SNES tiene la cola del eco). Lo que queda: el
sonar y los acordes en el piso del DAC (nada del FM lo arregla: haría falta tocarlos 6 dB o más sobre el SNES).

**Comprobado**: `--notas b` y `--coherencia b` como antes; la ROM B3 usa 6 páginas, `.data` + 0x16e = 0x2FFAAE, arranca
(el laboratorio en el cuadro 900); `res/gen` con el sonido por defecto idéntico byte a byte; sin las claves nuevas
(`eco`, `dac9`) `mksnd.py` da lo de antes.

```
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x03/5 --inventario
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x03/5 --medir [--solo 30,31] [--audio carpeta]
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x03/5 --snes-titulo snes_titulo.wav
sh tools/snd/grabar_juego.sh work/snd/titulo/juego/nueva titulo          # la ROM normal, sin tocar el mando, 3400 cuadros
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x03/5 --juego snes_titulo.wav nueva=nueva/titulo.wav:407 \
    --snes-desde 2 --dur 39 --audio carpeta
sh tools/snd/variantes_juego.sh 0x03 24 work/snd/titulo/juego/v24 titulo b_env_d_bajo
```

Los archivos (no van a git): `out/entrega/titulo/` (`juego/`, `cancion_entera/`, `instrumentos/`, las medidas y
`LEEME.txt`), `Megametroid_beta_097_dev_TITULO.zip` (los audios) y `Megametroid_beta_097_dev_MUSICA_B3_TITULO.zip` (la
ROM). Las grabaciones en `work/snd/titulo/`.

### Ceres, repaso completo (2026-12-31)

Toda la música de Ceres con las lecciones del prólogo y del título (la familia de cada muestra, los ecos falsos, los
operadores desafinados que baten, el DAC9, el brillo y el balance), medida en `genrender` y en el juego.

**Qué canciones son** (los pedidos del SNES, `work/snd/nave/log_full.txt`; confirmado en el juego con la traza):
- **$2D/6, la estación**: suena en todas las salas de Ceres, desde que se baja de la nave hasta Ridley y otra vez
  después de la huida (cuadro 10617 del SNES; en la ROM de prueba `full.s`, cuadro 65 de la consola);
- **$24/5, Ridley** (13057; Genesis 2511) y **$24/7, la huida** (15759; Genesis 5175-5184): el conjunto $24;
- **$2D/8 no es del interior**: es el apagón con Samus dentro (`kGameState_37`, el tiempo agotado); solo las
  explosiones (muestra 8). La ROM de prueba `full.s` llega ahí (cuadro 9698-9708);
- $2D/5 (el vuelo) y $2D/7 (la explosión y el viaje): la nave y su paneo ya aprobados; no se tocaron.

**Cómo se midió en el juego** (la música sola): `grabar_juego.sh CARPETA ceres` con `SOLO_MUSICA=1` (nuevo: la ROM de
prueba con `MD_SND_NOSFX`) contra el SNES con solo los pedidos de música (`snesref.py` sobre `log_full_mus.txt`). Ojo:
ese registro empieza en el cuadro 10609, después de que se sube el conjunto $2D; sin agregarle `10600 8 up 45` al
principio el SPC toca la pista 6 de otro conjunto (la primera medida de la sala salió así: -10 dB, croma 0). También con
los efectos (`juego_con_efectos/` de la entrega).

**Qué tiene el SNES** (`prologo.py --cancion 0x24/7 --inventario`; ahora `--cancion` acepta cualquier canción: las
muestras con la variante de `eleccion_b.txt` y las de `variantes_b.txt`):

| canción | muestra | qué es (familia) | uso | B3 |
|---|---|---|---|---|
| 2D/6 | 24 | ambiente: un retumbo (7-40 Hz) con dos silbidos de la muestra (356 Hz y ~4/8 kHz a su altura natural) | dos voces en lazo de 4,6 s: la 1 a $1D4 (40,7 Hz, 457 y 909 Hz) fija en 28; la 0 a $0C4 (17, 191 y 381 Hz) que crece de 1 a 40 y se apaga a 7; eco 100 % | `b_viento` sega (realimentación 7) + `b_brisa` doblado (arreglos) |
| 24/5, 24/7 | 25 | bajo (ostinato de notas de 0,12 s) | voces 1/0 que se cruzan de izquierda a derecha en 4 s con la 29; eco 84-94 % | `b_env` |
| 24/5, 24/7 | 29 | la misma figura del bajo una octava arriba, con una onda sintética | voz 3, del lado contrario al bajo | `media` |
| 24/5, 24/7 | 26, 27 | trompas (muestra sintética de 4 ciclos; la melodía) | 27: entra a -6/-12 dB y sube en 150 ms | 26 `sega`, 27 `media` |
| 24/5, 24/7 | 28 | la gemela de los acordes de piano del prólogo; aquí notas de 0,2 s que suben en 150-200 ms | Ridley: voz 2 con eco; huida: voz 4 seca | `b_env` (cuerdas) |
| 24/7 | 30 | ruido sostenido de 400-1600 Hz (0,83 s, dos voces que se cruzan) | | ruido del PSG |
| 24/5 | 24 | hi-hat | | ruido del PSG |
| 2D/8 | 8 | explosiones (88 golpes) | | PCM `bombo_b` + FM |

**Los defectos** (de peor a mejor; nota de `prologo.py --medir`, 0-100):
- **La sala (2D 24), nota 23**: el FM con realimentación 7 era un siseo: +20 a +38 dB sobre el SNES arriba de 1,6 kHz
  (en el SNES no hay nada), y ninguno de los picos del SNES (40,7, 191, 381, 457 y 909 Hz). Croma de la canción -0,04;
  en el juego env 0,51. Un FM de senos tampoco lo arregla: el chip mismo deja +28 dB arriba de 1,6 kHz.
- **El bajo (24 25), nota 18-21**: `b_env` tenía la 2ª armónica 9 dB **sobre** la fundamental y la 9ª a -4 dB (el SNES:
  la 2ª a -5 dB, las demás a -18/-29): sonaba una octava arriba y metálico (brillo +0,53/+0,71 octavas). Es lo de
  "Ridley: el bajo lo más flojo".
- **Las trompas (24 27)**: `media` entra de golpe; el SNES entra a -6/-12 dB y sube en 150 ms (sube 74 ms); `media`
  tiene además DT 2 y 6 en dos operadores. Y los
  portadores de `b_env` (MUL 1 con DT +3 y -3) baten.
- **DT que baten** también en 24 26 `sega` (DT 1 y 7), 24 28 `b_env` (algoritmo 5, DT 2 y 6) y `fiel_croma` (2 y 6).
- **Las cuerdas (24 28) en la huida, nota 51**: en la huida suenan secas (sin eco): después de cada nota, silencio;
  `b_env` deja una cola de -10 dB (envolvente 8 dB). En Ridley esa misma cola es la del eco del SNES (-6/-7 dB): está
  bien; alargarla (lo de "algo cortas") la deja más fuerte que el SNES.
- **¿Piano o cuerdas? (24 28)**: es la misma muestra que el piano del prólogo, pero en Ceres cada nota sube en 150-200
  ms: se comporta como cuerdas. La variante `piano` (el parche del prólogo) da nota 53/47 contra 78/57 de las cuerdas.
- **El ruido de la huida (24 30), nota 19**: el PSG es ruido blanco (+8/+10 dB en 80-315 Hz, +26 a 6 kHz). Con la
  muestra del SNES en PCM (`ruido_snes`) el espectro queda bien (9,0 → 5,5 dB), pero las dos voces entran con 3 cuadros
  de diferencia y la segunda corta a la primera (envolvente 7,8 → 18 dB); juntarlas en una copia con el volumen de
  cada cuadro pide 34 copias y 393 KB. Se queda el PSG.
- **2D/8**: las 88 explosiones, una por golpe (`--coherencia`); el nivel -4,2 dB como las demás; sin eco falso. Bien.
- Los ecos falsos de `arreglos.txt` en Ceres (24/5 voz 6, 24/7 voz 3: la 29; 2D/5 y 2D/7 voces 4 y 5: la celesta) no
  caen en percusión; el doblado de 2D/6 (`b_brisa`) era parte del siseo.

**Lo hecho**:
- `mksnd.py`, en un golpe PCM con `pcm=snes`: **`pcm_vol=1`**, la copia sigue el volumen de su voz del SNES cuadro a
  cuadro (la voz de la sala que crece y se apaga en 4,6 s) y repite el lazo de la muestra hasta el final de la nota;
  dura 2 cuadros de más para que la vuelta de la pista no deje un hueco. `pcm_junta=N`: las notas que entran N cuadros
  después de otra van en su copia. **`doblar=0`**: la regla `doblar` de `arreglos.txt` no copia ese instrumento.
  **`sueltaN=RR`**: en la pista N los portadores se sueltan con ese RR (la misma muestra seca en una pista y con eco en
  otra). Sin estas claves la salida no cambia.
- **El PCM de la música se callaba** (`md_snd.c`, `lib_stop`): el silencio de la biblioteca 1 (los "efectos de
  silencio" 1/2...) llamaba `XGM2_stopPCM` del canal 1 aunque la biblioteca 1 no sonara o sonara en un canal prestado
  (el arreglo de la superbomba). Con la sala en PCM, el ambiente se cortaba 1,2-1,7 s hasta la vuelta siguiente. Ahora,
  con una pista con golpes PCM (`snd_music_pcm`), ese silencio va por `lib_stop_mpcm`, que solo calla el canal en que
  la biblioteca 1 suena de verdad. Sin pistas con golpes (el sonido por defecto) corre `lib_stop`, sin tocar: la
  primera versión (las comprobaciones dentro de `lib_stop`) movía los ciclos y la regresión daba 44-46 cuadros
  distintos en Ceres (32 sin el cambio); así, 37. Si suenan a la vez efectos de las tres
  bibliotecas, el de la 1 sigue yendo al canal 1 y corta el ambiente hasta la vuelta (4,6 s como mucho), como antes.
- Variantes (`variantes_b.txt`, comentario "(2026-12-31) Ceres"): 2D 24 `ambiente_snes`; 24 25 `bajo`, `bajo_b`,
  `bajo_d`; 24 26/27/28/29 `*_s` (sin DT, `dac9=0`) y `*_d`; 24 27 `trompa`; 24 28 `piano`, `b_env_c`, `sega_croma_c`;
  24 30 `ruido_snes`.

**Lo elegido** (`eleccion_b.txt`) y lo medido (`prologo.py --medir`; mezcla: el instrumento solo contra la canción,
Genesis (SNES); huida / Ridley):

| muestra | B3 → nueva | nota | mezcla | brillo | otras |
|---|---|---|---|---|---|
| 2D 24 sala | `sega` → **`ambiente_snes`** | 23 → 83 | (sola) | -0,75 → +0,33 oct; espectro 7,4 → 2,7 dB; croma 0,98 | b 25, fiel/media 26, b_env 30 |
| 24 25 bajo | `b_env` → **`bajo_b`** | 21/18 → 23/25 | -4,3 (-3,7) / -2,2 (-2,2) | +0,53/+0,71 → -0,26/-0,09 | bajo 20/23 (más oscuro) |
| 24 26 trompas | `sega` → **`b_env_s`** | 51/51 → 72/54 | -17,4 (-17,0) / -12,4 (-12,5) | ≈0 | b_env 63/52 |
| 24 27 trompas | `media` → **`media_s`** | 50/23 → 49/21 | -9,0 (-9,2) / -7,1 (-6,8) | -0,03/+0,31 | `trompa` 66/20, b_env_s 68/21 |
| 24 28 cuerdas | `b_env` → **`b_env_c`** | 53/58 → 78/57 | -16,6 (-15,9) / -12,4 (-12,5) | +0,11/-0,09 | sega_croma_c 80/56, piano 53/47 |
| 24 29 trompeta | `media` (igual) | 42/39 | -8,2 (-7,6) / -13,4 (-13,2) | | b_env 36, sega 32 |
| 24 30 ruido | PSG (igual) | 19 | -8,4 (-7,9) | | ruido_snes 21 (393 KB con el volumen) |

La 27: `trompa` (`b_env` sin DT, AR 12/15) sigue la entrada del SNES (sube 74/70 ms, envolvente 7,7 → 6,0 dB, nota
huida 49 → 66), pero en el juego la armonía de la canción entera baja: Ridley croma 0,692 con `media` contra 0,664 con
`trompa`, huida 0,770 contra 0,763 (`genrender`: 0,682/0,660). Se eligió `media_s` (`media` sin DT y sin DAC9); `trompa`
queda como alternativa (`0x24 27 trompa` en `eleccion_b.txt`).

`bajo` y `bajo_b`: la fundamental y la 2ª (-5 dB) en dos portadores sin DT, y las de arriba suaves con moduladores MUL 8
y 10 (la 7ª/9ª y la 8ª/12ª del SNES, a -12/-15 dB; `bajo_b` 4 pasos más fuerte que `bajo`). Nota a nota, en $4A4: SNES
64 Hz 0 / 127 -5 / 453 -18 / 582 -22; `b_env` 65 -9 / 129 0 / 580 -4; `bajo_b` 65 0 / 129 -5 / 452 -12 / 580 -12. Los
niveles de Ridley y la huida, otra vez como el SNES (`variantes_b.txt`, líneas `0x24 SRCN eleccion`), con la huida
entera 0,9 dB más suave (quedaba -3,0 dB contra el SNES y las demás canciones -4).

**En `genrender`** (la canción entera, `probar.py`): Ridley croma 0,633 → 0,660, envolvente 0,558 → 0,555; huida
0,747 → 0,782, 0,573 → 0,555 (el bajo nuevo: con `b_env` 0,757/0,575); la sala croma -0,04 → 0,98.

**En el juego** (Genesis Plus GX, música sola, contra el SNES; `out/entrega/ceres/medidas/`):

| canción | | sonoridad | croma | envolvente | huecos |
|---|---|---|---|---|---|
| sala (2D/6, 29 s) | B3 | -4,3 dB | -0,05 | 0,51 | 0 |
| | **nueva** | -4,2 dB | **0,97** | **0,88** | 2 de 10 ms (la vuelta de la pista) |
| Ridley (24/5, 44 s) | B3 | -4,3 dB | 0,619 | 0,637 | 0 |
| | **nueva** | -3,9 dB | **0,680** | 0,587 | 0 |
| | acompañamiento bajo | -4,3 dB | 0,688 | 0,602 | 0 |
| | con `trompa` (27) | -3,9 dB | 0,664 | 0,594 | 0 |
| huida (24/7, 50 s) | B3 | -4,0 dB | 0,743 | 0,535 | 0 |
| | **nueva** | -3,7 dB | **0,781** | 0,554 | 0 |
| | acompañamiento bajo | -4,3 dB | 0,783 | 0,539 | 0 |
| | con `trompa` (27) | -3,9 dB | 0,763 | 0,543 | 0 |
| explosión con Samus (2D/8, 12 s) | B3 | -4,7 dB | 0,293 | 0,864 | (los silencios entre explosiones) |
| | **nueva** (igual) | -4,6 dB | 0,301 | 0,863 | |

Con los efectos: la sala croma -0,02 → 0,94, envolvente 0,66 → 0,86 (antes del arreglo de `lib_stop`: 0,77 / 0,35, con
huecos de 1,2 y 1,7 s); Ridley 0,544 → 0,624 (envolvente 0,372 → 0,387); huida 0,618 → 0,650 (0,530 → 0,555). "Acompañamiento bajo": el bajo (25) y su doble
(29) 1 dB más suaves en las dos canciones (`0x24 25 eleccion nivel7=+4.9 nivel5=+6.2`, `0x24 29 eleccion nivel7=+2.1
nivel5=+4.0`, en vez de +5.9/+7.2 y +3.1/+5.0): en Ridley mide algo mejor (croma 0,688, envolvente 0,602), en
la huida igual; no se eligió porque cada instrumento solo ya está al nivel del SNES (±0,6 dB): es para oírla. La envolvente de Ridley baja en el juego (0,637 → 0,594) y no en `genrender`
(0,558 → 0,555), sobre todo en los primeros 10 s (0,62 → 0,50). Ninguno de los cambios solo la devuelve (cada uno con lo de
B3, en el juego: el bajo `b_env` 0,561, las cuerdas `b_env` 0,609, las trompas 27 `media` 0,598); la armonía sí sube
con cada uno. Queda anotado para oírlo.

**Comprobado**: `--notas b` y `--coherencia b` con la elección (rc 0; 2D/6 da 0 notas: va por el PCM, como el timbal
del prólogo; 0 golpes fuera de lugar); la ROM B3 arranca y llega al laboratorio en el cuadro 900 (`hold 900 -`), `.data` en 0x2ffa40 + 0x16e; `res/gen` con el sonido por defecto idéntico byte a byte (433 archivos);
`make full` bien; `regress.sh`: intro 0, Ceres y Zebes 37 cuadros distintos (rc 1, lo normal: 5297-5305 y 10000-10074).

```
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x24/7 --inventario
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x24/7 --medir [--solo 25,28] [--variantes b_env,bajo_b] [--audio carpeta]
SOLO_MUSICA=1 sh tools/snd/grabar_juego.sh work/snd/ceres/juego/nueva ceres      # 11 600 cuadros: sala, Ridley, huida, 2D/8
(echo "10600 8 up 45 0 91"; cat work/snd/nave/log_full_mus.txt) > log_mus.txt
python3 tools/snd/snesref.py sm/sm.smc log_mus.txt snes_ceres_mus.wav 10598 18840
python3 tools/snd/juego.py --comparar snes_ceres_mus.wav:5162 nueva=nueva/ceres.wav:5175 --dur 50 --audio carpeta
SOLO_MUSICA=1 sh tools/snd/variantes_juego.sh 0x24 25 work/snd/ceres/juego/v25 ceres b_env bajo_b
```

Los archivos (no van a git): `out/entrega/ceres/` (`juego/`, `juego_con_efectos/`, `instrumentos/`, `medidas/`,
`LEEME.txt`), `Megametroid_<v>_CERES.zip` (los audios) y `Megametroid_<v>_MUSICA_B3_CERES.zip` (la ROM). Las
grabaciones en `work/snd/ceres/`.

### Crateria antes de despertar, repaso completo (2026-12-31)

La llegada a Zebes con lluvia y las cuevas en calma, antes de que despierten los piratas, con el mismo método que Ceres.

**Qué canciones son** (las salas de la ROM y la traza del TAS: llegada en el cuadro 6169 de la consola):
- **$06/5, la llegada y las cuevas** (Landing Site, 91F8, y las salas que siguen hasta el ascensor: 92FD, 96BA y 975C
  la dejan sonar): 24 piano, 25 coro, 26 lluvia de fondo, 27 ráfagas. 86 s, el lazo desde 19,37 s;
- **$06/7, Brinstar azul dormido** (9E9F, la sala de la Morph Ball, y A107): la 5 sin la lluvia (24 y 25). **No estaba
  en `musica.txt`: en la Genesis sonaba silencio** desde el cuadro 9369 hasta el ascensor (12688);
- **$06/6, Landing Site despierto** (91F8 con el evento E612:00): solo la lluvia (26 a $192 y 27, con eco). En el TAS
  no llega (Zebes despierta en el cuadro 13025 con el conjunto $09); comparte la 26 y la 27, así que también cambia;
- 06/1-4: del motor; sin regla en `arreglos.txt`, no cambian. El conjunto $06 no se usa en el prólogo, el título, Ceres
  ni la nave (las claves de `variantes_b.txt` son por conjunto): no cambian (comprobado: fuera de las pistas 06/5-7, los
  archivos del sonido B3 son los mismos; los efectos solo cambian de página).

**Qué tiene el SNES** (`prologo.py --cancion 0x06/5 --inventario`):

| muestra | qué es | uso | mezcla SNES | B3 |
|---|---|---|---|---|
| 24 | piano (acorde que crece con fundidos) | voz 1, 28 notas de 1,74 s cada 5,27 s desde 0,52 s, eco 100 % | -3,2 dB | FM `tipo=auto` (4 armónicas, alg 7) |
| 25 | coro "voz" | voz 0, 14 notas de 5,24 s desde 8,84 s; entra despacio; sin eco | -5,5 dB | FM `tipo=auto` (dos senos) |
| 26 | lluvia de fondo: ruido oscuro hasta ~1,2 kHz, lazo de 4800 muestras | voz 2, notas largas, vol 19-25 | -15,6 dB | ruido del PSG (siseo blanco, -22,9 dB: casi no se oye) |
| 27 | ráfagas: ruido grave sin lazo (12 000 muestras) | voces 3/4 (izquierda 28 / derecha 5 y al revés), 57 notas en racimos (3,6-6,3, 17,7, 21,1-23,9, 30,2-32 s...) | -6,8 dB | una nota FM de 2 kHz (la `f0` de una muestra de ruido): un tono que zumba |

**Los defectos y su causa**:
- Brinstar azul dormido mudo: la pista 7 no estaba en `musica.txt`.
- La lluvia: con `tipo=auto` la 27 sale como un tono FM a 2 kHz (nota 4 de 100, espectro 15,5 dB, brillo +0,8 oct) y la
  26 como ruido blanco del PSG, 7 dB más suave que en el SNES (nota 6 de 100) y sin el cuerpo grave (bandas de 20-250 Hz
  30 dB abajo).
- El nivel: en el juego la pista 5 queda +0,4 dB contra el SNES; las demás canciones, -4 dB.
- El piano (24) y el coro (25): bien (notas 43 y 67); ninguna variante del ajuste (`fiel`, `media`, `sega`, sin DT,
  `dac9=0`, el parche del coro del prólogo) los mejora. Lo que queda arriba de 1,6 kHz en el piano es el piso del chip.

**El arreglo: la lluvia en el canal PCM, todo junto** (`pcm_mezcla`, mksnd.py). El canal PCM 1 de la música toca una
muestra a la vez y la lluvia son tres voces a la vez (la 26 sostenida y las 27 de los dos lados). Con `pcm_mezcla=1`
las muestras suenan juntas: entre dos entradas (una nota nueva, la vuelta de un fondo, el principio del lazo de la
pista) la copia lleva lo que suena de todas, cada voz con su volumen del SNES cuadro a cuadro y su altura; las copias
iguales se guardan una vez. Las claves:
- `pcm_trozo=N|lazo` (la 26): el fondo vuelve al principio de la muestra cada N cuadros sin otra nota encima (`lazo`:
  lo que dura el lazo de la muestra a esa altura) y donde entra una nota de las otras sin otra sonando (las ráfagas que
  se repiten salen iguales);
- `pcm_paso=dB`: el nivel de cada nota y de cada parte en pasos (los racimos de 28 y de 38 dan la misma copia), y una
  copia con las partes corridas 2 cuadros es la misma (el N-SPC corre las notas un cuadro de una vez a otra);
- `pcm_calla=1` (la 26): el fondo no va en las copias con una ráfaga (queda tapado, 9 dB más suave) y vuelve cuando se
  calla: las ráfagas se comparten esté o no el fondo. De 18 copias y 254 KB por pista a 13 y 163 KB.
- **6650 Hz no sirve en la música**: el Z80 del XGM2 toca una muestra a media velocidad solo hasta la mitad (el largo
  sale de la tabla de muestras y no se dobla; para los efectos lo dobla el 68000 en `XGM2_playPCMEx`). En el juego la
  primera prueba a 6650 Hz tenía silencios de 0,2 y 1 s donde terminaba cada copia. Va a 13 300 Hz.
- Lo que cuesta: las pistas 5 y 6 llevan cada una sus copias (163 y 162 KB); el conjunto $06 llena una página (499 KB):
  el sonido B3 pasa de 6 a 7 páginas (la ROM B3, 512 KB más). Sin estilo no cambia nada.
- Lo que queda: la 26 es suave (1-2 pasos de 8 bits): arriba de 2,5 kHz suena el escalón del DAC, un siseo que el SNES
  no tiene (por eso mide 3,6 dB fuerte en la sonoridad K, con el cuerpo grave a -1,9 dB, bien).

`musica.txt` admite `estilo=a,b` en una línea: la pista solo se convierte con ese estilo (la 06/7: sin estilo, el sonido
por defecto no cambia). Los niveles (`variantes_b.txt`, líneas `0x06 SRCN eleccion`): -4 dB en la pista 5 y -5 en la 6
y la 7.

**Medido** (`prologo.py --cancion 0x06/5 --medir`: nota 0-100 y mezcla contra la canción, SNES entre paréntesis):

| muestra | B3 | nueva |
|---|---|---|
| 26 lluvia de fondo | nota 6, -22,9 (-15,6) dB | `lluvia_snes`: 16, -12,0 dB; cuerpo 40-1200 Hz -1,9 dB |
| 27 ráfagas | nota 4, espectro 15,5 dB | `lluvia_snes`: 75, espectro 1,7 dB, -6,9 (-6,8) dB |
| 24, 25 | 43, 67 | igual (no cambian) |

**En el juego** (Genesis Plus GX, el TAS de la partida, música sola, contra el SNES; `out/entrega/crateria/medidas/`):

| canción | | sonoridad | croma | envolvente | huecos |
|---|---|---|---|---|---|
| llegada y cuevas (06/5, 50 s) | B3 | +0,4 dB | 0,733 | 0,879 | 0 |
| | **nueva** | -4,2 dB | **0,841** | **0,939** | 0 |
| | la lluvia de B3 (solo el nivel y la 7) | -4,5 dB | 0,705 | 0,896 | 2 de 40-60 ms |
| Brinstar azul dormido (06/7, 19 s) | B3 | silencio | | | |
| | **nueva** | -4,0 dB | **0,892** | **0,962** | (2,7 s también callado en el SNES) |
| Landing Site despierto (06/6, en el PC, 40 s) | B3 | -1,2 dB | 0,173 | 0,526 | 35 |
| | **nueva** | -3,3 dB | **0,570** | **0,974** | 0 |

Con los efectos: 06/5 croma 0,694 → 0,757 (envolvente 0,818 → 0,813: la música 4 dB más suave contra los mismos
efectos); 06/7 0,328 → 0,729 (0,586 → 0,953). `estilos.py --notas b`: las mismas notas del SNES en las tres pistas;
`--coherencia b` (con `MM_SND_VARIANTE=eleccion`): las 3 notas de la 26 y las 57 de la 27 por el PCM, sin golpes fuera
de lugar.

**Cómo se midió**: `grabar_juego.sh` tiene la escena `tas` (la partida del TAS de `TAS=carpeta`, con `hd/h7941.ram`,
`r.in`, `r.pk`, `r.tr`: 13 100 cuadros, de la llegada al ascensor de Brinstar); `SOLO_MUSICA=1` para la música sola. El
SNES, con `snesref.py` y el registro armado desde la traza de la Genesis.

```
TAS=$S/todo SOLO_MUSICA=1 sh tools/snd/grabar_juego.sh work/snd/crateria/juego/nueva tas
python3 tools/snd/juego.py --comparar snes_mus.wav:107 nueva=nueva/tas.wav:6285 --dur 50 --audio carpeta
python3 tools/snd/probar.py sm/sm.smc 0x06/5 26=lluvia_snes 27=lluvia_snes:pcm_db=-4
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x06/5 --medir --audio carpeta
```

Los archivos (no van a git): `out/entrega/crateria/` (`juego/`, `juego_con_efectos/`, `instrumentos/`, `medidas/`,
`LEEME.txt`), `Megametroid_<v>_CRATERIA.zip` (los audios) y `Megametroid_<v>_MUSICA_B3_CRATERIA.zip` (la ROM). Las
grabaciones en `work/snd/crateria/`.

### Brinstar dormido, segundo intento (2026-12-31)

`$06/7` (Brinstar azul antes de despertar: 9E9F, la sala de la Morph Ball, y A107) se rechazó de oído: "en snes suena
como las voces de un órgano en grave, pero en genesis quedó un sonido distorsionado y en el segundo 8 y algo que entra
la voz de órgano atmosférica, en genesis quedó como un pito de un carro". 06/5 y 06/6 están aprobadas y comparten las
muestras 24 y 25: el arreglo va solo en la pista 7.

**Qué suena** (`prologo.py --cancion 0x06/7 --inventario`, `probar.py --golpes`): dos voces, nada más.
- 0-6 s, el "órgano en grave": la muestra **24** (voz 1, con eco), notas de 1,7-5 s que crecen con fundidos, a
  36-73 Hz ($15F-$2BF; la muestra tiene la 2ª armónica más fuerte: suena a 73-146 Hz). En la Genesis, B3 `tipo=auto`.
- desde 8,83 s, la "voz de órgano atmosférica": la **25** (voz 0, sin eco), notas de 5,2 s que entran en 2,7 s.

**Las causas, medidas cada una sola** (genrender y el juego en Genesis Plus GX):
- **El piso del DAC de 9 bits (lo "distorsionado").** La canción es muy suave en el SNES: en el chip va con TL mediano 45
  (Ridley 24, el prólogo 24, el vuelo a Ceres 14), y el 63 % de los cuadros con TL 40 o más. Cada canal del YM2612
  deja un piso fijo (la onda cuadrada de un escalón del DAC en los cruces por cero, el mismo en genrender y en el juego,
  unos 28-32 dB absolutos con nota y nada sin nota) que no baja con el volumen: en el juego, arriba de 2 kHz la Genesis
  tenía -10..-29 dB de la energía contra -26..-60 del SNES, peor en las partes suaves (el principio de cada fundido,
  las colas). Con la lluvia de la 06/5 encima no se oía. El PCM no lo arregla (el DAC es el mismo, con 8 bits) y no
  cabe: la 24 sola son 618 KB de copias, 24 y 25 1020 KB, y la página del conjunto 06 ya tiene 499.
- **El coro una octava arriba (el "pito").** `tipo=auto` mide la 25 con f0 = 842 Hz (dos senos, la 1ª y la 2ª): la
  muestra tiene la fundamental en 421 (1ª -21 dB, 2ª 0, 3ª -13, 4ª 0). El SNES suena en 174 Hz (la nota de 8,83 s);
  la Genesis tocaba 348 + 696 Hz, dos senos puros, con el piso encima (3ª y armónicas altas de mentira).
- **El acorde sin cuerpo.** La 24 de B3 son 4 senos (1ª, 2ª, 3ª, 8ª): de la 4ª a la 10ª, que el SNES tiene a -3..-18
  dB, nada (250-1600 Hz vacío: lo llenaba el piso). Y entra de golpe: la muestra crece 0,7 s (sube 133 ms; SNES 350).
- Sin realimentación ni DT en los dos (no hay batidos); la altura de la 24 está bien; no hay eco falso en la pista.

**El arreglo** (solo la pista 7):
- `mksnd.py`, **variantes de una pista**: una línea de `variantes_b.txt` con `pista=N` vale solo en la pista N del
  conjunto (`apply_variant` la guarda en `@pistaN`, `make_instr` hace el otro instrumento con la línea y la variante
  encima y `apply_track_level` lo cambia en esa pista). `probar.py` pasa las claves de más también a esa variante.
- **`calla=TL`**: una nota FM más suave que ese TL (el portador más fuerte, antes de DAC9) calla el canal (TL 127) en
  lugar de quedarse en el piso (DAC9 la deja en TL 64: la onda cuadrada); **`techo=TL`**: el portador más fuerte no
  baja de ese TL (con varios portadores la suma satura el canal antes: los pocos cuadros más fuertes quedan ahí). Sin
  esas claves nada cambia.
- `0x06 24 organo7` (`pista=7`): algoritmo 5, un modulador MUL 4 (TL 38) sobre portadores MUL 2, 3 y 4 (TL 0, 2, 2) que
  entran con AR 11; armónicas 1ª-8ª -12 0 -6 -7 -22 -12 -11 -11 dB (SNES -13 0 -6 -3 -21 -9 -18 -13); `calla=56`,
  `techo=11` (la suma llega a 2,6). Se buscaron parches con una síntesis de los algoritmos 4-6 en numpy
  (comprobada contra genrender, armónica por armónica) y se eligió por el espectro y la armonía de la canción.
- `0x06 25 coro7` (`pista=7`): `tipo=auto` con `f0=421.0526`: 1ª, 2ª, 3ª y 4ª como el SNES; `calla=56`, `techo=8`.
- Los niveles: `nivel7` de la 24 -5 → 0 y de la 25 -5 → +1,5 (en la mezcla -1,8 y -4,9 dB; SNES -2,0 y -4,3): 5 dB
  más contra el piso. Con +8 dB (`nivel7=+3`) el piso baja 3 dB más pero con los efectos queda peor (la música los
  tapa: croma 0,736 contra 0,762); queda como alternativa.
- `variantes_b.txt` también tiene `0x06 24 b7` (el acorde de B3 con `calla`/`techo`, para comparar).

**Medido** (`prologo.py --cancion 0x06/7 --medir`, al nivel de la elección; SNES entre paréntesis):

| muestra | | mezcla | nota | sube | espectro | brillo |
|---|---|---|---|---|---|---|
| 24 órgano grave | rechazada (B3 `b`, `nivel7=-5`) | -2,6 (-2,0) | 45 | 133/350 ms | 7,1 dB | -0,31 oct |
| | **nueva** (`organo7`) | -1,8 (-2,0) | **60** | **322/350** | **4,4** | **+0,06** |
| 25 coro | rechazada | -3,5 (-4,3) | 65 | 2772/2656 | 5,3 | +0,11 |
| | **nueva** (`coro7`) | -4,9 (-4,3) | **85** | 2717/2656 | **2,2** | +0,04 |

**En el juego** (TAS, la sala de la Morph Ball, 19 s desde el cuadro 11532 de la consola; `out/entrega/brinstar_dormido/medidas/`):

| | sonoridad | croma | envolvente | con efectos (croma / env) |
|---|---|---|---|---|
| rechazada | -4,0 dB | 0,892 | 0,962 | 0,729 / 0,953 |
| **nueva** | +4,0 dB | 0,885 | **0,974** | **0,762 / 0,974** |
| más fuerte (`nivel7=+3`) | +6,7 dB | 0,879 | 0,974 | 0,736 / 0,955 |
| el acorde de B3 (`b7`) | +1,9 dB | 0,893 | 0,971 | 0,752 / 0,973 |

Arriba de 2 kHz (parte de la energía cada 0,5 s; `agudos_juego.txt`): 1-4 s -19..-29 → **-28..-39 dB** (SNES
-54..-60), 9-18 s -10..-25 → **-11..-34** (SNES -26..-40). La cola de 6 s (el piso solo, SNES callado) ya no suena.
Lo que queda: el principio del coro (8,8-9,5 s, todavía en el piso: -11 dB) y el piso debajo de las partes suaves.
La canción queda 8 dB más fuerte que antes (+4 contra el SNES; las demás -4): es lo que cuesta sacarla del piso.

**06/5 y 06/6 no cambian**: con `MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion`, contra 19ec243 solo cambian
`kSndMus06_7.vgm`, `kSndMus06_7.xgc` y su copia `kSndPcm242.pcm` (sha1 de los 466 archivos). Sin estilo, nada.

```
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x06/7 --medir --audio carpeta
python3 tools/snd/probar.py sm/sm.smc 0x06/7 24=organo7 25=coro7 -- 24=organo7:nivel7=3 25=coro7:nivel7=3
TAS=$S/todo SOLO_MUSICA=1 sh tools/snd/grabar_juego.sh work/snd/brinstar_dormido/juego/n2m tas
python3 tools/snd/juego.py --comparar snes_mus.wav:5344 nueva=n2m/tas.wav:11532 --dur 19 --audio carpeta
```

Los archivos (no van a git): `out/entrega/brinstar_dormido/`, `Megametroid_<v>_BRINSTAR_DORMIDO.zip` y
`Megametroid_<v>_MUSICA_B3_BRINSTAR_DORMIDO.zip`; las grabaciones en `work/snd/brinstar_dormido/`.

**Brinstar dormido, segundo intento: rechazado (2027-01-01)** por la muestra 25 (la voz que entra a 8,8 s; comparó
`25_0_snes.mp3` con `25_2_nueva.mp3`): "No se aprueba la nueva por culpa de este instrumento, en snes suena mas como
organo de iglesia ohhhhhh, proufundo, en geénsis sigue sonando como un piano sin efectos (solo tiene una leve
profundidad), el instrumento no es, hay que hacer uno que sea mas como coro de iglesia". El órgano 24 (`organo7`) no lo
criticó: queda igual.

### Brinstar dormido, tercer intento: el coro (2027-01-01)

Solo cambia la muestra **25** de la 06/7 (la voz de 8,8 s). Elegida: `0x06 25 coro_snes` (`eleccion_b.txt`).

**Por qué sonaba a piano.** En el SNES la 25 es un coro grabado: cada armónica es un racimo de líneas a 2,27 Hz una de
otra (la 2ª ocupa ±25 Hz, la 4ª ±35), así que su intensidad sube y baja todo el tiempo. Un seno de la Genesis está
quieto. La medida es el *contraste*: la desviación de la intensidad de la 2ª y la 4ª armónica, 0 = un seno, cerca de
1 = un coro. Un vibrato, un LFO o un DT no lo suben; varias voces desafinadas sí. Todo sobre la frase real:

| variante | | canales | contraste 2ª/4ª | CLAP con el SNES | nota | espectro | sube (SNES 2656 ms) |
|---|---|---|---|---|---|---|---|
| SNES | | | 0,90 / 0,75 | 1 | | | |
| `coro7` (rechazada) | dos senos y sus armónicas | 1 FM | 0,10 / 0,11 | 0,00 | 85 | 2,2 dB | 2717 |
| `coro_lento` | un canal con DT y LFO: sigue siendo piano | 1 FM | 0,09 | | 78 | 3,7 | |
| `coro_doble` | la voz y dos copias a ±22 cents | 3 FM | 0,83 / 0,66 | 0,11 | 80 | 3,4 | |
| `coro_profundo` | copias atrasadas y una más grave | 4 FM | 0,69 / 0,67 | 0,21 | 80 | 3,4 | 2989 |
| `coro_ancho` | cuatro voces, dos a los lados | 4 FM | 0,76-0,84 / 0,77-0,80 | 0,19 | 83 | 2,6 | 2972 |
| `coro_cuatro` | cuatro voces de cuatro senos (lo mejor en FM) | 4 FM | (lo mismo) | 0,32 | 80 | 2,4 | 2933 |
| **`coro_snes`** | la grabación del SNES por el PCM | DAC | **0,90 / 0,76** | **0,77** | **98** | **0,6** | **2639** |

**Por qué el PCM entra ahora** (el segundo intento lo había descartado):
- **Corrido sobre el cero** (`CENTRO`). El escalón del DAC del YM2612 está en el cruce por cero. La muestra va
  desplazada hacia arriba según su volumen (hasta 32 escalones): no lo cruza, y el piso casi desaparece.
- **Página propia para la pista.** La página del conjunto 06 está llena. `mksnd.py` (`pista_aparte`) saca de ella la
  pista más grande y la pone en otra página (28, 502 KB) con los efectos que se piden mientras suena (`sndmap.py`,
  `per_track`: 8, 73 KB). En `kSndMusic` queda una fila `kind=3` con el número de página; `music_play` cambia la ventana 6
  y vuelve a buscar. Sin RAM nueva. `snd_page_ok` guarda el número de la página, así `SfxMemo` no devuelve un efecto
  de la otra. `snd_page_now` y `snd_map_page` van en `.late_text` sin `inline`: la ROM fija está al borde.
- **Las puntas de cada nota a 6650 Hz** (`MEDIA`). La nota entera (5,2 s) a 13300 Hz son 614 KB; lo que está a más de
  6 dB de su máximo va a media velocidad: 438 KB, 9 copias de 3 tramos, sin recortar. Los recortes sonaban a nota
  cortada (sube 1739 ms).
- **El largo a media velocidad en la música** (`xgc_medias`; hoy `Xgc`). El Z80 saca el largo de la dirección siguiente de la
  tabla y a 6650 Hz toca solo la mitad. Cada muestra pasa a tener dos entradas (su dirección y la que da su largo). El
  XGC lleva los comandos FM comprimidos: se abren, se cambian y se vuelven a comprimir (`xgc_abre`/`xgc_cierra`,
  comprobados con las 39 pistas de la elección: abren y cierran igual, ±2 bytes contra `XGCPacker`).

Claves nuevas de `variantes_b.txt`: `pcm_nota=PICO:CORTE:CRUCE[:JUNTA[:CENTRO[:MEDIA]]]`, y para FM
`coro=C:DB[:N[:LADO]],...` (copias desafinadas C cents, DB dB, N cuadros después), `coro_parche=`, `vibrato=C:HZ`,
`lfohz=N`.

**En el juego** (TAS, la sala de la Morph Ball, música sola, 19 s):

| | sonoridad | croma | envolvente | CLAP 8,9-19 s | con efectos (croma / env) |
|---|---|---|---|---|---|
| rechazada | +4,0 dB | 0,885 | 0,974 | 0,28 | 0,762 / 0,974 |
| **`coro_snes`** | +4,1 | **0,897** | 0,967 | **0,61** | 0,738 / **0,984** |
| `coro_cuatro` | +4,2 | 0,882 | 0,954 | 0,40 | 0,746 / 0,959 |
| `coro_ancho` | +4,1 | 0,885 | 0,967 | 0,38 | 0,752 / 0,979 |

(El SNES mismo, filtrado a 4-8 kHz, da 0,69-0,76 contra sí: 0,61 está cerca de lo que esta medida puede dar.) Mezcla de la
25: -4,8 dB (SNES -4,3). El órgano 24 no se tocó. Los 12 efectos que pide el juego en esa sala tienen su sonido.

**Lo que falta contra el SNES:** el coro sale por el centro (el SNES, en el juego, no es mono: correlación entre lados
0,79; la Genesis 1,00); arriba de 5,5 kHz queda un soplo a -35 dB (SNES -65; la rechazada -38); el principio de la primera
nota (8,8-9,5 s) es lo más suave y lo más cerca del piso. No probado en consola.

**06/5 y 06/6 no cambian** (sha1 contra 37da23b): por contenido solo cambian `kSndMus06_7.vgm`/`.xgc` (y su copia en
`kSndPcm`; los números de los `kSndPcm` siguientes se corren). Sin estilo, nada cambia (433 archivos).

```
python3 tools/snd/prologo.py sm/sm.smc --cancion 0x06/7 --medir --solo 25 --variantes coro_cuatro,coro_ancho,coro7 --audio carpeta
make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion
```

Los archivos (no van a git): `out/entrega/brinstar_dormido_3/`, `Megametroid_<v>_BRINSTAR_DORMIDO_3.zip` y
`Megametroid_<v>_MUSICA_B3_BRINSTAR_DORMIDO_3.zip`; las grabaciones en `work/snd/brinstar_dormido3/`.

### Familias de instrumentos (2026-12-30)

En B3 había muestras del SNES con un instrumento Genesis de otra familia; Edwin confirmó de oído: el plato del título
(03 28, se tomaba como ruido), el piano del prólogo (36 24/25 como bajo de cuerdas y órgano, 36 27 como cuerdas), el
timbal (36 31, un FM grave que sonaba a bajo) y el coro (36 36, como flauta). Para encontrar los demás sin escuchar
las 125 muestras de las 37 canciones una por una:

- `tools/snd/familias.py sm.smc --rasgos`: graba con el N-SPC tres notas de cada muestra en cada canción (la más
  larga, la de altura mediana, la más fuerte; seca) y mide la muestra (lazo, ciclos del lazo, tramo antes del lazo,
  armónicas, fundamental débil), cada nota (caída, aperiodicidad YIN, inarmonía de los parciales, planitud, brillo,
  formantes, vibrato, el parcial partido de un ensemble) y el uso (la envolvente del DSP y la que se oye, ENVX por el
  volumen: los fundidos de la secuencia; acordes, voces a la vez, redobles, alturas, registro). Las muestras con los
  mismos datos BRR en otros conjuntos son "gemelas" y suman su timbre y su uso. ~5 min, en `work/snd/familias/`;
- `--clasificar [--sin-confirmadas]`: las reglas, la primera opinión: puntos por familia (piano, cuerdas, voz, viento,
  organo, bajo, pad, campana, timbal, bombo, caja, plato, hihat, ruido, otro) con sus razones legibles, más 0,6 del
  promedio de las gemelas; la confianza sale de la ventaja sobre la segunda;
- `--clap`: LAION CLAP (`laion/clap-htsat-unfused`, transformers en la CPU), la segunda opinión: zero-shot con dos
  frases en inglés por familia sobre las notas y el fragmento de la canción con la muestra sola, y la similitud
  audio-audio de cada variante Genesis (genrender) contra el SNES. Solo con los pesos en la caché de Hugging Face (no
  baja nada; `MM_CLAP_BAJAR=1` deja ir a la red, `MM_CLAP_ALEATORIO=1` prueba la herramienta con pesos al azar);
- la combinación: confirmada > "segura" (reglas y CLAP dicen lo mismo) > lo de las reglas solas cuando CLAP dice
  otra cosa o no está ("probable" con 80 % o más, si no "a escuchar"). CLAP solo confirma, no decide: en los seis
  casos de oído acertó 2 (las reglas, 6);
- `tools/snd/familias_confirmadas.txt` (`CONJ SRCN familia  # nota`, etiquetas nuestras, van a git): manda sobre el
  clasificador; sembrado con los seis casos de arriba;
- `--coherencia [--todo] [--contra COMMIT]` y `estilos.py sm.smc --familias`: la familia de cada muestra contra la del
  instrumento Genesis de B3 (`estilo_b.txt`: `usa=`, `capa=@`, `perc=`) y de la elección (`eleccion_b.txt`: las
  variantes piano/coro/timbal/plato cambian de familia), pista por pista, de lo que más suena (la parte de la energía
  de la canción: envolvente por volumen) a lo que menos. Las 29 pistas sin estilo solo se miran en lo grueso (una
  percusión tocada como nota FM, una nota tocada como ruido). `--contra` usa el estilo de otra versión (git show);
- `--aceptacion`: los seis casos sin `familias_confirmadas.txt`;
- `--entrega out/entrega/familias`: cada muestra sola (`CONJ_SRCN_1_nota`, `_2_sola`, `_3_cancion`: 6 s de la
  canción donde más suena, sola y entera), `planilla.csv`/`planilla.txt` con la columna vacía "familia según oído"
  (primero las "a escuchar" y los desajustes), `LEEME.txt`, y `Megametroid_<v>_FAMILIAS.zip`.

**Resultados** (2026-12-30):
- prueba de aceptación, solo con las reglas: **6 de 6** (03 28 plato 99 %, 36 24/25/27 piano 100/99/100 %, 36 31 timbal
  100 %, 36 36 voz 94 %); también 6 de 6 sin las gemelas;
- contra el B3 de antes (`--coherencia --contra 224c550 --sin-confirmadas`), de los siete primeros desajustes, cinco son
  los que oyó Edwin: 03 28 (plato como ruido, 42 % de la energía del título), 36 24, 36 36, 36 25 y 36 27 (los otros
  dos, 39/5 muestra 38 y 24/5 muestra 28, siguen en la lista de hoy). El timbal 36 31 no
  sale: B3 ya le daba un parche de timbal (`b_timbal`); lo que fallaba era el timbre, no la familia (eso lo mide
  `timbres.py`);
- las 125 muestras, con CLAP: 6 confirmadas, 37 segura, 38 probable y 44 a escuchar (sin CLAP: 69 probable y 56 a
  escuchar). Reglas: piano 28, viento 18, voz 17, timbal 15, bajo
  11, ruido 10, campana 6, hihat 5, bombo 4, pad 4, plato 3, órgano 1, cuerdas 1, otro 2;
- gemelas que importan: el piano de los acordes del prólogo (36 27) es la misma muestra que las "cuerdas" de Ridley y
  la huida (24 28) y que 3C 27 (créditos); el piano grave (36 24/25) es 3C 25; el coro (36 36) es 3C 31; el timbal
  (36 31) está en 8 conjuntos (09, 0C, 12, 15, 21, 30, 36, 48);
- los desajustes que quedan con la elección de hoy, de más a menos importante (todos "a escuchar" o "probable", ninguno
  confirmado): 39/5 muestra 38 (plato tocado como nota FM, sin estilo, 34 % de la canción), 24/5 y 24/7 muestra 28
  (piano: la gemela de 36 27, pero allí entra con un fundido de 1,8 s, B3 cuerdas), 36/5 muestra 11 (piano o pad; B3
  pad), 03/5 muestras 29/30/31 (piano o voz; B3 coro y celesta), 2D/5 y 2D/7 muestra 12 (B3 celesta: sintética);
- CLAP (2026-12-31, con `huggingface.co` y `us.aws.cdn.hf.co` permitidos; torch 2.16 y transformers 5.27 de PyPI,
  `download.pytorch.org` sigue cerrado): coincide con las reglas en 39 de 125 muestras; en los seis casos de oído acierta
  2 (36 25 piano, 36 31 timbal; al plato lo llama timbal, al piano grave bajo, a los acordes viento y al coro órgano).
  En los acordes y los tonos sostenidos tiende a decir "órgano" con poca confianza (33-57 %). Por eso solo suma
  confianza. Lo que sí sirve es la similitud de las variantes (`work/snd/familias/clap_variantes.txt`): en el
  prólogo las de piano y coro le ganan a B3 en las cuatro muestras (36 24: `piano_fiel` 0,635, `piano` 0,601, B3
  0,466; 36 27: `piano` 0,549, B3 0,189); el plato del título no sale (va por el PCM). La tabla de desajustes no
  cambia; 39/5 muestra 38 (plato, 34 % de la canción) pasa a "segura".

## Crateria despierta, repaso completo (2027-01-01)

Lo que suena en Crateria cuando ya despertaron los piratas (después de la bola y los misiles). Tres canciones, las tres
convertidas hasta aquí con `tipo=auto` (cuatro senos quietos), sin estilo ni variantes:

| pista | dónde | largo |
|---|---|---|
| `$09/5` | las cuevas de Crateria (92B3, 92FD, 96BA, 93D5, 975C, 9879 y vecinas) y Brinstar azul despierto (9E9F) | 104 s |
| `$0C/5` | la superficie (93FE, 94FD, 968F, y 91F8 con las bombas de poder) | 135 s |
| `$09/6` | la sala de las estatuas, camino a Tourian (A66A) | 44 s |

La `$06/6` (91F8, solo lluvia) ya estaba aprobada. Ninguna faltaba en `musica.txt`. Las variantes valen por conjunto:
`$48/5` (el tema de Samus, la misma partitura que `$0C/5`) y las demás canciones no cambian.

### Los instrumentos, lo que fallaba y lo que va ahora

| muestra | qué es | B3 (`tipo=auto`) | ahora |
|---|---|---|---|
| 09 24, 0C 26 | timbal grave, un latido | cuatro senos con la mitad de la fundamental real (321 por 644 Hz a `$1000`), sin la caída | la muestra del SNES por el PCM (`golpe_snes`, `timbal_snes`) |
| 09 28 | coro grabado (el de 06 25) | una octava arriba (f0 842 por 421): el "pito de carro" | la muestra del SNES (`coro_snes`) |
| 09 29 | el mismo coro, un crescendo de 1,8 s | no sonaba (solo: silencio en toda la canción) | la muestra del SNES (`coro_snes`) |
| 09 27, 0C 25 | conjunto de cuerdas grave grabado | senos quietos (contraste de las armónicas 0,00 por 0,73) | FM con `vivo=` (`conjunto_vivo`): 0,68 |
| 09 30 | voces densas, los acordes de las estatuas | cuatro senos | la muestra del SNES (`pad_snes`) |
| 09 31 | viento de fondo | un tono a 540 Hz, 12 dB fuerte | la muestra del SNES (`viento_snes`) |
| 0C 24 | trompas de la fanfarria | senos quietos, todas las armónicas a la vez | FM con `vivo=` (`cornos`): entran con la fundamental y se abren |
| 09 25 | bajo sintético de un ciclo | bien, 4 dB suave de más | el mismo FM, `nivel5=+4` |

### Las claves nuevas de mksnd.py (sin ellas los datos salen idénticos)

- `vivo=PASO`: cada portador FM sigue, cuadro a cuadro, la intensidad de su armónica (MUL por f0) en la muestra del SNES,
  a la altura de la nota y con el lazo repetido. Da el ataque y el batido de una grabación en un solo canal, sin eco ni
  desafinados. PASO: cuántos pasos de TL tiene que cambiar para escribirlo. En las cuerdas de 09/5 va mejor en la mezcla
  que tres canales desafinados (`conjunto`), que les quitan canales al bajo: envolvente 0,91 contra 0,62 en el juego.
- `pcm_medio=dB` (`pcm_mezcla`): una copia va a 6650 Hz si la imagen que agrega queda a más de dB por debajo (pesada como
  el oído); las demás a 13300. Las pistas con copias a 6650 pasan solas por `xgc_medias`.
- `pcm_recorta=1`: la nota termina cuando queda debajo de `pcm_min`. `pcm_centro=N`: la copia corrida sobre el cero.
- `cola ... rr=N` (`arreglos.txt`): los portadores FM de esas voces se sueltan con ese RR (el eco de la voz 0 de 0C/5).

### Medidas

En el juego (el TAS entero, música sola, contra el SNES; croma = armonía, 1 = igual):

| pista | B3 antes | ahora | otra variante |
|---|---|---|---|
| 09/5, 39 s | -5,3 dB, 0,905 / 0,623 | -4,5 dB, **0,983 / 0,911** | `conjunto`: 0,904 / 0,615 |
| 0C/5, 36 s | -3,6 dB, 0,688 / 0,753 | -4,2 dB, **0,904 / 0,863** | `cornos_quietos`: 0,890 / 0,851 |
| 09/6, 58 s | +1,3 dB, 0,422 / 0,802 | -4,5 dB, **0,889 / 0,946** | `pad_vivo`: +0,6 dB, 0,895 / 0,929 |

CLAP (parecido al oído, en el PC): 09/5 0,65 → 0,89; 09/6 0,46 → 0,90 (`pad_vivo` 0,82); 0C/5 0,71 → 0,84. Con los
efectos el croma también sube en las tres (0,85 → 0,92; 0,65 → 0,78; 0,51 → 0,61); la envolvente con efectos queda
igual o algo peor (0,80 → 0,77; 0,69 → 0,62; 0,63 → 0,62), se supone que por los efectos, que no cambiaron y pesan más que la música.

### La página propia de la Morph Ball, la vuelta (pendiente de "Brinstar dormido, tercer intento")

Bien. En el TAS, de 06/7 (página propia) al ascensor (pista del motor) y a 09/5 (otra página propia): suena y los efectos
siguen. El TAS no vuelve a 06/5 con Zebes dormido: se puso la pista 5 en la cola de música del juego mientras sonaba la
06/7 (`poke` de retrorun). La página vuelve a la del conjunto, la 06/5 suena como la primera vez (croma 0,76 y 0,71,
envolvente 0,89 las dos, 10,8 s) y los efectos siguen (46 pedidos; envolvente 0,82 contra el SNES con efectos).

### Lo que cuesta y lo que no llega

- **ROM B3: 15,5 MB** (antes 14,5): 10 páginas de sonido de 11; queda una (0,5 MB) hasta el tope de 16 MB, y unos
  500 KB sueltos en las páginas comunes. 09/5 tiene página propia (278 KB de copias más 178 de efectos); 09/6 (269 KB) hace que
  los demás conjuntos pidan otra. Con `0x09 30 pad_vivo` en vez de `pad_snes` la ROM baja a 15,0 MB.
- La música nueva pide más a la consola: los cuadros perdidos en el TAS suben de 15,9 a 17,0 % (09/5), 23,6 a 24,0 %
  (0C/5) y 11,7 a 12,7 % (09/6).
- El PCM mezcla en mono: los timbales de las estatuas pierden su lado (±8,5 dB). Queda un siseo suave en el viento
  solo (27-44 s de 09/6; los 8 bits) y por encima de 6 kHz en los coros. Los bajos de 09/5 son 0,99 de croma pero con menos caída
  (envolvente 0,77). En 0C/5, con cinco voces de trompas a la vez, el arpegio suave de la voz 0 va al PSG.

Entrega (no va a git): `out/entrega/crateria_despierta/`. Por aprobar.

## El sonido B3 más chico (2027-01-01)

El detalle y el presupuesto están en docs/48, "El sonido B3 más chico". Aquí, lo del sonido.

**Norma para las canciones que faltan**: FM por defecto, con `vivo=` si el instrumento se mueve; PCM solo para lo que
el FM no hace, 30 KB por pista (`presupuesto.txt`; `mksnd.py` avisa). Antes de una muestra nueva, mirar si otra canción
ya la tiene (las "gemelas" de `familias.py`) y usar los mismos ajustes: las copias iguales de una página se guardan una
vez.

Claves nuevas de `variantes_b.txt` (sin ellas los datos salen idénticos):
- `pcm_tapa=dB` (`pcm_mezcla`): una nota que ya sonaba y queda a más de dB por debajo de las otras de la copia no va en
  ella. En 09/5 la cola del timbal debajo del coro hacía distinta cada copia del coro: 39 → 25 copias con 9 dB.
- `pcm_banco=1`: la copia de una nota sola se guarda entera, al nivel en pasos fijos contra el tope del DAC: no depende
  de la canción. `pcm_largo=N` la corta a N cuadros.

`xgc_medias` ya no existe: `Xgc` separa las muestras de la pista y `Deposito` las pone en la página.

**Lo que cambia al oído** respecto de "Crateria despierta, repaso completo" (arriba; las canciones sin nombrar suenan
igual, comprobado con `espacio.py`):

| pista | cambio | en el PC, antes → ahora (croma, envolvente, CLAP) |
|---|---|---|
| 06/6 (aprobada) | 0,8 dB más fuerte, para usar las copias de la 06/5 | lo mismo |
| 09/5 | 23 copias en vez de 39, más a 6650 Hz | 0,984/0,881/0,907 → 0,984/0,881/0,890 |
| 09/6 | las voces en FM: `pad_vivo2` (`pad_vivo` con la 3ª y la 4ª armónica más fuertes); viento a 6650 Hz; niveles | 0,901/0,958/0,908 → 0,894/0,953/0,814 |
| 0C/5 | el timbal con `pcm_banco` | 0,920/0,826 → 0,920/0,828 (CLAP 0,833) |

En el juego (el TAS, música sola; croma y envolvente, antes → ahora): cuevas 0,983/0,911 → 0,971/0,845 (la sonoridad
cada 0,25 s queda a 1 dB de la de antes), superficie 0,904/0,863 → 0,911/0,856, estatuas 0,889/0,946 → 0,882/0,939
(-4,5 → -3,8 dB contra el SNES). Los 42 cambios de conjunto del TAS, por cuatro páginas: música y efectos siguen.

Entrega (no va a git): `out/entrega/espacio/`. Por aprobar.

## El comparador de oído (2027-01-01)

El croma, la envolvente y las medias por banda daban buena nota a cosas que el usuario rechazó: una media esconde un pito
y un coro quieto. `tools/snd/oido.py` es un comparador nuevo. Idea tomada de **ChronoTriggerGenesis** (MIT, versiones 1.0.5 a
1.0.9: `testes/juiz_ouvido.py`, `carater` y `ouvido` de `efeitos_md.py`, `senos.py`, `amostras.py`); el código es nuestro.

De ellos: bandas de 1/3 de octava cada 10 ms, el piso a -45 dB del máximo, cada banda pesa por lo que suena, los dos sonidos
alineados, y en cada banda cuánto es tono o soplo (el pico contra la media geométrica), con notas separadas: **tono** (pita
donde el SNES sopla), **soplo** (sisea donde el SNES canta), **agudo** y **grave** con signo, y la nota segundo por segundo
(`--seg`). Lo nuestro: dos ventanas (64 ms debajo de 400 Hz), **quieto** y **movido** (cuánto ondula cada banda fuera de los
ataques), **caida** (se queda, se apaga antes), **octava** y **golpes** de más. `general` las suma; 0 es igual.

    oido.py SNES.mp3 GENESIS.mp3... [--seg]            archivos
    oido.py --canciones sm.smc res/gen/snd [06/7...]   todas las canciones, en el PC
    oido.py --validar                                  contra los veredictos del usuario (out/entrega, no está en git)
    probar.py sm.smc 0x06/7 --solo 25 25=coro_snes -- 25=coro_fm      un instrumento solo

### Contra los veredictos del usuario

`general` (menos es mejor) de lo rechazado o de lo que había y de lo que lo reemplazó:

| Qué | Lo que dijo | Peor | Mejor | Lo que marca el comparador en el peor |
|---|---|---|---|---|
| 06/7 coro, 1ª | "pito de carro" | 14,7 | 2,3 | graves de menos, quieto, pita |
| 06/7 coro, 2ª | "piano sin efectos" | 10,5 | 2,3 | quieto (3,9 dB) |
| 06/7 en el juego, 1ª y 2ª | lo mismo | 13,8 y 8,1 | 7,0 | quieto; agudos de más en la 1ª |
| 06/7 órgano 24 | distorsionado | 11,4 | 7,0 | quieto |
| 36 piano 25, 5 s y 14 s | "pownn" | 12,7 y 12,9 | 11,2 y 12,1 | graves y agudos de más |
| 36 timbal 31, la muestra propia | golpes dobles | 7,5 | 5,0 | agudos de más |
| 36 timbal 31, B3 | suena como un bajo | 9,3 | 5,0 | graves de más |
| 36 piano 24 | es un piano | 8,1 | 7,1 | nada que sobresalga |
| 36 acordes 27 | es un piano | 12,5 | 10,1 | graves de más (12,6 dB) |
| 36 coro 36 | es un coro | 13,3 | 11,4 | pita, quieto |
| 36 prólogo en el juego | aprobada | 10,9 | 9,5 | agudos y golpes de más |
| 03 título en el juego | aprobada | 7,6 | 7,3 | agudos de más |
| 09/5, 0C/5 y 09/6 en el juego | "suenan genial" | 7,0, 9,3 y 13,9 | 4,5, 5,0 y 5,8 | quieto; nada; pita y quieto |

17 de 17 en el orden del usuario. Con dos salvedades: la primera corrida dio 16 (el piano 24 quedaba al revés: contaba como
golpe de más cada nota que en el SNES entra más blanda; ahora un golpe de más es uno donde el SNES no sube nada), y los
"golpes dobles" del timbal los separa por la fuerza y los agudos, no por la nota `golpes`, que en los dos da 0,01. La nota
`octava` tampoco marcó el "pito de carro": el coro del SNES tiene la segunda armónica casi tan fuerte como la primera, y lo
que lo delata es `grave` (-9,7 dB); con el mismo coro corrido una octava entera sí lo marca (0,47). Las diferencias chicas
(título, 7,6 contra 7,3) no alcanzan para elegir: entre dos notas a menos de 0,5 decide el oído.

### Todas las canciones

Las que ya se repasaron dan la mejor nota (09/5 4,0, 0C/5 4,6, 06/7 5,5, 09/6 5,8, 06/6 6,5, 03/5 7,0, 36/5 7,3) y las que
faltan, la peor (media de las 41: 9,7): 1E/5 18,3, 33/5 16,9, 39/5 16,4, 30/6 14,7, 0F/5 13,4. Sirve para decidir el orden.

### El lazo de las muestras, el punto de lazo y el volumen

- **El lazo de una muestra** (`brr.py`, `SEGUIR`): el DSP sigue desempaquetando el lazo con los dos últimos valores del
  final; nosotros lo abríamos una vez y repetíamos esa vuelta. Medido en las 49 muestras con lazo: 48 se repiten igual o casi
  (la que más, -17 dB contra la muestra). Solo la de las entradas 17 y 18 de todos los conjuntos (un ruido, 64 muestras)
  sale distinta 92 vueltas seguidas, y es de los efectos, que se graban del DSP emulado y salían bien. **El viento 09 31, la
  lluvia 06 26/27 y el ambiente 2D 24 no tienen ese problema.** Con un estilo ahora se abre hasta que se repite de verdad;
  cambian dos canciones, 03/6 (menú de partidas) y 06/3; ninguna aprobada, y el sonido por defecto queda idéntico.
- **Notas en el punto de lazo** (`lazocheck.py CARPETA`): en 30 pistas con lazo, todas las notas y golpes del `.vgm` desde
  el punto de lazo están en lo que el `.xgc` repite, y el lazo mide lo mismo. Hay de 1 a 5 notas o golpes justo ahí en casi
  todas. No nos pasa.
- **El volumen del XGM2** sumado al SL: el juego no usa el volumen de la música ni los fundidos del XGM2 (solo `play`,
  `stop` y los PCM), así que no nos afecta. Si algún día se usa, hay que corregir antes esa suma en el driver.

## El banco de percusión (2027-01-01)

Norma del usuario: PCM solo para la percusión, y de un banco común. `tools/snd/banco.txt` tiene un golpe por tipo y
`tools/snd/banco.py` toca con él cada golpe del SNES: a su altura (rejilla de un semitono), a uno de tres a cinco niveles fijos
(el XGM2 no tiene volumen de PCM) y a 6650 Hz salvo los charles. Las copias no dependen de la canción: las pistas de una página
comparten las mismas. El canal toca un golpe a la vez: el nuevo corta al anterior. En una variante:

    0x0C 26 timbal_banco tipo=bateria banco=timbal pcm_db=-3.8 capa=0 perc=timbal
    banco=timbal:3      tres semitonos más aguda que la nota (otra muestra, afinada distinto)
    fondo=1             un ruido sostenido (viento): una vuelta detrás de otra mientras no suena un golpe

El inventario, por BRR idéntico: el mismo timbal está en diez pistas (09/5-6, 0C/5, 12/5, 15/5, 21/5, 30/5-6, 36/5, 48/5: 1975 golpes);
los demás golpes son de una o dos canciones. Cada muestra, sola contra el SNES (`general` de `oido.py`): lo de hoy, la muestra
propia y la del banco que mejor encaja:

| canción, muestra | hoy | propia | banco |
|---|---|---|---|
| 0C/5 26, 09/5 24, 36/5 31: timbal | | 3,0; 2,6; 5,0 | timbal 3,7; 2,8; 5,8 |
| 3C/5 30 | 9,8 | 7,0 | timbal +3: 7,0 |
| 0F/5 28 | 11,9 | 4,1 | timbal +12: 7,3 |
| 0F/5 26 (redoblante) | 29,4 | 4,0 | caja 4,5 |
| 18/5 24 | 17,6 | 3,4 | bombo 4,7 (nuestro bombo_b 7,6) |
| 27/5 y 45/5 25 (toms) | 13,3 | 5,5 | tom 6,7 |
| 2D/7-8 8 | 7,9 | 5,4 | timbal -5: 7,6 |
| 24/5 24, 36/5 34, 0F/5 31 (charles) | 7,3; 7,5; 23,1 | 4,4; 4,8; 14,4 | hihat 6,8; 6,0; 8,7 |
| 12/5 30 (9 ms) | 34,4 | 7,4 | tic 9,7 |
| no encajan: 0F/5 27, 2A/5 25, 30/6 27, los platos de 39/5 | 13,7; 10,1; 25,0; 10 y 17 | 4,6; 4,1; -; 6,4 | 12 o más: FM o muestra propia |

Ocupa, con todas las canciones que tienen variante: timbal 209 KB (45 copias), tom 36, bombo 14, hihat 8, caja 4, tic 1: **272 KB**;
cada página lleva solo lo de sus canciones. Más viento 33 y ráfaga 149 si se usan en la lluvia. La rejilla de dos
semitonos baja el timbal a 149 KB pero lo desafina (croma 0,96 → 0,61). Solo están elegidos el timbal y el viento en 09 y 0C; las
variantes de las canciones que faltan están escritas en `variantes_b.txt` sin elegir (las de 1B/5 26 y 3C/5 33, sin medir). Los platos siguen siendo los de cada canción: el del título
(`plato_b`, nuestro) está aprobado.

## El banco FM (2027-01-01)

`resint=M+M+..[,M+M+..][:CENTS]` arma un instrumento grabado con senos: cada canal FM (algoritmo 7) toca hasta cuatro armónicas de la
muestra, con su nivel medio; cuadro a cuadro, el TL de cada una sigue la intensidad de esa armónica en la grabación y la altura del canal
sigue la de la primera. Un coro o un conjunto ondula como el grabado, no como un seno quieto. Cuesta solo notas. `brillo=dB` sube lo agudo;
`calla=TL` corta donde el DAC de 9 bits ya no baja.

`senos.py sm.smc 0xCONJ/PISTA MUESTRA PARTIDA...` busca: parte de una variante (también `parche=`) o de `puras` (las armónicas más fuertes) y
cambia una cosa por vez mientras baje la nota de `oido.py`. Cuatro operadores por canal: más armónicas no siempre es mejor (06 25 con 16 en
cuatro canales, 6,4; con ocho en dos, 4,2), porque cada canal más suave queda más cerca del piso del DAC.

| familia | de dónde partir | oído solo (PCM / antes en FM / ahora) |
|---|---|---|
| coro de iglesia (06 25, 09 28/29) | `coro_fm`: `f0=421.0526 resint=2+4+3+1,6+10+12+5`; con un canal, `2+4+3+1` | 2,1 / 8,5 / 4,2 |
| voces graves, pad (09 30) | `pad_fm`: `resint=2+15+3+13`, un canal por nota | 5,0 / 6,5 / 5,5 |
| cuerdas, conjunto (09 27, 0C 25) | `conjunto_vivo` (`vivo=`) | ya en FM |
| trompas, metales (0C 24) | `cornos` (`vivo=`) | ya en FM |
| órgano (06 24) | `organo7` | ya en FM, aprobado |
| piano (36 24/25/27) | `piano`; grave y sostenido, `piano_velado` (`vivo=`) | ya en FM; `piano_velado`, pendiente de aprobar |

Para otra canción se copia la línea con su conjunto y muestra, se ajusta `f0=` y se corre `senos.py` desde ahí. El coro corto de 09/5 es lo
más flojo (solo, 5,1 en PCM y 8,2 en FM; en la canción la diferencia es 0,3).

## El piano atmosférico del prólogo (2027-01-01)

**PENDIENTE de la aprobación del usuario.** En el prólogo (`36/5`), a 5,47 y 14,40 s (y en la vuelta, 54,6 y 63,6 s), entran a la vez el
timbal (31) y el piano grave sostenido (25). El usuario los oyó juntos como "un bajo de cuerdas algo fuera de lugar", aunque el timbal solo
suena a timbal. Después oyó los dos pianos solos:

> "6_solo_piano_genesis.mp3 de genesis no suena a piano, suena bajo de cuerdas, debería ser un piano atmosférico sin sonido de ataque a la
> cuerda, aunque en Snes suena un poco a ataque de tecla se oye como un piano atmosférico y algo mas bajo de volumen (puede que en niveles
> estén igual, pero el ataque de cuerda que tenemos hace que suene muy penetrante, por eso a lo mejor lo siento mas duro) que lo que tenemos
> en genesis"

**Lo que pasaba.** Comparten 156 y 233 Hz y se funden. El piano del SNES crece después del golpe (su muestra sube en 0,2-0,4 s); `piano2`
entraba de golpe con su máximo, 8 dB más en 600-5000 Hz, y el timbal quedaba tapado. La parcial de 77 Hz, la más fuerte del SNES, le faltaba
entre 0,1 y 0,5 s (57 dB contra 68), y las de 467 y 623 Hz le sobraban: armónicas planas, como una cuerda frotada.

**Lo nuevo**, `piano_velado` (`variantes_b.txt`): algoritmo 5, tres portadores en las armónicas 1, 2 y 3 (en las notas de 38,7 Hz y en la de
77,4) que siguen cuadro a cuadro la intensidad de la misma armónica en la muestra del SNES (`vivo=`), y un modulador suave de MUL 8 que da lo
de 270 y 470 Hz. Sin DT (nada que bata) y con 116 Hz al nivel del SNES, para que no vuelva el "pownn". Un canal por nota: con dos no entra
(son tres voces, y el ostinato y el coro ocupan los otros dos de los cinco canales FM: el sexto es el PCM). Los parches salen de una búsqueda
que mide los dos golpes contra el SNES: la envolvente en nueve ventanas y diez bandas en cinco tramos.

El piano solo, golpe de 5,47 s (genrender, la escala de la canción aprobada):

| | SNES | `piano2` (antes) | `piano_velado` | `piano_senos` | `piano_hondo` |
|---|---|---|---|---|---|
| 0-50 ms (dB) | 67,2 | 72,1 | 66,9 | 67,1 | 67,0 |
| 100-150 / 150-300 ms | 70,2 / 71,0 | 69,6 / 68,1 | 69,9 / 70,6 | 70,5 / 71,1 | 69,3 / 69,6 |
| 0,5-1 / 1-2 / 2-3 s | 65,8 / 62,8 / 61,2 | 66,1 / 63,6 / 60,7 | 64,5 / 61,5 / 61,5 | 65,3 / 62,1 / 61,9 | 66,0 / 62,7 / 61,7 |
| 600-1500 Hz en los primeros 0,12 s | 52,1 | 60,0 | 52,4 | 49,1 | 38,1 |
| 1500-5000 Hz en los primeros 0,12 s | 31,5 | 39,5 | 37,8 | 38,1 | 34,0 |
| 58-97 Hz (la de 77), 0,1-0,5 s | 68,3 | 56,9 | 68,3 | 69,1 | 66,1 |
| timbal (`timbal_snes`) menos piano, 0-0,15 s, a 5,47 / 14,40 s | +2,4 / 0,0 | -3,1 / -3,2 | -1,0 / -0,8 | -1,3 / -1,1 | -0,9 / -0,8 |
| lo mismo, 0,15-0,5 s | -6,9 / -10,1 | -7,1 / -7,2 | -9,3 / -9,3 | -9,9 / -10,0 | -9,2 / -9,2 |
| `oido.py` solo (menos es mejor) | 0 | 10,1 | 7,2 | 9,6 | 10,8 |

En `piano_velado` lo que pasa de 600 Hz entra en unos 80 ms (38, 46, 51, 54 dB cada 20 ms; el SNES y `piano2` lo dan entero en los primeros 20):
todavía menos tecla que el SNES, que es lo que pidió. `piano_senos` (cuatro senos puros) es más limpio; `piano_hondo` (cuatro senos quietos
con ataque lento) no tiene casi nada sobre 600 Hz. La canción entera: oído 7,0 a 6,7, croma 0,810 a 0,820, envolvente 0,766 a 0,772; el VGM
crece 5 KB (sin comprimir). Lo que no llega: el timbal de los dos golpes sigue 3 dB más suave que el del SNES, que suma dos voces (no se
tocó: es el aprobado); lo de 1500-5000 Hz sobra 6 dB (se supone que es el ruido del DAC de 9 bits); hay menos 310, 623 y 858 Hz que en el SNES (un canal no da más).

**Los otros pianos.** La 24 (el ostinato) y la 27 (los acordes) tienen el mismo ataque brillante, las dos aprobadas: la 24, +2,2 dB en los
primeros 30 ms y +5,5 dB en 180-350 Hz; la 27, +8,4 dB en los primeros 30 ms y +6 dB en 600-1500 Hz. Con `piano_suave` quedan en +0,2 y +1,1 dB.
No están elegidas. En `oido.py` la 27 mejora un poco (10,0 a 9,7) y la 24 no (7,1 a 7,4).

**El timbal del banco.** `timbal_banco` daba los redobles de 7 a 29 cents graves (la rejilla de un semitono corrida 40 cents; los del prólogo
caen en 59-69) y algunos niveles fuertes. `timbal_banco2` usa otra línea del banco, `timbal2`: la misma muestra, con `afina=64/47` (dos alturas
por semitono: cada golpe va a la más cercana) y `db=-6/-7.5/-12` (los niveles uno por uno). Quedan a 5 cents como mucho, y los redobles en
-0,2 dB de mediana (error medio 1,7; antes +0,8 y 2,1); los golpes de 5,47 y 14,40 s, al nivel de antes. La canción: croma 0,775 a 0,813, envolvente
0,727 a 0,776. Ocupa 57 KB contra 54,75: **2,25 KB más** (el aprobado, 247). `timbal` no cambia: 09/5, 09/6 y 0C/5 dan los mismos
bytes. Si una página llevara el prólogo y otra canción con `timbal`, no compartirían copias. No está elegido: sigue `timbal_snes`.

## Los efectos mudos (2027-01-01)

La partida entera del TAS pide 20 efectos que no estaban en los datos (65 pares efecto/conjunto, 825 pedidos): `md_snd.c` no los
encontraba y callaba. Pasaba con cualquier sonido. `sndmap.py` decide qué efectos lleva cada conjunto siguiendo el decomp, y no veía
a quien los pide:

1. **Los gritos de daño** (`EnemyDef.hurt_sfx`): `sfxscan.py` leía el campo `+0x0C` (el banco); es `+0x0E`. Ninguno salía de ahí.
2. **Los PLM que crean los bloques del nivel** (romper, pisar): la sala no los nombra. Ahora se leen los bloques y el BTS de cada sala
   y las tablas de `$94`, como el motor; también los bloques que pone un PLM (las barreras).
3. **Constantes con nombre y tablas de punteros** (`addr_kXxx`, `off_XXXXXX`, tablas del decomp fuera de las funciones).
4. **Las listas que siguen después de dormirse** (`PlmInstr_Sleep`, el huevo del Torizo dorado).
5. **Las funciones sin dirección en su línea**: su cuerpo se sumaba al de la anterior.
6. **Los colores y los tiles animados de la sala** (`$8D`, `$87`), que también piden efectos.

| efecto | qué es | dónde (salas del TAS) | pedidos | bytes |
|---|---|---|---|---|
| 2/06 | el bloque que cede al pisarlo, y el que vuelve | todo Zebes (D7E4, 965B, B457) | 139 | 1600 |
| 2/0A | un bloque que se rompe | todo Zebes (D8C5, ACF0, 9FBA) | 353 | 768 |
| 2/15 | la sala de Shaktool (PLM `$84:B8EB`) | D408 | 1 | 0: **mudo también en el SNES** |
| 2/18 | el latido de los pasillos rojos (colores animados, `$8D:F04F`) | Brinstar rojo (A253, A322, A4DA), la entrada a Tourian (A5ED) | 40 | 4608 |
| 2/19 | el alma que sale de cada estatua de Tourian | A66A | 4 | 23040 |
| 2/1F | Fune escupe fuego | Norfair (B6EE, AF14) | 11 | 1856 |
| 2/20 | daño: moscas y luciérnagas | 9879, AB8F, A815 | 19 | 4736 |
| 2/21 | daño: Metaree, Skree, piratas | 96BA, B62B, 92FD | 26 | 4736 |
| 2/22 | daño: los bichos de las tuberías (y el huevo del Torizo dorado) | B07A, A0A4, AF72 | 29 | 1600 |
| 2/23 | daño: los Zoomer, Sidehopper, el ojo | A7DE, 92FD, 990D | 62 | 1600 |
| 2/36 | daño: Rio, el caballito de lava | 9CB3, A788 | 18 | 2112 |
| 2/3E | daño: Ripper, Gripper, Yapping Maw | CA52 | 13 | 1408 |
| 2/47 | daño: Waver | 9BC8, 990D | 9 | 1664 |
| 2/49 | daño: el cangrejo y el pez de Maridia | CFC9, D1A3 | 15 | 3840 |
| 2/55 | daño: Beetom | 9FE5, A4B1 | 10 | 2240 |
| 2/58 | el Mochtroid | D913, D72A | 5 | 5312 |
| 2/5D | el salto del Sidehopper | 9E52, 9BC8 | 37 | 2368 |
| 2/5F | daño: el caballito que camina, el Sidehopper grande, el Rio de abajo | D95E, AB07 | 23 | 1856 |
| 2/69 | daño: Shaktool | D8C5 | 10 | 1408 |
| 3/1B | la muerte de Draygon | DA60 | 1 | 33856 / 20416 |

Con el N-SPC, quitando solo ese pedido del registro, los 19 suenan en el momento en que el TAS los pide y 2/15 no cambia nada. El
decomp pide además otros que el TAS no toca y que tampoco estaban (2/1A, 2/26, 2/31, 2/4A, 2/4C, 2/51, 2/61, 2/6C, 2/7C...): también
entraron. Leyendo el decomp no queda ninguno con sonido fuera; 3/34 y 3/54 aparecen en el recuento, pero son datos de dibujo y un
contador, no pedidos.

**Qué conjunto suena en cada sala** también se ajustó, para no gastar: la música pasa por las puertas en su sentido (las salas de la
huida no la reciben de Crateria), los ascensores cambian la pista y las tres fases de la partida (dormida, despierta, la huida) no se
mezclan. Un enemigo al que no se le puede hacer daño no lleva su grito (los ascensores tienen uno).

**Comprobado**
- `espacio.py`: las 41 pistas iguales y los 2689 pares efecto/conjunto de antes iguales; cambia uno, 2/6E con el conjunto 45 (un grito de
  Mother Brain), que antes sonaba con la grabación de otro conjunto y ahora con la suya. 160 pares nuevos. El sonido anterior: 40 pistas y
  2657 pares iguales, el mismo cambio, 192 nuevos.
- El TAS entero en la Genesis (traza de `libs[]`): de 820 pedidos sin sonar a 33 con el B3 y 6 con el sonido anterior, sin contar los que
  piden silencio. De la biblioteca 2 queda solo 2/15. Los demás son de la biblioteca 1 (disparos) cortados en el mismo cuadro.
- Esos 32 de la biblioteca 1 (antes 24): con una pista que toca percusión por el canal 1, el disparo usa el canal libre de otra
  biblioteca, y si esta pide algo en el mismo cuadro se lo quita (`sfx_ch`). Pasa un poco más porque ahora hay más efectos.
- Ninguno de los nuevos usa el canal PCM 1, el de la percusión de la música: son de las bibliotecas 2 y 3.
- La partida termina igual: los créditos empiezan en el cuadro 264 981 de la consola (264 586 con el sonido anterior sin los
  efectos): 395 cuadros perdidos más en 73 minutos, un 0,15 %. De ellos, unos 240 son de tocar los efectos nuevos.

## El sonido por defecto es el B3 (2027-01-01)

`make snd`, `make data` y `make full` sin variables arman el B3 con la elección aprobada: lo mismo que `MM_SND_ESTILO=b
MM_SND_VARIANTE=eleccion`. El de antes, la conversión literal con `instrumentos.txt`: `make snd MM_SND_ESTILO=anterior` (también valen
`hoy` y `0`). `MM_SND_ESTILO=b` sin variante sigue siendo el estilo B de base. Donde este documento dice "el sonido por defecto"
antes de esta fecha, es el anterior.

Regresión con el B3: intro 1 distinto (2142, la línea 9-10 del fundido, un cuadro); Ceres y Zebes 40 (37 con el sonido anterior), en los
mismos momentos: el aviso de la huida (5101-5305, el color un cuadro antes o después) y el borde derecho del círculo de la explosión
(9998-10073), que sale algo dentado según los ciclos que quita el Z80 (docs/54). Es cadencia; la referencia no se rehizo,
para no dar por bueno ese borde.

## El mando y el Z80 (2026-12-29, rama `claude/mando-z80`)

**Revertido el mismo día** (ver "Los chasquidos de la MiSTer", abajo): la bandera de DMA dejaba al Z80 esperando
varios cuadros en las cargas de sala y eso suena. La rama vuelve a `JOY_update` y a `md_snd_frames` en 0 en la partida,
como main. Lo que sigue queda como registro de lo que se probó y se midió.

Idea tomada de otro port (ChronoTriggerGenesis: lee el mando dentro de la ventana en que el XGM2 no usa el bus; solo
la idea, no el código). `md_main.c` llamaba a `JOY_update()` en cada cuadro y el SGDK del proyecto tiene
`HALT_Z80_ON_IO 1` (`third_party/SGDK/inc/config.h`): `joy.c` le pide el bus al Z80 (`Z80_getAndRequestBus`) en cada
lectura del mando. En SGDK esa opción solo la usa `joy.c` (las lecturas de los mandos, el ratón, las pistolas y el
multitap); el resto de la E/S no para el Z80. Con el Z80 parado el XGM2 no toca muestras: el PCM (las voces, los
efectos y el ambiente de Ceres) suena más lento y con un hueco en cada cuadro.

### Cómo se mide (`tools/perf/z80.sh`, `tools/perf/z80.py`)

- `z80.sh etiqueta intro|ceres`: la ROM de prueba de `regress.sh` con `EXPFL=-DMD_Z80MEAS` y
  `LDFL="-Wl,--wrap=Z80_requestBus -Wl,--wrap=Z80_getAndRequestBus -Wl,--wrap=JOY_update"` (variable nueva del
  Makefile: opciones de más para el enlace). `md_snd.c` cuenta en `md_z80_halts` las veces que el 68000 le pide el
  bus al Z80 estando libre: todas, las que pasan dentro de `JOY_update` y las de `md_snd_protect`. La ROM normal no
  tiene nada de esto.
- retrorun tiene un comando nuevo, `ztrace archivo`: en cada cuadro guarda los 8 KB de la RAM del Z80 (Genesis Plus
  GX no la da como memoria del núcleo; se saca del estado guardado, después de la cabecera de 16 bytes y la RAM del
  68000). Hay que compilarlo de `tools/emu_harness/retrorun.c` (`tools/setup/setup_tools.sh`) y pasarlo en
  `RETRORUN`. De ahí, las variables de depuración del XGM2: `PLAYED_SAMPLES` (0x159, muestras PCM tocadas en el último
  cuadro del Z80) y `FRAME_COUNT` (0x15A).
- `z80.py prefijo [desde-hasta ...]`: por tramos de cuadros del motor, paradas por cuadro, muestras por cuadro y
  cuadros perdidos (cuadros de la consola que repiten el cuadro del motor que se ve).

### Lo medido antes

| | paradas del Z80 por cuadro | del mando | muestras PCM por cuadro |
|---|---|---|---|
| intro | 1,04 | 0,99 | 221,66 |
| Ceres hasta 7000 / huida (7000-9900) / Zebes | 1,03 / 1,01 / 0,97 | 1,00 / 1,00 / 0,95 | 221,66 / 221,70 / 221,89 |

Sin leer el mando (una prueba que solo saca `JOY_update`), la intro toca 222,16-222,33 muestras por cuadro en los
mismos tramos en que con el mando toca 221,58-221,79: **la parada del mando le quita 0,55 muestras por cuadro, unas
33 por segundo** (como las 31-40 medidas en el otro port), unos 41 µs de Z80 parado en cada cuadro. El PCM sonaba
un 0,25 % más lento (0,04 semitonos) y con un hueco de media muestra en cada cuadro.

**Hallazgo:** las paradas de `md_snd_protect` dan 0. `md_snd_frames` (la bandera "el XGM2 está cargado" que mira el
vblank) está en la `.bss` de la partida y `reset_game_vars` la pone a cero al empezar cada partida: en el juego el
vblank **no** avisaba al XGM2 de sus DMA (lo que dice "En la Genesis", arriba, no pasaba). Medido en la ROM de la
intro: `md_snd_frames` = 0 en el cuadro 2000.

### El arreglo

- **`md_snd_frames` vuelve a 1** en `md_snd_reset` (al empezar la partida): el vblank vuelve a poner la bandera
  `XGM2_IN_DMA` del XGM2 durante sus DMA. Sin ella, el Z80 lee la ROM en medio de la DMA (en el hardware, DMA y
  muestras corruptas).
- **La bandera, antes del vblank** (`md_snd_early`, `md_engine.c`). El XGM2 la mira una sola vez por cuadro, en su
  interrupción del vblank (`waitDMA`), y antes de ese punto solo usa su RAM y el YM. Si el 68000 la pone ya empezado
  el vblank, ese cuadro el Z80 no espera. Se pone al publicar el cuadro (`md_publish`) o al terminar `pipe_wait` con
  el cuadro todavía publicado, solo entre la línea 160 (`SND_EARLY`) y la 0xDD: antes, el Z80 puede estar todavía en
  el principio de su cuadro anterior, se queda esperando hasta el vblank y pierde una interrupción (medido: 31-57
  vblanks sin cuadro del Z80 en la intro); en las dos últimas líneas o ya en el vblank, puede haber pasado su espera.
  `md_snd_prot` recuerda cómo está la bandera (no se pone dos veces).
- **El mando, al final del vblank** (`md_pad_read`, `md_engine.c`; `NT_LATE`, `Os`, las cuatro fases de TH en
  ensamblador como `joy.c`: en C costaba 1,1 líneas de vblank y 2 cuadros perdidos más en la intro). Si el vblank
  empezó con la bandera puesta y nadie la soltó (`md_pad_safe`; `md_snd_protect(0)` la borra), el Z80 está en su
  espera de la DMA y no usa el bus: se lee sin pararlo. Si no (cuadro publicado con el vblank empezado, o una carga de
  Zebes que soltó la bandera), se lee como SGDK, con el Z80 parado. Es el protocolo de `read6Btn`, que también sirve
  para el de 3 botones, y deja en `md_pad` el formato de SGDK (tipo << 12 | botones). Una sola lectura por vblank (el
  mando de 6 botones cuenta los pulsos de TH y vuelve a empezar 1,5 ms después del último).
- **`md_main.c`**: `read_joy` usa `md_pad` y el bucle ya no llama a `JOY_update` (el título y el menú, fuera de la
  partida, siguen con SGDK). Al empezar la partida `md_pad` toma lo último que leyó SGDK. La entrada de prueba
  (`test_input.s`, el TAS, `test_poke_ip`) no cambia: va antes que el mando. **`EXPFL=-DMD_PAD_SGDK`** vuelve a
  `JOY_update`.
- **Lo que se pierde:** la lógica del cuadro siguiente casi siempre empieza antes del vblank (`pipe_wait` corta en la
  línea 184), así que `md_pad` es el del vblank anterior (`z80.py`: "mando del vblank anterior", 99 % de los cuadros):
  en el hardware, unas 200 líneas (13 ms) más viejo que lo que leía `JOY_update`. En el emulador no se nota (GPGX
  cambia la entrada una vez por cuadro). Si se nota en la MiSTer, `MD_PAD_SGDK`.

### Lo medido después (Genesis Plus GX)

| | paradas del Z80 por cuadro | del mando | muestras PCM por cuadro | vblanks sin cuadro del Z80 | cuadros perdidos |
|---|---|---|---|---|---|
| intro, antes | 1,04 | 0,99 | 221,655 (13282 Hz) | 0 | 63 |
| intro, después | 2,06 | 0,04 | 222,339 (13323 Hz) | 6 | 63 |
| Ceres hasta 7000, antes / después | 1,03 / 2,49 | 1,00 / 0,47 | 221,66 / 222,36 | 2 / 2 | 37 / 36 |
| huida (7000-9900), antes / después | 1,01 / 2,62 | 1,00 / 0,61 | 221,70 / 222,34 | 0 / 4 | 9 / 9 |
| Zebes (9900-), antes / después | 0,97 / 2,00 | 0,95 / 0,09 | 221,89 / 222,42 | 1 / 1 | 21 / 22 |

(Muestras: solo los cuadros del Z80 de un vblank; `PLAYED_SAMPLES` es de 8 bits. Sin `JOY_update` y sin nada más, la
prueba de antes daba 222,21 / 222,28 / 222,30 / 222,40: lo de después está a la par.)

- Las paradas suben porque ahora `md_snd_protect` sí avisa al XGM2 (pone y suelta la bandera: 2 por cuadro, unos
  pocos µs cada una, el bus se pide solo para escribir un byte). Las del mando bajan de 1 a 0,04 en la intro y a
  0,5-0,6 en Ceres (los cuadros que se publican ya empezado el vblank).
- **El PCM ya no pierde muestras**: 222,3 por cuadro, como sin mando (13323 Hz contra 13282). Cuadros del Z80 de
  menos de 215 muestras: 30 → 1 en la intro. Y el XGM2 espera la DMA en 4190 de 8300 vblanks de la intro y 7518 de
  10200 en Ceres (antes, en ninguno: `DMA_WAIT_TIME`, 0x1FC).
- Los "vblanks sin cuadro del Z80" (el Z80 se perdió la interrupción) pasan de 0-2 a 1-6 en todo el recorrido.
- **Cuadros perdidos** (`regress.sh`, contados en las filas): intro 62 → 62; Ceres 37 / 8 / 21 → 36 / 8 / 21; Zebes
  39 / 8 / 21 → 38 / 8 / 21. En el TAS entero (`gen_cmp.py run`, 240000 cuadros, cuadros de la consola en que el
  motor no avanzó): 49252 → 49682 (+0,9 %). La lectura del mando no es: el arreglo de `md_snd_frames` solo, con
  `JOY_update`, da 49647; la ROM nueva sin leer el mando, 48989. Lo que cuesta es que el vblank vuelva a proteger sus
  DMA (que estaba roto): el Z80 ya no lee la ROM mientras el 68000 está parado por la DMA, sino después, cuando el
  68000 hace la lógica.
- **Mando** (ROM de prueba con `kTestInputLen` 1 y una secuencia de botones de retrorun, `RR_PAD` 6 y 3): los
  botones que ve el motor, `samus_x_pos` y la pose, cuadro a cuadro, iguales a los de antes en los 2065 cuadros con
  el de 6 botones; con el de 3, 2064 de 2065 (en uno, x 152 contra 154: la carrera arranca un cuadro distinto).
  El TAS: 114 entradas distintas contra hl, como antes.
- **`regress.sh`**: intro, 0 distintos. Ceres y Zebes, 51 distintos (antes 33): además de los de siempre (5297-5305,
  9998-10074), 5059-5062 y 5071-5077 (la pelea con Ridley: los tiles de Samus a medio escribir en algún cuadro; la
  referencia ya los tiene a medio escribir en 5073-5077, es una carrera del vblank que ya estaba y que el arreglo de
  la protección corre de sitio), 5357 (diez filas del texto de la cuenta atrás, el cuadro siguiente igual) y 10308
  (el último, el recorrido acaba un cuadro antes). Hay que mirarlos y, si se aceptan, rehacer la referencia.

### Pendiente

- Probarlo en la MiSTer y en una consola: el retraso de 13 ms del mando y que no haya ruidos con el Z80 sin parar.
- El título y el menú siguen con `JOY_update` y `SYS_doVBlankProcess` de SGDK (el Z80 parado al leer el mando).
- Ceres para el Z80 al leer el mando en la mitad de los cuadros (los publicados con el vblank empezado).
- La carrera de los tiles de Samus en la pelea con Ridley (5059-5077), que ya estaba.

## Los chasquidos de la MiSTer y la nota del final del diario (2026-12-29, rama `claude/mando-z80`)

Lo que oyó Edwin en la MiSTer con la ROM de la rama (`5425385`): un chasquido al subir por el primer ascensor y antes
de que el segundo ojo abra su haz, y la última nota del diario de la intro que seguía sonando suave.

### Los chasquidos: la bandera de DMA (nuevos de la rama)

Se grabó el TAS (`gen_cmp.py build`, 45000 cuadros, `RR_WAV` y `ztrace` de la RAM del Z80) con tres ROM: la rama, la
rama con `MD_PAD_SGDK` (la bandera sí, el mando de SGDK) y la rama como main (`MD_PAD_SGDK` y `md_snd_frames` en 0).

| | vblanks sin cuadro del Z80 | tramos de 3 o más | esperas de la DMA de 100 muestras o más |
|---|---|---|---|
| rama (`5425385`) | 645 | 115 (hasta 14 vblanks seguidos) | 173 |
| rama con `MD_PAD_SGDK` | 666 | 117 (hasta 14) | 175 |
| como main / ahora | 17 | 0 (ninguno de más de 1) | 0 |

- Lo causa `md_snd_frames = 1`, no la lectura del mando (con `MD_PAD_SGDK` pasa igual). Con la bandera puesta el XGM2
  espera en `waitDMA` (su interrupción del vblank), y las cargas de `md_zebes.c` la tienen puesta mientras
  descomprimen y suben tiles: el Z80 no sale de la espera en varios cuadros (las puertas, el ascensor).
- En `waitDMA` el XGM2 sigue sacando muestras de su búfer de 256 (4 segmentos de 64, unos 19 ms) pero no lo llena: el
  lector da la vuelta, repite lo viejo y pasa por el segmento que la mezcla dejó a medias. La RAM del Z80 muestra ahí
  40-64 bytes 0x00 (el DAC al mínimo): en la grabación, pulsos de -8000 de 2,5 ms, uno por vuelta. En el TAS, al
  salir de la sala de la bola en el ascensor (cuadro 12641-12643 de la consola): dos pulsos; como main, ninguno. Las
  otras esperas largas repiten 19 ms del sonido de antes (un zumbido corto). El caso del ojo no cae en el recorrido
  del TAS (en la sala del ojo no hay esperas); es el mismo mecanismo en la puerta o la carga anterior.
- **Arreglo:** se revierte `5425385` (la bandera vuelve a no ponerse en la partida y el mando se lee con `JOY_update`).
  Lo que se ganaba con el mando (0,25 % de muestras PCM) no se oye.

### La nota del diario: el PSG que no se calla (estaba en main)

- El SNES (`CinematicFunction_Intro_Func15b` $8B:B207) pide la pista 0 al terminar la última página: el N-SPC suelta
  todas las voces y queda el eco, unos 20 cuadros (grabado con `snesref.py`: 1509 → 750 → 12 de RMS en 9460-9480).
- La Genesis pide lo mismo en el mismo cuadro (`music_play(0)` → `XGM2_stop`). La pista $36/5 (`mksnd.py`) no termina:
  da la vuelta (lazo 1410-6498); en el cuadro del pedido va por el 1718, con tres voces FM y el **tono 0 del PSG a
  atenuación 14 (suave)**. El XGM2 calla el FM (SL/RR al máximo y key off; el YM2612 está en el bus del Z80) y pide
  callar el PSG, que escribe en su interrupción **después de `waitDMA`**: el PSG está en el VDP, en el bus del 68000.
  Sin la bandera de DMA (main), esa escritura cae durante las DMA del vblank del 68000. Genesis Plus GX no lo
  modela (con el núcleo MAME y con Nuked se calla en 1 cuadro), el hardware sí puede perderla.
- Prueba en el emulador: con la ROM de la intro y `PSG_mute` del XGM2 anulado (un `RET` en la ROM, como si la
  escritura se perdiera), después del pedido queda un tono de RMS 82 hasta el vuelo a Ceres (330 cuadros, 5,5 s): lo
  que se oía. Con el arreglo, el mismo caso se calla en 3 cuadros (RMS 19 → 1 → 0, como la ROM normal).
- **Arreglo** (`md_snd.c`): `music_silence` cuenta 3 cuadros (`psg_quiet`, un byte) y `md_snd_frame` calla los
  cuatro canales del PSG desde el 68000 (`psg_off`, `NT_LATE`, `Os`): para entonces el Z80 ya tomó el pedido y no
  toca más el PSG, y el 68000 escribe fuera de las DMA. Si antes empieza otra pista (`XGM2_play`) no se hace: la
  pista nueva escribe su PSG. Vale para todos los silencios (pista 0, cambios de conjunto, al empezar la partida).
- El resto de la música sigue escribiendo el PSG en la interrupción del Z80, durante las DMA del vblank: en el
  hardware alguna nota del PSG puede perderse a media pista (se corrige con la nota siguiente). Para eso haría falta la
  bandera de DMA solo durante la DMA de cada vblank, nunca varios cuadros (pendiente).

### Regresión

`regress.sh`: intro 0 distintos. Ceres y Zebes: con el revertido solo, 33 (los de main, idénticos fila a fila a la
corrida de antes de la rama); con el PSG, 34: 5297 ya no difiere y difieren 5101 (la pelea con Ridley: los tiles de
Samus a medio escribir, la carrera del vblank de 5059-5077) y 5357 (el texto de la cuenta atrás, ya visto en la
rama): `md_snd_frame` corre tres cuadros más después de cada silencio y mueve unas líneas esas carreras que ya
estaban. El cuadro siguiente a cada uno, igual.

### Pendiente

- En la MiSTer: que ya no haya chasquidos en el ascensor ni en el ojo, y que el diario termine sin la nota.
- La bandera de DMA bien puesta (solo la DMA de cada vblank) para que el PSG de la música no pierda escrituras.

**Prólogo aprobado (2026-12-31).** El usuario aprueba el prólogo como suena en `prologo_3_nueva_piano2` (entrega TIMBAL2): `0x36 31 timbal_snes` y `0x36 25 piano2`, con piano 24/27 y coro 36. `timbal_pcm` en toda la canción se probó y se descartó (redobles algo más lejos del SNES).

**Título aprobado (2026-12-31).** El usuario aprueba `titulo_3_nueva_organo_bajo`: la elección del repaso con `0x03 24 b_env_d_bajo` (el acorde 0,5 dB más suave que `b_env_d`).

**Ceres aprobado (2026-12-31).** El usuario aprueba todas las canciones de Ceres como suenan en `2_nueva` (entrega CERES): `0x2D 24 ambiente_snes`, `0x24 25 bajo_b`, `0x24 26 b_env_s`, `0x24 27 media_s`, `0x24 28 b_env_c`, con los niveles de la elección y la huida 0,9 dB más suave. El acompañamiento bajo y `trompa`/`ruido_snes` quedan como alternativas sin usar.

**Crateria antes de despertar: llegada y Landing Site despierto aprobados (2026-12-31).** El usuario aprueba `$06/5` (la llegada y las cuevas) y `$06/6` (Landing Site despierto) como suenan en `2_nueva` (entrega CRATERIA): la lluvia 26/27 `lluvia_snes` por el canal PCM (`pcm_mezcla`), el piano 24 y el coro 25 de B3 (`tipo=auto`), con los niveles de la elección.

**Brinstar azul dormido rechazado (2026-12-31).** `$06/7` (la sala de la Morph Ball) como sonaba en `2_nueva` (entrega CRATERIA), en palabras del usuario: "en snes suena como las voces de un órgano en grave, pero en genesis quedó un sonido distorsionado y en el segundo 8 y algo que entra la voz de órgano atmosférica, en genesis quedó como un pito de un carro". Ver "Brinstar dormido, segundo intento".

**Brinstar azul dormido aprobado (2027-01-01).** El usuario aprueba la 06/7 como suena en `juego/2_nueva.mp3` (entrega BRINSTAR_DORMIDO_3): `0x06 25 coro_snes` (el coro del SNES en PCM, con página propia) y `0x06 24 organo7`. Con esto queda aprobada toda la música de Crateria antes de despertar. Falta comprobar en el juego la vuelta de la 06/7 a la 06/5 (el cambio de página de regreso).

**Crateria despierta aprobada (2027-01-01).** El usuario da por buenas `$09/5` (cuevas), `$09/6` (estatuas) y `$0C/5` (superficie) como suenan en `2_fm` (entrega ESPACIO): coros y voces en FM, timbal y viento del banco común. Sus palabras: "Mucho mejor trabajo en fm, los timbales ahora sí suenan como timbales". Las alternativas de `eleccion_b_fm.txt` (06/7, 36/5 y la lluvia) siguen sin decidir.

**Brinstar azul dormido, el coro en FM, aprobado (2027-01-01).** El usuario: "lo importante es que las demás de esta pasada están aprobadas con fm". La elección de `0x06 25` pasa de `coro_snes` (PCM, página propia) a `coro_fm`; con esto `$06/7`, `$09/5`, `$09/6` y `$0C/5` quedan aprobadas con todo lo tonal en FM. Falta el prólogo (`$36/5`): el piano grave 25 y el timbal del banco, en repaso. La lluvia sigue con `lluvia_snes`: la del banco no es FM y no se decidió.

**El prólogo con el piano nuevo (2027-01-01).** El usuario, de `cancion/2_nueva` (`piano_velado` + `timbal_snes`): "2_nueva.mp3 quedó mucho mejor". Queda esa elección. `timbal_banco2` sigue de alternativa (190 KB menos): falta que diga si la prefiere.

**El timbal del prólogo, aprobado (2027-01-01).** El usuario: "usar timbal común". `0x36 31` pasa de `timbal_snes` a `timbal_banco2`; `$36/5` queda aprobada con `piano_velado` y el banco (57 KB de PCM en vez de 247).

### Dónde vamos (2027-01-01)

Para retomar sin el historial del chat. Todo lo aprobado está en `tools/snd/eleccion_b.txt` (+ `variantes_b.txt`, `banco.txt`); la ROM se arma con `make snd` (o `make full`), con la ROM del SNES de cada uno.

- **Aprobadas:** `$03/5` título, `$36/5` prólogo (`piano_velado`, `timbal_banco2`), Ceres (`$2D`, `$24`), `$06/5`, `$06/6`, `$06/7` (`coro_fm`), `$09/5`, `$09/6`, `$0C/5`.
- **Hecho:** los efectos mudos ("Los efectos mudos") y la ROM con todo junto.
- **Después, pedido por el usuario:** (1) volumen por golpe PCM en el XGM2, idea de MDSDRV (https://github.com/superctr/MDSDRV, zlib; `src/mdssub.z80`, una tabla de 256 bytes por nivel): primero ver si caben los ciclos y la RAM del Z80; (2) un instrumento de prueba en el canal FM 3 especial (el XGM2 lo permite, `mksnd.py` no lo usa), comparado con `piano_velado`.
- **Canciones que faltan (19):** se empieza por las peores en `oido.py`: `$1E/5`, `$33/5`, `$39/5`, `$30/6`, `$0F/5`.
- **Sin decidir:** la lluvia del banco (77 KB menos); `piano_suave` para `$36` 24 y 27.
- B3 es el sonido por defecto desde el 2027-01-01 ("El sonido por defecto es el B3"); el usuario pidió pasar a `main` lo aprobado hasta hoy.
