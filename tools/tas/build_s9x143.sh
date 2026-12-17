#!/bin/sh
# build_s9x143.sh dir_salida: baja snes9x-rr 1.43 (TASVideos/snes9x-rr, rama snes9x-143-v17, la versión del TAS) y
# compila s9x143, el reproductor sin pantalla (s9x_main.cpp + s9x_stubs64.cpp), en 64 bits. Es la build con la que
# se hizo todo el trabajo del TAS (s11.bin: 195987 registros, 100 cajas; el decomp y la Genesis llegan a los créditos).
# En 64 bits hacen falta PTR_NOT_INT y HAVE_STDINT_H (el código de 1.43 guardaba punteros en enteros de 32 bits).
# (build_s9x143_32.sh: la otra rama de snes9x-rr en 32 bits con las definiciones de la build de Windows; necesita
# gcc-multilib, que en Ubuntu no puede estar instalado junto con gcc-m68k-linux-gnu, el compilador de la Genesis.)
# Parche: S9xOpcode_NMI copia la RAM a g_nmiram al entrar (la foto NMI = fin de la lógica del cuadro).
# Hace falta zlib (zlib1g-dev).
set -e
H=$(cd "$(dirname "$0")" && pwd)
O=$(mkdir -p "$1" && cd "$1" && pwd)
S=$O/snes9x-rr
[ -d $S/.git ] || git clone -q https://github.com/TASVideos/snes9x-rr $S
git -C $S fetch -q origin snes9x-143-v17 2>/dev/null || true
git -C $S checkout -q FETCH_HEAD 2>/dev/null || git -C $S checkout -q origin/snes9x-143-v17
git -C $S checkout -q -- .
cd $S
python3 - <<'PY'
p='cpuops.cpp'; s=open(p).read()
s=s.replace('void S9xOpcode_NMI (void)\n{', 'extern unsigned char g_nmiram[];\nvoid S9xOpcode_NMI (void)\n{\n    memcpy(g_nmiram, Memory.RAM, 0x20000);',1)
open(p,'w').write(s)
p='snapshot.cpp'; s=open(p).read()   # sin ZSNES_FX: el bloque de la SuperFX de ZSNES no compila
old='\t\tif(local_zsuperfx)\n\t\t{\n\t\t\tSGlobalSuperFX globalSuperFX;'
i=s.index(old); j=s.index('}',s.index('SetCurrentGlobalSuperFX(globalSuperFX);',i))
s=s[:i]+'#ifdef ZSNES_FX\n'+s[i:j+1]+'\n#endif\n'+s[j+1:]
open(p,'w').write(s)
PY
D="-DSPC700_C -DSDD1_DECOMP -DCORRECT_VRAM_READS -DJP_FIX -DSPC700_SHUTDOWN -DCPU_SHUTDOWN -DVAR_CYCLES -DEXECUTE_SUPERFX_PER_LINE -DNEW_COLOUR_BLENDING -DZLIB -DHAVE_STDINT_H -DPTR_NOT_INT"
F="apu c4 c4emu cheats cheats2 clip cpu cpuexec cpuops data dma dsp1 fxinst fxemu fxdbg gfx globals memmap movie obc1 ppu sa1 sa1cpu sdd1 sdd1emu seta seta010 seta011 seta018 snapshot snaporig soundux spc700 spc7110 srtc tile reader apudebug 2xsai"
OBJ=""
for f in $F; do
  g++ -c -w -O2 -fpermissive $D -I. -Iunzip $f.cpp -o $O/$f.o
  OBJ="$OBJ $O/$f.o"
done
g++ -c -w -O2 -fpermissive $D -I. $H/s9x_main.cpp -o $O/s9x_main.o
g++ -c -w -O2 -fpermissive $D -I. $H/s9x_stubs64.cpp -o $O/s9x_stubs64.o
g++ -o $O/s9x143 $OBJ $O/s9x_main.o $O/s9x_stubs64.o -lz
echo "$O/s9x143"
