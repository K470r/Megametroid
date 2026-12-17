#!/bin/sh
# tools/tas/todo.sh [carpeta]   (por defecto work/tas)
#
# Todo de una vez, con tu ROM en sm/sm.smc (tools/check_rom.py) y las grabaciones de make_inputs.sh (work/inputs/env.sh):
#   1. megametroid.bin      la ROM jugable de la Genesis (make full; con TAS_SIN_FULL=1 solo make rom)
#   2. el TAS en el decomp  snes9x 1.43 corre el .smv de Cpadolf (nfull4.bin), mksync10.py lo pasa a registros del
#                           juego (s11.bin) y hltas (el decomp anclado al SNES) lo juega hasta los créditos:
#                           r.in (la entrada usada), r.tr (la traza), r.pk (lo puesto a mano), r.log
#   3. megametroid_tas.bin  la ROM de la Genesis que juega sola el TAS desde Ceres hasta los créditos
#                           (cualquier emulador de Genesis; gen_cmp.py build)
#   4. la comprobación      la ROM del TAS corrida en Genesis Plus GX y comparada cuadro a cuadro con el decomp
#                           (gen_cmp.py run/cmp; con TAS_SIN_CMP=1 no)
# Al final out/ queda con la ROM jugable (make rom). Todo lo que sale va a la carpeta (fuera del repositorio: sale de
# la ROM de Nintendo). Hace falta g++ con -m32 (gcc-multilib / g++-multilib) para snes9x 1.43 como la build de Windows;
# sin eso lo compila en 64 bits. Tiempo: ~25 min con make full, ~10 sin él. Detalles: tools/tas/NOTAS.md.
set -e
R=$(cd "$(dirname "$0")/../.." && pwd)
cd "$R"
W=${1:-work/tas}
mkdir -p "$W" && W=$(cd "$W" && pwd)
ROM=$R/sm/sm.smc
[ -f "$ROM" ] || { echo "falta tu ROM en sm/sm.smc (tools/check_rom.py)" >&2; exit 1; }
[ -f work/inputs/env.sh ] || { echo "falta work/inputs/env.sh (sh tools/inputs/make_inputs.sh)" >&2; exit 1; }
[ -d sm/src ] || { echo "falta el decomp en sm/src (sh tools/setup/setup_tools.sh)" >&2; exit 1; }
. work/inputs/env.sh
paso() { echo; echo "== $(date +%H:%M:%S) $*"; }

paso "1/5 ROM jugable"
if [ -n "$TAS_SIN_FULL" ]; then make rom > "$W/make.log" 2>&1; else make full > "$W/make.log" 2>&1; fi \
  || { tail -30 "$W/make.log"; exit 1; }
cp out/rom.bin "$W/megametroid.bin"
echo "   $W/megametroid.bin"

paso "2/5 snes9x 1.43 y el TAS en el SNES"
[ -x "$W/s9x/s9x143" ] || sh tools/tas/build_s9x143.sh "$W/s9x" > "$W/s9x_build.log" 2>&1 \
  || { tail -20 "$W/s9x_build.log"; exit 1; }
python3 tools/tas/smv_pad.py tools/tas/cpadolf-supermetroid-100.smv "$W/m1.smv"
(cd "$W" && S9X_NMI=1 ./s9x/s9x143 "$ROM" m1.smv 250000 nfull4.bin \
  998:2,79b:2,1f51:2,5e5:2,5b5:1,5b6:2,5b8:2,af6:2,afa:2,1c1f:2,e44:2 > s9x.log 2>&1)
python3 tools/tas/mksync10.py "$W/nfull4.bin" "$W/s11.bin" | tail -1 | sed 's/^/   registros, cajas: /'

paso "3/5 el decomp (hltas) siguiendo al SNES"
sh tools/tas/build.sh sm/src "$W/hltas" > "$W/hltas_build.log" 2>&1 || { tail -20 "$W/hltas_build.log"; exit 1; }
(cd "$W" && HL_DOORLOOK=1 HL_DOORRNG=1 HL_SYNCW=12 HL_RNGFIX=1 HL_SYNC=s11.bin HL_SYNCLOG=r.log HL_TRACE=r.tr \
  HL_OUT=r.in HL_POKELOG=r.pk setarch -R ./hltas "$ROM" /dev/null /dev/null 0 250000 > hltas.log 2>&1)
# S: el paso del primer estado 8 en Ceres (la Genesis del TAS empieza ahí, con la RAM del decomp)
S=$(python3 - "$W/r.tr" <<'EOF'
import struct, sys
d = open(sys.argv[1], 'rb').read()
H = [struct.unpack_from('<8Hi', d, i) for i in range(0, len(d) - 19, 20)]
cr = next((i for i, h in enumerate(H) if h[0] == 0x26), None)
sys.stderr.write('   %d cuadros del juego; créditos (estado $26): %s\n' % (len(H), cr if cr is not None else 'NO LLEGA'))
print(next(i for i, h in enumerate(H) if h[0] == 8) + 1)
EOF
)
mkdir -p "$W/hd"
(cd "$W" && HL_DOORLOOK=1 HL_DOORRNG=1 HL_SYNCW=12 HL_RNGFIX=1 HL_SYNC=s11.bin HL_SYNCLOG=/dev/null HL_TRACE=/dev/null \
  HL_OUT=/dev/null HL_DUMPFROM=$S HL_DUMPTO=$S HL_DUMPPFX="$W/hd/h" setarch -R ./hltas "$ROM" /dev/null /dev/null 0 \
  $((S + 60)) > /dev/null 2>&1)

paso "4/5 ROM de la Genesis con el TAS (desde el paso $S)"
python3 tools/tas/gen_cmp.py build "$W/hd/h$S.ram" "$W/r.in" "$W/r.pk" "$W/r.tr" $S "$W/gen"
cp "$W/gen/tas.bin" "$W/megametroid_tas.bin"
echo "   $W/megametroid_tas.bin"

if [ -z "$TAS_SIN_CMP" ]; then
  paso "5/5 la Genesis contra el decomp, cuadro a cuadro"
  python3 tools/tas/gen_cmp.py run "$W/gen" 260000
  python3 tools/tas/gen_cmp.py cmp "$W/gen" "$W/r.tr" $S > "$W/cmp.txt"
  tail -4 "$W/cmp.txt"
else
  paso "5/5 (sin comparación: TAS_SIN_CMP)"
fi

make rom > "$W/make2.log" 2>&1   # out/ otra vez con la ROM jugable
echo
echo "Listo en $W:"
echo "  megametroid.bin       la ROM jugable"
echo "  megametroid_tas.bin   la ROM que juega sola el TAS (Ceres -> créditos)"
echo "  r.tr r.in r.log       el TAS en el decomp (traza, entrada, anclaje)"
