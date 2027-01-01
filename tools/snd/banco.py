#!/usr/bin/env python3
"""banco.py: el banco común de percusión (docs/55, "El banco de percusión"): un golpe por tipo (banco.txt) que tocan todas
las canciones. mksnd.py llama a plan(): cada golpe del SNES de un instrumento con banco=TIPO toca la copia del banco de esa
altura (rejilla de semitonos) y ese nivel (pasos fijos contra el tope del DAC), siempre los mismos bytes, así que las pistas
de una página la comparten. El canal PCM 1 toca un golpe a la vez: el nuevo corta al anterior; uno mucho más suave que lo que
queda del anterior (`tapa`) no suena.

  banco.py sm.smc [CARPETA]     lo que ocupa cada tipo con todas las canciones que tienen una variante con banco=; con CARPETA, los golpes en .wav"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROM = None                                             # (mksnd.py y probar.py: de dónde sacar las muestras del SNES)
WORK = HERE.parents[1] / "work" / "snd"
TAPA = 14.0                                            # un golpe a más de esto (dB) debajo de la cola del anterior no suena
_tipos, _fuentes, _copias = {}, {}, {}


def tipos():
    if not _tipos:
        for ln in (HERE / "banco.txt").read_text().splitlines():
            p = ln.split("#")[0].split()
            if len(p) >= 3:
                f = (p[1], int(p[2], 0), int(p[3], 0)) if p[1] == "snes" else (p[1], p[2])
                kv = dict(x.split("=", 1) for x in p[len(f) + 1:])
                _tipos[p[0]] = dict(fuente=f, hz=int(kv.get("hz", 6650)), afina=[float(c) for c in kv.get("afina", "0").split("/")],
                                    rejilla=float(kv.get("rejilla", 1)), paso=float(kv.get("paso", 6)),
                                    db=[float(c) for c in kv["db"].split("/")] if "db" in kv else None,
                                    niveles=int(kv.get("niveles", 4)), largo=float(kv.get("largo", 1)),
                                    vuelta=float(kv.get("vuelta", 1)), fin=float(kv.get("fin", -30)), altura=int(kv.get("altura", "0x1000"), 0))
    return _tipos


def semitonos(t, k):
    """los semitonos contra $1000 de la altura `k` de la rejilla (con afina=A/B cada paso tiene dos: k = 2 * paso + 0 o 1)"""
    n = len(t["afina"])
    return k // n * t["rejilla"] + t["afina"][k % n] / 100


def altura(t, st):
    """la altura `k` de la rejilla más cerca de `st` semitonos"""
    n = len(t["afina"])
    ks = [int(round((st - c / 100) / t["rejilla"])) * n + i for i, c in enumerate(t["afina"])]
    return min(ks, key=lambda k: abs(semitonos(t, k) - st))


def baja(t, nivel):
    """cuántos dB debajo del tope está el nivel"""
    return -t["db"][nivel] if t["db"] else nivel * t["paso"]


def nivel(t, db):
    """el nivel más cerca de `db`"""
    if t["db"]:
        return min(range(len(t["db"])), key=lambda i: abs(t["db"][i] - db))
    return min(t["niveles"] - 1, max(0, int(round(-db / t["paso"]))))


def _ram(song):
    """la RAM del SPC con ese conjunto cargado (como la que vuelca mksnd.py por canción)"""
    import mksnd
    f = WORK / f"ram{song:02X}.bin"
    if not f.exists():
        import os
        w = WORK / f"spcb{os.getpid()}"
        mksnd.Spc(ROM, w).run(f"f 1\nup {song}\nram {f}\nf 2\n")   # (como run_track: la RAM después de cargar)
        import shutil
        shutil.rmtree(w, ignore_errors=True)
    return f.read_bytes()


def fuente(tipo):
    """(muestras, Hz a la altura $1000, el lazo o None)"""
    if tipo not in _fuentes:
        t = tipos()[tipo]
        if t["fuente"][0] == "snes":
            import brr
            x, lazo = brr.decode(_ram(t["fuente"][1]), t["fuente"][2])
            _fuentes[tipo] = (x, 32000.0, lazo)
        else:
            import bateria
            b, r = bateria.kit("b")[t["fuente"][1]]
            _fuentes[tipo] = (np.frombuffer(b, np.int8).astype(float), r * 4096.0 / t["altura"], None)
    return _fuentes[tipo]


def copia(tipo, semi, nivel):
    """los bytes de un golpe del banco: `semi` pasos de la rejilla desde $1000, `nivel` pasos debajo del tope"""
    k = (tipo, semi, nivel)
    if k not in _copias:
        import mksnd
        t = tipos()[tipo]
        x, r, _ = fuente(tipo)
        y = mksnd._resample(x, r * 2 ** (semitonos(t, semi) / 12) / t["hz"])
        y = y[:int(t["largo"] * t["hz"])]
        m = max(1, t["hz"] // 100)
        e = np.array([np.abs(y[i:i + m]).max() for i in range(0, len(y), m)])
        oye = np.nonzero(e > e.max() * 10 ** ((t["fin"] + baja(t, nivel) / 2) / 20))[0]   # (la suave termina antes)
        y = y[:(int(oye[-1]) + 1) * m]
        n = min(len(y), max(1, int(0.03 * t["hz"])))
        y[len(y) - n:] *= np.linspace(1, 0, n)
        y = y * 124.0 / np.abs(y).max() * 10 ** (-baja(t, nivel) / 20)
        _copias[k] = (mksnd._a8(mksnd._centra(y, 12.0, t["hz"])), t["hz"])
    return _copias[k]


def vuelta(tipo, semi, nivel):
    """(bytes, Hz, cuadros) de un fondo (un ruido sostenido): `vuelta=` segundos de la muestra, cerrados en sí mismos (el final
    se funde con lo de antes del principio) y un poco más: vuelve a empezar a los `cuadros` sin que se note"""
    k = (tipo, semi, nivel, "vuelta")
    if k not in _copias:
        import mksnd
        t = tipos()[tipo]
        x, r, lazo = fuente(tipo)
        q = r * 2 ** (semitonos(t, semi) / 12) / t["hz"]
        if lazo is not None:                           # (un lazo del SNES que dura cerca de `vuelta`: entero, a cuadros justos)
            lz = x[lazo:]
            N = max(6, int(round(len(lz) / q / t["hz"] * 60)))
            if N <= t["vuelta"] * 60:
                L = N * t["hz"] // 60
                z = mksnd._resample(np.tile(lz, 3), len(lz) / L)[L:L + L + t["hz"] // 30]
                z = (z - z.mean()) * 100.0 / np.abs(z).max() * 10 ** (-baja(t, nivel) / 20)
                _copias[k] = (mksnd._a8(z), t["hz"], N)
                return _copias[k]
        y = mksnd._resample(x, q)
        y = y - y.mean()
        m = t["hz"] // 20
        N = max(6, int(min(t["vuelta"], (len(y) - m) / t["hz"] - 0.02) * 60))
        L = N * t["hz"] // 60
        d = max(0, (len(y) - L - m) // 2)              # (del medio: sin la entrada ni el final de la muestra)
        z = y[d + m:d + m + L].copy()
        u = np.sqrt(np.linspace(0, 1, m))
        z[L - m:] = z[L - m:] * u[::-1] + y[d:d + m] * u
        z = np.concatenate([z, z[:t["hz"] // 30]])
        z = z * 100.0 / np.abs(z).max() * 10 ** (-baja(t, nivel) / 20)
        _copias[k] = (mksnd._a8(z), t["hz"], N)
    return _copias[k]


def plan(V, instrs, n, hit, oir=None):
    """{cuadro: nombre}, {nombre: (bytes, Hz)} de los golpes de los instrumentos con banco="""
    G = []
    for sk, ins in instrs.items():
        b = getattr(ins, "banco", None)
        if not b:
            continue
        tipo, _, mas = b.partition(":")
        t = tipos()[tipo]
        fs, vs = np.nonzero(V["kon"][:n] & (V["srcn"][:n] == sk))
        if getattr(ins, "fondo", False):
            continue
        H = [(f, vo, max(hit(vo, x) for x in range(f, min(n, f + 3)))) for f, vo in zip(fs.tolist(), vs.tolist())
             if not V["meta"][vo].get("virtual")]
        top = max([h for _, _, h in H] or [1.0])
        for f, vo, h in H:
            if h <= top * 10 ** (getattr(ins, "pcm_min", -30) / 20) or int(V["pitch"][f, vo]) == 0:
                continue
            db = ins.pcm_db + 20 * np.log10(h / top)
            st = 12 * np.log2(V["pitch"][f, vo] / 4096.0) + float(mas or 0)
            G.append((f, db, tipo, altura(t, st), nivel(t, db), sk))
    plan_, bank, cola = {}, {}, None
    ocupa = np.zeros(n + 600, bool)
    for f in sorted({g[0] for g in G}):
        _, db, tipo, semi, nv, sk = max((g for g in G if g[0] == f), key=lambda g: g[1])
        y, hz = copia(tipo, semi, nv)
        if cola:                                       # (lo que queda del anterior en este cuadro)
            z = cola[1][int((f - cola[0]) * cola[2] / 60):][:cola[2] // 30]
            if len(z) and np.abs(z).max() > np.abs(np.frombuffer(y, np.int8)).max() * 10 ** (TAPA / 20):
                continue
        cola = (f, np.abs(np.frombuffer(y, np.int8).astype(float)), hz)
        if oir is not None and sk not in oir:
            continue
        nombre = f"banco@{tipo}{semi:+d}n{nv}"
        plan_[f], bank[nombre] = nombre, (y, hz)
        fin = f + int(np.ceil(len(y) * 60 / hz))
        ocupa[f:fin] = True
    for sk, ins in instrs.items():                    # los fondos: donde no suena otra cosa, una vuelta detrás de otra
        if not getattr(ins, "banco", None) or not getattr(ins, "fondo", False):
            continue
        tipo, _, mas = ins.banco.partition(":")
        t = tipos()[tipo]
        vs = [vo for vo in range(V["srcn"].shape[1]) if not V["meta"][vo].get("virtual")]
        lv = np.array([[hit(vo, f) if V["srcn"][f, vo] == sk and V["env"][f, vo] > 0 else 0.0 for vo in vs] for f in range(n)])
        e = np.sqrt((lv ** 2).sum(1))
        top = max(e.max(), 1e-9)
        sig, ant = 0, None
        for f in range(n):
            if ocupa[f]:
                sig, ant = f + 1, None
                continue
            db = ins.pcm_db + 20 * np.log10(max(e[f:f + 12].mean(), 1e-9) / top)
            if db < ins.pcm_min or e[f] <= 0:
                if ant is not None and oir is None or ant is not None and sk in oir:
                    plan_[f], bank["banco@calla"] = "banco@calla", (bytes(256), t["hz"])
                sig, ant = f + 1, None
                continue
            vo = vs[int(lv[f].argmax())]
            semi = altura(t, 12 * np.log2(max(1, V["pitch"][f, vo]) / 4096.0) + float(mas or 0))
            nv = nivel(t, db)
            if f < sig and ant == (semi, nv) or f < sig - 1 and ant and ant[0] == semi and f - desde < 20:
                continue                              # (sigue; un nivel nuevo, no antes de 20 cuadros)
            y, hz, N = vuelta(tipo, semi, nv)
            sig, ant, desde = f + N, (semi, nv), f
            if oir is None or sk in oir:
                nombre = f"banco@{tipo}{semi:+d}v{nv}"
                plan_[f], bank[nombre] = nombre, (y, hz)
    return plan_, bank


def main():
    global ROM
    import probar
    import mksnd
    import juego                                       # noqa: F401
    ROM = sys.argv[1]
    mksnd.banco.ROM = ROM
    mksnd.brr.SEGUIR = True
    usos = {}
    var = {(s, k): v for (s, k, v), kv in mksnd.read_variants("b").items() if "banco" in kv}
    real = plan
    for m in mksnd.read_music(HERE / "musica.txt", "b"):
        s, t = m[0], m[1]
        ks = {k: v for (a, k), v in var.items() if a == s}
        if not ks:
            continue

        def mira(V, instrs, *a, **k):
            r = real(V, instrs, *a, **k)
            for n in r[1]:
                usos.setdefault(n, set()).add(f"{s:02X}/{t}")
            copias.update(r[1])
            return r
        mksnd.banco.plan = mira
        probar.Prueba(ROM, s, t).convertir(ks)
    mksnd.banco.plan = real
    for tp in tipos():
        q = [n for n in usos if n.startswith(f"banco@{tp}")]
        print(f"{tp:10s} {len(q):3d} copias {sum((len(copias[n][0]) + 255) // 256 for n in q) / 4:6.1f} KB  " +
              " ".join(sorted({c for n in q for c in usos[n]})))
    if len(sys.argv) > 2:
        import wave
        d = Path(sys.argv[2])
        d.mkdir(parents=True, exist_ok=True)
        for n, (b, r) in copias.items():
            with wave.open(str(d / (n[6:] + ".wav")), "wb") as w:
                w.setparams((1, 1, r, 0, "NONE", ""))
                w.writeframes(bytes((x + 128) & 0xFF for x in b))


copias = {}
if __name__ == "__main__":
    main()
