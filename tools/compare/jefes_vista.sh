#!/bin/sh
# MegaMetroid — cada jefe en su pelea y su muerte, Genesis | SNES del mismo cuadro del motor (docs/51).
#
# Como tools/perf/jefes/jefes.sh (la misma entrada, salto y posición), con la vida del jefe (enemigo 0, $0F8C) puesta
# en VIDA en el cuadro de la entrada POKE_N: la pelea grabada lo vence pronto y se ve su muerte. En la Genesis
# (MD_TEST_POKES) y en el SNES (hlref HL_POKE_AT) en el mismo cuadro del motor; los rayos del SNES como los de la ROM
# de prueba (HL_POKE 09A6/09A8). Capturas: la Genesis cada PASO cuadros de la consola y md_shown_frame de cada uno
# (trace); el SNES todos los cuadros de la ventana. Pares: tools/compare/mont.py (en work/vista/<jefe>).
#
# Uso: jefes_vista.sh jefe [jefe...]    (jefes de jefes.sh; motherbrain y crocomire no: su muerte es otra cosa)
#   VIDA (1), POKE_N (cuadro de la entrada; por omisión 600 después del salto), DESDE (13500: primer cuadro de la
#   consola de la Genesis capturado), N (3000 cuadros de la consola), PASO (6), EXTRA (más -D para la Genesis),
#   HLX (más variables para hlref, p. ej. "HL_POKE_AT=..."), PATF (otra entrada en lugar de la del jefe), HLPOKE
#   (más palabras de la RAM al empezar en el SNES), VIDA=- (sin tocar la vida), SXY=n:x:y (otra posición de Samus;
#   SXY=- sin moverla)
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd $ROOT; [ -f work/inputs/env.sh ] && . work/inputs/env.sh
J=$(sed -n '/^JEFES="/,/"$/p' tools/perf/jefes/jefes.sh | sed 's/^JEFES="//; s/"$//')
GT="-DMD_TEST_GOD -DMD_TEST_ITEMS=0 -DMD_TEST_BEAMS=0x100B -DMD_TEST_POKES={12764,0x9C2,0x3E7},{12764,0x9C4,0x3E7}"
KP="{12743,0x9C6,50},{12743,0x9C8,50},{12743,0x9CA,20},{12743,0x9CC,20}"
MBP=$(sed -n 's/^MBP="\(.*\)"$/\1/p' tools/perf/jefes/jefes.sh)
FROM=23500; WARP_N=21; T0=10757; WA=$((FROM + WARP_N - T0))
PN=${POKE_N:-$((WA + 600))}; VIDA=${VIDA:-1}
for JF in "$@"; do
  L=$(echo "$J" | grep "^$JF|") || { echo "jefe desconocido: $JF"; exit 1; }
  IFS='|' read -r _ PAT DOOR X Y XYN FL _ <<FIN
$L
FIN
  FL=$(echo "$FL" | sed "s/\$GT/$GT/; s/\$KP/$KP/; s/\$MBP/$MBP/")
  [ -n "$SXY" ] && IFS=: read -r XYN X Y <<FIN
$SXY
FIN
  W=$ROOT/work/vista/$JF; rm -rf $W; mkdir -p $W/gen $W/snes
  case $PAT in
    gen:spore) { echo "300 -"; for i in $(seq 1 200); do echo "2 UX"; echo "18 U"; done; } > $W/in.pat ;;
    gen:kraid) { echo "300 -"; for i in $(seq 1 60); do echo "2 X"; echo "18 -"; done; } > $W/in.pat ;;
    gen:*) echo "4000 -" > $W/in.pat ;;
    *) cp tools/compare/$PAT $W/in.pat ;;
  esac
  [ -n "$PATF" ] && cp $PATF $W/in.pat           # (PATF: otra entrada para el jefe)
  echo "8000 -" >> $W/in.pat                       # (que las dos sigan después del patrón: el SNES para al acabar)
  cat tools/snes_ref/ceres_bot/in_z2.txt $W/in.pat > $W/in.txt
  # la vida: en los -D de la Genesis se suma a MD_TEST_POKES (o se agrega)
  P="{$PN,0xF8C,$VIDA}"
  [ "$VIDA" = "-" ] && P=""                       # (VIDA=-: sin tocarla; Crocomire no muere por daño)
  [ -n "$P" ] && case "$FL" in
    *MD_TEST_POKES=*) FL=$(echo "$FL" | sed "s/-DMD_TEST_POKES=\([^ ]*\)/-DMD_TEST_POKES=\1,$P/") ;;
    *) FL="$FL -DMD_TEST_POKES=$P" ;;
  esac
  FL="$FL $EXTRA"
  HLSXY=""; XYFL=""
  [ "$XYN" != "-" ] && { HLSXY="HL_SETXY=$XYN:$X:$Y"; XYFL="-DMD_TEST_SETXY_AT=$((FROM + XYN - T0)) -DMD_TEST_SETXY_X=$X -DMD_TEST_SETXY_Y=$Y"; }
  case "$FL" in *SETXY_SCROLL*) HLSXY="$HLSXY HL_SETXY_SCROLL=1" ;; esac
  # el SNES como la ROM de prueba: rayos (HL_POKE 09A6/09A8), energía 999 (09C2/09C4) e invencible solo si la Genesis
  # lo es (MD_TEST_GOD; sin él, Samus recibe daño en las dos)
  HP=""; case "$FL" in *MD_TEST_BEAMS=0x100B*) HP="9A6:100B,9A8:100B" ;; esac
  case "$FL" in *0x9C2,0x3E7*) HP="${HP:+$HP,}9C2:3E7,9C4:3E7" ;; esac
  [ -n "$HLPOKE" ] && HP="${HP:+$HP,}$HLPOKE"        # (HLPOKE: más palabras al empezar, p. ej. misiles 9C6/9C8)
  BEAMS=""; [ -n "$HP" ] && BEAMS="HL_POKE=$HP"
  GOD=""; case "$FL" in *MD_TEST_GOD*) GOD="HL_GOD=1" ;; esac
  G0=${DESDE:-13500}; GN=${N:-3000}; ST=${PASO:-6}
  # SNES (los cuadros del motor de la ventana, con margen)
  S0=$((T0 + G0 - 1200)); S1=$((T0 + G0 + GN))
  env HL_WARP=$WARP_N:$DOOR HL_ENEMIES=1 $GOD $HLSXY $BEAMS $([ "$VIDA" != "-" ] && echo HL_POKE_AT=$((PN + T0 - FROM)):F8C:$VIDA) $HLX \
    HL_SHOTS=$S0,1,$S1,$W/snes/a setarch -R work/inputs/hlref sm/sm.smc $W/in.txt /dev/null $FROM > $W/snes.log 2>&1
  # Genesis
  python3 - $W/in.txt $T0 res/gen/md/test_input.s <<'P'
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
  env TEST=1 EXPFL="-DMD_TEST_WARP_AT=$WA -DMD_TEST_WARP_DOOR=0x$DOOR $XYFL $FL" make rom > $W/build.log 2>&1 \
    || { echo "$JF: no compila ($W/build.log)"; rm -f res/gen/md/test_input.s; exit 1; }
  rm -f res/gen/md/test_input.s
  cp out/rom.bin $W/gen.bin
  A=$(m68k-linux-gnu-nm out/rom.out | awk '$3=="md_shown_frame"{print substr($1,length($1)-3)}')
  { echo "trace $W/gen/tr.bin $A"; echo "hold $G0 -"; i=0
    while [ $i -lt $GN ]; do printf "shot $W/gen/g%05d.ppm\nhold $ST -\n" $i; i=$((i + ST)); done; } > $W/gen.txt
  tools/bin/retrorun tools/bin/genesis_plus_gx_libretro.so $W/gen.bin $W/gen.txt > /dev/null 2>&1
  echo "$G0 $T0" > $W/gen/desde.txt
  echo "$JF: $(ls $W/gen | wc -l) capturas de la Genesis, $(ls $W/snes | wc -l) del SNES ($(grep -c poke $W/snes.log) pokes en el SNES)"
done
