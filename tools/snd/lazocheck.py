#!/usr/bin/env python3
"""lazocheck.py CARPETA: ninguna nota ni golpe se pierde en el punto de lazo (docs/55, "El comparador de oído"). En
ChronoTriggerGenesis los golpes justo en el lazo sonaban la primera vez y nunca más; aquí se comparan, pista por pista, las
notas y los golpes PCM que el .vgm tiene desde su lazo con los que el .xgc repite, y el largo del lazo."""
import glob
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mksnd                                           # noqa: E402

LARGO = {0: 1, 1: 2, 2: 31, 3: 3, 4: 1, 5: 1, 6: 1, 7: 1, 8: 3, 9: 2, 10: 2, 11: 2, 12: 2, 13: 2}
VGM = {0x50: 2, 0x52: 3, 0x53: 3, 0x61: 3, 0x62: 1, 0x90: 5, 0x91: 5, 0x92: 6, 0x93: 11, 0x94: 2}


def de_vgm(b):
    """(cuadro del lazo, cuadros, golpes, notas): los cuadros de cada uno"""
    p, t, lazo, pcm, on = 0x100, 0, None, [], []
    lo = int.from_bytes(b[0x1C:0x20], "little")
    while b[p] != 0x66:
        if lo and p == lo + 0x1C:
            lazo = t // 735
        c = b[p]
        if c == 0x62:
            t += 735
        elif c == 0x61:
            t += int.from_bytes(b[p + 1:p + 3], "little")
        elif c == 0x93:
            pcm.append(t // 735)
        elif c == 0x52 and b[p + 1] == 0x28 and b[p + 2] >> 4:
            on.append(t // 735)
        p += 7 + int.from_bytes(b[p + 3:p + 7], "little") if c == 0x67 else VGM[c]
    return lazo, t // 735, pcm, on


def de_xgc(x):
    """(cuadro del lazo, cuadros, golpes y notas desde el lazo) de los comandos FM (third_party/SGDK/bin/xgm2.txt)"""
    sl, fl = (int.from_bytes(x[i:i + 2], "little") << 8 for i in (2, 4))
    tramos, ini = mksnd.xgc_abre(x[0x100 + sl:0x100 + sl + fl])
    d = b"".join(tramos)
    donde, o = {}, 0
    for t, a in zip(tramos, ini):
        donde[a], o = o, o + len(t)
    p, t, cuadro, pcm, on = 0, 0, {}, [], []
    while d[p] != 0xFF:
        cuadro[p] = t
        c, y = d[p] >> 4, d[p] & 15
        if c == 1 and d[p + 1]:
            pcm.append(p)
        if c == 5 or (c == 4 and y & 8) or (c in (3, 8) and d[p + 1] & 0x80) or (c == 15 and y == 8 and d[p + 1] >> 4):
            on.append(p)
        t += (d[p + 1] + 16 if y == 15 else y + 1) if c == 0 else 1 if c in (8, 11, 13) else 0
        p += {0: 1 + (y == 15), 14: 1 + 2 * ((y & 7) + 1), 15: 1 + (y in (8, 9))}.get(c) or LARGO[c]
    z = donde[int.from_bytes(d[p + 1:p + 4], "little")]
    return cuadro[z], t, sum(q >= z for q in pcm), sum(q >= z for q in on)


def main():
    mal = n = 0
    for f in sorted(glob.glob(sys.argv[1] + "/kSndMus*.vgm")):
        lazo, fin, pcm, on = de_vgm(Path(f).read_bytes())
        if lazo is None:
            continue
        a = (lazo, fin, sum(h >= lazo for h in pcm), sum(h >= lazo for h in on))
        b = de_xgc(Path(f[:-3] + "xgc").read_bytes())
        n += 1
        mal += a != b
        print(f"{Path(f).stem[7:]:6s} lazo {a[0]}-{a[1]}, golpes {a[2]}, notas {a[3]}; en el punto de lazo "
              f"{sum(h == lazo for h in pcm)} golpes y {sum(h == lazo for h in on)} notas", "" if a == b else f"<<< el .xgc: {b}")
    print(f"{n} pistas con lazo, {mal} distintas")
    return mal > 0


if __name__ == "__main__":
    sys.exit(main())
