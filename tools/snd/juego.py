#!/usr/bin/env python3
"""juego.py: una canción grabada en el juego (la Genesis con grabar_juego.sh, el SNES con snesref.py) contra el SNES.

Las medidas son las del prólogo y la nave (docs/55 "El prólogo", "El paneo de la nave"), para cualquier canción:
  juego.py --comparar snes.wav[:cuadros] etiqueta=genesis.wav[:cuadro] ... [--dur s] [--audio carpeta]
      la sonoridad K, la armonía (croma) y la envolvente cada 0,1 s por bloques de 10 s con el mejor desfase de hasta
      0,6 s, el paneo (la curva derecha-izquierda) y los silencios de la Genesis (10 ms o más sin nada: golpes PCM
      perdidos). snes.wav:cuadros: la pista se pide esos cuadros del SPC (534 muestras) después del principio;
      genesis.wav:cuadro: el cuadro de la consola en que la pide (la traza de grabar_juego.sh, md_snd_ev). Con
      --audio, cada grabación a la misma sonoridad que el SNES y el SNES a la izquierda con la Genesis a la derecha.
  juego.py --pistas traza.bin
      los pedidos de sonido de la traza de grabar_juego.sh: el cuadro de la consola de cada pista (y de cada subida de
      conjunto); el de la pista es el `cuadro` de --comparar
  juego.py --nivel genesis.wav desde hasta [paso]
      el nivel (RMS) cada `paso` cuadros de la consola: si una nota se corta donde debe (el final del diario)
  juego.py --paneo snes.wav:segundos etiqueta=genesis.wav:cuadro ... desde hasta [paso]
      la curva derecha-izquierda (dB, + derecha) cada `paso` s entre `desde` y `hasta` (s desde que suena la pista),
      del mismo lado que el SNES y la correlación de la curva
Las grabaciones son de una ROM: no van a git.
"""
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plato                                           # noqa: E402
import timbres as T                                    # noqa: E402

FS = T.FS
MD_FPS = 53693175 / (3420 * 262)                      # (un cuadro de la consola NTSC)
SPC_CUADRO = 534 / 32000.0                            # (un cuadro del SPC)


def leer(p):
    with wave.open(str(p)) as w:
        r = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, w.getnchannels()).astype(float)
    return x, r


def desde(p, segundos, dur=None):
    """la grabación a FS desde `segundos`"""
    x, r = leer(p)
    x = T.to_fs(x[int(segundos * r):], r)
    return x[:int(dur * FS)] if dur else x


def por_bloques(a, b, f, bloque=100, lags=6):
    """f cada `bloque` ventanas (de 0,1 s), con el mejor desfase de hasta `lags` ventanas en cada bloque (los relojes
    del SNES y de la Genesis no van igual); la lista de los bloques"""
    n = min(len(a), len(b))
    return [max(f(a[i:i + bloque], b[i + l:i + l + bloque]) for l in range(-lags, lags + 1))
            for i in range(lags, n - bloque - lags, bloque)]


def croma(x):
    return T.croma_rapido(x.mean(1))


def env(x):
    return np.log(T.env_rapido(x.mean(1)))


def comparar_croma(a, b):
    return por_bloques(croma(a), croma(b), lambda u, v: float(np.nanmean(T.corr_filas(u, v))))


def comparar_env(a, b):
    return por_bloques(env(a), env(b), lambda u, v: float(np.corrcoef(u, v)[0, 1]))


def curva_di(x, paso=0.1):
    """nivel (dB) y derecha contra izquierda (dB) cada `paso` s"""
    h = int(paso * FS)
    k = len(x) // h
    s = x[:k * h].reshape(k, h, 2)
    L = np.sqrt((s[:, :, 0] ** 2).mean(1)) + 1e-9
    R = np.sqrt((s[:, :, 1] ** 2).mean(1)) + 1e-9
    return 20 * np.log10(np.maximum(L, R)), 20 * np.log10(R / L)


def huecos(x, minimo=1.0):
    """los silencios (RMS < minimo en ventanas de 10 ms), sin el primer segundo: [(segundos, ms)]"""
    m = x.mean(1)
    h = FS // 100
    k = len(m) // h
    e = np.sqrt(np.mean(m[:k * h].reshape(k, h) ** 2, 1))
    z = [i for i in range(100, k) if e[i] < minimo]
    out = []
    for i in z:
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [(a / 100.0, (b - a + 1) * 10) for a, b in out]


def comparar(snes, gens, dur=None, carpeta=None):
    p, _, c = snes.partition(":")
    s = desde(p, float(c or 0) * SPC_CUADRO, dur)
    ks = plato.son(s)
    ds = curva_di(s)[1]
    L = ["# contra el SNES: sonoridad K (Genesis menos SNES), croma y envolvente (1 igual; cada 10 s con el mejor desfase",
         "# de 0,6 s), paneo (la diferencia media de la curva derecha-izquierda, dB), huecos (silencios de la Genesis)", ""]
    if carpeta:
        carpeta = Path(carpeta)
        carpeta.mkdir(parents=True, exist_ok=True)
        k = 0.9 * 32767 / max(np.abs(s).max(), 1)
        T.guardar_audio(carpeta / "0_snes", s * k)
    for i, (nombre, (gp, cuadro)) in enumerate(gens.items(), 1):
        g = desde(gp, cuadro / MD_FPS, dur or len(s) / FS)
        n = min(len(s), len(g))
        a, b = s[:n], g[:n]
        kg = plato.son(b)
        cr, ev = comparar_croma(a, b), comparar_env(a, b)
        dg = curva_di(b)[1]
        q = min(len(ds), len(dg))
        hu = huecos(b)
        L.append(f"{nombre:20s} sonoridad {kg - ks:+5.1f} dB  croma {np.mean(cr):.3f}  env {np.mean(ev):.3f}  paneo "
                 f"{np.mean(np.abs(np.clip(dg[:q], -20, 20) - np.clip(ds[:q], -20, 20))):4.1f} dB  huecos {len(hu)}"
                 + (" (" + ", ".join(f"{t:.2f} s {ms} ms" for t, ms in hu[:6]) + ")" if hu else ""))
        L.append(f"{'':20s} croma por bloques " + " ".join(f"{x:.2f}" for x in cr))
        L.append(f"{'':20s} env por bloques   " + " ".join(f"{x:.2f}" for x in ev))
        if carpeta:
            gg = b * 10 ** (-(kg - ks) / 20) * k
            T.guardar_audio(carpeta / f"{i}_{nombre}", gg)
            T.guardar_audio(carpeta / f"{i}_{nombre}_snes_izq_genesis_der", np.stack([a.mean(1) * k, gg.mean(1)], 1))
    return "\n".join(L) + "\n"


def nivel(p, a, b, paso=10):
    x, r = leer(p)
    m = x.mean(1)
    return " ".join(f"{f}:{np.sqrt(np.mean(m[int(f / MD_FPS * r):int((f + paso) / MD_FPS * r)] ** 2)):.0f}"
                    for f in range(a, b, paso))


def paneo(snes, gens, a, b, paso=0.1):
    p, _, t0 = snes.partition(":")
    cs = {"snes": curva_di(desde(p, float(t0 or 0)), paso)[1]}
    for nombre, (gp, cuadro) in gens.items():
        cs[nombre] = curva_di(desde(gp, cuadro / MD_FPS), paso)[1]
    i0, i1 = int(a / paso), int(b / paso)
    cs = {k: np.clip(v[i0:i1], -20, 20) for k, v in cs.items()}
    s = cs["snes"]
    L = ["  t     " + " ".join(f"{g:>8s}" for g in cs)]
    for i in range(len(s)):
        L.append(f"  {a + i * paso:5.1f} " + " ".join(f"{c[i]:+8.1f}" for c in cs.values()))
    m = np.abs(s) >= 3
    for g, c in cs.items():
        if g != "snes":
            L.append(f"  {g}: error medio {np.mean(np.abs(c - s)):.1f} dB; del lado del SNES "
                     f"{np.sum(m & (np.sign(c) == np.sign(s)) & (np.abs(c) >= 3))} de {m.sum()}; correlación "
                     f"{np.corrcoef(c, s)[0, 1] if np.std(c) > 0 else 0:.2f}")
    return "\n".join(L) + "\n"


def pistas(p):
    tr = np.fromfile(p, dtype="<u2").reshape(-1, 3)    # md_shown_frame, md_snd_ev[0] (cuántos), [1] (tipo << 8 | número)
    tipo = {1: "sube el conjunto", 2: "pista", 3: "efecto", 4: "efecto", 5: "efecto"}
    return "\n".join(f"cuadro {c:6d}: {tipo.get(int(tr[c, 2]) >> 8, '?')} {int(tr[c, 2]) & 0xFF:#04x}"
                     for c in range(1, len(tr)) if tr[c, 1] != tr[c - 1, 1] and int(tr[c, 2]) >> 8 in (1, 2)) + "\n"


def _gens(args):
    out = {}
    for x in args:
        k, v = x.split("=", 1)
        p, _, c = v.partition(":")
        out[k] = (p, float(c or 0))
    return out


def main():
    a = sys.argv[1:]

    def opt(k, d=None):
        return a.pop(a.index(k) + 1) if k in a else d
    if not a:
        print(__doc__)
        return 1
    dur = float(opt("--dur") or 0) or None
    carpeta = opt("--audio")
    if a[0] == "--comparar":
        txt = comparar(a[1], _gens([x for x in a[2:] if "=" in x]), dur, carpeta)
        print(txt)
        if carpeta:
            (Path(carpeta) / "medidas_juego.txt").write_text(txt)
    elif a[0] == "--pistas":
        print(pistas(a[1]))
    elif a[0] == "--nivel":
        print(nivel(a[1], int(a[2]), int(a[3]), int(a[4]) if len(a) > 4 else 10))
    elif a[0] == "--paneo":
        g = [x for x in a[2:] if "=" in x]
        r = [float(x) for x in a[2:] if "=" not in x]
        print(paneo(a[1], _gens(g), r[0], r[1], r[2] if len(r) > 2 else 0.1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
