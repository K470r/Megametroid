#!/usr/bin/env python3
"""espacio.py: compara el sonido de dos compilaciones por lo que suena, no por dónde está guardado (docs/48, "El sonido
B3 más chico"). Lee res/gen/md/md_snd_data.s y snd/ de cada una, arma cada página como la ve la Genesis en la ventana 6 y
sigue las tablas.

  espacio.py ANTES DESPUES sm.smc      (las dos carpetas: la que tiene md_snd_data.s)

  - música: los comandos FM y PSG de cada pista y, en cada pedido de una muestra, sus bytes y su velocidad;
  - efectos: los bytes de cada (biblioteca, efecto) con cada conjunto con que se puede pedir (sndmap.py, justo=True), con
    el lazo y las marcas.
Dice qué pistas y qué efectos suenan distinto, y los efectos que faltan. Nada de lo que lee va a git."""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mksnd                                         # noqa: E402


class Sonido:
    def __init__(self, d):
        d = Path(d)
        self.arch, self.tab = {}, {}                  # nombre -> bytes; tabla -> filas
        self.pag, self.dir = {}, {}                   # página -> imagen; nombre -> (página, dirección)
        sec = nombre = None
        for ln in (d / "md_snd_data.s").read_text().splitlines():
            m = re.match(r"\s*\.section (\S+?)(,|$)", ln)
            if m:
                sec = m[1]
                continue
            m = re.match(r"(\w+):", ln)
            if m:
                nombre = m[1]
                continue
            m = re.search(r'\.incbin "snd/(\w+)\.pcm"', ln)
            if m:
                b = (d / "snd" / f"{m[1]}.pcm").read_bytes()
                self.arch[m[1]] = b
                im = self.pag.setdefault(sec, bytearray(256))   # (la tabla del principio no importa)
                im += bytes(-len(im) % 256)
                self.dir[m[1]] = (sec, len(im))
                im += b
            elif nombre and (".long" in ln or ".byte" in ln or ".short" in ln):
                self.tab.setdefault(nombre, []).append(ln.split(None, 1)[1])
        for f in (d / "snd").glob("kSndPcm*.pcm"):    # (las de md_voice.s)
            self.arch.setdefault(f.stem, f.read_bytes())
        self.set_page = [int(x) for x in self.tab["kSndSetPage"][0].split(",")]
        self.musica, self.otra, self.sfx = {}, {}, {}
        for t, filas in self.tab.items():
            pg = re.match(r"kSndPage(\d+)(Music|Sfx)$", t)
            if t == "kSndMusic" or pg and pg[2] == "Music":
                for a, b in zip(filas[::2], filas[1::2]):
                    s, k, kind, pcm = (int(x) for x in a.split(","))
                    if kind == 1 or kind == 2:
                        self.musica[(s, k)] = (kind, pcm, b.split(",")[0])
            elif t == "kSndSfx" or pg:
                for a, b, c in zip(filas[::3], filas[1::3], filas[2::3]):
                    p, n, lz, ln = (x.strip() for x in a.split(","))
                    lib, i, s, fl = (int(x) for x in c.split(",")[:4])
                    if lib:
                        v = (self.arch.get(p, b""), self.arch.get(lz, b""), int(b), fl)
                        self.sfx.setdefault((lib, i), {})[(int(pg[1]) if pg else 0, s)] = v

    def pista(self, k):
        """lo que toca una pista: los comandos sin los números de muestra, las muestras pedidas y el PSG"""
        kind, pcm, nom = self.musica[k]
        b = self.arch[nom]
        if kind == 2:
            return b
        slen, flen = (int.from_bytes(b[i:i + 2], "little") << 8 for i in (2, 4))
        tab = [int.from_bytes(b[8 + 2 * i:10 + 2 * i], "little") for i in range(124)]
        fm = 0x100 + slen
        d = bytearray(b"".join(mksnd.xgc_abre(b[fm:fm + flen])[0]))
        toca = []
        p = 0
        sec, at = self.dir.get(nom, (None, 0))
        im = self.pag[sec] if sec else b
        while d[p] != 0xFF:
            c, x = d[p] >> 4, d[p] & 15
            if c == 1 and d[p + 1]:
                i, media = d[p + 1] - 1, bool(x & 4)
                ini, fin = (((at + 0x100 >> 8) + tab[j] & 0xFFFF) << 8 for j in (i, i + 1))
                toca.append((media, bytes(im[ini:ini + (fin - ini) // (2 if media else 1)])))
                d[p + 1] = 1
            p += {0: 2 if x == 15 else 1, 1: 2, 2: 31, 3: 3, 4: 1, 5: 1, 6: 1, 7: 1, 8: 3, 9: 2, 10: 2, 11: 2, 12: 2,
                  13: 2, 14: 1 + 2 * ((x & 7) + 1), 15: 2 if x in (8, 9) else 1}[c]
        d[p + 1:p + 4] = bytes(3)                     # (el lazo: cambia con la compresión)
        return bytes(d), toca, b[fm + flen:]

    def efecto(self, lib, i, s):
        """el que elige find_sfx (md_snd.c) con el conjunto s: el grabado con él, el de cualquiera (0xFF) o el fijo"""
        v = self.sfx.get((lib, i), {})
        pg = self.set_page[s]
        return v.get((pg, s)) or v.get((pg, 255)) or v.get((0, 255)) or v.get((0, 0))


def main():
    a, b = Sonido(sys.argv[1]), Sonido(sys.argv[2])
    dist = []
    for k in sorted(set(a.musica) | set(b.musica)):
        if k not in a.musica or k not in b.musica:
            dist.append(f"{k[0]:02X}/{k[1]} (solo en una)")
        elif a.pista(k) != b.pista(k):
            x, y = a.pista(k), b.pista(k)
            q = "" if isinstance(x, bytes) else " (" + ", ".join(
                n for n, i in (("FM", 0), ("muestras", 1), ("PSG", 2)) if x[i] != y[i]) + ")"
            dist.append(f"{k[0]:02X}/{k[1]}{q}")
    print(f"música: {len(a.musica)} pistas; suenan distinto: {', '.join(dist) or 'ninguna'}")
    import sndmap
    m = sndmap.build(sys.argv[3], justo=True)
    igual, otro, falta, nada, nuevo = 0, [], [], set(), []
    for st, ks in sorted(m["per_set"].items()):
        for k in sorted(set(ks) | set(m["global"])) if a.set_page[st] and b.set_page[st] else ():
            x, y = a.efecto(*k, st), b.efecto(*k, st)
            if x is None and y is None:
                nada.add(f"{k[0]}/{k[1]:02X}")
            elif x and y is None:
                falta.append(f"{k[0]}/{k[1]:02X}:{st:02X}")
            elif x is None:
                nuevo.append(f"{k[0]}/{k[1]:02X}:{st:02X}")
            elif x != y:
                otro.append(f"{k[0]}/{k[1]:02X}:{st:02X}")
            else:
                igual += 1
    print(f"efectos (cada uno con cada conjunto): {igual} iguales; distintos {len(otro)} {' '.join(otro)}; "
          f"faltan {len(falta)} {' '.join(falta)}; nuevos {len(nuevo)}; sin sonido en las dos: {' '.join(sorted(nada)) or 'ninguno'}")
    return 1 if dist or otro or falta else 0


if __name__ == "__main__":
    sys.exit(main())
