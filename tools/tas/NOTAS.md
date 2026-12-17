# Notas de trabajo: TAS SNES vs decomp vs Genesis

Se actualiza con cada commit. Lo que está aquí está en GitHub; nada queda solo en la máquina.

## El TAS de referencia

`cpadolf-supermetroid-100.smv`: **Super Metroid 100 %, por Cpadolf** ("Cpadolf - hero of the day"), grabado en snes9x
1.43 (SMV v1, desde reset, NTSC, un mando, sincronía WIP1Timing y Left+Right). 245452 cuadros (~68 min),
319061 regrabaciones, fecha de grabación 2008-02-21. Créditos del TAS: Cpadolf. El archivo es solo la entrada del
mando; no tiene nada de la ROM.
- SHA-1 del .smv: `5e2c12975500a57478125494071ea11a8077037a`
- ROM esperada (no va al repo): Super Metroid JU, SHA-1 `da957f0d63d14cb441d215462904c4fa8519c613`

## Hecho
- `build_s9x143.sh` + `s9x_stubs.cpp`: snes9x-rr 1.43 (TASEmulators/snes9x-rr, rama snes9x-143, 450b6cb) compilado
  sin pantalla con las definiciones de la build de Windows (SPC700_C, VAR_CYCLES, CPU_SHUTDOWN, SPC700_SHUTDOWN,
  CORRECT_VRAM_READS, JP_FIX, NEW_COLOUR_BLENDING...). Sin SuperFX de ZSNES (no la usa el juego), sin Lua, sin sonido.
- `smv_pad.py`: arma `m1.smv` (un cuadro sin entrada al principio).

## Arreglos perdidos al reiniciarse el equipo (por rehacer, sin verificar)
1. snes9x 1.43 con las opciones de Windows (hecho arriba, falta probar hasta los créditos).
2. Reproductor: conteo de cuadros de lag en las cajas de mensaje.
3. Bomba de poder: la muerte de un enemigo pisa el ancho del área ($12) → un enemigo muere por cuadro; acarreo en el alto.
4. Caja de mensaje ($85:8494): a los 360 cuadros lee el mando crudo y cierra en el mismo cuadro (también `src/core/msgbox.c`).
5. Puertas: botón apretado en el último cuadro = pulsación nueva en el primer cuadro de la sala ($0E00); gancho en D78F y D646.
6. Tras una caja, el RNG puede avanzar varias veces en un cuadro (sala 9F64).
7. Pausa (DDF3): un cuadro sin hacer nada después de cargar la pantalla de pausa.
8. Shitroid ($A9:F46B, $A9:F4E6): acarreo encadenado como Ridley (decomp y `src/core/port_gen.c`).
Con todo eso quedaban 90 cuadros distintos de 221000 (Mother Brain 1 cuadro adelantada ~205881; RNG del final).

- **SNES completo:** con `build_s9x143.sh` (32 bits) el TAS llega a los créditos (estado $26/$27 en el cuadro 246093)
  y pasa por las 100 cajas de mensaje:
  ```
  python3 tools/tas/smv_pad.py tools/tas/cpadolf-supermetroid-100.smv m1.smv
  S9X_NMI=1 s9x143 sm.smc m1.smv 250000 nfull4.bin 998:2,79b:2,1f51:2,5e5:2,5b5:1,5b6:2,5b8:2,af6:2,afa:2,1c1f:2,e44:2
  python3 tools/tas/mksync10.py nfull4.bin s10.bin     # 195296 registros, 100 cajas
  ```
  (~90 s). Con 64 bits no carga la ROM: el código de 1.43 trunca punteros.

- **Cajas de mensaje en mksync10.py:** el cuadro que abre la caja (el que toma el objeto) corre la lógica con la
  entrada real del mando; después 373 cuadros sin entrada (13 abrir + 360 espera), las teclas y 13 al cerrar. Antes
  ese cuadro iba sin entrada y en la sala de la bola (9E9F) Samus no la tomaba (le faltaba L).
- `cmp.py q.tr s10.bin nfull5.bin [desde hasta]`: comparación hl/SNES con la traza nueva (nfull5 = nfull4 + a1c, 9c2).
- **Tecla de la caja ($85:84A7)**: pasados los 360 cuadros el SNES lee el mando crudo ($4218/$4219) sin esperar NMI
  y cierra en ese cuadro con cualquier botón apretado, sin tocar joypad1_newkeys. Arreglado en el decomp
  (`tools/snes_ref/viewer_check/patch_decomp.py`) y en mksync10 (la fase de la tecla dura hasta el primer mando no cero).
  Con eso hl sigue al SNES hasta el cuadro hl 47952 (SNES 53189).

## Pendiente
- Seguir desde hl 47952. Falta el mismo arreglo de la tecla en `src/core/msgbox.c` (Genesis).
- hltas se cae (segfault) en algunas corridas hacia el cuadro 40140: revisar si vuelve.

- Dec 16: tras una caja en una sala con lava, el cambio de bytes del RNG se decide con el primer registro del SNES que
  cambia el RNG (antes se miraba el último antes de la caja). El decomp sigue al SNES hasta hl 68903 (SNES 76878).
- Dec 16: Genesis `src/core/msgbox.c`: la caja cierra con el mando crudo del cuadro ($85:84A7), como el decomp.
- Dec 16: bomba de poder ($A0:A306): el radio vive en $12/$14 y la muerte de un enemigo pisa $12 con su bit de
  reaparecer, así que el SNES mata uno por cuadro; el alto lleva el acarreo del LSR. En el decomp (patch_decomp.py) y en
  la Genesis (enemy_main.c, port_gen.c: `mm_dp12`). El decomp sigue al SNES hasta hl 91210 (SNES 101769).
- Dec 16: hltas, al saltar de registro en un cambio de estado o sala, pone el mando previo ($97) del registro anterior
  del SNES (la puerta dura distinto en hl y un botón ya apretado salía como pulsación nueva). Va en q.pk para la Genesis.
  El decomp sigue al SNES hasta hl 103262 (SNES 115392); cuadros distintos 61716 de 227606.
- Dec 16: aquí se detiene el trabajo de esta tarea (ver el hilo).

## Hasta los créditos (Dec 16, tarde)
Con estos arreglos el decomp (hlref) sigue al SNES **todo el TAS**: llega a los créditos (estado $26 en hl 219370,
$27 en 219385; SNES 246093). `cmp.py`: **10 cuadros distintos de 223012**, y en los 10 solo difiere el RNG de la
foto de un cuadro con lag (posiciones y poses iguales). En 64 bits el `s9x143` también llega a los créditos.
```
python3 tools/tas/mksync10.py nfull4.bin s11.bin     # 195987 registros, 100 cajas
HL_DOORLOOK=1 HL_DOORRNG=1 HL_SYNCW=12 HL_RNGFIX=1 HL_SYNC=s11.bin HL_SYNCLOG=r.log HL_TRACE=r.tr HL_OUT=r.in \
  HL_POKELOG=r.pk setarch -R ./hltas sm.smc /dev/null /dev/null 0 250000      # ~3 min
python3 tools/tas/cmp.py r.tr s11.bin nfull5.bin
```
1. **Fin de puerta (HL_DOORLOOK, hltas.c):** el último cuadro de la puerta del SNES (estado 11 → 8 en el mismo
   cuadro) ya corre el juego con la entrada de ese cuadro: el gancho de D78F (X apretado en ese cuadro) y el misil
   que abre la puerta de D646 antes del shinespark. La puerta de hl dura distinto, así que en cada cuadro de puerta
   hltas prueba el paso en un hijo (fork) y, si la puerta termina, ese cuadro usa el registro del último cuadro de
   puerta del SNES y el mando previo de dos registros antes. (Era el arreglo 5 perdido.) De hl 124974 a 188497.
2. **RNG doble tras la caja (hltas.c):** en 9F64, después de la caja del objeto, el RNG avanza dos veces por cuadro
   durante ~20 cuadros; si el primer registro tras la caja es así, se resincroniza con él. (Arreglo 6.) Con eso
   también desaparecen las diferencias de 103306 y 108227. Hasta hl 206064.
3. **Cuadro largo (mksync10.py):** en Mother Brain (DD58) un cuadro del juego dura 37 cuadros (racha de lag); el
   registro de ese cuadro lleva el mando leído antes de la racha, no el del último cuadro de lag (Samus saltaba un
   cuadro antes). Rachas de 8 o más en el estado 8. (Era "Mother Brain 1 cuadro adelantada".) Hasta hl 213660.
4. **Bebé metroide ($A9:F46B y $A9:F4E6) con el acarreo del SNES** (`tools/port/shitroid_carry.py`, en el decomp por
   patch_decomp.py y en la Genesis por port.py → port_gen.c): `CLC : ADC #8 : ADC $16 : ADC $16` encadena el
   acarreo, y fuera de la pantalla `ADC $1A` suma con el acarreo del JSL (r26 + 1). Sin eso el bebé llegaba a Samus
   más tarde, la energía se rellenaba 135 cuadros después y un ataque de Mother Brain la alcanzaba. (Arreglo 8.)
- Genesis: la bomba de poder ya no usa la variable `mm_dp12` (la RAM está llena): tras la reacción del enemigo,
  si quedó en 0 o en $DAFF (lo que deja la muerte), el radio pasa a 0 o $4000, lo mismo que relee el SNES de $12.
- port.py: `Ridley_Func_104_0` y `Ridley_Func_106` (las llama ceres_ridley.c) cuentan como comunes con lo que llaman;
  ridley_carry.py acepta el prefijo NT_BOSS.
- Regresión: ceres y zebes aprobadas de nuevo; las diferencias de los cuadros ~10000 (la estación explotando) eran
  de ritmo: misma lógica, mismo RNG y misma imagen comparada a mano; cambian con cualquier cambio de código.

## Pendiente
- Arreglo 7 (pausa en DDF3) no hizo falta: no aparece en la comparación.
- (hecho abajo) ROM de prueba de la Genesis con el TAS y comparación Genesis contra hl.

## La Genesis contra el decomp, cuadro a cuadro (Dec 16, noche)
`tools/tas/gen_cmp.py` (ver su ayuda). La ROM de prueba arranca con la RAM de hl en el primer estado 8 de Ceres
(paso 7941), lee la entrada de hl desde ahí (TEST_PAGE: 13 MB, la entrada en la página 25), aplica los pokes de hl
(TEST_POKES) y en el fin de cada puerta de hl salta a la entrada que sigue (TEST_ANCHORS: la puerta de la Genesis
puede durar un cuadro distinto, la de hl depende del SPC). Al terminar la lógica de cada cuadro copia el estado a
`md_test_snap`/`md_test_done` (la foto del emulador cae a mitad del cuadro siguiente).
```
T=tas2   # hltas, s11.bin, r2.* (corrida de arriba con HL_TRACE=r2.tr HL_OUT=r2.in HL_POKELOG=r2.pk)
HL_DOORLOOK=1 HL_DOORRNG=1 HL_SYNCW=12 HL_RNGFIX=1 HL_SYNC=$T/s11.bin HL_SYNCLOG=/dev/null HL_TRACE=/dev/null \
  HL_OUT=/dev/null HL_DUMPFROM=7941 HL_DUMPTO=7941 HL_DUMPPFX=$T/hd/h setarch -R ./hltas sm.smc /dev/null /dev/null 0 8000
python3 tools/tas/gen_cmp.py build $T/hd/h7941.ram $T/r2.in $T/r2.pk $T/r2.tr 7941 $T/gw
python3 tools/tas/gen_cmp.py run $T/gw 260000            # ~1.5 min
python3 tools/tas/gen_cmp.py cmp $T/gw $T/r2.tr 7941      # cambios de sala y tramos distintos
python3 tools/tas/gen_cmp.py ram $T/gw k $T/hd/h<7942+k>.ram [nombres]   # RAM entera de los dos tras la entrada k
```
(HL_DUMPPFX con ruta absoluta; `h<N>.ram` es la RAM de hl tras N pasos = la traza en N - 1 = la Genesis en k = N - 7942.)
`ram` detiene la Genesis con `md_test_halt_pos`, vuelca su RAM y compara variable por variable (vars_map.c) más
enemy_data, enemy_spawn_data y enemy_ram7800. Para buscar el primer cuadro distinto: bisección con `ram` sobre un
rango de volcados de hl (quitar el ruido: tilemaps, hdma, cinemáticas, CGADSUB).

Los tramos de un solo cuadro con la Genesis un cuadro adelantada (x/y que coinciden con hl en el cuadro siguiente)
son cuadros de lag de hl (la lógica quedó a medias en la traza): no son errores.

Errores encontrados y arreglados:
1. **Visor de salas en la ROM del TAS**: rellenaba la energía cada cuadro. Fuera con TEST_PAGE.
2. **`Samus_MoveY_Simple_` inventada** (samus_move.c, movimiento 0F agacharse/transición): solo movía con
   `samus_y_dir == 1`; el decomp ($90:92C7) mueve con cualquier dirección y antes revisa el inicio de la caída
   (Samus caía distinto en 9E9F, la sala de la morfosfera).
3. **Despachos con varios `case` seguidos (port.py)**: del switch del decomp solo se tomaba el último `case` de cada
   cuerpo. En `CallEnemyAi` faltaban las reacciones normales a la superbomba de $A0, $A2-$AA y $B2
   (Enemy_NormalPowerBombAI_XX): la bomba de poder no dañaba a esos enemigos (aviso "IA de enemigo sin portar").
   Con los tres, la Genesis sigue a hl hasta la entrada ~101300 (hl 109249, sala A0D2).

4. **RNG tras las puertas**: la puerta de la Genesis dura distinto y el RNG avanza cada cuadro de puerta, así que
   lo que sueltan los enemigos cambiaba (sala A0D2). Las anclas llevan ahora el RNG de hl (`k rng` por línea, tres
   palabras en TEST_ANCHORS). `RNGLOG=1 gen_cmp.py ram ...` muestra quién llamó a Random (md_rng_log, solo TEST).
5. **`jp -= n` en xlate.py**: el puntero de instrucciones avanza en bytes, `jp -= 3` (palabras) se traducía como 3
   bytes; ahora 2n (MaridiaSnail_Instr_5 leía una instrucción impar en D5A7).
6. **Enemigos $A2 congelados nunca se descongelaban** (sala 99F9, Bouncing Goofball): el `CallEnemyAi` a mano trataba
   $A2:800F (reacción al garfio) y $A2:8041 (Enemy_NormalFrozenAI_A2) como nullsubs. Solo $A2:804C lo es.
7. **Intro colgada según la posición del código** (no del TAS, salió en la regresión): el bucle de carga de grupos
   de intro_vblank releía `G->nseg` desde la ventana 7 tras cada DMA y podía leer basura; ahora se lee una vez.

8. **"Otro Mother Brain" detrás del fondo, a la derecha** (sala DD58, después del rayo arco iris): pedazos de tiles
   en el plano B que se veían por los huecos del BG1. md_rbeam.c guarda lo que hay debajo del rayo en
   cinematic_text_tilemap + 2528..3193, y en esa sala frz_hc (los congelados por cuadro, + 2880: las Rinkas) pisaba lo
   guardado; al quitar el rayo se reponían celdas ajenas. En DD58 frz_hc va ahora en + 3840 (FRZ_HC_OFF, también en
   zfrz_put). Cómo se encontró: capturas cada 300 cuadros en la pelea (retrorun `shot`), volcado de la VRAM
   (`dumpvram`) y del plano B celda por celda, y volcados de la RAM cuadro a cuadro hasta ver qué cambiaba lo guardado.
   (Probado y descartado: llevar el estado del rayo a la cola de md_scratch; la descompresión de los tiles de la sala,
   zebes_load_ops, la usa al entrar y terminó subiendo basura a los tiles del HUD.)
9. **Lo que sueltan los enemigos cambiaba de color según la sala**: EprojInit_F337 ($86:EF29) los dibuja con
   eproj_gfx_idx = 0, la paleta 5 del SNES (común y fija), pero mkzobj.py juntaba esos colores con los de los
   enemigos de cada sala en los 10 lugares de la línea 3 (el misil salía magenta en B283, verde en DA60, blanco en
   D95E). Ahora van a 5 anclas fijas de la paleta 5 (COMMON_ANCHORS: blanco, magenta, verde, gris, gris oscuro) que no
   se juntan entre ellas ni ceden su lugar; un enemigo de color parecido puede compartirlas. El reparto de las líneas
   en las salas de jefes se elige igual que antes (sin las anclas). Comprobado con recortes de las capturas en 22
   pares (tipo, sala) del TAS antes y después.

Resultado: la Genesis sigue a hl por todo el TAS hasta los créditos (estado $27 en la entrada 211445, sala 91F8).
De 206612 entradas comparadas, 120 distintas: 97 son cuadros de lag de hl y 23 cuadros sueltos (pose o x un cuadro
corrido) que se igualan en el siguiente. La lógica coincide.

10. **Claves de dibujo que faltaban en el recorrido** (avisos de `missing` de md_engine.c por todo el TAS: anillo
    md_missing_ring, traza con retrorun `trace`): de 37150 avisos y ~720 claves distintas a ~5800 y ~50.
    - 411 claves que nadie había visto (68 de enemigos, el banco por las referencias del spritemap en los bancos
      de la población; 227 de proyectiles; 113 de objetos de sprite) en res/snes_ref/zdraw.log.
    - El contador de la huida también en las salas de Tourian después de Mother Brain (DE4D, DE7A, DEA7, DEDE: un
      solo estado, sin el evento 0x0E; mkzobj.ESCAPE_TIMER_ROOMS).
    - La explosión de la muerte por contacto (16 claves) donde no entra en la VRAM de la sala (11 salas del
      recorrido, 48 estados en total): al juego común (mkzobj.common_entry, con los colores de la sala) y la Genesis
      la sube al depósito de los congelados (zebes_ep_frozen/zebes_ep_draw fuera de las salas por cuadro; su lugar
      se suelta un cuadro después, no FRZ_KEEP: cada cuadro suyo dura 2 y hay 3 lugares). Lo mismo con los
      proyectiles del recorrido estático que no entran (91F8 estado 9261: el polvo del despegue, que con los
      tiles del estado no dibuja nada; queda la clave vacía, como en los otros estados).
    - Mother Brain: con sus proyectiles nuevos el estado pasaba de 2047 tiles; en las salas por cuadro el número de
      tile pasa de 11 bits hasta stream_entries (mkzobj.tbits/tnum). Sus proyectiles con la paleta 6 en la línea
      del jefe: los colores del rayo (225-229) al más parecido de esa línea.
    - Crocomire: en la fase del esqueleto, la pieza con la paleta 0E00 (los ~46 cuadros mientras se copia) se dibuja
      con la de la paleta 0 (md_zebes.c, zebes_obj_draw_slow).
11. **Basura amarilla en el logo de arranque y en "1994"** (no del TAS: la regresión empieza en la intro y se salta
    el título): la toma 1 se cargaba en el plano B en el negro de antes del logo y ocupa las 64 columnas, así que el
    scroll de -256 no la escondía. Su mapa se dibuja ahora en los últimos cuadros antes de verse y nunca con sprites
    en pantalla (src/front/title.c, prep_job). Además el título y el menú ponen su página también en md_cur_page y
    md_hw_page (md_main.c, front_page).
12. **La lluvia salía marrón**: las motas usan un lugar libre de la línea 3 y las anclas del punto 9 llenaban todos
    en la sala de aterrizaje; en los estados con lluvia (FX 0x0A) el 8 queda libre (mkzobj.RAIN_SLOT) y la caché de
    conversiones (ck) separa los estados con y sin lluvia.
13. **Puntos que parpadeaban entre el HUD y la sala (91F8)**: eran motas de la lluvia en la primera línea de la sala,
    que por la consola (ZH_L0, MiSTer) todavía tiene los colores del HUD en la línea 3 (con el 7 salían verdes; con el
    15, negras). Con el 8 (en el HUD 0x668, casi el gris de las motas) ya no se notan; rain_post prueba primero el 8.

14. **`todo.sh`**: la ROM jugable, el TAS en el decomp y la ROM de la Genesis con el TAS, de una vez (ver README).
    Probado desde cero: s11.bin 195987 registros, 100 cajas; hl llega a los créditos (paso 219370); la Genesis
    compara 206687 entradas con 102 distintas (cuadros de lag de hl y sueltos) y llega a los créditos.

15. **Cadáveres de la sala de la bebé (DCB1)**: sus 22 claves (los enemigos secos que se pudren y la bebé) no
    entraban en la VRAM de la sala; DCB1 pasa a las salas por cuadro (mkzobj.STREAM_ROOMS), que ya llevan cadáveres
    (el cerebro de DD58). Quedan 2 cuadros sueltos de la bebé con el depósito lleno.
16. **Clave 5 (Samus de frente, $90:868D)**: el tile 0x21 de los sprites comunes ($9A:D200, kFrontTile de mkmd.py)
    con la línea de Samus (mismos índices) en FRONT_TILE, el último de la mitad de arriba de Samus, que en esa pose
    usa 8 de 16 (md_engine.c, DrawSamusFrontExtra y el vblank).
    Con 15 y 16 los avisos de claves en todo el TAS bajan de 5822 a 591 (40 claves, casi todas cuadros sueltos de
    DA60 y DD58 con el depósito por cuadro lleno). La Genesis sigue al decomp igual (206882 entradas, 109 distintas).
17. **Lo común bajo 0x300000 en las ROM de prueba**: el visor de salas solo con EXPFL=-DMD_VIEWER (viewer.h); en la
    regresión (intro, Ceres) no hacía nada y en el TAS iba apagado. Al crecer los datos de Zebes el sonido se reparte
    otra vez (make snd, o make full): la página 14 ya no queda libre.

18. **Auditoría de imagen SNES contra Genesis (Dec 17)**: 349 pares del recorrido + 50 del final; 28 hallazgos (14
    altos). Arreglados:
    - A12, el final decía "00%": la tabla de celdas del final (mkending.py) salía de una partida que solo mostró el
      "0" y el "%"; cualquier otra cifra quedaba en blanco (con 40 % se veía "0%"). Ahora lleva las 10 cifras de
      $8B:E741. El "GENESIS DOES..." queda.
    - A06, sala de Ridley de Ceres sin bloques ni piso: con la línea 1 de Ridley y el HUD usando 11 colores de la 3,
      a la sala le quedaban 18 para 47 (29 fundidos, todos los azules en uno). Como en Zebes, la línea 3 cambia debajo
      del HUD (mkmd.py hud_swap, kSrc3; md_engine.c: un paso más en la cadena del haze, marca 0xFFFF en md_hint, o
      md_hint_obj sin haze). Al fundir se pesa por los píxeles del color que se pierde.
      Ojo: más tiles de fondo corren RIDLEY_TILE_FIRST; hay que rehacer mkgetaway.py y md_cine.o (`.incbin`: make no
      lo sigue; `make full` sí).
    - A05, Phantoon pegado arriba con la onda: el plano B tomaba el scroll vertical del A (solo para el cielo).
    Queda de Ceres: todo algo más oscuro y verdoso que el SNES (el haze azul solo va al color de fondo).
    - A01/A02/M01, colores oscuros que salían grises o verde azulado (Norfair, arena de Maridia, el azul marino de
      Crateria y Brinstar): el nivel más cercano por canal llevaba el marrón (64,40,16) a (1,1,1) y el marino
      (0,16,48) a (0,1,1). Ahora (convert_rooms.py, `_dac_dark`, solo con el canal mayor < 128) se elige entre los dos
      niveles vecinos de cada canal el más cercano que guarda el orden de los canales que difieren bastante y la
      igualdad de los que son casi iguales (los grises quedan grises). Cambian 1443 de los 32768 colores, todos
      oscuros. El tinte (tint_cram) y los líquidos (lqc, kLqExt) componen en BGR555 y pasan por kCram555, así que
      usan la misma regla. Al bajar a 2 líneas (mkzebes.py) se pesa por uso en todas las salas (MM_USAGE_ALL), por los
      fondos BG2 de biblioteca (MM_BG2_WEIGHT) y por los bloques de ítems, con +1 para que lo que no se ve no decida.
      Los drops (paleta común 128-143) no tienen colores oscuros: no cambian. Queda: D4C2 sin el muro marrón del SNES
      (capas, no color) y el verde azulado muy oscuro de Maridia (0,16,8) que sale verde.
    - A03, Crocomire con el brazo, la garra y la bola magenta: sus piezas (paleta 7 de sprites) iban a la línea de
      los objetos (10 lugares para 39 colores) y sus rojos se juntaban con el magenta de la paleta 5. Ahora van a la
      línea de su cuerpo del BG2 (ROOM_SPR_PAL, como Kraid; su cuerpo usa la paleta 6 del BG, parecida: cada color
      al lugar más cercano, modo "near").
    - A04, Botwoon: el cuerpo blanco de la auditoría era un cuadro de destello, pero el cuerpo salía con franjas
      magenta y la cabeza magenta. Botwoon va en BOSS_PALETTES (su línea propia, los 8 juegos de
      Botwoon_HealthBasedPalHandling) y su cuerpo, que son proyectiles con la paleta 7, con él (BOSS_EPROJ_PAL).
      La sala va en una línea.
19. **Rayas en la consola (MiSTer) debajo de la caja de mensaje y entre el HUD y la sala (Norfair)**: escribir la
    CRAM con la imagen en curso deja en la consola un punto del color escrito donde está el haz (Genesis Plus GX no lo
    muestra); los 15 colores de la línea 3 seguidos eran una línea punteada. md_hint_obj, md_hint_msg y los pasos de
    hasta 16 colores de md_hint_lq los escriben de a 4 en el borrado horizontal (bit 2 del estado del VDP) de 4
    líneas seguidas; el paso de arriba de la caja salta 4 líneas antes (MB_PACE). Pendiente: los pasos de 48 y 64
    colores de la superficie del líquido (no entran en el borrado de sus 8 líneas) y el de Ceres (md_hint, marca
    0xFFFF). Visto también: al abrir una caja, un cuadro con un rectángulo rojo (15399 de la ROM TAS), y la puerta
    algo más oscura con la caja abierta.

## Pendiente (Genesis contra hl)
- DA60 y DD58: algunas claves que existen no se dibujan un cuadro suelto (el depósito por cuadro lleno).
- A0D2: wrecked_ship_robot_palanim_timer distinto (0x35 contra 0x15), cosmético.
- Comparar imágenes en puntos clave (pares SNES|Genesis por sala y jefe) y juntar los avisos nt_unimpl por sala.
