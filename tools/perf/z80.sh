#!/bin/bash
# z80.sh etiqueta escena [EXPFL de más]: cuántas veces el 68000 para el Z80 y cuántas muestras PCM toca el XGM2 en cada
# cuadro (docs/55, "El mando y el Z80"). Escena: intro o ceres (las entradas de regress.sh). Compila la ROM de prueba
# con MD_Z80MEAS (los contadores de md_snd.c, con --wrap de las funciones del bus del Z80 de SGDK) y la corre con
# retrorun: `trace` de los contadores, `ztrace` de la RAM del Z80, las filas de la imagen (como regress.sh) y el audio
# (RR_WAV). Después: python3 tools/perf/z80.py $WORK/etiqueta_escena [desde-hasta ...] (cuadros del motor).
#   WORK (salida; work/z80)  RETRORUN (uno con ztrace: tools/emu_harness/retrorun.c)
set -e
L=$1; SC=$2; X=$3
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
WORK=${WORK:-$ROOT/work/z80}
RETRORUN=${RETRORUN:-$ROOT/tools/bin/retrorun}
CORE=${CORE:-$ROOT/tools/bin/genesis_plus_gx_libretro.so}
mkdir -p $WORK
case $SC in
  intro) IN=intro.s; EE="TEST_INTRO=1"; FR=9000 ;;
  ceres) IN=full.s; EE=""; FR=10900 ;;
  *) echo "escena desconocida: $SC"; exit 2 ;;
esac
cp $ROOT/tests/regress/inputs/$IN $ROOT/res/gen/md/test_input.s
(cd $ROOT && env TEST=1 $EE EXPFL="-DMD_Z80MEAS $X" \
   LDFL="-Wl,--wrap=Z80_requestBus -Wl,--wrap=Z80_getAndRequestBus -Wl,--wrap=JOY_update" make rom > $WORK/build_${L}_$SC.log 2>&1)
P=$WORK/${L}_$SC
cp $ROOT/out/rom.bin $P.bin; cp $ROOT/out/rom.out $P.out
A=$(m68k-linux-gnu-nm $P.out | awk '$3=="md_z80_halts"{print $1}')
F=$(m68k-linux-gnu-nm $P.out | awk '$3=="md_shown_frame"{print $1}')
printf "trace $P.halts ${A:4}:8,${F:4}:2\nztrace $P.z80\nrowhashseq $P.rows $F\nhold $FR -\nunrowhashseq\nuntrace\nunztrace\n" > $P.txt
RR_WAV=$P.wav $RETRORUN $CORE $P.bin $P.txt > /dev/null 2>&1
echo "$P: listo"
