# TAS del SNES en hlref y en la Genesis (en curso)

El usuario tiene un TAS del SNES (100 %, con glitches; `.smv` de snes9x 1.43, **no va en el repo**). La idea:
reproducirlo en hlref (el decomp) anclado al SNES, y después en la ROM de prueba de la Genesis, para comparar la
partida entera y arreglar la Genesis.

## Todo de una vez: `tools/tas/todo.sh`

Con tu ROM en `sm/sm.smc` y lo de `make_inputs.sh` (`work/inputs/env.sh`):

    sh tools/tas/todo.sh            # deja todo en work/tas (~35 min; TAS_SIN_FULL=1: sin make full, ~10)

- `work/tas/megametroid.bin`: la ROM jugable.
- `work/tas/megametroid_tas.bin`: la ROM que juega sola el TAS desde Ceres hasta los créditos (cualquier emulador
  de Genesis).
- `work/tas/r.tr`, `r.in`, `r.log`: el TAS en el decomp (hltas) siguiendo al SNES hasta los créditos.
- `work/tas/cmp.txt`: la Genesis contra el decomp cuadro a cuadro (Genesis Plus GX).

Para grabarlo en video (1080p, píxeles nítidos, sonido; ~1 h para la partida entera, ~1 GB libre a la vez):

    sh tools/tas/video.sh           # work/tas/megametroid_tas.bin -> work/tas/megametroid_tas.mp4
    DESDE=20000 CUADROS=3000 sh tools/tas/video.sh   # un trozo, para probar

Hace falta `ffmpeg` y Pillow. Variables: `ESCALA` (4), `CALIDAD` (CRF 16), `TRAMO` (3000 cuadros por tramo).

Además de lo del README principal hace falta `g++` y `zlib1g-dev`. snes9x 1.43 se compila en 64 bits
(`build_s9x143.sh`, rama snes9x-143-v17). La de 32 bits (`build_s9x143_32.sh`) necesita gcc-multilib, que en Ubuntu
desinstala gcc-m68k-linux-gnu.

## Piezas

1. **snes9x-rr 1.43** (se baja y compila aparte, fuera del repo). Cambios:
   - En `cpuops.cpp`, `S9xOpcode_NMI` empieza con `memcpy(g_nmiram, Memory.RAM, 0x20000)`. Esa es la foto NMI: el fin
     de la lógica del cuadro. La foto de la línea 0 cae a mitad del cuadro y no sirve.
   - `s9x_main.cpp` es el `main.cpp` del frontend. Variables de entorno:
     - `S9X_NMI=1`: las trazas y los volcados usan la foto NMI.
     - `S9X_DUMP=lista` con `S9X_DUMPPFX=pfx`: vuelca la RAM de esos cuadros.
     - Traza: `s9x143 rom m1.smv N salida dir:tam,...`.
   - El `.smv` sincroniza entero con un cuadro en cero agregado al principio (`m1.smv`).
   - Traza usada:
     ```
     S9X_NMI=1 ./s9x143 sm.smc m1.smv 250000 nfull4.bin 998:2,79b:2,1f51:2,5e5:2,5b5:1,5b6:2,5b8:2,af6:2,afa:2,1c1f:2,e44:2
     ```
2. **`mksync10.py nfull4.bin s10.bin`**: registros de 12 palabras, uno por cuadro de juego del SNES. Cada registro
   tiene la entrada, el estado/sala/cinemática de antes, el RNG de antes y de después, los contadores y
   `random_enemy_counter`.
   - Los cuadros con lag se saltan, salvo los que cambian el RNG.
   - Las cajas de mensaje van sintetizadas: 373 cuadros sin entrada, los de la tecla y 13 al cerrar. Van marcadas con
     `0xB0C5` en el campo 4. En el SNES duran 380 + tecla + 18 por el lag de la consola.
3. **`hltas.c`**: hlref anclado a esos registros. Se compila con
   `sh build.sh sm/src salida`, que aplica `patch_decomp.py` y quita el filtro L+R/U+D de `sm_rtl.c`.
   - Corrida:
     ```
     HL_DOORRNG=1 HL_SYNCW=12 HL_RNGFIX=1 HL_SYNC=s10.bin HL_SYNCLOG=q.log HL_TRACE=q.tr \
       HL_OUT=q.in HL_POKELOG=q.pk setarch -R ./hltas sm.smc /dev/null /dev/null 0 69000
     ```
   - Anclaje: al cambiar estado/sala/cinemática se busca el primer registro con la misma clave.
   - En el estado 8 se resincroniza por el RNG (NextRandom corre una vez por vuelta del juego).
   - `HL_RNGFIX`: al entrar al estado 8 pone el RNG del SNES (el inverso de NextRandom) y los contadores 5B5/5B6/5B8
     y E44.
   - `HL_DOORRNG`: al cambiar de sala en una puerta pone el RNG del SNES, porque la carga de la sala inicia los
     enemigos con él.
   - Después de cada caja: salta al primer registro que cambia el RNG de verdad (`REALCH`), sin las fotos de un cuadro
     con lag a mitad de la lógica.
   - `HL_POKELOG`: escribe lo que se cambió a mano (`cuadro dirección valor`) para la Genesis.
   - `HL_DUMPEVERY` / `HL_DUMPFROM..TO`: vuelcan la RAM.
4. **Comparación:**
   - `cmp2.py q.tr s10.bin 12`: cambios de sala, hl contra SNES.
   - `dense2.py q.tr s10.bin 12 a b`: cuadro a cuadro.
   - `energy.py`: la energía.
   - `rdiff.py s0 s1 off` y `nmicmp.py`: RAM, sin las variables `REMOVED_`.
   - Estos scripts leen `../s9xb/nfull.bin` (traza NMI vieja: `998,79b,a1c,af6,afa,5e5,9c2` + lag + mando, 20 bytes
     por cuadro). Hay que rehacerla o cambiar la ruta.

## Errores del decomp encontrados con el TAS (ya arreglados en hlref y en la Genesis)

- **`Ridley_Func_104..107`**: les faltaba el acarreo encadenado del SNES (`tools/port/ridley_carry.py`).
- **`RestorePpuForMessageBox` ($85:861A)**: le faltaban `HdmaObjectHandler` + `HandleSoundEffects` al final
  ($85:8692). Sin eso, la lava de Norfair y el RNG quedaban un paso atrás después de cada caja.

## Hasta dónde llega la sincronía SNES/decomp

hl cuadro ~68896 (SNES ~76877, sala A37C, Norfair alto). Para entonces ya pasó Ceres, Crateria, Brinstar, Norfair,
Kraid (A59F), el traje Varia (A6E2) y el camino de vuelta.

En el hl cuadro 68897 el RNG se adelanta un paso:
- Hay un proyectil enemigo (eproj, 1A5B/1AA3/1B9D) distinto desde antes.
- En 76289 la lista de enemigos activos (17AC) también es distinta.

Samus muere más adelante en hl (estado 5 en hl 79737). `UNUSED_word_7E0E46` y los temporizadores de los objetos HDMA
(18E4) también difieren: las puertas duran distinto por el sonido. Es inofensivo.

## Genesis (a medio hacer cuando se paró)

- `Makefile`:
  - `TEST_PAGE=n`: la entrada de prueba (RLE) y los pokes van en la página n del SSF2 (sección `.bank<n>`).
    `md_main.c` (`test_rd`) la pone en la ventana 7 solo para leer.
  - `TEST_POKES=archivo`: tabla `kTestPokes` (cuadro, dirección, valor) aplicada con `nt_ram_set_w`
    (`MD_TEST_POKE_TABLE`).
- **Falta compilarlo con `TEST=1 TEST_PAGE=25 TEST_POKES=...` y probarlo**:
  1. Estado inicial: la RAM de hl después del cuadro 7957 (el primer cuadro con estado 8 en Ceres: `HL_DUMPFROM=7958`
     da `h7958.ram`). Armar una grabación falsa: 0x30000 bytes de cabecera + 2 + RAM. Después
     `host/mkinit falsa.bin 0 res/gen/md` reemplaza `init_state.bin`; guardar el original.
  2. Entrada: `q.in` (palabras en el formato de hl) desde el índice 7958, pasada a los bits del SNES como en
     `tools/compare/partida.sh`, en `res/gen/md/test_input.s`. Son 61042 cuadros; `test_pos` es u16.
  3. Pokes: `q.pk` con el cuadro menos 7958.
  4. Comparar la Genesis con hl. Mirar el ±1 en el cuadro inicial comparando la posición de Samus en los primeros
     cuadros.
