#!/usr/bin/env python3
"""oido.py: el comparador de oído (docs/55, "El comparador de oído"): cuánto difiere un sonido de la Genesis del mismo del
SNES y EN QUÉ, con notas separadas: una media sola esconde un pito o un coro quieto.

Idea tomada de ChronoTriggerGenesis (MIT, martinsomorg-cpu: testes/juiz_ouvido.py y efeitos_md.carater): bandas de 1/3
de octava cada 10 ms, el piso a 45 dB del máximo, cada banda pesa por lo fuerte que suena, y además de la fuerza se mide
cuánto es TONO o SOPLO (el pico de la banda contra su media geométrica). Lo escrito aquí es nuestro, y agrega lo que pedían
los rechazos del usuario: el movimiento, la caída, la octava y los golpes de más.

  oido.py SNES GENESIS [GENESIS...] [--seg] [--dur S]    archivos de audio (o los .npy de probar.py); la menor, la más parecida
  oido.py --validar [CARPETA]             las notas contra los veredictos del usuario (out/entrega)
  oido.py --canciones sm.smc CARPETA [CONJ/PISTA...] [--seg] [--dur S]   todas las canciones (los .vgm que mksnd.py dejó
                                          en CARPETA, p. ej. res/gen/snd) contra el SNES; 60 s si no se dice
Un instrumento solo, mientras se elige: probar.py CONJ/PISTA --solo N (usa compara)

Las notas (0 = igual; dB pesados por lo que suena):
  fuerza      la diferencia de cada banda
  tono        pita: donde el SNES sopla, tono de más      soplo     sisea: donde el SNES canta, soplo de más
  agudo       (con signo) lo de arriba de 2,5 kHz          grave     (con signo) lo de abajo de 200 Hz
  quieto      el SNES ondula (un coro, un conjunto) y el nuestro no    movido   al revés (un temblor de más)
  caida       (con signo) + se queda cuando el SNES se apaga; - se apaga antes
  octava      cuánto mejor encaja el sonido corrido una octava (un coro una octava arriba: el "pito de carro")
  golpes      ataques de más por segundo (un golpe doble, un eco que es otro golpe)
  general     la suma pesada (PESOS)"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FS = 32000
BANDAS = 50 * 2 ** (np.arange(0, 24) / 3)             # 50 Hz a 10 kHz
PESOS = dict(fuerza=1.0, tono=0.5, soplo=0.5, quieto=1.0, movido=0.5, caida=0.3, octava=8.0, golpes=1.0)


NPY = 32040                                           # los .npy de probar.py (timbres.FS)


def a_fs(x):
    """lo de probar.py y timbres.py (32 040 Hz, estéreo) a FS, en mono"""
    x = np.asarray(x, dtype=float)
    x = x.mean(1) if x.ndim == 2 else x
    t = np.arange(int(len(x) * FS / NPY)) * NPY / FS
    return np.interp(t, np.arange(len(x)), x)


def lee(f):
    if str(f).endswith(".npy"):
        return a_fs(np.load(f))
    b = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "s16le", "-ac", "1", "-ar", str(FS), "-"],
                       capture_output=True, check=True).stdout
    return np.frombuffer(b, "<i2").astype(float)


def _cuadros(x, n, h):
    k = len(x) // h
    x = np.concatenate([np.zeros(n // 2), x, np.zeros(n)])
    return np.lib.stride_tricks.sliding_window_view(x, n)[::h][:k]


def caracter(x):
    """cada 10 ms y banda: la fuerza (dB) y el tono (dB del pico contra la media geométrica). Dos ventanas: 64 ms
    debajo de 400 Hz (con 32 no separa las armónicas de una nota grave) y 32 ms arriba"""
    E, T = [], []
    for n, sel in ((2048, BANDAS[:-1] < 400), (1024, BANDAS[:-1] >= 400)):
        J = _cuadros(x, n, FS // 100)
        w = np.hanning(n)
        P = np.concatenate([np.abs(np.fft.rfft(J[i:i + 2000] * w, axis=1)) ** 2 for i in range(0, len(J), 2000)]) * 4 / w.sum() ** 2
        f = np.fft.rfftfreq(n, 1 / FS)
        for a, b in zip(BANDAS[:-1][sel], BANDAS[1:][sel]):
            p = P[:, (f >= a) & (f < max(b, a + 3 * FS / n))] + 1e-3
            E.append(10 * np.log10(p.sum(1)))
            T.append(10 * np.log10(p.max(1) / np.exp(np.log(p).mean(1))))
    return np.array(E).T, np.array(T).T


def _suave(E, n):
    k = np.ones(n) / n
    return np.array([np.convolve(c, k, "same") for c in E.T]).T


def _semitonos(x):
    """el espectro por medios semitonos cada 0,25 s (65 Hz a 4 kHz), para la octava"""
    n = 8192
    J = _cuadros(x, n, FS // 4) * np.hanning(n)
    P = np.abs(np.fft.rfft(J, axis=1)) ** 2
    f = np.fft.rfftfreq(n, 1 / FS)
    b = np.round(24 * np.log2(np.maximum(f, 1) / 65.4)).astype(int)
    return np.array([P[:, b == i].sum(1) if (b == i).any() else np.zeros(len(P)) for i in range(144)]).T


def _ataques(E, piso, u=4.0):
    """los cuadros donde entra un golpe: la media de las subidas de las bandas en 30 ms pasa de u dB"""
    e = np.maximum(E, piso)
    d = np.maximum(0, e[3:] - e[:-3]).mean(1)
    return [i for i in range(5, len(d) - 5) if d[i] > u and d[i] == d[max(0, i - 7):i + 8].max() and e[i + 3:i + 6].max() > piso + 15]


def compara(x, y, desfase=60):
    """(notas, nota por segundo) de y (Genesis) contra x (SNES), los dos a FS"""
    k = np.abs(x).max() + 1e-9
    x, y = x / k * 20000, y / k * 20000
    (E0, T0), (E1, T1) = caracter(x), caracter(y)
    s0, s1 = np.maximum(E0, 10).sum(1), np.maximum(E1, 10).sum(1)
    m = min(len(s0), len(s1))
    a = min(desfase, m // 4)
    u, v = s0[a:m - a] - s0[a:m - a].mean(), s1 - s1.mean()
    d = max(range(-a, a + 1), key=lambda d: float((u * v[a + d:m - a + d]).sum() / (np.linalg.norm(v[a + d:m - a + d]) + 1e-9)))
    i0, i1 = max(0, -d), max(0, d)
    m = min(len(E0) - i0, len(E1) - i1)
    E0, T0, E1, T1 = E0[i0:i0 + m], T0[i0:i0 + m], E1[i1:i1 + m], T1[i1:i1 + m]
    x, y = x[i0 * FS // 100:][:m * FS // 100], y[i1 * FS // 100:][:m * FS // 100]
    piso = E0.max() - 45
    e0 = np.maximum(E0, piso)
    alto = e0 > piso + 15
    # el nivel: el de las bandas que suenan en los dos (la mezcla va aparte)
    g = float(np.median((E0 - E1)[alto])) if alto.any() else 0.0
    e1 = np.maximum(E1 + g, piso)
    w = np.maximum(e0, e1) - piso
    W = w.sum() + 1e-9
    fu = np.abs(e0 - e1)
    D = T1 - T0
    r = dict(fuerza=(w * fu).sum() / W, tono=(w * np.clip(D, 0, 25)).sum() / W, soplo=(w * np.clip(-D, 0, 25)).sum() / W)
    for nom, sel in (("agudo", BANDAS[:-1] >= 2500), ("grave", BANDAS[:-1] < 200)):
        r[nom] = (w * (e1 - e0))[:, sel].sum() / (w[:, sel].sum() + 1e-9)
    # el movimiento: cuánto ondula cada banda alrededor de su curva de 0,6 s, sin los ataques; en ventanas de 1,2 s
    q0, q1 = e0 - _suave(e0, 61), e1 - _suave(e1, 61)
    at = np.zeros(m)
    for t in _ataques(E0, piso) + _ataques(E1 + g, piso):
        at[max(0, t - 8):t + 25] = 1
    lib = ((1 - at)[:, None] * (e0 > piso + 12) * (e1 > piso + 12))
    K = 121
    n_ = _suave(lib, K) + 1e-6
    mv0, mv1 = (np.sqrt(_suave(lib * q * q, K) / n_) for q in (q0, q1))
    wm = w * (n_ > .3)
    M = mv1 - mv0
    r["quieto"] = (wm * np.clip(-M, 0, 10)).sum() / (wm.sum() + 1e-9)
    r["movido"] = (wm * np.clip(M, 0, 10)).sum() / (wm.sum() + 1e-9)
    # la caída: lo que baja el total en 0,4 s, donde el SNES baja (o el nuestro)
    l0, l1 = (10 * np.log10((10 ** (e / 10)).sum(1)) for e in (e0, e1))
    c0, c1 = l0[40:] - l0[:-40], l1[40:] - l1[:-40]
    z = (l0[:-40] > l0.max() - 30) & ((c0 < -3) | (c1 < -3))
    r["caida"] = float(np.clip(c1 - c0, -20, 20)[z].mean() * z.mean()) if z.any() else 0.0
    # la octava
    A, B = np.sqrt(_semitonos(x)), np.sqrt(_semitonos(y))
    n = min(len(A), len(B))
    A, B = A[:n], B[:n]
    co = {}
    for c in (-24, -1, 0, 1, 24):
        b = np.roll(B, -c, axis=1)
        co[c] = (A * b).sum(1) / (np.linalg.norm(A, axis=1) * np.linalg.norm(b, axis=1) + 1e-9)
    p = np.linalg.norm(A, axis=1)
    de = np.maximum(0, np.maximum(co[24], co[-24]) - np.maximum(co[0], np.maximum(co[1], co[-1])))
    r["octava"] = float((p * de).sum() / (p.sum() + 1e-9))
    # los golpes de más: ataques nuestros donde el SNES, a 60 ms, no sube ni un poco (un piano con el ataque más
    # blando que el nuestro no es un golpe de más)
    t0, t1 = _ataques(E0, piso, 1.5), _ataques(E1 + g, piso)
    r["golpes"] = sum(1 for t in t1 if not any(abs(t - s) <= 6 for s in t0)) / max(1.0, m / 100)
    r["nivel"] = -g
    r["general"] = sum(v * abs(r[k]) for k, v in PESOS.items())
    loc = w * (fu + .5 * np.minimum(np.abs(D), 25) + np.clip(np.abs(M), 0, 10) * (n_ > .3))
    seg = [float(loc[i:i + 100].sum() / (w[i:i + 100].sum() + 1e-9)) for i in range(0, max(1, m - 50), 100)]
    return {k: round(float(v), 2) for k, v in r.items()}, seg


COLS = ("general", "fuerza", "tono", "soplo", "agudo", "grave", "quieto", "movido", "caida", "octava", "golpes", "nivel")


def cabeza(n=34):
    return " " * n + "".join(f"{c:>8s}" for c in COLS)


def linea(nombre, r, n=34):
    return f"{nombre[:n - 1]:{n}s}" + "".join(f"{r[c]:8.2f}" for c in COLS)


def dice(r):
    """lo que falla, en palabras"""
    L = [(r["tono"] - 3.5, "pita (tono donde el SNES sopla)"), (r["soplo"] - 3.5, "sisea (soplo donde el SNES canta)"),
         (r["quieto"] - 1.0, "quieto (el SNES ondula)"), (r["movido"] - 1.0, "tiembla de más"),
         (r["octava"] * 20 - 1, "octava equivocada"), (r["golpes"] - .4, "golpes de más"),
         (abs(r["agudo"]) - 5, "agudos de " + ("más" if r["agudo"] > 0 else "menos")),
         (abs(r["grave"]) - 5, "graves de " + ("más" if r["grave"] > 0 else "menos")),
         (abs(r["caida"]) - 1, "se queda" if r["caida"] > 0 else "se apaga antes")]
    return ", ".join(t for v, t in sorted(L, key=lambda z: -z[0]) if v > 0) or "nada que sobresalga"


# los veredictos del usuario: (qué, carpeta, SNES, peor, mejor, qué dijo). Los audios no van a git (out/entrega)
VEREDICTOS = [
    ("06/7 coro, 1a", "brinstar_dormido/instrumentos", "25_0_snes", "25_1_rechazada", "../../brinstar_dormido_3/instrumentos/25/2_nueva", "pito de carro"),
    ("06/7 coro, 2a", "brinstar_dormido_3/instrumentos/25", "0_snes", "1_rechazada", "2_nueva", "piano sin efectos"),
    ("06/7 entera, 1a", "brinstar_dormido/juego", "0_snes", "2_rechazada", "../../brinstar_dormido_3/juego/2_nueva", "pito de carro"),
    ("06/7 entera, 2a", "brinstar_dormido_3/juego", "0_snes", "1_rechazada", "2_nueva", "piano sin efectos"),
    ("06/7 órgano 24", "brinstar_dormido/instrumentos", "24_0_snes", "24_1_rechazada", "24_2_nueva", "distorsionado"),
    ("36 piano 25, 5 s", "prologo/golpe_grande", "05s_piano25_0_snes", "05s_piano25_2_antes_piano", "05s_piano25_3_nueva_piano2", "pownn"),
    ("36 piano 25, 14 s", "prologo/golpe_grande", "14s_piano25_0_snes", "14s_piano25_2_antes_piano", "14s_piano25_3_nueva_piano2", "pownn"),
    ("36 timbal 31", "prologo/instrumentos", "31_0_snes", "31_2_timbal_pcm", "31_3_timbal_snes", "golpes dobles"),
    ("36 timbal 31 (B3)", "prologo/instrumentos", "31_0_snes", "31_1_b3", "31_3_timbal_snes", "suena como un bajo"),
    ("36 piano 24", "prologo/instrumentos", "24_0_snes", "24_1_b3", "24_2_piano", "es un piano"),
    ("36 acordes 27", "prologo/instrumentos", "27_0_snes", "27_1_b3", "27_2_piano", "es un piano"),
    ("36 coro 36", "prologo/instrumentos", "36_0_snes", "36_1_b3", "36_2_coro", "es un coro"),
    ("36 entera", "prologo/juego", "prologo_0_snes", "prologo_1_b3", "prologo_3_nueva_piano2", "aprobada"),
    ("03 entera", "titulo/juego", "titulo_0_snes", "titulo_1_b3_actual", "titulo_3_nueva_organo_bajo", "aprobada"),
    ("03 plato 28", "titulo/instrumentos", "28_0_snes", "28_1_b3", None, ""),
    ("09/5 cuevas", "crateria_despierta/juego/1_cuevas", "0_snes", "1_b3", "2_nueva", "suenan genial"),
    ("0C/5 superficie", "crateria_despierta/juego/2_superficie", "0_snes", "1_b3", "2_nueva", "suenan genial"),
    ("09/6 estatuas", "crateria_despierta/juego/3_estatuas", "0_snes", "1_b3", "2_nueva", "suenan genial"),
]


def validar(base):
    bien = total = 0
    print(cabeza())
    for que, d, s, peor, mejor, dijo in VEREDICTOS:
        fs = [base / d / (f + ".mp3") for f in (s, peor, mejor) if f]
        if mejor is None or not all(f.exists() for f in fs):
            continue
        x, a, b = (lee(f) for f in fs)
        ra, rb = compara(x, a)[0], compara(x, b)[0]
        ok = rb["general"] < ra["general"]
        total += 1
        bien += ok
        print(linea(f"{que}: peor", ra), f'"{dijo}"', "|", dice(ra))
        print(linea("   mejor", rb), "BIEN" if ok else "AL REVÉS", "|", dice(rb), flush=True)
    print(f"{bien} de {total} en el orden del usuario")


def _cancion(a):
    """una canción: el .vgm ya generado contra el motor del SNES (spcrun), los primeros `dur` segundos"""
    rom, vgm, s, t, dur = a
    sys.path.insert(0, str(HERE))
    import mksnd
    import timbres as T
    w = T.WORK / f"oido{os.getpid()}"                  # (cada proceso con su carpeta)
    spc = mksnd.Spc(rom, w)
    x, _, _ = spc.run(f"f 1\nup {s:#04x}\nf 2\np 0 {t}\nf {int(dur * 60)}\n")
    y = T.to_fs(T.render_vgm(Path(vgm).read_bytes(), dur, pcm=True), T.GEN_RATE)
    shutil.rmtree(w, ignore_errors=True)
    r, seg = compara(a_fs(x[2 * 534:]), a_fs(y))
    return s, t, r, seg


def canciones(rom, d, cuales, dur, ver):
    import re
    from multiprocessing import Pool
    L = []
    for f in sorted(Path(d).glob("kSndMus*.vgm")):
        m = re.match(r"kSndMus([0-9A-F]{2})_(\d+)", f.name)
        if m and (not cuales or f"{m[1]}/{m[2]}" in cuales):
            L.append((rom, str(f), int(m[1], 16), int(m[2]), dur))
    print(cabeza(10))
    R = []
    with Pool() as p:
        for s, t, r, seg in p.imap(_cancion, L):
            R.append(r)
            print(linea(f"{s:02X}/{t}", r, 10), "|", dice(r), flush=True)
            if ver:
                print("   por segundo:", " ".join(f"{v:.0f}" for v in seg))
    print(linea("media", {c: float(np.mean([abs(r[c]) for r in R])) for c in COLS}, 10))


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "--validar":
        return validar(Path(a[1]) if len(a) > 1 else ROOT / "out" / "entrega")
    ver = "--seg" in a
    dur = float(a[a.index("--dur") + 1]) if "--dur" in a else None
    a = [x for i, x in enumerate(a) if not x.startswith("--seg") and x != "--dur" and (i == 0 or a[i - 1] != "--dur")]
    if a[0] == "--canciones":
        return canciones(a[1], a[2], a[3:], dur or 60.0, ver)
    x = lee(a[0])[:int(dur * FS) if dur else None]
    print(cabeza())
    for f in a[1:]:
        r, seg = compara(x, lee(f)[:int(dur * FS) if dur else None])
        print(linea(Path(f).stem, r), "|", dice(r))
        if ver:
            print("   por segundo:", " ".join(f"{v:.0f}" for v in seg))


if __name__ == "__main__":
    main()
