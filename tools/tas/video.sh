#!/bin/sh
# tools/tas/video.sh [rom] [salida.mp4]   (por omisión work/tas/megametroid_tas.bin -> work/tas/megametroid_tas.mp4)
#
# Graba en video la ROM del TAS (todo.sh, paso 4: juega sola de Ceres a los créditos) con Genesis Plus GX, sin
# filtros: cada cuadro tal cual sale del VDP y el sonido del núcleo, píxeles nítidos (escalado entero, vecino más
# cercano) y a la velocidad real de la consola (59,92 cuadros por segundo, el sonido sincronizado).
#
# Va por tramos (TRAMO cuadros): retrorun saca cada cuadro como imagen y el sonido (RR_WAV), el tramo se codifica
# sin pérdida y se borran las imágenes (así basta ~1 GB libre); el estado del emulador pasa de un tramo al siguiente
# (save/load), sin volver a jugar desde el principio. Al final se juntan los tramos, se escala y se pone el sonido.
#
# Variables:
#   CUADROS   cuadros a grabar (260000: la partida entera con los créditos, ~72 min)
#   DESDE     primer cuadro (0); para probar: DESDE=20000 CUADROS=3000
#   TRAMO     cuadros por tramo (3000: ~500 MB de imágenes a la vez)
#   ESCALA    escala entera (4: 1024x896 en un cuadro de 1920x1080, con bordes negros); 0: sin escalar
#   CALIDAD   CRF de x264 del video final (16: muy bueno; más bajo, mejor y más grande)
#   TRABAJO   carpeta temporal (work/video)
# Hace falta ffmpeg (con libx264) y python3 con Pillow, además de lo de todo.sh (tools/bin/retrorun y el núcleo).
set -e
R=$(cd "$(dirname "$0")/../.." && pwd)
ROMB=${1:-$R/work/tas/megametroid_tas.bin}
OUT=${2:-$R/work/tas/megametroid_tas.mp4}
CUADROS=${CUADROS:-260000}
DESDE=${DESDE:-0}
TRAMO=${TRAMO:-3000}
ESCALA=${ESCALA:-4}
CALIDAD=${CALIDAD:-16}
T=${TRABAJO:-$R/work/video}
RR=$R/tools/bin/retrorun
CORE=$R/tools/bin/genesis_plus_gx_libretro.so
FPS=59.922743                                    # NTSC: 53693175 / 15 / 3420 / 262 (Genesis Plus GX)
[ -f "$ROMB" ] || { echo "falta la ROM del TAS: $ROMB (tools/tas/todo.sh)" >&2; exit 1; }
[ -x "$RR" ] && [ -f "$CORE" ] || { echo "falta retrorun o el núcleo (sh tools/setup/setup_tools.sh)" >&2; exit 1; }
command -v ffmpeg > /dev/null || { echo "falta ffmpeg" >&2; exit 1; }
python3 -c "import PIL" 2> /dev/null || { echo "falta Pillow (pip install pillow)" >&2; exit 1; }
ROMB=$(cd "$(dirname "$ROMB")" && pwd)/$(basename "$ROMB")
mkdir -p "$T" "$(dirname "$OUT")"
OUT=$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")
rm -rf "$T/img" "$T"/tramo_*.mkv "$T"/tramo_*.wav "$T"/estado_*
mkdir -p "$T/img"

# las imágenes de un tramo (todas del mismo tamaño: si el VDP cambia de modo, se centran en el primero) -> ffmpeg
cat > "$T/junta.py" <<'EOF'
import sys, glob
from PIL import Image
fs = sorted(glob.glob(sys.argv[1] + '/c_*.ppm'))
W, H = int(sys.argv[2]), int(sys.argv[3])
out = sys.stdout.buffer
for f in fs:
    im = Image.open(f).convert('RGB')
    if im.size != (W, H):
        bg = Image.new('RGB', (W, H))
        k = min(W / im.width, H / im.height, 1.0)
        if k < 1.0:
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.NEAREST)
        bg.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
        im = bg
    out.write(im.tobytes())
EOF

n=0; hecho=0; prev=""
echo "grabando $CUADROS cuadros desde el $DESDE, de a $TRAMO ($(date +%H:%M:%S))"
while [ $hecho -lt $CUADROS ]; do
  k=$TRAMO; [ $((CUADROS - hecho)) -lt $k ] && k=$((CUADROS - hecho))
  t=$(printf %04d $n)
  {
    if [ -n "$prev" ]; then echo "load $prev"; elif [ $DESDE -gt 0 ]; then echo "hold $DESDE -"; fi
    echo "shotseq $T/img/c_"
    echo "hold $k -"
    echo "unshotseq"
    echo "save $T/estado_$t"
  } > "$T/guion.txt"
  if [ -z "$prev" ] && [ $DESDE -gt 0 ]; then
    # (el primer tramo: hasta DESDE sin sonido; el sonido desde el primer cuadro grabado)
    printf "hold $DESDE -\nsave $T/estado_ini\n" > "$T/guion0.txt"
    "$RR" "$CORE" "$ROMB" "$T/guion0.txt" > /dev/null 2>&1
    sed -i "s#^hold $DESDE -#load $T/estado_ini#" "$T/guion.txt"
  fi
  (cd "$T" && RR_WAV="$T/tramo_$t.wav" "$RR" "$CORE" "$ROMB" "$T/guion.txt" > /dev/null 2>&1)
  if [ -z "$prev" ]; then
    WH=$(head -c 20 "$(ls "$T"/img/c_*.ppm | head -1)" | sed -n 2p)
    W=${WH% *}; H=${WH#* }
  fi
  python3 "$T/junta.py" "$T/img" $W $H | ffmpeg -v error -y -f rawvideo -pix_fmt rgb24 -s ${W}x$H -framerate $FPS -i - \
    -c:v libx264 -qp 0 -preset ultrafast -pix_fmt yuv444p "$T/tramo_$t.mkv"
  rm -f "$T"/img/c_*.ppm
  [ -n "$prev" ] && rm -f "$prev"
  prev=$T/estado_$t
  hecho=$((hecho + k)); n=$((n + 1))
  echo "  $hecho/$CUADROS ($(date +%H:%M:%S))"
done

# todo junto: escala entera con vecino más cercano en 1920x1080 (o sin escalar) y el sonido
ls "$T"/tramo_*.mkv | sed "s#.*#file '&'#" > "$T/video.txt"
ls "$T"/tramo_*.wav | sed "s#.*#file '&'#" > "$T/sonido.txt"
if [ "$ESCALA" -gt 0 ]; then
  VF="scale=iw*$ESCALA:ih*$ESCALA:flags=neighbor,pad=max(1920\,iw):max(1080\,ih):(ow-iw)/2:(oh-ih)/2,format=yuv420p"
else
  VF="format=yuv444p"
fi
ffmpeg -v error -y -f concat -safe 0 -i "$T/video.txt" -f concat -safe 0 -i "$T/sonido.txt" \
  -map 0:v -map 1:a -vf "$VF" -c:v libx264 -crf $CALIDAD -preset slow -tune animation \
  -c:a aac -b:a 192k -shortest -movflags +faststart "$OUT"
rm -rf "$T/img" "$T"/tramo_*.mkv "$T"/tramo_*.wav "$T"/estado_*
echo "listo: $OUT ($(date +%H:%M:%S))"
