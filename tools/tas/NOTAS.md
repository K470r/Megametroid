# Notas de trabajo: TAS SNES vs decomp vs Genesis

Se actualiza con cada commit. Lo que está aquí está en GitHub; nada queda solo en la máquina.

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

## Pendiente
- Correr el TAS en s9x143 hasta los créditos.
