# MegaMetroid

Metroid 3 (Super Metroid) para Sega Genesis/MegaDrive. El código del juego está reescrito a mano para el 68000 a partir del
decomp de snesrev (`sm/`), no incluye código fuente propietario ni código fuente sujeto a derechos de autor; todo lo que 
viene de la ROM se convierte desde **un dump propio del cartucho**: este repositorio no contiene nada de la first-party 
(ni la ROM, ni datos extraídos, ni ROM compiladas).

En Genesis/Megadrive el tamaño del juego portado es mayor a la ROM de SNES porque muchos de los datos están crudos, 
la consola solo tiene 64 KB de RAM, no pude descomprimir niveles enteros de golpe, por ello se usó el mapeador SSF2

Estado (2026-11-19): el juego entero está portado, de la intro al final: Ceres, todo Zebes (salas, enemigos, efectos y
sonido), todos los jefes, la huida, el final con los créditos, la muerte de Samus y las partidas guardadas. Falta
jugarlo de principio a fin para encontrar lo que se escapó, algunos detalles de imagen y la traducción. Lo que anda, lo
que falta y el plan, más abajo ([Estado del port](#estado-del-port)). Detalle técnico: [docs/46](docs/46_ESTADO_Y_CONTINUACION.md). Índice de la
documentación: [docs/README.md](docs/README.md).

## Requisitos

- Linux (Debian/Ubuntu probado) o Windows con WSL (Ubuntu), con lo esencial instalado y actualizado

- Un volcado de tu propio cartucho de **Super Metroid (Japón / EE. UU.)**, 3 MB, sin cabecera de copiadora (la quita `check_rom.py`):
  SHA-1 `da957f0d63d14cb441d215462904c4fa8519c613`, MD5 `21f3e98df4780ee1c667b84e57d88675`.

## Compilar la ROM de la Genesis

En Linux, o en Windows con WSL (Ubuntu). La primera vez tarda un rato (las herramientas, las grabaciones del SNES y
`make full`, hasta 30 minutos) y usa ~5 GB de disco; todo queda dentro de la carpeta del proyecto.

1. Instalar lo necesario (una vez), en consola:
   
       sudo apt update && sudo apt install git build-essential g++ zlib1g-dev gcc-m68k-linux-gnu python3 python3-numpy python3-pil util-linux default-jre-headless ffmpeg

   (Java lo usan rescomp, lz4w y xgm2tool de SGDK; g++ y zlib1g-dev, el snes9x del TAS.)
   
2. Bajar el proyecto y entrar en la carpeta:

       git clone https://github.com/K470r/Megametroid
       cd Megametroid

   No cierres la consola, todos los comandos se deben ejecutar desde `/Megametroid`

3. Bajar y compilar las herramientas (decomp, SGDK, emuladores):

       sh tools/setup/setup_tools.sh

4. Comprobar el volcado de tu propio cartucho de super metroid:
   Se necesita que la rom dumpeada esté renombrada a `sm.smc` y debe estar dentro de la carpteta `Megametroid/sm`
   En consola se verifica con:

       python3 tools/check_rom.py

5. Extraer y grabar desde tu ROM lo que se necesita (~4 GB en `work/`):
   En consola:

       sh tools/inputs/make_inputs.sh

   El comando anterior deja en `work/inputs/` las grabaciones del SNES (`ref_full.bin`, `ref_intro0.bin`...), el SNES de referencia
   (`hlref`) y `env.sh`; en `res/snes_ref/` las capturas (salas, cinemáticas, título, menú y el final). No hay que
   borrar nada de eso: `make full` lo usa.

6. Compilar la ROM (~30 minutos):
    En consola:

       . work/inputs/env.sh && make full

   Deja la ROM jugable en `out/` (ver abajo).

   Si quieres además la ROM del TAS (juega sola la partida desde Ceres hasta los créditos, en cualquier emulador de
   Genesis o en MiSTer), en vez del comando anterior (~35 minutos):

       sh tools/tas/todo.sh

   Deja la ROM jugable en `out/` como `make full` (y una copia en `work/tas/megametroid.bin`) y la ROM del TAS en
   `work/tas/megametroid_tas.bin`.

La ROM jugable queda en **`Megametroid/out/`** con su versión en el nombre, por ejemplo **`out/Megametroid_beta_062.bin`**
(12,5 MB de los 16 que permite el mapeador SSF2), y también como `out/rom.bin` (la misma, la que usan las pruebas). Se
carga en MiSTer, en la Mega EverDrive o en un emulador con SSF2 (Genesis Plus GX, BlastEm). Sale igual byte a byte para
cualquiera que use la misma ROM (ver [docs/45](docs/45_REPRODUCIBLE.md)): con `md5sum out/rom.bin` se puede comparar con
la de otro.

**La versión** es el número del último cambio que entró a `main` (su pull request en GitHub): cada vez que se pasa algo a
`main`, la ROM que compiles después lleva el número siguiente. Las ROM de versiones anteriores se quedan en `out/`. Si
compilas una rama de trabajo que todavía no está en `main`, el nombre lleva `_dev` (por ejemplo
`Megametroid_beta_062_dev.bin`).

### Actualizar a lo último si hay cambios

Siempre desde la carpeta del proyecto, en consola:

    cd ~/Megametroid
    git checkout main
    git fetch origin
    git reset --hard origin/main
    . work/inputs/env.sh && make full

Con eso tu copia queda **igual a la de GitHub** y la ROM jugable nueva sale en `out/` con su versión. Si quieres además
la ROM del TAS nueva, en vez de la última línea: `sh tools/tas/todo.sh`. `git reset --hard` descarta
lo que hayas cambiado a mano en los archivos del proyecto (tu ROM `sm/sm.smc`, `work/` y `out/` no se tocan: no son
parte de git).

Solo si el cambio lo pide (lo dice la nota del cambio), o si `todo.sh` o `make full` se quejan de que falta una herramienta o
`work/inputs/`, hace falta además rehacer las herramientas y las grabaciones antes de compilar (tarda):

    sh tools/setup/setup_tools.sh
    rm -f work/inputs/hlref work/inputs/hlref_ceres
    sh tools/inputs/make_inputs.sh

#### Probar una rama antes de que pase a `main`

A veces se pide probar un cambio que todavía está en una rama (p. ej. `claude/trusting-galileo-ct4zjp`). Para no
mezclarla con tu `main`, se baja aparte y después se vuelve:

    cd ~/Megametroid
    git fetch origin
    git checkout -B prueba origin/claude/trusting-galileo-ct4zjp
    . work/inputs/env.sh && make full        # la ROM sale con _dev en el nombre

    git checkout main                        # al terminar, de vuelta a main (y "Actualizar a lo último")

Si alguna vez hiciste `git pull` de una rama estando en `main` y ya no sabes en qué estado quedó, los cuatro comandos de
"Actualizar a lo último" lo arreglan: dejan `main` igual a la de GitHub.

### Comandos

| Comando | Qué hace |
|---|---|
| `make full` | todo: los datos desde tu ROM (`make data`) y la ROM |
| `make` | solo recompila el código (los datos de `res/gen/` ya hechos) |
| `make data` | solo los datos desde tu ROM (`tools/conv/make_data.sh`) |
| `make snd` | rehace la música y los efectos (`tools/snd/mksnd.py`) y la ROM, con el sonido del juego (B3) |
| `make snd MM_SND_ESTILO=anterior` | lo mismo con el sonido de antes del 2027-01-01 (la conversión literal del SNES) |
| `make fur` | las canciones del juego como proyectos de Furnace en `work/furnace/` (para elegir instrumentos a oído) |
| `make host` | el motor en el PC (`host/check`: comparación cuadro a cuadro con el SNES) |
| `make TEST=1` | la ROM de prueba con la entrada de mando grabada (la usa la regresión) |
| `make clean` | borra `out/` |

Detalle de la estructura y del `Makefile`: [docs/47](docs/47_ESTRUCTURA_SGDK.md).

### Instrumentos de la música (Furnace)

La música sale de las secuencias del SNES de la ROM dumpeada, con un instrumento FM por muestra (`tools/snd/instrumentos.txt`,
en git: solo números). Las canciones ya trabajadas llevan encima lo elegido para Genesis, el sonido **B3**
(`tools/snd/eleccion_b.txt`, también solo números): es el de `make full`, `make data` y `make snd`. Para ajustar los
instrumentos de base a oído ([docs/55](docs/55_SONIDO_XGM2.md)):

    make fur                                                       # proyectos en work/furnace/ (+ muestras/ y la lista)
    # en Furnace: abrir el .fur, cambiar los instrumentos FM (nombres CONJ_MUESTRA, p. ej. 03_25), guardar
    python3 tools/snd/fur2tabla.py work/furnace/03_5_titulo.fur --envolvente-snes --escribir
    make snd MM_SND_ESTILO=anterior                                # la ROM solo con los instrumentos de la tabla

## Probar

    sh tests/regress/regress.sh          # la imagen de la intro, Ceres y Zebes contra la aprobada (0 distintos)
    sh tools/rooms/beams.sh              # rayos contra el SNES (también sba.sh, powerbomb.sh, chargebeam.sh...)
    make host                            # el motor en el PC (host/check: comparación con el SNES)

La regresión usa la ROM de prueba (`TEST=1`), que empieza sin el título: después hay que probar también el arranque
normal (`out/rom.bin`) en un emulador.

## Estado del port

### Anda

- Encendido (logo), título con su música y los chillidos del bebé metroide.
- Menú de partidas con las tres ranuras (energía, tanques y tiempo), copiar y borrar partidas, opciones, y el idioma
  (inglés o español) guardado en la SRAM ([docs/65](docs/65_PARTIDAS.md)).
- Partidas guardadas: la SRAM es la del SNES byte por byte (se guarda en las estaciones, la nave, la huida de Ceres y
  la partida nueva); al cargar, el mapa de la partida (el planeta y el mapa del área, [docs/67](docs/67_MAPA_PARTIDA.md)).
- Intro completa con voces, música y efectos; Ceres entero (Ridley, la huida, la explosión) y el viaje a Zebes.
- Zebes: las 6 áreas con todas sus salas y sus enemigos (las 194 salas con enemigos probadas contra el SNES), pausa y
  mapa ([docs/53](docs/53_PAUSA_Y_MAPA.md)), bloques con el ícono del arma que los rompe.
- Efectos de las salas: lava (también en las salas calientes de Norfair), ácido, agua, lluvia, niebla y neblina. En la
  Genesis van como un tinte de los colores (no hay una tercera capa que se sume como en el SNES).
- Sonido de todo el juego: la música y los efectos de cada área ([docs/55](docs/55_SONIDO_XGM2.md)).
- Samus completa: movimientos, trajes, gancho, salto espacial, shinespark ([docs/56](docs/56_SAMUS_COMPLETA.md));
  rayos y sus combinaciones, rayo cargado, ataques especiales ([docs/49](docs/49_RAYO_CARGADO.md),
  [57](docs/57_CLAVES_DE_RAYOS.md)); misiles, bombas, bomba de poder con su luz, enemigos congelados
  ([docs/58](docs/58_HIELO_BOMBA_ESTELAS.md)); rayos X ([docs/61](docs/61_RAYOS_X.md)); la muerte de Samus y el
  fin de juego ([docs/64](docs/64_MUERTE.md)).
- Jefes ([docs/59](docs/59_JEFES.md)): Spore Spawn, Bomb Torizo, Golden Torizo, Kraid, Crocomire, Phantoon, Botwoon,
  Draygon, Ridley y Mother Brain (con el rayo arco iris y la bebé). Ojos de las paredes y su haz de luz
  ([docs/52](docs/52_OJO_HAZ.md)). La sala de las estatuas de Tourian.
- La huida de Zebes con su cuenta regresiva y el despegue ([docs/62](docs/62_HUIDA_ZEBES.md)); el final con los tres
  finales según el tiempo y los créditos ([docs/63](docs/63_FINAL.md)).
- Tamaño de la ROM ([docs/48](docs/48_TAMANO_ROM.md)): los tiles de las salas van comprimidos y se descomprimen en
  la transición de puerta.

### Falta

**Para poder terminarlo (bloqueos):**

1. (Hecho) El visor de pruebas ya no está en la ROM normal (solo en las de prueba y en el PC); con él Samus no perdía
   energía. Y al cargar una partida Samus ya recibe el control después de la fanfarria (`Samus_Func16`).

2. (Hecho) Jugar el juego entero de principio a fin, con las salidas secretas y los atajos: la ROM del TAS
   (`tools/tas/todo.sh`) juega sola la partida al 100 % de Ceres a los créditos, también en el MiSTer.

3. (Hecho) El destello de cristal (crystal flash, [docs/69](docs/69_DESTELLO_CRISTAL.md)): igual al SNES en la lógica;
   Samus dentro de la burbuja sale con otros colores (el SNES la mezcla). Con 6 botones: abajo + C + Z + Y; con 3
   botones: abajo + A + B + C (solo con una bomba de poder puesta; cómo se hace, en docs/69).

**Funcionan, pero no se ven igual que en el SNES:**

4. (Hecho) Mother Brain: el tanque de vidrio, el cerebro magenta, los colores del hiperrayo en la huida y la bebé
   (ya no desaparece ni sale con tiles a medio subir: docs/59).

5. (Hecho) Los cadáveres que se pudren (docs/59): el Torizo muerto, los de la sala de la bebé y el cerebro de Mother
   Brain se deshacen como en el SNES. Queda: el sidehopper que la bebé chupa sale verdoso (el SNES: gris).

6. (Hecho) La huida: el cielo del aterrizaje de un solo color (el SNES: nubes moradas); los colores de la alarma de
   Tourian. Probado en el MiSTer (2026-11-25): el cielo de la llegada mucho mejor. Queda para más adelante: las
   montañas del fondo del aterrizaje, que todavía no se parecen tanto a las del SNES.

7. (Hecho) El mapa de la partida: adentro del cuadrado la cuadrícula del mapa (el SNES también muestra el marco); la
   cuadrícula con el color del SNES; el cuadrado se abre a la velocidad del SNES (docs/67).

8. (Hecho) Kraid: las uñas ya coinciden con el SNES también con Kraid grande (fuera de la sala el nivel tiene lo que el
    SNES deja en su búfer; en la Genesis, además, faltaban prototipos y un `uint8` devuelto se leía con basura arriba);
    los misiles, el polvo, las explosiones y las rocas con sus colores (la paleta de inicio de Kraid pisaba las de los
    sprites); sus piezas con la línea de su cuerpo; la plataforma de la panza, verde como en el SNES. Draygon: el cuerpo
    ya no se ve donde el SNES lo esconde (el HDMA del agua, por línea) y la puerta tiene su color. Queda un detalle de
    color (docs/59): en la sala de Kraid los grises de los objetos en un solo gris (el cuerpo del misil, más claro).

9. Rendimiento ([docs/44](docs/44_OPTIMIZACION.md)): medido en las 255 salas (`tools/perf/salas/todas.sh`): 8256 ->
   8029 cuadros perdidos de 153 000 (el Torizo que se pudre 393 -> 246, Crocomire 293 -> 214). La sobrecarga es pareja y
   repartida en muchas funciones: va por tandas. La bajada de la nave en la llegada, ~16 cuadros más con el cielo nuevo
   (docs/62). Los objetos por cuadro (Draygon, Kraid, Mother Brain) que faltaban en los cuadros atrasados dibujan su
   cuadro anterior mientras se sube el nuevo: faltan la mitad o menos (docs/59). Espacio ([docs/48](docs/48_TAMANO_ROM.md)):
   fondos del BG2 comprimidos, BTS, capa 2 y registros de sprites sin repetir, y el sonido en las páginas que quedan
   libres: **la ROM pasa de 16 MB a 14,4 MB**.

10. La niebla sin la forma de las nubes y la neblina con un color medio en vez del degradado.

**Traducción al español** (completa; [docs/66](docs/66_TRADUCCION.md); el menú, las opciones y copiar/borrar partidas
ya estaban):

11. (Hecho) La intro: `tools/lang/intro_es.txt` ([docs/66](docs/66_TRADUCCION.md)); las voces siguen en inglés.

12. (Hecho) Las cajas de mensaje: `tools/lang/msgbox_es.txt` ([docs/66](docs/66_TRADUCCION.md)).

13. (Hecho) La pausa: `tools/lang/pause_es.txt` ([docs/66](docs/66_TRADUCCION.md)); los nombres de las áreas, también
    en el mapa de la partida.

14. (Hecho) El fin de juego: `tools/lang/gameover_es.txt` ([docs/66](docs/66_TRADUCCION.md)); el mismo menú al morir,
    al acabarse el tiempo en Ceres y en la huida de Zebes.

15. (Hecho) El final: `tools/lang/ending_es.txt` ([docs/66](docs/66_TRADUCCION.md)): la nave, los cargos de los créditos
    y la última pantalla. "GENESIS DOES..." queda en inglés (el eslogan del comercial).

16. (Hecho) El mapa de la partida (PLANETA ZEBES, NAVE HUNDIDA, MOVER / MAPA, JUGAR, VOLVER), "SPACE COLONY" al
    llegar a Ceres (COLONIA ESPACIAL), "PLANET ZEBES" en el viaje a Zebes (PLANETA ZEBES) y los textos de las
    huidas de Ceres y de Zebes (`tools/lang/huida_es.txt`) ([docs/66](docs/66_TRADUCCION.md)).

**Extras futuros:**

17. La música en CD (Mega CD, modo 1): si hay Mega CD y el disco de MegaMetroid, la música sale del CD; si no, la del
    cartucho ([docs/48](docs/48_TAMANO_ROM.md)).

18. Los instrumentos ajustados a oído (el eco del SNES no existe en la Genesis).

19. (Hecho) Los botones como en la Genesis, con el mando de 3 y el de 6 botones: en el título, los menús, el mapa de la
    partida, el fin de juego y las cajas de mensaje se acepta con A o START y se vuelve con B; C no hace nada. En la
    pausa A pone o quita, B va al mapa, C al equipo y START sale; los botones de abajo de la pausa muestran B y C. Las
    cajas de los ítems muestran el ícono de disparo (en vez de X) y A para correr; la pantalla de controles muestra el
    ícono junto a SHOOT y la línea de la pausa. Las cajas de las armas siguen diciendo SELECT: se deja así (se lee
    como "seleccionar", no como el nombre del botón).

20. (Hecho) Espacio en la ROM: las copias de los bancos del SNES ya van recortadas
    ([docs/68](docs/68_RECORTE_BANCOS.md)); la parte común (los primeros 3 MB) sigue casi llena y lo nuevo va en las
    páginas del SSF2.

21. El japonés del original (lo siguiente: el español ya está terminado): una sola ROM con tres idiomas, ENGLISH /
    SPANISH / JAPANESE TEXT. En el SNES el japonés no traduce el juego: agrega subtítulos en japonés a la intro (la
    primera página y el diario) y a algunos letreros de las cinemáticas (la huida de Ceres, la bomba de Mother Brain),
    con los caracteres de la fuente de la ROM. Falta portar ese camino (`japanese_text_flag`, intro.c) y convertir sus
    caracteres ([docs/66](docs/66_TRADUCCION.md)).

**Errores encontrados al jugar (2026-12):**

22. (Hecho) Estaciones de guardado: en algunas se perdía la animación sobre la cápsula (y en las de Norfair con
    calor la cápsula hasta desaparecía al guardar). Faltaban los bloques de la cápsula encendida: el análisis de
    los PLMs (plmscan.py) se paraba en PlmInstr_Sleep, y lo que sigue al despertar no entraba en los tiles de la
    sala.

23. (Hecho) Estaciones de mapa: el brazo de la estación no se estiraba hacia Samus. Lo dibujan los PLMs de acceso
    ($84:B6D7/B6DB), que crea el bloque al tocarlo y no están en la lista de la sala: sus bloques no se convertían.

24. (Hecho) Estaciones de energía: lo mismo (PLMs de acceso $84:B6E3/B6E7).

25. (Hecho) Estaciones de misiles: lo mismo (PLMs de acceso $84:B6EF/B6F3).

26. (Hecho) Guardar en la nave: salían colores raros en partes de la nave, a la izquierda o a la derecha según qué
    tan centrada estuviera. En las líneas de la caja de mensaje la paleta 3 pasaba a los colores del HUD (md_hint_msg),
    y la nave es un sprite con esa paleta. Ahora la caja usa la paleta 3 de la sala (mb_map): cada color suyo toma el
    mismo color de los enemigos, o un lugar que ningún enemigo usa, o (si no queda ninguno) el más parecido. En la
    sala de aterrizaje la nave usa los 15 colores: la flecha y el NO de la caja salen con colores parecidos (el NO
    verde azulado en vez de azul).

27. (Hecho) HUD: en algunas salas aparece una raya blanca justo en el borde entre el HUD
    y la sala. En español no aparece.

28. (Hecho) Las cajas de mensaje al agarrar un objeto: salen rayas blancas como de
    contorno.

29. (Hecho) La lluvia de Crateria al salir de la nave se veía como rayas azules. Sus tiles convertidos estaban en la
    misma RAM que las tablas de la bruma de la lluvia (lq_tab): al volver a subirlos salían pisados. Ahora van aparte.

30. (Hecho) Los piratas espaciales que se pegan a las paredes salían sin el cuerpo completo (la sala 975C de
    Crateria, con Zebes despierto: morph y misiles). Faltaban 39 claves de dibujo: zcover no entraba a ese estado de
    la sala. Con `ZC_POKE` (zcover.c) se cubrieron y se agregaron a zdraw.log (también las de la huida en Tourian).

31. (Hecho) Piratas de pared (975C): en la Genesis les faltaba el rosado de las piernas y los brazos (salían verdes).
    Usan la paleta 9 del SNES (verdes, rosados, amarillos) y en la línea de la Genesis quedan 10 lugares libres; al
    juntar colores (mkzobj, `merge_colors`) los rosados iban a los verdes porque, en distancia RGB con los niveles del
    DAC, quedan cerca. Ahora juntar matices opuestos (y perder saturación) cuesta más (`hue_cost`): el rosado oscuro
    queda rosado y los verdes se juntan entre ellos; el rosado claro va a un blanco azulado (no hay más lugares).

32. (Hecho: no era un error) Sala 975C: la tapa de la puerta salía parda en vez de azul. Es la puerta gris
    (PLM C848, `PlmSetup_C794_GreyDoor`) que con Zebes despierto se cierra hasta matar a los piratas (argumento
    0x0C1A: `GotoLinkIfEnemyDeathQuotaOk`); su color es el de la paleta 1 del SNES (rosado grisáceo), igual en las dos.
    El azul de las capturas del SNES era del salto de prueba de hlref: la cámara de la sala de aterrizaje deja
    `bg1_x_offset` corrido y los dibujos de los PLMs caen en columnas que no se ven (con `HL_WARP_ALIGN=1` el SNES
    también la muestra gris). La lógica (el nivel, los PLMs) es la misma en las dos.

33. (Hecho) Sala de aterrizaje (91F8): el cielo de la Genesis no tenía las franjas de nubes del SNES (se veía liso) y
    las rocas verde azuladas salían oliva. Dos causas: al convertir, los grises de las franjas (a 8 de distancia en el
    SNES, menos de un nivel del DAC) se juntaban en un lugar de la paleta, y la tabla del cielo (`kCramFine`) los
    llevaba todos al mismo gris. Ahora cada índice del cielo tiene su lugar (mkzebes, `SkyCol`) y la tabla elige, por
    brillo, vecinos del matiz del SNES: franjas azuladas y grises con lluvia, pardas y grises después de las bombas de
    poder; las montañas del fondo tienen más tonos. Las franjas ya se movían por separado (scroll por línea: el
    paralaje del SNES); con colores distintos se ve. Los estados de la sala (el decomp, $8F:E5D2): huida (evento 0x0E),
    con bombas de poder (sin lluvia, cielo despejado), Zebes despierto (evento 0) y el de la llegada; los tres primeros
    de la superficie usan la misma tabla.

34. (Hecho) Lluvia: como en el decomp (HdmaobjPreInstr_RainBg3Scroll), la capa de motas baja 6 píxeles por cuadro y
    va de lado con el viento que se elige al entrar (4 o 6 píxeles, a un lado o al otro), fija a la pantalla. Antes
    eran 32 sprites de 4 tiles en fila o en columna: se veían bloques y rayas y ~40 % de las motas. Ahora va en el
    plano A, como una capa: las celdas vacías llevan 16 tiles que juntos son un trozo de 32x32 de la imagen del BG3
    del SNES, rehechos cada cuadro con el corrimiento (cada bloque de 4x4 celdas empieza en otro lugar del trozo, sin
    cuadrícula). Las mismas motas que el SNES por superficie y de su color (la mota más el cielo oscuro), y menos
    cuadros perdidos que con los sprites (22 contra 35 en la prueba de Ceres). Los tiles van por columnas (dos copias
    por columna; con el color 15, sin máscara) y por DMA desde la RAM: desde la ROM, en 8 tramos, la DMA tardaba
    cuatro veces más en el vblank y se perdían 77. Diferencia que queda: en el SNES
    el BG3 va encima de todo y las motas también caen delante de las rocas; aquí solo en el cielo (las celdas
    vacías del plano A).

35. (Hecho) Salas de luciérnagas (9C5E, A293, B6EE; FX 0x24): las luciérnagas iluminan la sala; con cada una que
    muere se oscurece más. En el decomp HdmaobjPreInstr_FirefleaBG3XScroll pone la oscuridad (sube 2 por luciérnaga,
    hasta 12) más el parpadeo en COLDATA, y la resta solo al BG2 y al fondo (CGADSUB 0xA2): el nivel, Samus y los
    enemigos quedan igual. En la Genesis se oscurecen los lugares de la CRAM que usa solo el BG2 (`kZebesDark`, de
    mkzebes; `ff_dark` en md_engine.c), escalados (los azules del fondo van en lugares más oscuros que en el SNES).
    Como en el cartucho, con la sexta luciérnaga (nivel 12) la tabla se lee fuera (`kFirefleaDarknessShades[6]`, los
    bytes del código que sigue) y la sala vuelve a aclararse un poco; con la quinta queda negra.

36. (Hecho) Cielo con lluvia: el scroll de las nubes no se veía. Se movía (las franjas, como en el SNES), pero en
    este estado las franjas son casi lisas y lo que se ve moverse son sus bordes, que en el SNES mezclan tres grises
    a un nivel de 5 bits entre sí; en la Genesis dos caían en el mismo color y el borde salía liso. La tabla del
    cielo (kCramFine, mkzebes) estira el contraste de los grises azulados (la bruma de la lluvia): ahora son tres
    colores y el borde se ve correr. Los pardos y grises de los otros estados quedan como estaban.

37. (Hecho) El agua de Maridia oscurecía demasiado (probado en el MiSTer). En el SNES el agua se resta píxel a píxel con
    su textura (LayerBlendFunc_14/16, CGADSUB restando) y el fondo oscuro queda en varios tonos; en la Genesis va un
    solo color medio y con 8 niveles por canal el fondo caía al negro (los pilares de CFC9). Ahora se resta 5/8 del
    color medio: el fondo se ve. El MiSTer usa los niveles del DAC de la consola (su núcleo Nuked-MD: 0, 49, 84, 114,
    142, 172, 206, 255), los mismos con que se eligen los colores (0, 52, 87, 116, 144, 172, 206, 255).

38. (Hecho) Oscuros: el juego se veía oscuro en el MiSTer (Maridia, Norfair, Tourian). El primer nivel de la Genesis
    (52 de 255) está lejos del negro y el más cercano llevaba al negro los canales de 5 bits 2 y 3 del SNES (16-25):
    se perdían el fondo morado de Tourian y el relleno de los pilares de Maridia. Con los rayos X se veían (fuera del
    cono el tinte y el modo sombra los sacan del negro). Ahora desde el 2 van al nivel 1 (`DARK_MIN`,
    convert_rooms.py): todas las tablas de color (kCram555, el líquido, la neblina de Ceres, las paletas de Zebes).

39. (Hecho) Bloqueantes de la partida completa:
    - Sala de Draygon (DA60) al volver después de matarlo: el mapa del BG2 de la sala apunta a tiles del cuerpo, que
      sin Draygon no se suben; el plano B tapaba la sala y a Samus. Con Draygon muerto el plano B va vacío (como el
      SNES).
    - Zebetites (las barreras antes de Mother Brain) invisibles: Zebetites_Init pone su paleta y sus tiles
      (palette_index 1024, vram_tiles_index 128) y las claves de mkzkeys.py tenían las de la población. Ahora también
      las que pone el Init.
    - Piratas ninja (96BA, B62B) invisibles al saltar y patear: NinjaSpacePirates_Init solo nombra sus dos primeras
      listas; el salto y la patada los ponen SpacePirates_Func_* (código común). mkzkeys.py recorre también ese código
      (`SHARED_CODE`).
40. (Hecho) Sala de Phantoon (CD13) al volver después de matarlo: el estado de la nave con energía (CD3F, fondo
    $8F:E113) borra el BG2, pero el motor seguía tratando la sala como la del cuerpo en el BG2 y el plano B tapaba
    todo con basura. Como la de Draygon: con el jefe muerto el plano B va vacío.
41. (Hecho) Línea de color bajo el HUD en el hardware real (MiSTer): la línea 3 de la CRAM cambia de los colores del
    HUD a los de los objetos en la interrupción de línea; en el VDP real (Nuked-MD) el cambio ya se ve en la misma
    línea de la interrupción, así que con reg 10 = 31 la última línea del HUD salía con colores de los objetos (GPGX
    lo aplica desde la siguiente, por eso no se veía en emulador). La primera interrupción pasa a la línea 32
    (`ZH_L0`, md_engine.c).
42. (Hecho) Cajas de mensaje (objetos, estaciones, guardar):
    - Colores raros según la sala: la caja comparte la línea 3 con los enemigos y tomaba sus colores más parecidos.
      Ahora los sprites de la línea 3 (enemigos, sus disparos, los de Samus) que tocan las líneas de la caja se ocultan
      mientras está (el juego está parado) y la caja tiene sus colores exactos. Menos en la sala del aterrizaje (la
      nave queda debajo de la caja de guardar): ahí se reparten los colores, y sin los 14 y 15 con sombra/realce
      (en un sprite realzan u oscurecen lo de abajo: fondo gris y letras oscuras).
    - Guardar en la nave: la caja usaba los tiles 2027-2042, los de la lluvia (plano A en toda la sala): la pantalla
      se llenaba de basura que tapaba la nave. Ya no los usa, y la lluvia se apaga mientras está la caja (en el SNES
      la caja ocupa el BG3, que era la lluvia). Las alas de la nave a los lados de la caja se perdían por el límite de
      256 píxeles de sprites por línea: los sprites que quedan debajo de la caja van al final de la lista.
    - Barrido lento de izquierda a derecha: los tiles subían de a un sprite por cuadro y mb_map (lenta) corría dos
      veces por cuadro: la caja se abría a 30 cuadros por segundo en ~24 cuadros. Ahora tres sprites por cuadro (en
      la cola de md_scratch) y mb_map una vez por caja: se abre a 60.
    - Tardan en cerrarse: es como el SNES (HandleMessageBoxInteraction: 360 cuadros, 6 segundos, en las cajas de los
      objetos, mientras suena la música del objeto).

**Pendiente (2026-12-22):**

43. Jefes, vistos al jugar:
    - (Hecho) Mother Brain y el Golden Torizo perdían partes (la cabeza y el cuello; el torso): la Genesis tiene 64
      sprites y los disparos de Samus y las explosiones, que el SNES pone antes que el jefe, llenaban la lista. Con
      los Torizos, Ridley, Botwoon y Mother Brain ahora dejan para el jefe los lugares que usó en el cuadro anterior
      (md_engine.c, boss_cap; con 40 fijos el rayo de Samus salía a trozos aunque sobraran).
    - (Hecho) La cabeza de Mother Brain faltaba varios cuadros al dispararle: cada cuadro de la cabeza (y su destello)
      era una clave de 40 tiles que tardaba en subirse, y mientras tanto no se dibujaba la anterior. Ahora la cabeza
      tiene su propio respaldo en el depósito y el destello es el de los jefes (bosses.c, md_zebes.c).
    - (Hecho) El destello de los jefes era una mancha blanca (Mother Brain en el vidrio): ahora usa los colores de
      la paleta 0, como el SNES (md_engine.c, boss_flash_post). Los Rinkas, que comparten la paleta de Mother Brain,
      también cambian en esos cuadros (en el SNES no).
    - (Hecho) El tiempo del final ("CLEAR TIME") solo mostraba las cifras 0 y 2: las diez van en mkending.py.
    - (Hecho) Los anillos láser de Mother Brain salían con otros tiles: se convierten con los que ella sube al
      levantarse (mkzobj.py, EPROJ_VRAM_COPIES).
    - (Hecho) Ridley se veía a medias antes de la pelea: su paleta 7, negra hasta que empieza, se juntaba con la de
      los pedazos de su explosión (mkzobj.py, BOSS_KEEP).
    - (Hecho) Los caños que caen en la falsa muerte de Mother Brain salían como bloques rojos y blancos: usan la
      paleta 7, gris en la fase 1, y se convertían con los colores de la bebé (mkzobj.py, BOSS_EPROJ_PAL).
    - (Hecho) Mother Brain, fase 2: la bebé se ponía gris o morada con Mother Brain (iba en la línea del jefe) y la
      pierna de atrás (su paleta 3, kMotherBrain_HealthBasedPalettes_BackLeg: cuatro grises oscuros) salía de un solo
      color. Ahora la sala tiene colores por fase (mkzobj.py, COLOR_PHASES): la bebé va en la línea de los objetos y
      cada lugar de esa línea tiene un color de la fase 1 (Rinkas, zebetites, torretas, el vidrio) y otro de la fase 2
      (la pierna, la bebé, los ataques); md_zebes.c cambia de uno a otro cuando Mother Brain sube los gráficos de la
      fase 2 (mbn_var_02 del cerebro). La bebé sale verde con el rojo adentro y la pierna gris oscuro con sus brillos.
    - (Hecho) La pierna de atrás no seguía los cambios de color de Mother Brain (en la última etapa se pone roja):
      MotherBrain_HealthBasedPaletteHandling ($AD:E3D5) cambia su paleta 3 según la vida y su lugar de color leía un
      gris fijo. Ahora su tono oscuro sigue a la paleta 3 en la fase 2 (mkzobj.py, COLOR_PHASES, follow2); el brillo
      queda gris (su lugar es también de colores de la bebé, que no cambian con ella).
    - (Hecho) Los "pedazos detrás del fondo, a la izquierda" en la fase 2: desde que Mother Brain se abre para el
      rayo arco iris su cuerpo (el BG2) usa 49 tiles que el registro zbg2.log no tenía (0x175, 0x176, 0x17D, 0x17E y
      0x18A-0x1B6): esas celdas salían vacías y el cuerpo quedaba a pedazos con el fondo de tubos por los huecos hasta
      que moría. Se agregan en mkzebes.py (BOSS_BG2_EXTRA); los que no entran en 0xF000 (allí el rayo usa lo que
      sigue a los 87 del cuerpo: BOSS_HI_CAP) van con los tiles de la sala.
    - (Hecho) Los caños que caen entre la fase 1 y la 2 de Mother Brain salían con tiles rotos (y los caños de las
      torretas, como bloques naranjas): el conversor les ponía los tiles de las piernas, que Mother Brain sube después
      (MotherBrainBody_FakeDeath_Ascent_10_LoadLegTiles, $A9:8DB4). Ahora esa copia solo vale para la fase 2
      (mkzobj.py, EPROJ_VRAM_COPIES).
    - (Hecho) Los anillos láser de la fase 2 salían verdes en vez de celestes: sus colores (paleta 2) compartían lugar
      con un verde fijo; ahora tienen un lugar propio, claro en la fase 1 (torretas) y celeste en la 2 (mkzobj.py,
      COLOR_PHASES, own).
    - (Hecho) El cerebro de Mother Brain se veía blanco casi todo el tiempo al recibir daño: el SNES lo hace parpadear
      cuadro por medio; aquí los colores volvían un cuadro tarde y el destello siguiente los pisaba. Ahora vuelven en
      el mismo cuadro (md_engine.c, boss_flash_restore).
    - Límites de colores de la transición: las explosiones moradas en anillo salen gris oscuro (ese morado se junta
      con un gris común) y en los destellos amarillos el fondo conserva su dibujo (en el SNES queda de un color). En
      la fase 2 el destello pone blanco todo el cuerpo y no solo el cerebro (comparten la línea de colores).
44. Colores rosados que quedan: salas con agua o lava (el tinte del líquido: D408 y otras), grises que pasan a
    magenta (D5A7, 96BA), la luz roja de la huida de Tourian y el vidrio del tanque de Mother Brain.
45. De la auditoría cuadro a cuadro contra el SNES (con el TAS):
    - Estatuas de Tourian (A66A): siguen doradas en vez de volverse grises.
    - Pantalla de pausa: otros colores y una letra cambiada.
    - Caja de mensaje en AC5A: letras sueltas como sprite.
    - Wasteland (B5D5): amarillo pálido durante la caja de la bomba de poder.
    - Huida (DE4D): rayas verdes y magenta bajo los caños; faltan partículas de la explosión.
    - West Ocean (93FE): el cielo con franjas granate.
    - Muerte de Draygon: falta la mitad de abajo de Samus y hay un cuadrado negro.
    - De gravedad media: colores sueltos de enemigos y fondos, sprites en el borde izquierdo que no se dibujan,
      enemigos congelados sin el color de hielo, el tubo de una puerta verde (A011), la nave del final, la fase
      oscura de Mother Brain y el núcleo de la bebé metroide.
46. Compilación reproducible: confirmar que la ROM que sale en otro equipo es igual byte a byte a la de referencia
    (`md5sum out/rom.bin`, [docs/45](docs/45_REPRODUCIBLE.md)).

## Las escenas en modo 7

El SNES tiene el **modo 7**: el chip de video (la PPU) gira y escala un plano entero en cada cuadro con una matriz
(registros M7A-M7D, el centro M7X/M7Y y el scroll). La Genesis no tiene nada parecido: su VDP solo mueve los planos
(scroll por pantalla, por línea o por columnas de 16 píxeles). Por eso cada escena en modo 7 se resolvió aparte,
casi siempre **dibujando las imágenes en el PC al compilar** (`make data`, con tu ROM) con la misma cuenta que hace la
PPU del SNES, de modo que salgan los mismos píxeles. La Genesis solo copia tiles y mueve el scroll. Todas esas imágenes
salen de tu ROM y van en `res/gen/` (no se distribuyen).

### Cuáles son

| Escena | Qué gira o escala en el SNES | Cómo se hace en la Genesis | Dónde |
|---|---|---|---|
| Título: las 3 tomas del laboratorio | la cámara del modo 7 con zoom fijo (72, 96, 96) | 3 imágenes anchas o altas ya dibujadas; solo se desplaza el plano | `make_title_data.py`, `front/title.c` |
| Título: el alejamiento (zoom 67 → 256) | el laboratorio se aleja | 33 tamaños ya dibujados, en doble búfer | ídem |
| Título: el bebé metroide | objeto de modo 7 que reescribe 4 tiles del plano | 4 tiles propios que se cambian según el cuadro grabado | ídem |
| Intro: el vuelo a Ceres | la nave (BG1) cambia de tamaño y posición | 385 cuadros ya dibujados, uno por cada juego de registros | `mkintro.py`, `md_intro.c` |
| Ceres: Ridley se va con la bebé | Ridley, capa de modo 7 | 113 cuadros armados desde capturas del SNES, en doble búfer | `snap_getaway.py`, `mkgetaway.py` |
| Ceres: el pozo del ascensor en la huida | el pozo se balancea (hasta ~8 grados) | se aproxima con scroll por línea y por columnas, sin imágenes | `md_engine.c` |
| Ceres explota y el viaje a Zebes | la estación, la nave al explotar, Ceres con Samus adentro, el viaje y Zebes con mosaico | 238 imágenes ya dibujadas, en doble búfer | `snap_cine.py`, `mkm7.py`, `md_engine.c` |
| Final: Zebes de cerca, las nubes, Zebes se aleja, la nave que se acerca, el símbolo que gira | la superficie, las nubes, la nave y el símbolo | la Genesis calcula la imagen a bloques de 8x4 píxeles | `mkending.py`, `md_ending.c` |

### Cómo están hechas

**1. Imágenes ya dibujadas en el PC (título, vuelo de la intro, Ceres explota).** El convertidor replica la cuenta de
la PPU del SNES con numpy (`render_m7` en `mkintro.py` y `mkm7.py`): para cada píxel de la pantalla calcula, con la
matriz y el centro en aritmética entera, de qué texel del mapa de modo 7 viene, y lee el tile y el color como lo haría
el SNES (fuera del mapa de 1024x1024, transparente o repetido según el registro M7SEL). La imagen se pasa a tiles de la
Genesis (4 bits, sin repetir) con su mapa de celdas y su paleta. Los registros de cada cuadro salen del motor (es el
mismo código del juego) o de grabaciones del SNES con tu ROM (`snes_ref/`).

- **Título** (`make_title_data.py`): la grabación del SNES (`title.rec`) da por cuadro la cámara del modo 7, el
  brillo, los sprites y la paleta. Las 3 tomas se dibujan como una sola imagen grande (584x224, 480x224 y 256x552) y la
  Genesis solo las desplaza. Para el alejamiento, el generador simula el cargador de la Genesis y elige cuántos tamaños
  caben sin perder cuadros: se carga el siguiente (comprimido con LZ4W) en un banco de la VRAM mientras se ve el otro.
  El alejamiento va 1,4 veces más rápido que en el SNES (`ZOOM_SPEED`) para que todo entre.
- **Vuelo a Ceres** (`mkintro.py`): la nave no gira, solo cambia de tamaño y de lugar. Cada uno de los 385 juegos de
  registros que usa el juego se dibuja y se guarda en tiles (en las páginas del SSF2). En cada cuadro la Genesis busca
  el que corresponde a los registros del motor. Los cuadros muy grandes (la nave pegada a la cámara) se mandan en
  varios vblanks; los pocos que pasan de 512 tiles no se dibujan y queda el anterior.
- **Ceres explota y el viaje a Zebes** (`mkm7.py`): una imagen por cuadro no entraría en la ROM. Se dibuja una nueva
  solo cuando la escala cambia más de un 3 % o el ángulo más de 2,5 grados; entre tanto se usa la anterior y se mueve
  con el scroll (el desplazamiento del modo 7 no cambia la imagen, solo la mueve). Cada imagen tiene hasta 14 colores y
  hasta 200 tiles (si son más, se juntan los más parecidos). La tabla `kM7Keys` dice qué imagen va con cada matriz
  (M7A-D) y la Genesis la busca con los valores del motor (`m7_lookup`). La parte de Zebes con mosaico usa el nivel
  del mosaico en lugar de la matriz.

**Doble búfer.** El plano A tiene dos mitades. La imagen que se ve está en una; la siguiente se arma en la otra
durante uno o varios vblanks (tiles, después las celdas). Cuando está completa, se cambia de mitad con el scroll y se
suben sus colores en el mismo vblank: nunca se ve una imagen a medio cambiar. Cuánto trabajo se hace por cuadro se
calcula de antemano, así que la imagen no depende de cuánto vblank sobre y el resultado es siempre el mismo
([docs/54](docs/54_CINEMATICA_DETERMINISTA.md)).

**2. Cuadros armados desde capturas del SNES (Ridley se va con la bebé).** Aquí la capa de modo 7 se mezcla con el
color math, así que en lugar de rehacer la cuenta se toman capturas del SNES con y sin esa capa (`snap_getaway.py`).
Cada uno de los 113 cuadros queda como un rectángulo del plano B con prioridad alta, una paleta de 15 colores y sus
tiles sin repetir, en doble búfer ([docs/33](docs/33_RIDLEY_CERES.md)).

**3. Un truco de scroll (el pozo del ascensor).** El balanceo de la huida es un giro chico. La Genesis no gira, pero
lo imita con el scroll horizontal por línea (el corrimiento crece con la altura) y el vertical por columnas de 16
píxeles (crece hacia los lados). Para menos de ~8 grados se ve casi igual. El pozo usa un plano de 64x64: la pared
que el SNES repite fuera del pozo en las columnas 32-63 y el pozo en las 0-31, en un anillo que sigue a la cámara
([docs/34](docs/34_ESCAPE_CERES.md)).

**4. Calculado en la Genesis, a bloques (el final).** Las escenas del final cambian mucho y durante mucho tiempo:
no entrarían ya dibujadas. El 68000 calcula la imagen con la misma matriz del motor, pero a bloques de 8x4 píxeles
en lugar de píxel a píxel. Cada celda son dos bloques (arriba y abajo) y hay un tile fijo por cada par de colores
(256 tiles), así que solo se escriben celdas, no tiles. La textura (256x256 texels, hasta 15 colores) la prepara
`mkending.py`. Solo se arma una imagen nueva si cambian los registros, y solo con el tiempo que le sobra al cuadro:
en los momentos pesados la imagen cambia menos veces por segundo, pero el final no se atrasa. Cuesta ~10 líneas por
fila de celdas. Con bloques de 4x4 se veía mejor, pero cada imagen costaba ~600 líneas
([docs/63](docs/63_FINAL.md)).

Más detalles: título [docs/29](docs/29_INTRO_GENESIS.md) y [docs/36](docs/36_TITULO_MENU_NATIVO.md), intro
[docs/38](docs/38_INTRO_NATIVA.md), Ceres [docs/35](docs/35_CINEMATICAS_CERES.md).

## Estructura

Organizada como un proyecto de SGDK (`src/`, `inc/`, `res/`, `out/`):

| Ruta | Qué es |
|---|---|
| `Makefile` | compila la ROM (ver "Comandos") |
| `src/core/`, `inc/core/` | el motor (C sin SGDK, igual en el PC y en la Genesis); `port_gen.c/.h` los genera `tools/port` del decomp |
| `src/platform/`, `inc/platform/` | la capa de la Genesis: VDP, dibujo, mando, sonido |
| `src/front/`, `inc/front/` | título y menú (con SGDK) |
| `src/boot/` | cabecera del cartucho (`rom_header.c`) y enlace SSF2 (`md_ssf2.ld`) |
| `res/` | recursos: `resources.res` (rescomp, arte propio), `snes_ref/` (claves de dibujo), `gen/` (lo que sale de tu ROM, fuera de git) |
| `out/` | lo compilado: `Megametroid_beta_NNN.bin` (la ROM con su versión), `rom.bin`, `rom.out`, `rom.map`, `symbol.txt` |
| `host/` | el motor en el PC: comparación con el SNES (`check`), estado inicial (`mkinit`) |
| `tools/conv/` | conversores de la ROM a datos de la Genesis (`mkdata`, `mkmd`, `mkzebes`, `mkzobj`, `mkintro`...) |
| `tools/snd/` | el sonido: el N-SPC del decomp en el PC (`spcrun.c`), `mksnd.py` (XGM2), `mkfur.py` y `fur2tabla.py` (Furnace) |
| `tools/` | traductor del decomp (`port/`), extractor, grabador del SNES (`snes_ref/`), arnés de emulador, medición |
| `tests/regress/` | regresión de imagen: entradas de mando grabadas y hashes por línea de la imagen aprobada |
| `docs/` | documentación (en español) |

## Licencia

MIT ([LICENSE](LICENSE)): se puede usar, copiar, modificar y distribuir sin restricción, siempre que se conserve el
aviso con los autores: **S í n d r o m e y Claude (Anthropic)**. Lo derivado del decomp (snesrev/sm) conserva también su
aviso MIT. SGDK, Genesis Plus GX y snes9x tienen sus propias licencias y no se incluyen (los baja `setup_tools.sh`).
