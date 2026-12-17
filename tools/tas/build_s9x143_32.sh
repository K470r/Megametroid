#!/bin/sh
# build_s9x143_32.sh dir_salida (en 32 bits; build_s9x143.sh: la de 64 bits que usa todo.sh): baja snes9x-rr 1.43 (la versión del TAS) y compila s9x143, el reproductor sin pantalla
# (s9x_main.cpp), con las mismas definiciones que la build de Windows (snes9xw.vcxproj, Release). Sin SPC700_C,
# VAR_CYCLES, CPU_SHUTDOWN... el TAS se desincroniza (en la huida de Ceres).
# 32 bits (-m32) como la build de Windows: el código de 1.43 trunca punteros en 64 bits.
# Parche: S9xOpcode_NMI copia la RAM a g_nmiram al entrar (la foto NMI = fin de la lógica del cuadro).
set -e
H=$(cd "$(dirname "$0")" && pwd)
O=$(mkdir -p "$1" && cd "$1" && pwd)
S=$O/snes9x-rr
[ -d $S/.git ] || git clone -q https://github.com/TASEmulators/snes9x-rr $S
git -C $S checkout -q 450b6cb   # rama snes9x-143
git -C $S checkout -q -- .
cd $S
python3 - <<'PY'
p='cpuops.cpp'; s=open(p).read()
s=s.replace('void S9xOpcode_NMI (void)\n{', 'extern unsigned char g_nmiram[0x20000];\nvoid S9xOpcode_NMI (void)\n{\n    memcpy(g_nmiram, Memory.RAM, 0x20000);',1)
open(p,'w').write(s)
p='snapshot.cpp'; s=open(p).read()   # sin ZSNES_FX: el bloque de la SuperFX de ZSNES no compila
import re
s=re.sub(r'(\t\tif\(local_zsuperfx\)\n\t\t\{\n\t\t\tSGlobalSuperFX globalSuperFX;[^}]*\})', r'#ifdef ZSNES_FX\n\1\n#endif', s)
open(p,'w').write(s)
PY
D="-DSPC700_C -DSDD1_DECOMP -DCORRECT_VRAM_READS -DJP_FIX -DSPC700_SHUTDOWN -DCPU_SHUTDOWN -DVAR_CYCLES -DEXECUTE_SUPERFX_PER_LINE -DNEW_COLOUR_BLENDING -DNDEBUG"
F="cpuops cpuexec sa1cpu spc700 soundux apu apudebug fxinst fxemu fxdbg c4 c4emu cpu sa1 debug sdd1 sdd1emu tile srtc gfx memmap clip dsp1 ppu dma snes9x data globals reader conffile logger cheats cheats2 snaporig snapshot movie spc7110 obc1 seta seta010 seta011 seta018"
OBJ=""
for f in $(echo $F | tr ' ' '\n' | sort -u); do
  src=$f.cpp; [ -f $src ] || src=$f.c
  g++ -m32 -O2 -w -fpermissive -fno-strict-aliasing $D -I. -Iunzip -c $src -o $O/$f.o
  OBJ="$OBJ $O/$f.o"
done
g++ -m32 -O2 -w -fpermissive $D -I. -c $H/s9x_main.cpp -o $O/s9x_main.o
g++ -m32 -O2 -w -fpermissive $D -I. -c $H/s9x_stubs.cpp -o $O/s9x_stubs.o
g++ -m32 -o $O/s9x143 $OBJ $O/s9x_main.o $O/s9x_stubs.o
echo "$O/s9x143"
