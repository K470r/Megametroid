#!/bin/sh
# build.sh sm/src salida: compila hltas (hlref anclado al TAS) con el decomp parcheado
set -e
H=$(cd "$(dirname "$0")/../snes_ref/viewer_check" && pwd)
T=$(mktemp -d)
python3 $H/patch_decomp.py "$1" $T/src
S=$T/src
sed -i "s/  if ((inputs & 0x30) == 0x30) inputs ^= 0x30;//; s/  if ((inputs & 0xc0) == 0xc0) inputs ^= 0xc0;//" $S/sm_rtl.c
grep -c "inputs ^= 0x" $S/sm_rtl.c || true
# -O1: con -O2 el decomp tiene comportamiento indefinido que a veces se cuelga al saltar de sala
gcc -O1 -w -iquote $S -I$H/../ceres_bot -o "$2" $(dirname "$0")/hltas.c $(ls $S/*.c | grep -v -e main.c -e opengl.c -e glsl_shader.c -e config.c -e spc_player.c) $S/snes/*.c -lm
rm -rf $T
