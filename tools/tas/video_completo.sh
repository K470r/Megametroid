#!/bin/sh
# tools/tas/video_completo.sh [rom_del_tas] [salida.mp4]
#   (por omisión work/tas/megametroid_tas.bin -> work/tas/megametroid_completo.mp4)
#
# El video de corrido: el encendido, el título, el prólogo y la llegada a la colonia espacial (la intro, jugada con
# la grabación del SNES de las pruebas, tests/regress/inputs/intro.s) y, desde la llegada a Ceres, la partida del TAS
# hasta los créditos. Son dos ROMs: la de la intro se arma aquí (TEST=1 TEST_INTRO=1, como regress.sh) y la del TAS
# es la de todo.sh. Cada una se graba con video.sh y los dos videos se juntan sin volver a codificar.
#
# El corte: la intro se graba hasta que la pantalla queda negra después de "SPACE COLONY" (INTRO_CUADROS) y la ROM
# del TAS empieza en negro y entra a Ceres; así el paso de una a otra es el mismo fundido a negro del juego.
#
# Variables:
#   INTRO_CUADROS  cuadros de la intro (8566: hasta el negro antes de Ceres)
#   CUADROS        cuadros del TAS (260000: hasta los créditos); para probar, CUADROS=3000
#   ESCALA, CALIDAD, TRAMO, TRABAJO: las de video.sh (las dos partes tienen que ir con las mismas)
# Hace falta lo mismo que video.sh, más el compilador (make rom) y los datos generados (make full).
set -e
R=$(cd "$(dirname "$0")/../.." && pwd)
TAS=${1:-$R/work/tas/megametroid_tas.bin}
OUT=${2:-$R/work/tas/megametroid_completo.mp4}
INTRO_CUADROS=${INTRO_CUADROS:-8566}
[ -f "$TAS" ] || { echo "falta la ROM del TAS: $TAS (tools/tas/todo.sh)" >&2; exit 1; }
[ -d "$R/res/gen/md" ] || { echo "faltan los datos (make full)" >&2; exit 1; }
TAS=$(cd "$(dirname "$TAS")" && pwd)/$(basename "$TAS")
mkdir -p "$(dirname "$OUT")"
OUT=$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")
P=$(dirname "$OUT")/.partes_$$
mkdir -p "$P"

# 1. la ROM de la intro (y después la ROM normal otra vez en out/)
echo "armando la ROM de la intro"
cp "$R/tests/regress/inputs/intro.s" "$R/res/gen/md/test_input.s"
env TEST=1 TEST_INTRO=1 make -C "$R" rom > "$P/intro_build.log" 2>&1 || { echo "la intro no compila (ver $P/intro_build.log)" >&2; exit 1; }
cp "$R/out/rom.bin" "$P/intro.bin"
make -C "$R" rom > "$P/rom_build.log" 2>&1 || { echo "la ROM normal no compila (ver $P/rom_build.log)" >&2; exit 1; }

# 2. las dos partes
CUADROS=$INTRO_CUADROS DESDE=0 sh "$R/tools/tas/video.sh" "$P/intro.bin" "$P/1_intro.mp4"
DESDE=0 sh "$R/tools/tas/video.sh" "$TAS" "$P/2_tas.mp4"

# 3. juntas (mismo formato: se copian tal cual)
printf "file '%s'\nfile '%s'\n" "$P/1_intro.mp4" "$P/2_tas.mp4" > "$P/lista.txt"
ffmpeg -v error -y -f concat -safe 0 -i "$P/lista.txt" -c copy -movflags +faststart "$OUT"
rm -rf "$P"
echo "listo: $OUT"
