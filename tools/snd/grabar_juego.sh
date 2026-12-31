#!/bin/sh
# grabar_juego.sh CARPETA [ESCENA [CUADROS]]: la ROM de prueba (TEST=1) con el sonido que hay en res/gen, jugada en
# Genesis Plus GX (retrorun) con la entrada de tests/regress/inputs; graba CARPETA/ESCENA.wav (44 100 Hz, estéreo) y la
# traza ESCENA_tr.bin (md_shown_frame y md_snd_ev: en qué cuadro de la consola se pide cada pista, para juego.py).
# ESCENA: intro (TEST_INTRO=1, intro.s, 7900 cuadros: el prólogo entero), ceres (full.s, 11 600) o titulo (la ROM
# normal, sin tocar el mando: el logo y la línea de tiempo del título, 3400 cuadros; la música del título suena
# 0-39 s y la secuencia vuelve a empezar; docs/55 "El título, repaso completo"). Deja la ROM en
# CARPETA/ESCENA.bin y res/gen/md/test_input.s como estaba. Compila: no correr con otro make ni con la regresión.
# SOLO_MUSICA=1: sin los efectos (MD_SND_NOSFX), para medir la música sola contra el SNES con solo los pedidos de
# música (docs/55 "Ceres, repaso completo"). Todo lo que graba es de la ROM: no va a git (docs/55 "El prólogo").
# ESCENA tas: la partida del TAS (tools/tas/gen_cmp.py build desde el primer estado 8 en Ceres) con TAS=carpeta que
# tenga hd/h7941.ram, r.in, r.pk y r.tr (tools/tas/NOTAS.md); 13 100 cuadros por defecto: Ceres, la llegada a Zebes y
# Crateria y Brinstar azul antes de que despierte (docs/55 "Crateria antes de despertar"). Graba CARPETA/tas.wav.
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
W=$1; ESC=${2:-intro}
case $ESC in
  intro) IN=intro.s; EXTRA="TEST_INTRO=1"; FR=${3:-7900} ;;
  ceres) IN=full.s; EXTRA=""; FR=${3:-11600} ;;
  titulo) IN=; EXTRA=""; FR=${3:-3400} ;;
  tas) FR=${3:-13100} ;;
  *) echo "escena: intro, ceres, titulo o tas"; exit 1 ;;
esac
mkdir -p "$W"
if [ "$ESC" = tas ]; then
  [ -n "$TAS" ] || { echo "tas: falta TAS=carpeta del TAS"; exit 1; }
  if [ -n "$SOLO_MUSICA" ]; then export EXPFL=-DMD_SND_NOSFX; fi
  python3 "$ROOT/tools/tas/gen_cmp.py" build "$TAS/hd/h7941.ram" "$TAS/r.in" "$TAS/r.pk" "$TAS/r.tr" 7941 "$W" \
    > "$W/build_tas.log" 2>&1 || { echo "tas: no compila ($W/build_tas.log)"; exit 1; }
  A=$(awk '$3=="md_shown_frame"{print substr($1,length($1)-3)}' "$W/tas.sym")
  E=$(awk '$3=="md_snd_ev"{print substr($1,length($1)-3)}' "$W/tas.sym")
  printf "trace $W/tas_tr.bin $A:2,$E:4\nhold $FR -\n" > "$W/tas.txt"
  RR_WAV="$W/tas.wav" "$ROOT/tools/bin/retrorun" "$ROOT/tools/bin/genesis_plus_gx_libretro.so" "$W/tas.bin" "$W/tas.txt" > /dev/null 2>&1
  echo "grabado $W/tas.wav"; exit 0
fi
cp "$ROOT/res/gen/md/test_input.s" "$W/test_input.orig.s"
if [ -n "$IN" ]; then cp "$ROOT/tests/regress/inputs/$IN" "$ROOT/res/gen/md/test_input.s"; T=1; else T=; fi
if [ -n "$SOLO_MUSICA" ]; then EXTRA="$EXTRA EXPFL=-DMD_SND_NOSFX"; fi
if ! env TEST=$T $EXTRA make -C "$ROOT" rom > "$W/build_$ESC.log" 2>&1; then
  cp "$W/test_input.orig.s" "$ROOT/res/gen/md/test_input.s"; echo "$ESC: no compila ($W/build_$ESC.log)"; exit 1
fi
cp "$W/test_input.orig.s" "$ROOT/res/gen/md/test_input.s"
cp "$ROOT/out/rom.bin" "$W/$ESC.bin"
A=$(m68k-linux-gnu-nm "$ROOT/out/rom.out" | awk '$3=="md_shown_frame"{print substr($1,length($1)-3)}')
E=$(m68k-linux-gnu-nm "$ROOT/out/rom.out" | awk '$3=="md_snd_ev"{print substr($1,length($1)-3)}')
printf "trace $W/${ESC}_tr.bin $A:2,$E:4\nhold $FR -\n" > "$W/$ESC.txt"
RR_WAV="$W/$ESC.wav" "$ROOT/tools/bin/retrorun" "$ROOT/tools/bin/genesis_plus_gx_libretro.so" "$W/$ESC.bin" "$W/$ESC.txt" > /dev/null 2>&1
echo "grabado $W/$ESC.wav"
