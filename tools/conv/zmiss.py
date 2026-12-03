#!/usr/bin/env python3
"""MegaMetroid — claves de dibujo que faltan (docs/42).

Compara lo que el motor dibujó de verdad (un registro de MM_DRAWLOG, p. ej. de zcover por todas las salas) con las
claves que tendrá la Genesis (res/snes_ref/zdraw.log + res/gen/engine/zkeys.log de mkzkeys.py). Lo que sale aquí
se dibujó y no tiene clave: en la Genesis no se vería.

No cuenta como falta:
  * el congelado (paleta 0C00) y el destello (paleta 0000) de un spritemap que ya tiene clave: mkzobj.py los deriva;
  * el spritemap vacío $804D y el proyectil sin spritemap (0000).

Uso: zmiss.py registro.log [zdraw.log zkeys.log ...]     (con --lineas: las líneas para agregar a zdraw.log)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mkzobj  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith('--')]
lines_mode = '--lineas' in sys.argv
if not args:
    sys.exit(__doc__)
logs = args[1:] or [str(HERE.parents[1] / 'res' / 'snes_ref' / 'zdraw.log'),
                    str(HERE.parents[1] / 'res' / 'gen' / 'engine' / 'zkeys.log')]
have = mkzobj.read_logs(logs)
base = {r: {(k[1], k[2], k[4]) for k in ks if k[0] == 'e'} for r, ks in have.items()}


def key_of(f):
    if f[1] == 'enemy' and len(f) == 6:
        return ('e', f[2], f[3], f[4], f[5])
    if f[1] == 'sprobj' and len(f) == 5:
        return ('s', f[2], f[3], f[4])
    if f[1] == 'eproj' and len(f) == 4:
        return ('p', f[2], f[3])
    if f[1] == 'enemyext' and len(f) == 6 and f[4] not in ('0000', '0C00'):
        return ('x', f[2], f[3], f[4], f[5])          # (el cuerpo entero: sin él, pieza por pieza; docs/44)
    return None


out = {}
for l in Path(args[0]).read_text().splitlines():
    f = l.split()
    if len(f) < 4:
        continue
    k = key_of(f)
    if k is None:
        continue
    room = int(f[0], 16)
    if 0xDF45 <= room <= 0xE0B5 or 0xC000 <= room < 0xC100:   # Ceres y cinemáticas: mkmd.py
        continue
    if k in have.get(room, set()):
        continue
    if k[0] == 'e' and (k[2] == '804D' or k[3] in ('0C00', '0000') and (k[1], k[2], k[4]) in base.get(room, set())):
        continue
    if k[0] == 'p' and k[1] == '0000':
        continue
    out[l.strip()] = k
if lines_mode:
    print('\n'.join(sorted(out)))
else:
    for l in sorted(out):
        print(l)
    print('%d claves dibujadas sin conversión' % len(out), file=sys.stderr)
