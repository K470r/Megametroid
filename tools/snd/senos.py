#!/usr/bin/env python3
"""senos.py: buscar el parche FM de un instrumento guiado por el comparador de oído (oido.py; docs/55, "El banco FM").

  senos.py sm.smc 0xCONJ/PISTA MUESTRA[,MUESTRA] PARTIDA [PARTIDA...] [--vueltas N]

PARTIDA: una variante de variantes_b.txt (con claves de más: coro_fm:vol=3, las comas de un valor con |) o `puras` (senos
sueltos en las armónicas más fuertes de la muestra, que la siguen: resint=, un canal). Parte de la mejor y cambia una cosa por vez
(el nivel, el MUL, la envolvente o el DT de un operador, la realimentación; en resint=, qué armónicas van en qué canal) mientras
la nota `general` del instrumento solo, contra el SNES solo, baje. Imprime cada mejora con las claves para variantes_b.txt.
La idea de partir también de cuatro ondas puras en los tonos reales y de ir cambiando de a poco es de ChronoTriggerGenesis
(senos.py, MIT); el código es nuestro. Cada prueba convierte y toca la canción: cerca de un segundo por prueba."""
import os
import random
import shutil
import sys
from multiprocessing import Pool
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")          # (cuatro procesos: sin los hilos de numpy)
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contextlib                                      # noqa: E402
import io                                              # noqa: E402

import mksnd                                           # noqa: E402
import oido                                            # noqa: E402
import probar                                          # noqa: E402

P = X = None
DUR = 60 * oido.FS                                    # (con un minuto alcanza)
CONV, BASE = mksnd.convert_track, probar.WORK


def _abre(rom, s, t, ks):
    global P, X
    probar.WORK = BASE / f"senos{os.getpid()}"
    P = probar.Prueba(rom, s, t)
    X = oido.a_fs(P.snes(solo=",".join(map(str, ks))))
    mksnd.convert_track = lambda *a, **k: CONV(*a, **dict(k, oir=set(ks)))


def _nota(a):
    ks, var, kv = a
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            g, _ = P.genesis({k: var for k in ks}, {k: dict(kv) for k in ks} if kv else {})
        return oido.compara(X[:DUR], oido.a_fs(g)[:DUR])[0]
    except (SystemExit, Exception):
        return None


def vecinos(kv):
    """los cambios de una cosa"""
    L = []
    if "resint" in kv:
        gs, _, ct = kv["resint"].partition(":")
        G = [[int(m) for m in g.split("+")] for g in gs.split(",")]
        for i, g in enumerate(G):
            usadas = {m for h in G for m in h}
            for j in range(len(g)):
                for m in range(1, 16):
                    if m not in usadas:
                        L.append([h if k != i else g[:j] + [m] + g[j + 1:] for k, h in enumerate(G)])
                if len(g) > 1:
                    L.append([h if k != i else g[:j] + g[j + 1:] for k, h in enumerate(G)])
                    L.append([h if k != i else [g[j]] + g[:j] + g[j + 1:] for k, h in enumerate(G)])
                for q in range(i + 1, len(G)):
                    for r in range(len(G[q])):
                        H = [list(h) for h in G]
                        H[i][j], H[q][r] = H[q][r], H[i][j]
                        L.append(H)
            if len(g) < 4:
                L += [[h if k != i else g + [m] for k, h in enumerate(G)] for m in range(1, 16) if m not in usadas]
        out = [dict(kv, resint=",".join("+".join(map(str, g)) for g in H) + (":" + ct if ct else "")) for H in L]
        b = float(kv.get("brillo", 0))
        return out + [dict(kv, brillo=str(b + d)) for d in (-1.5, -.5, .5, 1.5)]
    c = kv["parche"].split(",")
    for d in (-1, 1):
        if 0 <= int(c[1]) + d <= 7:
            L.append([c[0], str(int(c[1]) + d)] + c[2:])
    PASOS = {0: (-1, 1), 1: (-1, 1, 2), 2: (-10, -3, -1, 1, 3, 10), 4: (-3, -1, 1, 3), 5: (-3, -1, 1, 3), 6: (-2, 2), 7: (-2, -1, 1, 2),
             8: (-3, 3)}                              # (dt:mul:tl:ks:ar:d1r:sl:d2r:rr)
    TOPE = (7, 15, 127, 3, 31, 31, 15, 31, 15)
    for o in range(4):
        op = [int(v) for v in c[2 + o].split(":")]
        if op[2] >= 127:
            continue
        for i, ps in PASOS.items():
            for d in ps:
                if 0 <= op[i] + d <= TOPE[i] and not (i == 4 and op[i] + d < 2):
                    q = op[:i] + [op[i] + d] + op[i + 1:]
                    L.append(c[:2 + o] + [":".join(map(str, q))] + c[3 + o:])
    return [dict(kv, parche=",".join(x)) for x in L]


def main():
    a = sys.argv[1:]
    if len(a) < 4:
        sys.exit(__doc__)
    vueltas = int(a.pop(a.index("--vueltas") + 1)) if "--vueltas" in a else 6
    a = [x for x in a if x != "--vueltas"]
    rom, (s, t), ks = a[0], (int(x, 0) for x in a[1].split("/")), tuple(int(x) for x in a[2].split(","))
    _abre(rom, s, t, ks)
    random.seed(1)
    ini = []
    for x in a[3:]:
        var, _, op = x.partition(":")
        kv = dict(o.replace("|", ",").split("=", 1) for o in op.split(",")) if op else {}
        if var == "puras":
            ram = P.c.ram
            m, lp = mksnd.brr.decode(ram, ks[0])
            f0 = float(kv.get("f0", 0)) or mksnd.brr.fundamental(m, lp) or 440.0
            h = mksnd.brr.harmonics(m, lp, f0, 15)
            kv = dict({"tipo": "fm", "f0": f"{f0:.4f}", "resint": "+".join(str(i + 1) for i in (-h).argsort()[:4])}, **kv)
            var = "b"
        else:
            base = {k: v for k, v in mksnd.read_variants("b").get((s, ks[0], var), {}).items() if k != "pista"}
            if "parche" not in base and "resint" not in base and "parche" not in kv and "resint" not in kv:
                tab, pat, _ = P.tablas({ks[0]: var}, {})
                base = dict(base, parche=pat[tab[(s, ks[0])]["usa"]]["parche"])
            kv = dict(base, **kv)
        ini.append((x, var, kv))
    with Pool(4, _abre, (rom, s, t, ks)) as p:
        R = p.map(_nota, [(ks, v, tuple(kv.items())) for _, v, kv in ini])
        print(oido.cabeza())
        for (x, _, _), r in zip(ini, R):
            print(oido.linea(x, r) if r else f"{x}: no se pudo", flush=True)
        nota, i = min((r["general"], i) for i, r in enumerate(R) if r)
        _, var, kv = ini[i]
        for v in range(vueltas):
            L = vecinos(kv)
            random.shuffle(L)
            R = p.map(_nota, [(ks, var, tuple(q.items())) for q in L], 1)
            B = sorted((r["general"], j) for j, r in enumerate(R) if r)
            if not B or B[0][0] >= nota - .02:
                break
            nota, j = B[0]
            kv = L[j]
            print(oido.linea(f"vuelta {v + 1}", R[j]), "|", " ".join(f"{k}={z}" for k, z in kv.items()), flush=True)
        pids = [q.pid for q in p._pool]
    for i in pids + [os.getpid()]:
        shutil.rmtree(BASE / f"senos{i}", ignore_errors=True)


if __name__ == "__main__":
    main()
