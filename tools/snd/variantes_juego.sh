#!/bin/sh
# variantes_juego.sh 0xSS MUESTRA CARPETA ESCENA v1 v2 ...: para cada variante de la línea "0xSS MUESTRA" de
# eleccion_b.txt, compila el sonido B (make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion) y graba la escena en el
# juego (grabar_juego.sh) en CARPETA/vN; al terminar repone eleccion_b.txt (y deja res/gen con la última: después,
# make snd). Para medirlas: juego.py --comparar. Compila: no correr con otro make ni con la regresión.
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
SONG=$1; S=$2; W=$3; ESC=$4; shift 4
E=$ROOT/tools/snd/eleccion_b.txt
mkdir -p "$W"; cp "$E" "$W/eleccion_b.orig.txt"
for v in "$@"; do
  if grep -q "^$SONG $S " "$E"; then sed -i "s/^$SONG $S [A-Za-z0-9_]*/$SONG $S $v/" "$E"; else echo "$SONG $S $v" >> "$E"; fi
  if (cd "$ROOT" && make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion > "$W/snd_$v.log" 2>&1); then
    sh "$ROOT/tools/snd/grabar_juego.sh" "$W/$v" "$ESC"
  else
    echo "$v: falla make snd ($W/snd_$v.log)"
  fi
  cp "$W/eleccion_b.orig.txt" "$E"
done
