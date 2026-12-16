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
