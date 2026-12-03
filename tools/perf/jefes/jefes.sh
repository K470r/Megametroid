#!/bin/sh
# MegaMetroid — rendimiento de cada jefe en su pelea grabada, en ciclos del 68000 (docs/44).
#
# La entrada de prueba se lee por cuadro del motor (md_main.c): con la misma grabación la pelea es la misma aunque una
# versión pierda más cuadros, así que los ciclos de trabajo por cuadro del motor se pueden comparar entre versiones
# (los cuadros perdidos sueltos no: cambian con la disposición del código).
#
# Uso: jefes.sh nombre [jefes...]          (sin jefes: todos; lista abajo, JEFES)
#   nombre: carpeta del resultado, work/perf/jefes/<nombre>/ (un .rep por jefe y resumen.txt)
#   VAR_FL: más -D para esta versión (p. ej. VAR_FL=-DALGO para medir una variante), J: en paralelo (4),
#   RESUMEN=1: solo rehace resumen.txt con lo ya medido
#   (dibujo de enemigos: zebes_obj*, zfrz_put, DrawEnemy*, md_putrecs*, WriteEnemyOams, DrawOneEnemy; md_putrecs
#   también lo usan los proyectiles enemigos)
# Comparar dos: python3 tools/perf/jefes/cmp.py nombre_a nombre_b [jefe]
#
# Cada jefe: in_z2.txt (el bot hasta Zebes) + su entrada, el salto a la puerta en el cuadro de la entrada 12764 y la
# posición (como tools/compare/lado_a_lado.sh); se miden los cuadros del motor [E0, E0 + N) con dos corridas del núcleo
# con perfil restadas: la ROM de prueba se detiene sola al terminar el cuadro del motor que se le escribe en
# md_test_halt_at (md_main.c), sin interrupciones (md_test_halt cuenta como espera). Así las dos versiones miden
# exactamente los mismos cuadros de la pelea; los cuadros de la consola salen de md_test_vcount (md_vint).
# resumen.txt, por jefe: jefe cuadros_motor perdidos trabajo/cuadro dibujo_enemigos/cuadro %cuadro: ciclos de la CPU
# por cuadro del motor, los cuadros perdidos en la ventana (los de la consola menos los del motor; aproximado) (el perfil de gpgx_prof cuenta ciclos del reloj maestro: 7 por ciclo de la CPU) y el trabajo
# como % de un cuadro de la consola (127841 ciclos: 7,67 MHz / 60). Trabajo: todo menos la espera del cuadro
# (md_cone_idle, md_wait_free, md_test_halt)
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
NOMBRE=${1:?uso: jefes.sh nombre [jefes...]}; shift
W=$ROOT/work/perf/jefes/$NOMBRE; mkdir -p $W
GT="-DMD_TEST_GOD -DMD_TEST_ITEMS=0 -DMD_TEST_BEAMS=0x100B -DMD_TEST_POKES={12764,0x9C2,0x3E7},{12764,0x9C4,0x3E7}"
KP="{12743,0x9C6,50},{12743,0x9C8,50},{12743,0x9CA,20},{12743,0x9CC,20}"
MBP="{12750,0xD820,4},{12764,0x9C2,0x3E7},{12764,0x9C4,0x3E7},{14543,0xFCC,0x12C},{21193,0xFCC,0x64},{21193,0x9C2,0x3E7}"
# jefe|entrada (tools/compare, o gen:...)|puerta|x|y|cuadro de la posición (- sin)|-D|cuadros del motor a medir
JEFES="torizo|torizo_in.txt|8BC2|60|160|170||6000
spore|gen:spore|8D2A|0|0|-|$GT|5000
kraid|gen:kraid|91B6|80|443|170|-DMD_TEST_SETXY_SCROLL -DMD_TEST_GOD -DMD_TEST_ITEMS=0x1004 -DMD_TEST_HUD_ITEM=1 -DMD_TEST_POKES=$KP|1500
crocomire|gen:croco|93D2|1150|160|170|-DMD_TEST_GOD|4000
phantoon|phantoon_in.txt|A2AC|80|150|170|$GT|6000
botwoon|botwoon_in.txt|A774|200|150|170|$GT|6000
draygon|draygon_in.txt|A924|100|400|170|$GT|6000
golden|golden_in.txt|9A86|300|370|170|$GT|5000
ridley|ridley_in.txt|9A62|60|400|170|$GT|8000
motherbrain|motherbrain_in.txt|AAE0|28|130|170|-DMD_TEST_ITEMS=0 -DMD_TEST_BEAMS=0x100B -DMD_TEST_AMMO=99 -DMD_TEST_HUD_ITEM=2 -DMD_TEST_POKES=$MBP|8000"
FROM=23500; WARP_N=21; T0=10757                  # (como lado_a_lado.sh)
WA=$((FROM + WARP_N - T0))                        # cuadro de la entrada del salto (12764)
E0=$((WA + 600))                                  # primer cuadro del motor medido (md_frame_count va uno detrás
                                                  # del cuadro de la entrada): 600 después del salto
export E0
if [ "$1" = "--una" ]; then                       # (interno: las dos corridas de un jefe ya compilado)
  J_=$2; N=$3
  sym() { A_=$(awk -v n=$1 '$3==n{print $1}' $W/$J_.sym); echo $((0x$A_ & 0xFFFF)); }
  FC=$(sym md_frame_count); HA=$(sym md_test_halt_at)
  H=$((E0 + E0 / 10 + 2 * N + 600))               # (de sobra: la ROM se detiene sola en el cuadro pedido)
  for x in a b; do
    T=$E0; [ $x = b ] && T=$((E0 + N))
    printf "hold 50 -\npoke %X %X 2\nhold $H -\ndumpram $W/$J_.$x.ram\n" $HA $T > $W/$J_.$x.txt
    MM_PROF=$W/$J_.$x.prof $ROOT/tools/bin/retrorun $ROOT/tools/bin/gpgx_prof/genesis_plus_gx_libretro.so \
      $W/$J_.bin $W/$J_.$x.txt > /dev/null 2>&1
  done
  python3 - $W $J_ $N $FC $E0 <<'PY'
import struct, sys
W, j, n, fc, e0 = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:])
def ld(x):
    d = open(f'{W}/{j}.{x}.prof', 'rb').read(); return struct.unpack(f'<{len(d) // 4}I', d)
g = lambda d, a: d[a] | d[a + 1] << 8
ra, rb = (open(f'{W}/{j}.{x}.ram', 'rb').read() for x in 'ab')
if (g(ra, fc), g(rb, fc)) != (e0, e0 + n):
    sys.exit(f'{j}: no llegó a los cuadros del motor {e0} y {e0 + n} (llegó a {g(ra, fc)} y {g(rb, fc)})')
A, B = ld('a'), ld('b')
open(f'{W}/{j}.prof', 'wb').write(struct.pack(f'<{len(A)}I', *[max(0, y - x) for x, y in zip(A, B)]))
# los cuadros de la consola hasta detenerse: todo lo corrido menos lo detenido (md_test_halt hasta el símbolo que
# sigue), 896040 ciclos del reloj maestro por cuadro (3420 x 262). Aproximado: da ~1,5 % menos (Spore Spawn, que casi
# no pierde, sale en -79 de 5000); lo detenido sin interrupciones el perfil no lo cuenta entero (no sirve para medir)
sy = sorted((int(l.split()[0], 16), l.split()[2]) for l in open(f'{W}/{j}.sym') if len(l.split()) >= 3 and l.split()[1] in 'TtWw')
h0 = [a for a, nm in sy if nm == 'md_test_halt'][0]; h1 = min(a for a, _ in sy if a > h0)
run = lambda P: sum(P) - sum(P[h0 // 2:h1 // 2])
open(f'{W}/{j}.frames', 'w').write('%d %d\n' % (round((run(B) - run(A)) / 896040), n))   # consola, motor
PY
  python3 $ROOT/tools/emu_harness/prof_report.py $W/$J_.prof $W/$J_.sym 100000 > $W/$J_.rep
  rm -f $W/$J_.a.* $W/$J_.b.*; [ -n "$KEEP_PROF" ] || rm -f $W/$J_.prof   # (KEEP_PROF=1: el perfil por dirección, para hot.py)
  exit 0
fi
cd $ROOT
[ -f work/inputs/env.sh ] && . work/inputs/env.sh
SEL=${*:-$(echo "$JEFES" | cut -d'|' -f1)}
[ -n "$RESUMEN" ] || {
for J_ in $SEL; do
  L=$(echo "$JEFES" | grep "^$J_|") || { echo "jefe desconocido: $J_"; exit 1; }
  IFS='|' read -r _ PAT DOOR X Y XYN FL N <<EOF
$L
EOF
  case $PAT in                                    # (las que no tienen grabación: un patrón sencillo)
    gen:spore) { echo "300 -"; for i in $(seq 1 200); do echo "2 UX"; echo "18 U"; done; } > $W/$J_.in ;;
    gen:kraid) { echo "300 -"; for i in $(seq 1 60); do echo "2 X"; echo "18 -"; done; } > $W/$J_.in ;;
    gen:croco) echo "4000 -" > $W/$J_.in ;;
    *) cp tools/compare/$PAT $W/$J_.in ;;
  esac
  cat tools/snes_ref/ceres_bot/in_z2.txt $W/$J_.in > $W/$J_.full
  python3 - $W/$J_.full $T0 res/gen/md/test_input.s <<'P'
import sys
B = {'B': 1, 'Y': 2, 's': 4, 'S': 8, 'U': 16, 'D': 32, '<': 64, '>': 128, 'A': 256, 'X': 512, 'L': 1024, 'R': 2048}
SN = [0x8000, 0x4000, 0x2000, 0x1000, 0x800, 0x400, 0x200, 0x100, 0x80, 0x40, 0x20, 0x10]
v = []
for l in open(sys.argv[1]):
    p = l.split()
    if not p: continue
    x = 0
    for ch in (p[1] if len(p) > 1 else ''): x |= B.get(ch, 0)
    v += [sum(m for i, m in enumerate(SN) if x & (1 << i))] * int(p[0])
v = v[int(sys.argv[2]):]
with open(sys.argv[3], 'w') as o:
    o.write("    .section .rodata\n    .align 2\n    .global kTestInputLen\nkTestInputLen:\n    .word %d\n    .global kTestInput\nkTestInput:\n" % len(v))
    for i in range(0, len(v), 16): o.write("    .word " + ",".join("0x%04X" % x for x in v[i:i + 16]) + "\n")
P
  XYFL=""
  [ "$XYN" != "-" ] && XYFL="-DMD_TEST_SETXY_AT=$((FROM + XYN - T0)) -DMD_TEST_SETXY_X=$X -DMD_TEST_SETXY_Y=$Y"
  env TEST=1 EXPFL="-DMD_TEST_WARP_AT=$WA -DMD_TEST_WARP_DOOR=0x$DOOR $XYFL $FL $VAR_FL" make rom > $W/$J_.build.log 2>&1 \
    || { echo "$J_: no compila ($W/$J_.build.log)" >&2; rm -f res/gen/md/test_input.s; exit 1; }
  cp out/rom.bin $W/$J_.bin; m68k-linux-gnu-nm out/rom.out > $W/$J_.sym; [ -n "$KEEP_PROF" ] && cp out/rom.out $W/$J_.out
  echo "$J_ $N"
done > $W/cola.txt
rm -f res/gen/md/test_input.s                     # (la ROM normal no la lleva: make rom la vuelve a armar sin ella)
W=$W xargs -P ${J:-4} -L 1 sh $0 "$NOMBRE" --una < $W/cola.txt
}
for J_ in $SEL; do
  [ -f $W/$J_.rep ] || continue
  awk -v j=$J_ 'FNR==NR{n=$1; m=$2; next} {t+=$2} $3=="md_cone_idle"||$3=="md_wait_free"||$3=="md_test_halt"{i+=$2}
    $3~/^(zebes_obj|zfrz_put|DrawEnemy|md_putrecs|WriteEnemyOams|DrawOneEnemy)/{d+=$2}
    END{printf "%-12s %6d %6d %9d %9d %5.1f\n", j, m, n-m, (t-i)/m/7, d/m/7, (t-i)/m/7*100/127841}' $W/$J_.frames $W/$J_.rep
done > $W/resumen.txt
echo "jefe         motor perdidos trabajo/cuadro dibujo_enemigos/cuadro %cuadro  ($W)"
cat $W/resumen.txt
