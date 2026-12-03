#!/usr/bin/env python3
"""MegaMetroid — rejilla de pares Genesis | SNES de jefes_vista.sh (cada par: Genesis a la izquierda), a la mitad.
Uso (en work/vista/<jefe>): vista_grid.py salida.png desde hasta paso   (cuadros de la consola de la Genesis)"""
import sys
from pathlib import Path
from PIL import Image
G0, T0 = map(int, open('gen/desde.txt').read().split())
tr = open('gen/tr.bin', 'rb').read()
shown = lambda e: tr[2 * e + 1] << 8 | tr[2 * e]
a, b, st = map(int, sys.argv[2:5])
es = [e for e in range(a, b, st) if Path('gen/g%05d.ppm' % (e - G0)).exists()]
C = 3
rows = (len(es) + C - 1) // C
im = Image.new('RGB', (C * 260, rows * 114), (255, 255, 255))
for i, e in enumerate(es):
    m = shown(e)
    x, y = (i % C) * 260, (i // C) * 114
    im.paste(Image.open('gen/g%05d.ppm' % (e - G0)).resize((128, 112)), (x, y))
    s = Path('snes/a%05d.ppm' % (T0 + m))
    if s.exists():
        im.paste(Image.open(s).resize((128, 112)), (x + 129, y))
im.save(sys.argv[1])
print(len(es), 'pares')
