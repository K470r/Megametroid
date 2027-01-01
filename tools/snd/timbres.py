#!/usr/bin/env python3
"""MegaMetroid — el comparador de instrumentos SNES / Genesis y su ajuste (docs/55, "Timbres").

Para cada instrumento (muestra BRR del SNES, CONJ SRCN) de las canciones que se le piden:
  1. Elige notas que el SNES toca de verdad en esa canción (las de la altura más grave, la del medio y la más aguda, las
     más cortas y las más largas, las más fuertes y las más suaves) y graba cada una sola:
       - en el SNES: el N-SPC del decomp con tu ROM (tools/snd/spcrun.c, orden "voces": solo suena esa voz), con su
         ADSR/GAIN, su altura, su vibrato y su paneo; seca (sin eco) para el timbre y con eco para la cola;
       - en la Genesis: lo que escribe tools/snd/mksnd.py (convert_track, con el estilo y su LFO y su cola) para esa voz
         sola, tocado por los chips de Genesis Plus GX (tools/snd/genrender: el YM2612 de MAME y el PSG, como retrorun).
  2. Mide en cada nota y compara (medidas()): sonoridad (RMS, pico, ponderación K de la BS.1770), envolvente (ataque,
     caída a -6 dB, sostén, suelta, duración, cola con eco), afinación (YIN, en cents: una octava corrida se ve como
     1200), espectro (armónicas, brillo = centroide, bandas mel, MFCC y la distancia en el tiempo de las bandas),
     vibrato y trémolo.
  3. Da una nota de parecido de 0 a 100 por instrumento y la tabla de peor a mejor.
  4. --ajustar: busca el parche FM (algoritmo, realimentación, y de cada operador TL AR D1R SL D2R RR MUL DT KS; LFO)
     que más se parece, con CMA-ES, empezando por el del estilo B y con un peso que conserva su timbre ("carácter
     Sega"); cada nota queda tan fuerte como con el parche B. Escribe tres variantes por instrumento (fiel, media,
     sega) en tools/snd/variantes_b.txt y la elección de cada una en tools/snd/eleccion_b.txt; se usan con
     MM_SND_VARIANTE=fiel|media|sega|eleccion (mksnd.py). El estilo B de siempre no cambia.
  5. --mezcla / --equilibrar: cuánto suena cada muestra dentro de su canción (sonoridad K de la muestra sola contra la
     de la canción entera, en el SNES con eco y en la Genesis con los arreglos y la batería PCM) y el nivel de cada
     instrumento en cada pista (nivelN=dB) para que la mezcla quede como la del SNES, y todas las canciones igual de
     fuertes contra el SNES. La percusión (aprobada) solo se toca si se aleja más de 2 dB: la nave del modo 7.

Uso:
  timbres.py sm.smc --medir [--canciones piloto|todas|03/5,24/5] [--variante b|fiel|media|sega|eleccion] [--audio carpeta]
  timbres.py sm.smc --ajustar [--canciones ...] [--evals N] [--solo CONJ:SRCN,...]
  timbres.py sm.smc --ajustar --croma [--variantes fiel_croma,media_croma,sega_croma,b_env] [--solo ...]
                                     con la armonía en el costo: el croma de cada nota (PESOS["croma_nota"]) y el de
                                     la canción entera con el resto como en la elección de hoy (Armonia); variantes
                                     *_croma y b_env (el B con otra envolvente y brillo); se guarda por variante en
                                     work/snd/timbres/ajuste_croma/ y se retoma. Parten también de semillas_b.txt
  timbres.py sm.smc --escuchar carpeta --solo CONJ:SRCN,... [--antes b] [--despues eleccion] [--nombres B2,B3]
                                     esos instrumentos: SNES / antes / después nota por nota y sus medidas
  timbres.py sm.smc --comparar-croma [--variantes ...] [--tabla archivo]
                                     cada instrumento con cada variante, en la canción de la elección de hoy, con la
                                     armonía en la nota: lo que mejora la elección
  timbres.py sm.smc --mezcla [--canciones ...] [--variante ...] [--tabla archivo]
                                     cuánto suena cada muestra dentro de su canción, SNES contra Genesis
  timbres.py sm.smc --equilibrar [--variante fiel,media,sega] [--objetivo -3.9]
                                     los niveles (nivelN=) de cada variante para que la mezcla quede como la del SNES
  timbres.py sm.smc --elegir [--margen 5]   eleccion_b.txt: la variante de cada instrumento (la de nota más alta;
                                     si una con más carácter Sega queda a menos del margen, esa; si ninguna le gana
                                     al B por el margen, b)
  timbres.py sm.smc --revisar-croma   la elección revisada con la canción entera (que la armonía no se ensucie)
  timbres.py sm.smc --unir otro.txt   de dos corridas del ajuste, la variante de nota más alta de cada una
  timbres.py sm.smc --entrega carpeta   los audios y las tablas de todas las variantes, con su índice (LEEME.txt)
Todo lo que graba va a work/snd/timbres/ y a la carpeta de audio (out/entrega/instrumentos): son grabaciones del juego,
no van a git. A git van esta herramienta y los parches FM (son nuestros)."""
import copy
import ctypes
import os
import subprocess
import sys
import wave
from pathlib import Path

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")                     # (los procesos de la búsqueda van en paralelo, uno por núcleo)
import numpy as np                                     # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import mksnd                                           # noqa: E402

WORK = ROOT / "work" / "snd" / "timbres"
FS = mksnd.RATE_IN                                     # 32 040 Hz: el análisis va a la frecuencia del SNES
GEN_RATE = 44100
PILOTO = [(0x03, 5), (0x36, 5), (0x2D, 5), (0x2D, 6), (0x24, 5), (0x24, 7), (0x2D, 7), (0x2D, 8)]
NOMBRES = {(0x03, 5): "titulo", (0x36, 5): "prologo", (0x2D, 5): "ceres_vuelo", (0x2D, 6): "ceres_sala",
           (0x24, 5): "ceres_ridley", (0x24, 7): "ceres_huida", (0x2D, 7): "ceres_explosion_viaje",
           (0x2D, 8): "ceres_explosion_samus", (0x06, 5): "crateria", (0x06, 6): "crateria_lluvia",
           (0x06, 7): "crateria_brinstar"}
NOTAS_POR_INSTR = 6
TAIL_S = 0.8                                           # lo que se graba después de que la nota termina (la cola)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ------------------------------------------------------------------------------------------------ la Genesis
_GR = None


def genrender():
    """los chips de Genesis Plus GX (tools/snd/genrender/genrender.c + third_party/gpgx/core/sound) por ctypes"""
    global _GR
    if _GR is not None:
        return _GR
    WORK.mkdir(parents=True, exist_ok=True)
    so = WORK / "genrender.so"
    g = ROOT / "third_party" / "gpgx" / "core" / "sound"
    src = [HERE / "genrender" / "genrender.c", g / "ym2612.c", g / "ym3438.c", g / "psg.c", g / "blip_buf.c"]
    if not so.exists() or so.stat().st_mtime < max(s.stat().st_mtime for s in src + [HERE / "genrender" / "shared.h"]):
        subprocess.run(["gcc", "-O2", "-fPIC", "-shared", "-w", "-DLSB_FIRST", "-DHAVE_YM3438_CORE",
                        "-I" + str(HERE / "genrender"), "-I" + str(g), "-o", str(so)] + [str(s) for s in src] + ["-lm"],
                       check=True)
    lib = ctypes.CDLL(str(so))
    lib.gr_render.restype = ctypes.c_int
    lib.gr_render.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_int]
    _GR = lib
    return lib


def render_vgm(vgm, secs, core=0, pcm=False):
    """el VGM tocado por el YM2612 (MAME, como retrorun; core=1 el Nuked) y el PSG (y con pcm=True la batería PCM al
    DAC): estéreo float a 44 100 Hz"""
    lib = genrender()
    lib.gr_render_pcm(1 if pcm else 0)
    n = int(secs * GEN_RATE) + GEN_RATE
    buf = (ctypes.c_short * (2 * n))()
    got = lib.gr_render(bytes(vgm), len(vgm), buf, n, core)
    if got < 0:
        raise SystemExit("genrender: VGM que no entiende")
    return np.frombuffer(buf, dtype=np.int16, count=2 * got).reshape(-1, 2).astype(np.float64)


def to_fs(x, rin):
    """a 32 040 Hz (44 100 -> 32 040 = 735 -> 534: los dos son 60 cuadros por segundo)"""
    from scipy.signal import resample_poly
    if rin == FS:
        return x
    return resample_poly(x, 534, 735, axis=0)


# ------------------------------------------------------------------------------------------------ las canciones
class Cancion:
    """una pista del SPC: sus estados por cuadro, sus instrumentos (hoy, el estilo, una variante) y sus notas"""

    def __init__(self, rom, song, track, spc=None):
        self.rom, self.song, self.track = rom, song, track
        self.spc = spc or mksnd.Spc(rom, WORK / "spc")
        self.work = self.spc.work                       # (cada proceso con su carpeta: dos a la vez no se pisan)
        _, st = mksnd.run_track(self.spc, song, track, mksnd.MAX_FRAMES, self.work / f"ram{song:02X}.bin")
        self.loop = mksnd.find_loop(st)
        play = np.nonzero(st[:, 98])[0]
        self.end = self.loop[1] if self.loop else (int(play[-1]) + 2 if len(play) and play[-1] < len(st) - 2
                                                   else len(st))
        self.st = st
        self.ram = (self.work / f"ram{song:02X}.bin").read_bytes()
        self.V = mksnd.voice_arrays(st[:self.end])
        self.used = sorted(set(self.V["srcn"][self.V["kon"]].tolist()))

    def nombre(self):
        return NOMBRES.get((self.song, self.track), f"{self.song:02X}_{self.track}")

    def notas(self, srcn):
        """cada nota de esa muestra: (voz, cuadro del KON, cuadro de la suelta (KOF) o None, cuadro en que termina
        (el siguiente KON de la voz o el silencio), altura del DSP, fuerza (envmax * volumen))"""
        V, n = self.V, self.end
        out = []
        for vo in range(8):
            ks = np.nonzero(V["kon"][:n, vo])[0]
            for i, f in enumerate(ks):
                if V["srcn"][f, vo] != srcn:
                    continue
                nxt = int(ks[i + 1]) if i + 1 < len(ks) else n
                e = V["env"][f:nxt, vo]
                quiet = np.nonzero(e[1:] == 0)[0]
                fin = f + 1 + int(quiet[0]) if len(quiet) else nxt
                kof = np.nonzero(V["kof"][f + 1:fin + 1, vo])[0]
                rel = f + 1 + int(kof[0]) if len(kof) else None
                vel = V["envmax"][f, vo] / 2047.0 * max(abs(V["volL"][f, vo]), abs(V["volR"][f, vo])) / 127.0
                if vel <= 1e-4 or V["noise"][f, vo]:
                    continue
                out.append(dict(voz=vo, on=int(f), rel=rel, fin=int(fin), sig=int(nxt), pitch=int(V["pitch"][f, vo]),
                                vel=float(vel), natural=fin < nxt))
        return out


def elegir(notas, k=NOTAS_POR_INSTR):
    """notas representativas: la más grave, la más aguda, la del medio, la más larga, la más corta, la más fuerte y
    la más suave (sin repetir), prefiriendo las que terminan solas (no las corta la nota siguiente)"""
    if not notas:
        return []
    top = max(x["vel"] for x in notas)
    ok = [x for x in notas if x["fin"] - x["on"] >= 3 and x["vel"] >= top * 0.12] or notas   # (sin las de un fundido)
    nat = [x for x in ok if x["natural"]]
    pool = nat if len(nat) >= min(k, len(ok)) else ok

    def dur(x):
        return x["fin"] - x["on"]
    cands = [min(pool, key=lambda x: x["pitch"]), max(pool, key=lambda x: x["pitch"]),
             sorted(pool, key=lambda x: x["pitch"])[len(pool) // 2], max(pool, key=dur), min(pool, key=dur),
             max(pool, key=lambda x: x["vel"]), sorted(pool, key=lambda x: x["vel"])[len(pool) // 8]]
    out, seen = [], set()
    for x in cands:
        key = (x["voz"], x["on"])
        if key not in seen:
            seen.add(key)
            out.append(x)
    i = 0
    while len(out) < k and i < len(pool):              # (si hay pocas distintas, las primeras de la canción)
        x = pool[(i * 7919) % len(pool)]
        if (x["voz"], x["on"]) not in seen:
            seen.add((x["voz"], x["on"]))
            out.append(x)
        i += 1
    return sorted(out[:k], key=lambda x: x["on"])


def ventana(nota):
    """los cuadros que se graban de una nota: desde el KON hasta que termina, más la cola"""
    largo = min(nota["sig"], nota["fin"] + 2) - nota["on"]
    largo = max(4, min(largo, 6 * 60))
    return largo, int(TAIL_S * 60)


def snes_nota(c, nota, eco):
    """la nota sola en el SNES: el N-SPC toca la canción con todas las voces calladas salvo esa, desde su KON hasta
    el siguiente KON de la voz; devuelve estéreo float a 32 040 Hz desde el cuadro del KON"""
    largo, cola = ventana(nota)
    f0 = nota["on"] + 2                                 # (run_track: el estado 0 es el cuadro 2 de spcrun)
    s = [f"voces 0\n", "f 1\n", f"up {c.song}\n", "f 2\n", f"p 0 {c.track}\n"]
    if not eco:
        s.insert(0, "noecho\n")
    s += [f"f {f0}\n", f"voces {1 << nota['voz']}\n", f"f {nota['on'] + largo + 2}\n", "voces 0\n",
          f"f {nota['on'] + largo + cola + 2}\n"]
    a, _, _ = c.spc.run("".join(s))
    return a[f0 * 534:]


def estado_nota(c, nota):
    """los estados del SPC de esa nota sola (las otras voces calladas), desde su KON: lo que lee convert_track"""
    largo, cola = ventana(nota)
    st = c.st[nota["on"]:nota["on"] + largo + cola].copy()
    if len(st) < largo + cola:
        st = np.concatenate([st, np.zeros((largo + cola - len(st), st.shape[1]), st.dtype)])
    v = st[:, :96].reshape(-1, 8, 12)
    for vo in range(8):
        if vo != nota["voz"]:
            v[:, vo, 5:11] = 0
    v[largo:, nota["voz"], 5:11] = 0                    # (después de la nota: la voz se suelta)
    v[1:, nota["voz"], 9] = 0                           # (un solo KON: el de la nota)
    st[:, :96] = v.reshape(-1, 96)
    return st


def gen_nota(c, nota, ins, reglas=None, patches=None, core=0):
    """la nota sola en la Genesis: convert_track con ese instrumento (y el LFO y la cola del estilo), en los chips de
    Genesis Plus GX; estéreo float a 32 040 Hz desde el cuadro del KON"""
    st = estado_nota(c, nota)
    s = int(st[0, nota["voz"] * 12])
    instrs = {s: copy.copy(ins)}
    rules = None
    if reglas is not None:
        lines = [r for r in reglas if r[0] in ("lfo", "cola")] or [("estilo", {})]
        rules = mksnd.Rules(lines, patches or {})
    vg = mksnd.convert_track(st, instrs, None, len(st), mksnd.MIX, rules=rules)
    a = render_vgm(vg.bytes(), len(st) / 60.0 + 0.1, core)
    return to_fs(a, GEN_RATE)


# ------------------------------------------------------------------------------------------------ las medidas
def _kweight(x, fs):
    """la ponderación K de la BS.1770 (un estante de +4 dB arriba de 1,7 kHz y un pasaaltos de 38 Hz)"""
    from scipy.signal import lfilter
    f0, G, Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    K = np.tan(np.pi * f0 / fs)
    Vh, Vb = 10 ** (G / 20), (10 ** (G / 20)) ** 0.4996667741545416
    a0 = 1 + K / Q + K * K
    b = [(Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0]
    a = [1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0]
    y = lfilter(b, a, x)
    f0, Q = 38.13547087602444, 0.5003270373238773
    K = np.tan(np.pi * f0 / fs)
    a0 = 1 + K / Q + K * K
    return lfilter([1, -2, 1], [1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0], y)


_MEL = {}


def _melbank(nfft, fs, n=40, lo=40.0, hi=12000.0):
    key = (nfft, fs, n)
    if key not in _MEL:
        def mel(f):
            return 2595 * np.log10(1 + f / 700.0)

        def imel(m):
            return 700 * (10 ** (m / 2595.0) - 1)
        pts = imel(np.linspace(mel(lo), mel(hi), n + 2))
        fr = np.fft.rfftfreq(nfft, 1 / fs)
        W = np.zeros((n, len(fr)))
        for i in range(n):
            a, b, cc = pts[i], pts[i + 1], pts[i + 2]
            W[i] = np.clip(np.minimum((fr - a) / (b - a), (cc - fr) / (cc - b)), 0, None)
        _MEL[key] = W
    return _MEL[key]


def _yin(x, fs, fmin, fmax):
    """la altura de un tramo (YIN: diferencia normalizada acumulada); (Hz, aperiodicidad)"""
    tmax = min(int(fs / fmin) + 2, len(x) // 2)
    tmin = max(2, int(fs / fmax))
    if tmax <= tmin + 2:
        return None, 1.0
    w = len(x) - tmax
    if w < 64:
        return None, 1.0
    x0 = x[:w + tmax]
    e = np.cumsum(np.concatenate([[0.0], x0 ** 2]))
    f = np.fft.rfft(x0, 2 * len(x0))
    seg = np.fft.rfft(x0[:w], 2 * len(x0))
    corr = np.fft.irfft(f * np.conj(seg))[:tmax]
    d = e[w] + (e[np.arange(tmax) + w] - e[np.arange(tmax)]) - 2 * corr
    d[0] = 0
    cm = d[1:] * np.arange(1, tmax) / np.maximum(np.cumsum(d[1:]), 1e-12)
    cm = np.concatenate([[1.0], cm])
    below = np.nonzero(cm[tmin:] < 0.2)[0]
    if len(below):
        t = tmin + below[0]
        while t + 1 < tmax and cm[t + 1] < cm[t]:
            t += 1
    else:
        t = tmin + int(np.argmin(cm[tmin:]))
    ap = float(cm[t])
    if 0 < t < tmax - 1:
        a, b, cc = cm[t - 1], cm[t], cm[t + 1]
        den = a - 2 * b + cc
        t = t + (0.5 * (a - cc) / den if den else 0)
    return fs / t, ap


def medidas(x, hz, rel_s=None, fs=FS, rapido=False):
    """las medidas de una nota (x estéreo a fs, desde el KON). hz: la altura que pide el SNES; rel_s: cuándo se suelta
    la nota (segundos desde el KON) o None"""
    m = x.mean(1) if x.ndim == 2 else x
    n = len(m)
    hop = 160                                           # 5 ms
    nf = max(1, n // hop)
    e = np.array([np.mean(m[i * hop:(i + 1) * hop] ** 2) for i in range(nf)]) + 1e-12
    edb = 10 * np.log10(e)
    pk = float(edb.max())
    act = edb > pk - 45
    r = {"pico_db": 20 * np.log10(np.abs(m).max() + 1e-9), "env_db": edb, "pk_env": pk}
    k = _kweight(m, fs)
    ka = np.repeat(act, hop)[:n]
    if len(ka) < n:
        ka = np.concatenate([ka, np.zeros(n - len(ka), bool)])
    r["rms_db"] = 10 * np.log10(np.mean(m[ka] ** 2) + 1e-12) if ka.any() else -120.0
    r["sonoridad"] = 10 * np.log10(np.mean(k[ka] ** 2) + 1e-12) if ka.any() else -120.0
    r["energia"] = 10 * np.log10(np.sum(k ** 2) / fs + 1e-12)
    # la envolvente
    ipk = int(np.argmax(edb))
    a20 = np.nonzero(edb > pk - 20)[0]
    a3 = np.nonzero(edb > pk - 3)[0]
    r["ataque_ms"] = (a3[0] - a20[0]) * 5.0 if len(a20) and len(a3) else 0.0   # (de -20 dB a -3 dB del pico)
    after = edb[ipk:]
    d6 = np.nonzero(after < pk - 6)[0]
    r["caida6_ms"] = d6[0] * 5.0 if len(d6) else len(after) * 5.0
    last = np.nonzero(edb > pk - 30)[0]
    r["duracion_ms"] = (last[-1] + 1) * 5.0 if len(last) else 0.0
    last45 = np.nonzero(edb > pk - 45)[0]
    r["cola_ms"] = (last45[-1] + 1) * 5.0 if len(last45) else 0.0
    rf = int(rel_s * 1000 / 5) if rel_s else None
    if rf and ipk + 10 < rf - 4 <= nf:
        r["sosten_db"] = float(np.median(edb[ipk + 10:rf - 4]) - pk)
    else:
        r["sosten_db"] = float("nan")
    if rf and rf < nf:
        lv = edb[max(0, rf - 2)]
        fall = np.nonzero(edb[rf:] < lv - 30)[0]
        r["suelta_ms"] = fall[0] * 5.0 if len(fall) else (nf - rf) * 5.0
    else:
        r["suelta_ms"] = float("nan")
    # el espectro: bandas mel cada 10 ms (ventana de 1024), el promedio pesado por la energía, el centroide
    nfft, h2 = 1024, 320
    pad = np.concatenate([m, np.zeros(nfft)])
    idx = np.arange(0, max(1, n - nfft // 2), h2)
    win = np.hanning(nfft)
    frames = np.stack([pad[i:i + nfft] * win for i in idx])
    P = np.abs(np.fft.rfft(frames, axis=1)) ** 2 + 1e-9
    W = _melbank(nfft, fs)
    mel = 10 * np.log10(P @ W.T + 1e-9)
    fe = P.sum(1)
    fdb = 10 * np.log10(fe)
    fact = fdb > fdb.max() - 40
    wts = fe * fact
    fr = np.fft.rfftfreq(nfft, 1 / fs)
    ltas = (P * wts[:, None]).sum(0) / max(wts.sum(), 1e-12)
    r["ltas_db"] = 10 * np.log10(ltas + 1e-12)
    r["mel_db"] = 10 * np.log10((ltas @ W.T) + 1e-12)
    r["mel_t"] = mel
    r["mel_act"] = fact
    # (el brillo y los MFCC solo con lo que está a menos de 30 dB del máximo: el YM2612 tiene un piso de ruido de su
    # convertidor de 9 bits a -35/-45 dB que ningún parche cambia, y el SNES el de su interpolación)
    cf = (W * fr).sum(1) / np.maximum(W.sum(1), 1e-12)
    melv = r["mel_db"] - r["mel_db"].max()
    pw = np.where(melv > -30, 10 ** (melv / 10), 0.0)
    r["centroide"] = float((pw * cf).sum() / max(pw.sum(), 1e-12))
    melv = np.maximum(melv, -30)
    from scipy.fft import dct
    r["mfcc"] = dct(melv, type=2, norm="ortho")[1:13]
    # las armónicas (a la altura que pide el SNES) en el espectro promedio de alta resolución
    r["armonicas"] = None
    if hz and hz > 20:
        N = 1 << int(np.ceil(np.log2(max(4096, min(n, 1 << 16)))))
        seg = m[:N] if n >= N else np.concatenate([m, np.zeros(N - n)])
        sp = np.abs(np.fft.rfft(seg * np.hanning(N))) ** 2
        frq = np.fft.rfftfreq(N, 1 / fs)
        hs = []
        for kk in range(1, 13):
            f = kk * hz
            if f > fs / 2 - 500:
                hs.append(-60.0)
                continue
            sel = (frq > f * 0.97) & (frq < f * 1.03)
            hs.append(10 * np.log10(sp[sel].max() + 1e-12) if sel.any() else -60.0)
        hs = np.array(hs)
        r["armonicas"] = np.maximum(hs - hs.max(), -50)
    # el croma de la nota (12 notas, 80-4000 Hz, como sndcmp.chroma): dónde caen sus armónicas. La 3ª armónica es la
    # quinta y la 5ª la tercera: un timbre que las tiene más fuertes que el SNES suena bien solo pero ensucia el acorde
    r["croma"] = croma_espectro(m, fs)
    # la altura y el vibrato: YIN cada 10 ms en lo que suena, ventanas de 60 ms (o más para las notas graves)
    r["f0"], r["vib_cents"], r["vib_hz"], r["trem_db"] = None, 0.0, 0.0, 0.0
    if hz and hz > 20:
        wl = int(max(0.06, 3.0 / hz) * fs)
        fts, aps, ts = [], [], []
        for i in range(ipk, nf, 6 if rapido else 1):   # (rápido: cada 30 ms, sin vibrato: para la búsqueda)
            if not act[i] or edb[i] < pk - 25:
                continue
            a = i * hop
            if a + wl > n:
                break
            f, ap = _yin(m[a:a + wl], fs, hz / 2.3, min(hz * 2.3, fs / 4))
            if f:
                fts.append(f)
                aps.append(ap)
                ts.append(i)
        fts, aps = np.array(fts), np.array(aps)
        good = aps < 0.35
        if good.sum() >= 3:
            ff = fts[good]
            r["f0"] = float(np.median(ff))
            cents = 1200 * np.log2(ff / r["f0"])
            cents = cents[np.abs(cents) < 300]
            if len(cents) >= 80 and not rapido:                         # (el vibrato: la onda de 3 a 9 Hz de la altura, 0,4 s o más)
                c0 = cents - np.polyval(np.polyfit(np.arange(len(cents)), cents, 1), np.arange(len(cents)))
                win = np.hanning(len(c0))
                sp = np.abs(np.fft.rfft(c0 * win)) * 2 / win.sum()
                fq = np.fft.rfftfreq(len(c0), 0.005)
                sel = (fq >= 3) & (fq <= 9)
                if sel.any():
                    j = int(np.argmax(sp[sel]))
                    r["vib_cents"] = float(sp[sel][j])
                    r["vib_hz"] = float(fq[sel][j])
    # el trémolo: lo que el volumen sube y baja en el sostén (dB, sin la tendencia)
    if rf and ipk + 30 < rf:
        sus = edb[ipk + 10:rf]
        t = np.arange(len(sus))
        if len(sus) > 10:
            p = np.polyfit(t, sus, 1)
            r["trem_db"] = float(np.std(sus - np.polyval(p, t)) * np.sqrt(2))
    return r


def croma_espectro(m, fs):
    """el croma de una nota (o de cualquier tramo): el espectro de alta resolución de sus primeros 2 s, cada casilla
    de 80 a 4000 Hz sumada a su nota (12, la del medio a 440 Hz), y normalizado a suma 1"""
    n = len(m)
    N = 1 << int(np.ceil(np.log2(max(4096, min(n, 1 << 16)))))
    seg = m[:N] if n >= N else np.concatenate([m, np.zeros(N - n)])
    sp = np.abs(np.fft.rfft(seg * np.hanning(N))) ** 2
    frq = np.fft.rfftfreq(N, 1 / fs)
    sel = (frq > 80) & (frq < 4000)
    pc = np.round(12 * np.log2(frq[sel] / 440.0)).astype(int) % 12
    c = np.bincount(pc, weights=sp[sel], minlength=12)
    return c / (c.sum() + 1e-12)


def alinear(a, b):
    """el corrimiento de b (en bloques de 5 ms, ±8) que mejor sigue la envolvente de a"""
    ea, eb = np.maximum(a["env_db"] - a["pk_env"], -50), np.maximum(b["env_db"] - b["pk_env"], -50)
    best, bs = 0, None
    for s in range(-8, 9):
        x = ea[max(0, s):]
        y = eb[max(0, -s):]
        k = min(len(x), len(y), 200)
        if k < 4:
            continue
        d = np.mean(np.abs(x[:k] - y[:k]))
        if bs is None or d < bs:
            best, bs = s, d
    return best


def distancias(a0, b, w=None):
    """lo que separa la nota b (Genesis) de la a0 (SNES seca: el timbre); la envolvente, la duración y la cola contra
    w (el SNES con su eco: lo que se oye; la cola de la Genesis hace de eco), o contra a0 si no hay w"""
    d = {}
    a = w if w is not None else a0
    s = alinear(a, b)
    ea = np.maximum(a["env_db"] - a["pk_env"], -50)
    eb = np.maximum(b["env_db"] - b["pk_env"], -50)
    ea, eb = ea[max(0, s):], eb[max(0, -s):]
    k = max(len(ea), len(eb))
    ea = np.concatenate([ea, np.full(k - len(ea), -50.0)])
    eb = np.concatenate([eb, np.full(k - len(eb), -50.0)])
    use = (ea > -45) | (eb > -45)
    d["envolvente_db"] = float(np.mean(np.abs(ea[use] - eb[use]))) if use.any() else 0.0
    d["sonoridad_db"] = b["sonoridad"] - a0["sonoridad"]
    d["energia_db"] = b["energia"] - a0["energia"]
    d["pico_db"] = b["pico_db"] - a0["pico_db"]
    d["ataque_ms"] = b["ataque_ms"] - a["ataque_ms"]
    d["duracion_oct"] = float(np.log2(max(b["duracion_ms"], 5) / max(a["duracion_ms"], 5)))
    d["cola_oct"] = float(np.log2(max(b["cola_ms"], 5) / max(a["cola_ms"], 5)))
    a = a0
    # el espectro (bandas mel, cada uno contra su máximo, con piso de -30 dB)
    ma, mb = np.maximum(a["mel_db"] - a["mel_db"].max(), -30), np.maximum(b["mel_db"] - b["mel_db"].max(), -30)
    sel = (ma > -30) | (mb > -30)
    d["espectro_db"] = float(np.sqrt(np.mean((ma[sel] - mb[sel]) ** 2))) if sel.any() else 0.0
    d["brillo_oct"] = float(np.log2(max(b["centroide"], 1) / max(a["centroide"], 1)))
    d["mfcc"] = float(np.linalg.norm(a["mfcc"] - b["mfcc"]) / np.sqrt(len(a["mfcc"])))
    # las bandas en el tiempo (cada 10 ms, cada una contra su pico; la Genesis alineada)
    s10 = int(round(s / 2))
    A, B = a["mel_t"], b["mel_t"]
    A, B = A[max(0, s10):], B[max(0, -s10):]
    k = min(len(A), len(B))
    if k:
        A = np.maximum(A[:k] - A.max(), -40)
        B = np.maximum(B[:k] - B.max(), -40)
        u = (A.max(1) > -30) | (B.max(1) > -30)
        d["tiempo_db"] = float(np.mean(np.sqrt(np.mean((A[u] - B[u]) ** 2, axis=1)))) if u.any() else 0.0
    else:
        d["tiempo_db"] = 0.0
    if a["armonicas"] is not None and b["armonicas"] is not None:
        d["armonicas_db"] = float(np.sqrt(np.mean((np.maximum(a["armonicas"][:8], -40) -
                                                    np.maximum(b["armonicas"][:8], -40)) ** 2)))
    else:
        d["armonicas_db"] = 0.0
    if a["f0"] and b["f0"]:
        c = 1200 * np.log2(b["f0"] / a["f0"])
        d["afinacion_cents"] = float(c)
    else:
        d["afinacion_cents"] = 0.0
    d["vibrato_cents"] = b["vib_cents"] - a["vib_cents"]
    # el croma de la nota: la distancia de variación total (0 igual, 1 nada en común)
    d["croma_nota"] = float(0.5 * np.abs(a["croma"] - b["croma"]).sum()) if "croma" in a and "croma" in b else 0.0
    d["tremolo_db"] = b["trem_db"] - a["trem_db"]
    return d


# cuánto pesa cada diferencia (la unidad: lo que "se nota claro") y si es timbre (lo que el carácter Sega puede
# cambiar a propósito) o un defecto (volumen, altura, envolvente, duración: siempre como el SNES)
PESOS = {
    "envolvente_db": (6.0, 1.0, "defecto"),
    "duracion_oct": (0.5, 0.8, "defecto"),
    "cola_oct": (1.0, 0.3, "defecto"),
    "afinacion_cents": (25.0, 1.5, "defecto"),
    "vibrato_cents": (15.0, 0.3, "defecto"),
    "tremolo_db": (3.0, 0.2, "defecto"),
    "espectro_db": (6.0, 1.0, "timbre"),
    "tiempo_db": (8.0, 0.8, "timbre"),
    "brillo_oct": (0.5, 0.8, "timbre"),
    "mfcc": (4.0, 0.5, "timbre"),
    "armonicas_db": (10.0, 0.5, "timbre"),
    # (la armonía es un defecto, no el carácter: el estilo B también tiene que dejar los acordes como en el SNES)
    "croma_nota": (0.15, 0.8, "defecto"),
}
PESO_SONORIDAD = (3.0, 1.0)                            # la sonoridad contra la de la mezcla (ver equilibrio)


def costo(dists, lam=0.0, dists_b=None, off=0.0):
    """la distancia total de un instrumento (promedio de sus notas). lam: cuánto del timbre se mide contra el del
    estilo B en vez del SNES (0 fiel, 1 todo B); off: la sonoridad que se espera (la diferencia de la mezcla)"""
    tot = 0.0
    for i, d in enumerate(dists):
        t = 0.0
        for k, (u, w, kind) in PESOS.items():
            v = abs(d.get(k, 0.0))
            if k == "afinacion_cents" and v > 600:
                v = 600 + (v - 600) * 0.2           # (una octava: muy mal, pero no infinito)
            x = (v / u) ** 2
            if kind == "timbre" and dists_b is not None and lam > 0:
                vb = abs(dists_b[i].get(k, 0.0))
                x = (1 - lam) * x + lam * (vb / u) ** 2
            t += w * min(x, 9.0)
        if off is not None:
            u, w = PESO_SONORIDAD
            t += w * min(((d["sonoridad_db"] - off) / u) ** 2, 9.0)
        tot += t
    return tot / max(1, len(dists))


def nota100(c):
    """de la distancia a la nota de 0 a 100 (100 igual; 50 cuando la suma pesada de las diferencias, cada una en
    unidades de "se nota claro" y al cuadrado, es 6: por ejemplo, seis cosas que se notan apenas)"""
    return float(100.0 * np.exp(-c * np.log(2) / 6.0))


# ------------------------------------------------------------------------------------------------ los instrumentos
def tablas(estilo="b", variante="b"):
    """(tabla, parches, reglas) de un estilo con una variante (como mksnd.py)"""
    table = mksnd.read_instr_table(HERE / "instrumentos.txt")
    if not estilo:
        return table, None, {}
    tab, pat = mksnd.read_style(estilo)
    st = dict(table)
    st.update(tab)
    if variante and variante != "b":
        st = mksnd.apply_variant(st, estilo, variante)
    return st, pat, mksnd.read_rules(estilo)


def instrumento(c, srcn, tab, pat):
    return mksnd.make_instr(c.ram, c.song, srcn, tab, pat)


def melodico(ins):
    """los instrumentos que se comparan y se ajustan: FM y PSG con altura. La percusión (tipo=bateria, ruido) no: ya
    está aprobada golpe por golpe (docs/55, "La percusión del estilo B, segunda vuelta")"""
    return ins.kind in ("fm", "psg")


def hz_de(ins, pitch):
    return (ins.f0 or 0) * pitch / 4096.0 * 2.0 ** ins.oct


# ------------------------------------------------------------------------------------------------ medir
class Caso:
    """un instrumento en una canción: sus notas, las del SNES grabadas y medidas"""

    def __init__(self, c, srcn, tab, pat, reglas):
        self.c, self.srcn = c, srcn
        self.ins = instrumento(c, srcn, tab, pat)
        self.reglas = reglas.get((c.song, c.track))
        self.pat = pat
        self.notas = elegir(c.notas(srcn))
        self.snes, self.snes_eco, self.m_snes, self.m_eco = [], [], [], []
        for nt in self.notas:
            a = snes_nota(c, nt, eco=False)
            w = snes_nota(c, nt, eco=True)
            self.snes.append(a)
            self.snes_eco.append(w)
            rel = (nt["rel"] - nt["on"]) / 60.0 if nt["rel"] else None
            self.m_snes.append(medidas(a, hz_de(self.ins, nt["pitch"]), rel))
            self.m_eco.append(medidas(w, None, rel))

    def genesis(self, ins=None, core=0):
        ins = ins or self.ins
        out = []
        for nt in self.notas:
            out.append(gen_nota(self.c, nt, ins, self.reglas, self.pat, core))
        return out

    def medir(self, audios, ins=None, rapido=False):
        ins = ins or self.ins
        ms = []
        for nt, a in zip(self.notas, audios):
            rel = (nt["rel"] - nt["on"]) / 60.0 if nt["rel"] else None
            ms.append(medidas(a, hz_de(ins, nt["pitch"]), rel, rapido=rapido))
        return ms


def resumen(m_snes, m_gen, m_eco=None):
    """las diferencias de un instrumento: el promedio de sus notas (la afinación y la sonoridad, la mediana)"""
    ds = [distancias(a, b, w) for a, b, w in zip(m_snes, m_gen, m_eco or [None] * len(m_snes))]
    out = {}
    for k in ds[0]:
        v = np.array([d[k] for d in ds])
        out[k] = float(np.median(v)) if k in ("afinacion_cents", "sonoridad_db", "energia_db", "pico_db") else \
            float(np.mean(np.abs(v)) * np.sign(np.mean(v)) if np.mean(v) else 0.0)
    return ds, out


def guardar_audio(path, x, r=FS):
    y = np.clip(np.round(x), -32767, 32767).astype("<i2")
    wv = path.with_suffix(".wav")
    with wave.open(str(wv), "wb") as w:
        w.setnchannels(2 if y.ndim == 2 else 1)
        w.setsampwidth(2)
        w.setframerate(r)
        w.writeframes(y.tobytes())
    mp3 = path.with_suffix(".mp3")
    if subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wv), "-b:a", "192k", str(mp3)]).returncode == 0:
        wv.unlink()
        return mp3
    return wv


def audios_instrumento(carpeta, nombre, snes, gens, ganancia_gen):
    """las notas del SNES y de la Genesis seguidas (SNES, Genesis, SNES, Genesis...) y a la vez (SNES a la izquierda,
    Genesis a la derecha). ganancia_gen: lo que la mezcla de la Genesis suena de más contra el SNES (se le quita, así
    la diferencia que queda es la del instrumento)"""
    sil = np.zeros((int(0.25 * FS), 2))
    seq, lr = [], []
    g = 10 ** (-ganancia_gen / 20)
    for a, b in zip(snes, gens):
        b = b * g
        k = max(len(a), len(b))
        a2 = np.concatenate([a, np.zeros((k - len(a), 2))])
        b2 = np.concatenate([b, np.zeros((k - len(b), 2))])
        seq += [a2, sil, b2, sil, sil]
        lr += [np.stack([a2.mean(1), b2.mean(1)], 1), sil]
    top = max(np.abs(np.concatenate(seq)).max(), 1.0)
    k = 0.9 * 32767 / top if top > 32767 * 0.9 else 1.0
    f1 = guardar_audio(carpeta / f"{nombre}_1_snes_luego_genesis", np.concatenate(seq) * k)
    f2 = guardar_audio(carpeta / f"{nombre}_2_snes_izq_genesis_der", np.concatenate(lr) * k)
    return f1, f2


def audios_antes_despues(carpeta, nombre, snes, antes, despues, g_antes, g_despues):
    """cada nota en el SNES, con el sonido de antes y con el de después, una tras otra (SNES, antes, después...), y a la
    vez (SNES a la izquierda, después a la derecha); como audios_instrumento"""
    sil = np.zeros((int(0.25 * FS), 2))
    seq, lr = [], []
    for a, b, c in zip(snes, antes, despues):
        b, c = b * 10 ** (-g_antes / 20), c * 10 ** (-g_despues / 20)
        k = max(len(a), len(b), len(c))
        a2, b2, c2 = (np.concatenate([x, np.zeros((k - len(x), 2))]) for x in (a, b, c))
        seq += [a2, sil, b2, sil, c2, sil, sil]
        lr += [np.stack([a2.mean(1), c2.mean(1)], 1), sil]
    top = max(np.abs(np.concatenate(seq)).max(), 1.0)
    k = 0.9 * 32767 / top if top > 32767 * 0.9 else 1.0
    f1 = guardar_audio(carpeta / f"{nombre}_1_snes_antes_despues", np.concatenate(seq) * k)
    f2 = guardar_audio(carpeta / f"{nombre}_2_snes_izq_despues_der", np.concatenate(lr) * k)
    return f1, f2


def escuchar(rom, canciones, filtro, antes, despues, carpeta, spc=None, nombres=("antes", "despues")):
    """los instrumentos de filtro: audios SNES / antes / después y la tabla de las medidas (con la armonía de la
    canción entera, en la elección de hoy) de cada uno"""
    carpeta.mkdir(parents=True, exist_ok=True)
    fa, _ = medir_todo(rom, canciones, antes, spc=spc, filtro=filtro, armonia="eleccion")
    fd, _ = medir_todo(rom, canciones, despues, spc=spc, filtro=filtro, armonia="eleccion")
    da = {(f["song"], f["track"], f["srcn"]): f for f in fa}
    L = []
    for f in fd:
        k = (f["song"], f["track"], f["srcn"])
        a = da[k]
        nom = f"{f['song']:02X}_{f['track']}_{f['srcn']:02d}_{f['cancion']}"
        audios_antes_despues(carpeta, nom, f["caso"].snes, a["gens"], f["gens"], a["off"], f["off"])
        L.append((a, f))
    txt = [f"# {nombres[0]} -> {nombres[1]} (timbres.py --escuchar): nota 0-100 con la armonía; son: dB contra la mezcla;",
           "# env dB; dur y brillo en octavas; afin cents; crN croma de la nota sola (0 igual); crC croma de la canción",
           "# en los tramos del instrumento (1 igual); envC envolvente de la canción entera (correlación con el SNES)"]
    for a, f in L:
        txt.append(f"{f['song']:02X}/{f['track']} {f['srcn']:2d} {f['cancion']}")
        for nm, x in ((nombres[0], a), (nombres[1], f)):
            r = x["res"]
            cr = x["croma"][0]
            txt.append(f"   {nm:8s} nota {x['nota']:5.1f}  son {r['sonoridad_db'] - x['off']:+5.1f}  env "
                       f"{r['envolvente_db']:4.1f}  dur {r['duracion_oct']:+5.2f}  cola {r['cola_oct']:+5.2f}  esp "
                       f"{r['espectro_db']:4.1f}  brillo {r['brillo_oct']:+5.2f}  arm {r['armonicas_db']:4.1f}  afin "
                       f"{r['afinacion_cents']:+4.0f}  ataque {r['ataque_ms']:+4.0f}ms  crN {r['croma_nota']:.2f}  crC "
                       + (f"{cr:.3f}" if cr is not None else "-") +
                       (f"  envC {x['croma'][2]:.3f}" if len(x["croma"]) > 2 and x["croma"][2] is not None else ""))
    (carpeta / "medidas_instrumentos.txt").write_text("\n".join(txt) + "\n")
    return "\n".join(txt) + "\n"


def canciones_de(arg, rom):
    if arg in (None, "piloto"):
        return list(PILOTO)
    if arg == "todas":
        return [(s, t) for s, t, tipo, _ in mksnd.read_music(HERE / "musica.txt") if tipo == "xgm2" and t >= 5]
    return [(int(a, 16), int(b)) for a, b in (x.split("/") for x in arg.split(","))]


def equilibrio(filas):
    """lo que la mezcla de la Genesis suena de más (o de menos) contra el SNES en cada canción: la mediana de la
    sonoridad de todas las notas, pesada por su energía en el SNES (así un instrumento que suena poco no la mueve)"""
    out = {}
    for key in {(f["song"], f["track"]) for f in filas}:
        v, w = [], []
        for f in filas:
            if (f["song"], f["track"]) != key:
                continue
            for d, m in zip(f["ds"], f["m_snes"]):
                v.append(d["sonoridad_db"])
                w.append(10 ** (m["energia"] / 10))
        if v:
            o = np.argsort(v)
            cw = np.cumsum(np.array(w)[o])
            out[key] = float(np.array(v)[o][np.searchsorted(cw, cw[-1] / 2)])
    return out


_ARMONIAS = {}


def armonia_de(rom, song, track, srcn, contexto, spc):
    key = (song, track, srcn, contexto)
    if key not in _ARMONIAS:
        _ARMONIAS[key] = Armonia(rom, song, track, srcn, variante=contexto, spc=spc)
    return _ARMONIAS[key]


def medir_todo(rom, canciones, variante="b", audio=None, estilo="b", spc=None, filtro=None, armonia=None):
    """armonia: la variante del resto de la canción ("eleccion": la de hoy) para medir también el croma de la canción
    entera con cada instrumento (Armonia) y sumarlo al costo; None, solo la nota sola"""
    tab, pat, reglas = tablas(estilo, variante)
    filas = []
    for song, track in canciones:
        c = Cancion(rom, song, track, spc)
        styled = (song, track) in reglas
        T, P = (tab, pat) if styled else (mksnd.read_instr_table(HERE / "instrumentos.txt"), None)
        for s in c.used:
            if filtro and (song, s) not in filtro:
                continue
            ins = instrumento(c, s, T, P)
            if not melodico(ins):
                continue
            caso = Caso(c, s, T, P, reglas if styled else {})
            if not caso.notas:
                continue
            gens = caso.genesis()
            mg = caso.medir(gens)
            ds, res = resumen(caso.m_snes, mg, caso.m_eco)
            filas.append(dict(song=song, track=track, srcn=s, cancion=c.nombre(), ins=ins, caso=caso, gens=gens,
                              m_snes=caso.m_snes, m_gen=mg, ds=ds, res=res,
                              parche=(T.get((song, s)) or {}).get("usa", ins.kind)))
            log(f"  {song:02X}/{track} {s:2d} {filas[-1]['parche']:12s} {len(caso.notas)} notas")
    eq = equilibrio(filas)
    for f in filas:
        f["off"] = eq[(f["song"], f["track"])]
        f["costo"] = costo(f["ds"], off=f["off"])
        f["croma"] = (None, None, None)
        if armonia and f["ins"].kind == "fm":
            A = armonia_de(rom, f["song"], f["track"], f["srcn"], armonia, spc)
            if A.ok:
                f["croma"] = A.medir(f["ins"], con_env=True)
                f["costo"] += costo_armonia(f["croma"][0], A.r_hoy, f["croma"][2], A.e_hoy)
        f["nota"] = nota100(f["costo"])
    if audio:
        audio.mkdir(parents=True, exist_ok=True)
        for f in filas:
            nom = f"{f['song']:02X}_{f['srcn']:02d}_{f['cancion']}_{variante}"
            audios_instrumento(audio, nom, f["caso"].snes, f["gens"], f["off"])
    return filas, eq


# ------------------------------------------------------------------------------------------------ la mezcla
def st_solo(st, srcns):
    """los estados del SPC con solo las voces que tocan esas muestras (las demás calladas en ese cuadro), como la
    orden "solo" de spcrun: las voces de mentira de los arreglos (eco, doblado) salen de estas y también callan"""
    st = st.copy()
    v = st[:, :96].reshape(-1, 8, 12)
    keep = np.isin(v[:, :, 0], list(srcns))
    for k in range(5, 11):
        v[:, :, k] = np.where(keep, v[:, :, k], 0)
    st[:, :96] = v.reshape(-1, 96)
    return st


def mezcla(rom, song, track, estilo="b", variante="b", secs=60.0, spc=None, solo=None, tabla=None, snes_cache=None):
    """cuánto suena cada muestra dentro de la mezcla, en el SNES (con su eco) y en la Genesis (con los arreglos, la
    batería PCM y la cola): sonoridad K de la muestra sola contra la de la canción entera, en dB. Devuelve
    {srcn: (snes, genesis)} y las sonoridades de la canción entera (snes, genesis)"""
    c = Cancion(rom, song, track, spc)
    tab, pat, reglas = tablas(estilo, variante)
    if tabla is not None:
        tab = tabla
    styled = (song, track) in reglas
    if not styled:
        tab, pat = mksnd.read_instr_table(HERE / "instrumentos.txt"), None
    frames = min(c.end, int(secs * 60))
    import bateria

    def gen(srcns):
        instrs = {s: mksnd.make_instr(c.ram, song, s, tab, pat) for s in c.used}
        if styled:
            mksnd.apply_track_level(instrs, track)
        st = c.st[:frames] if srcns is None else st_solo(c.st[:frames], srcns)
        if styled:
            want = {m for ins in instrs.values() if ins.kind == "bateria" for _, m in ins.golpes} | \
                {ins.pcm for ins in instrs.values() if ins.kind == "bateria" and ins.pcm}
            drums = {k: b for k, b in bateria.kit(estilo).items() if k in want} or None
            vg = mksnd.convert_track(st, instrs, None, frames, mksnd.MIX, rules=mksnd.Rules(reglas[(song, track)], pat),
                                     drums=drums)
        else:
            vg = mksnd.convert_track(st, instrs, None, frames, mksnd.MIX)
        return to_fs(render_vgm(vg.bytes(), frames / 60.0 + 0.5, pcm=True), GEN_RATE)[:int(frames / 60 * FS)]

    def snes(srcns):
        so = f"solo {','.join(str(x) for x in srcns)}\n" if srcns else ""
        a, _, _ = c.spc.run(f"{so}f 1\nup {song}\nf 2\np 0 {track}\nf {frames + 2}\n")
        return a[2 * 534:][:int(frames / 60 * FS)]

    def son(x):
        k = _kweight(x.mean(1), FS)
        return 10 * np.log10(np.mean(k ** 2) + 1e-12)
    sc = snes_cache if snes_cache is not None else {}
    if (song, track, None) not in sc:
        sc[(song, track, None)] = son(snes(None))
    full_s, full_g = sc[(song, track, None)], son(gen(None))
    out = {}
    for s in (c.used if solo is None else solo):
        if (song, track, s) not in sc:
            sc[(song, track, s)] = son(snes([s]))
        out[s] = (sc[(song, track, s)] - full_s, son(gen([s])) - full_g)
    return out, (full_s, full_g), c


def _equilibrar_job(args):
    rom, song, track, variante, objetivo, umbral_perc = args[:6]
    solo = args[6] if len(args) > 6 else None
    import shutil
    try:
        return (song, track), equilibrar_cancion(rom, song, track, variante, objetivo, umbral_perc, solo=solo)
    finally:
        shutil.rmtree(WORK / f"spc_eq{os.getpid()}", ignore_errors=True)   # (las grabaciones: ocupan mucho)


def equilibrar_cancion(rom, song, track, variante, objetivo, umbral_perc=2.0, vueltas=4, solo=None):
    """el nivel de cada instrumento en esta canción (nivelN de las variantes) para que cada uno suene dentro de la
    mezcla como en el SNES, y la canción entera tan fuerte contra el SNES como `objetivo` dB (el mismo en todas: así
    las canciones quedan entre sí como en el SNES). La percusión (aprobada) solo se toca si se aleja más de
    umbral_perc dB (la nave del modo 7: el estruendo de 2D 25). Devuelve {srcn: dB}"""
    spc = mksnd.Spc(rom, WORK / f"spc_eq{os.getpid()}")
    tab0, pat, reglas = tablas("b", variante)
    # (desde cero; con solo={srcn...}, solo esos: los demás quedan con el nivel que tienen)
    tab0 = {k: {a: b for a, b in v.items() if a != f"nivel{track}" or (solo and k[1] not in solo)}
            for k, v in tab0.items()}
    niv, perc_ok, sc, best = {}, set(), {}, None
    for it in range(vueltas):
        tab = {k: dict(v) for k, v in tab0.items()}
        for s_, d in niv.items():
            line = tab.setdefault((song, s_), {})
            line[f"nivel{track}"] = str(float(line.get(f"nivel{track}", 0)) + d)
        m, (fs_, fg), c = mezcla(rom, song, track, "b", variante, spc=spc, tabla=tab, snes_cache=sc)
        shift = {}
        for s_, (a, b) in m.items():
            ins = mksnd.make_instr(c.ram, song, s_, tab0, pat)
            if ins.kind == "no" or a < -45 or b < -60 or (solo and s_ not in solo):
                continue
            if not melodico(ins):
                if it == 0 and abs(a - b) >= umbral_perc:
                    perc_ok.add(s_)
                if s_ not in perc_ok:
                    continue                            # (la percusión aprobada, si está cerca)
            shift[s_] = a - b
        # lo que la canción entera cambia con esos corrimientos (cada muestra pesa por lo que suena)
        tot0 = sum(10 ** (b / 10) for _, b in m.values())
        tot1 = sum(10 ** ((b + shift.get(s_, 0.0)) / 10) for s_, (_, b) in m.items())
        g = objetivo - (fg - fs_) - 10 * np.log10(max(tot1, 1e-12) / max(tot0, 1e-12))
        if solo:
            g = 0.0                                     # (la canción queda como está: solo se mueven esos)
        err = max([abs(v) for v in shift.values()] + [abs(g)])
        if best is None or err < best[0]:
            best = (err, dict(niv))                     # (lo medido: los niveles de esta vuelta)
        log(f"  {song:02X}/{track} {variante} vuelta {it + 1}: canción {fg - fs_:+.1f} dB contra el SNES; dentro de la "
            f"mezcla " + ", ".join(f"{k}:{v:+.1f}" for k, v in sorted(shift.items())))
        if err < 0.4:
            break
        for s_ in c.used:
            if mksnd.make_instr(c.ram, song, s_, tab0, pat).kind != "no" and (not solo or s_ in solo):
                niv[s_] = niv.get(s_, 0.0) + shift.get(s_, 0.0) + g
    else:
        niv = best[1]                                   # (no se llegó: los niveles de la mejor vuelta medida)
    return {k: round(v * 2) / 2 for k, v in niv.items()}


def nivel_cancion(rom, song, track, variante, objetivo, spc=None):
    """la canción entera al `objetivo` dB contra el SNES (sonoridad K), moviendo igual el nivel de todos sus
    instrumentos (también la percusión: su nivel va con la canción); dentro de la mezcla todo queda como estaba.
    Devuelve {srcn: nivel nuevo}"""
    tab, pat, _ = tablas("b", variante)
    m, (fs_, fg), c = mezcla(rom, song, track, "b", variante, spc=spc, solo=[])
    g = round((objetivo - (fg - fs_)) * 2) / 2
    out = {}
    for s_ in c.used:
        if mksnd.make_instr(c.ram, song, s_, tab, pat).kind == "no":
            continue
        out[s_] = float(tab.get((song, s_), {}).get(f"nivel{track}", 0)) + g
    log(f"  {song:02X}/{track} {variante}: la canción {fg - fs_:+.1f} dB contra el SNES; todos {g:+.1f} dB")
    return out


def escribir_niveles(path, niveles, variante):
    """agrega nivelN=dB a las líneas de una variante (y líneas nuevas con solo el nivel para los instrumentos que no
    tienen variante de timbre: la percusión)"""
    lines = path.read_text().splitlines() if path.exists() else []
    idx = {}
    for i, line in enumerate(lines):
        p = line.split("#")[0].split()
        if len(p) >= 3:
            idx[(int(p[0], 0), int(p[1], 0), p[2])] = i
    for (song, track), nv in niveles.items():
        for s_, d in nv.items():
            key = (song, s_, variante)
            if key not in idx:
                lines.append(f"0x{song:02X} {s_} {variante}")
                idx[key] = len(lines) - 1
            line = lines[idx[key]]
            body, _, com = line.partition("#")
            toks = [t for t in body.split() if not t.startswith(f"nivel{track}=")]
            if abs(d) >= 0.5:
                toks.append(f"nivel{track}={d:+.1f}")
            lines[idx[key]] = " ".join(toks) + (f"   #{com}" if com else "")
    head = [l for l in lines if l.startswith("#")]
    body = sorted((l for l in lines if l.strip() and not l.startswith("#")),
                  key=lambda l: (int(l.split()[0], 0), int(l.split()[1]), l.split()[2]))
    path.write_text("\n".join(head + body) + "\n")


def tabla_texto(filas, titulo):
    fs_ = sorted(filas, key=lambda f: f["nota"])
    out = [f"# {titulo}", "# de peor a mejor. nota: parecido de 0 a 100 (ver docs/55, \"Timbres\"); son: la sonoridad del",
           "# instrumento contra la de su mezcla (dB; 0 = como en el SNES); env: diferencia de la envolvente (dB);",
           "# esp: del espectro (dB); brillo: centroide de la Genesis contra el del SNES (octavas); afin: cents; dur:",
           "# duración (octavas, + más larga); cola: con el eco del SNES (octavas); vib: vibrato de más (cents);",
           "# crN: croma de la nota sola (variación total, 0 igual); crC: croma de la canción entera en los tramos del",
           "# instrumento (correlación con el SNES, 1 igual; - sin medir)",
           f"{'canción':24s} {'CONJ':4s} {'mues':4s} {'instrumento':14s} {'nota':>5s} {'son':>6s} {'env':>5s} "
           f"{'esp':>5s} {'brillo':>6s} {'afin':>6s} {'dur':>5s} {'cola':>5s} {'vib':>5s} {'ataque':>7s} {'crN':>5s} "
           f"{'crC':>5s}"]
    for f in fs_:
        r = f["res"]
        cr = (f.get("croma") or (None, None))[0]
        out.append(f"{f['cancion']:24s} {f['song']:02X}   {f['srcn']:4d} {str(f['parche'])[:14]:14s} {f['nota']:5.1f} "
                   f"{r['sonoridad_db'] - f['off']:+6.1f} {r['envolvente_db']:5.1f} {r['espectro_db']:5.1f} "
                   f"{r['brillo_oct']:+6.2f} {r['afinacion_cents']:+6.0f} {r['duracion_oct']:+5.2f} "
                   f"{r['cola_oct']:+5.2f} {r['vibrato_cents']:+5.1f} {r['ataque_ms']:+6.0f}ms "
                   f"{r.get('croma_nota', 0):5.2f} " + (f"{cr:5.2f}" if cr is not None else "    -"))
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------ la armonía
def croma_rapido(x, fs=FS, step=0.1, win=0.4):
    """sndcmp.chroma (12 notas cada 0,1 s, ventanas de 0,4 s, 80-4000 Hz), por tandas con numpy"""
    n, hop = int(fs * win), int(fs * step)
    if len(x) <= n:
        return np.zeros((0, 12))
    fr = np.fft.rfftfreq(n, 1 / fs)
    sel = (fr > 80) & (fr < 4000)
    pc = np.round(12 * np.log2(fr[sel] / 440.0)).astype(int) % 12
    M = np.zeros((sel.sum(), 12))
    M[np.arange(sel.sum()), pc] = 1.0
    w = np.hanning(n).astype(np.float32)
    starts = np.arange(0, len(x) - n, hop)
    out = []
    x = np.asarray(x, dtype=np.float32)
    for i in range(0, len(starts), 64):
        idx = starts[i:i + 64, None] + np.arange(n)[None, :]
        sp = np.abs(np.fft.rfft(x[idx] * w, axis=1)[:, sel]) ** 2
        c = sp @ M
        out.append(c / (c.sum(1, keepdims=True) + 1e-9))
    return np.concatenate(out)


def env_rapido(x, fs=FS):
    """el volumen (RMS) cada 0,1 s (estilos.env10)"""
    h = int(fs * 0.1)
    k = len(x) // h
    return np.sqrt(np.mean(np.asarray(x[:k * h], np.float64).reshape(k, h) ** 2, axis=1) + 1e-9)


def corr_filas(a, b):
    """la correlación de cada fila de a con la de b (las filas sin variación quedan fuera: NaN)"""
    a = a - a.mean(1, keepdims=True)
    b = b - b.mean(1, keepdims=True)
    den = np.sqrt((a * a).sum(1) * (b * b).sum(1))
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 0, (a * b).sum(1) / den, np.nan)


class Armonia:
    """el instrumento dentro de su canción: el croma (sndcmp.chroma) de la canción entera de la Genesis, con el
    resto de los instrumentos como en la elección de hoy (y sus niveles) y este con el parche que se prueba, contra el
    del SNES, en los tramos en que suena este instrumento. Así la búsqueda ve lo que la nota sola no ve: un timbre con
    armónicas que caen en otra nota del acorde, o una cola que se monta sobre el acorde siguiente.
    El resto de la canción se toca una vez; en cada prueba solo se toca este instrumento (las voces que lo usan, con
    los arreglos) y se suma, con la sonoridad que tiene con el parche de hoy (después vol= y nivelN= lo dejan así)."""

    def __init__(self, rom, song, track, srcn, variante="eleccion", elec=None, spc=None, secs=75.0):
        import bateria
        c = Cancion(rom, song, track, spc)
        self.song, self.track, self.srcn = song, track, srcn
        V = c.V
        act = ((V["srcn"] == srcn) & (V["env"] > 0)).any(1)
        idx = np.nonzero(act[:c.end])[0]
        self.ok = len(idx) > 30
        if not self.ok:
            return
        self.f0 = max(0, int(idx[0]) - 30)
        self.f1 = min(c.end, self.f0 + int(secs * 60))
        a, _, _ = c.spc.run(f"f 1\nup {song}\nf 2\np 0 {track}\nf {self.f1 + 2}\n")
        a = a[(self.f0 + 2) * 534:][:int((self.f1 - self.f0) / 60 * FS)]
        self.ca = croma_rapido(a.mean(1))
        self.ea = env_rapido(a.mean(1))
        # la tabla: los instrumentos con esa variante (la elección de hoy y sus niveles: "eleccion"); elec
        # {srcn: variante} cambia la de algunos (con los niveles de la variante de la tabla)
        te, pat, reglas = tablas("b", variante)
        full = dict(te)
        for s_, v in (elec or {}).items():
            t, _, _ = tablas("b", v)
            line = {k: x for k, x in t.get((song, s_), {}).items() if not k.startswith("nivel")}
            line.update({k: x for k, x in te.get((song, s_), {}).items() if k.startswith("nivel")})
            full[(song, s_)] = line
        self.instrs = {s_: mksnd.make_instr(c.ram, song, s_, full, pat) for s_ in c.used}
        mksnd.apply_track_level(self.instrs, track)
        self.base = self.instrs[srcn]
        self.rules = mksnd.Rules(reglas[(song, track)], pat) if (song, track) in reglas else None
        want = {m for i in self.instrs.values() if i.kind == "bateria" for _, m in i.golpes} | \
            {i.pcm for i in self.instrs.values() if i.kind == "bateria" and i.pcm}
        self.drums = {k: b for k, b in bateria.kit("b").items() if k in want} or None
        self.st = c.st[self.f0:self.f1]
        otros = [s_ for s_ in c.used if s_ != srcn]
        self.resto = self._tocar(st_solo(self.st, otros), self.instrs, pcm=True) if otros else \
            np.zeros(int((self.f1 - self.f0) / 60 * FS), np.float32)
        self.st_este = st_solo(self.st, [srcn])
        solo = self._tocar(self.st_este, self.instrs)
        self.son_base = self._son(solo)
        # los tramos en que suena (el cuadro del medio de cada ventana del croma) y el corrimiento de la Genesis
        a2 = act[self.f0:self.f1]
        mid = np.arange(len(self.ca)) * 6 + 12
        self.mask = a2[np.minimum(mid, len(a2) - 1)]
        cg = croma_rapido(self.resto + solo)
        best = (-2.0, 0)
        for lag in range(-3, 4):
            r = self._r(cg, lag, None)
            if r > best[0]:
                best = (r, lag)
        self.lag = best[1]
        self.r_hoy = self._r(cg, self.lag, self.mask)
        self.r_cancion_hoy = best[0]
        # (la envolvente de referencia: con el parche del estilo B aprobado, el que no puede empeorar)
        tb, pb, _ = tablas("b", "b")
        self.e_hoy = self.medir(mksnd.make_instr(c.ram, song, srcn, tb, pb), con_env=True)[2]

    def _tocar(self, st, instrs, pcm=False):
        n = len(st)
        vg = mksnd.convert_track(st, instrs, None, n, mksnd.MIX, rules=self.rules, drums=self.drums if pcm else None)
        return to_fs(render_vgm(vg.bytes(), n / 60 + 0.5, pcm=pcm), GEN_RATE)[:int(n / 60 * FS)].mean(1) \
            .astype(np.float32)

    @staticmethod
    def _son(x):
        k = _kweight(np.asarray(x, np.float64), FS)
        return 10 * np.log10(np.mean(k ** 2) + 1e-12)

    def _r(self, cg, lag, mask):
        n = min(len(self.ca), len(cg))
        x, y = self.ca[max(0, lag):n], cg[max(0, -lag):n]
        k = min(len(x), len(y))
        r = corr_filas(x[:k], y[:k])
        if mask is not None:
            m = mask[max(0, lag):][:k]
            r = r[m[:len(r)]]
        r = r[~np.isnan(r)]
        return float(np.mean(r)) if len(r) else -1.0

    def _e(self, g):
        """la envolvente de la canción (log RMS cada 0,1 s, como estilos.py) contra la del SNES: correlación"""
        eg = env_rapido(g)
        n = min(len(self.ea), len(eg))
        best = -1.0
        for lag in range(-3, 4):
            x, y = self.ea[max(0, lag):n], eg[max(0, -lag):n]
            k = min(len(x), len(y))
            if k > 10:
                best = max(best, float(np.corrcoef(np.log(x[:k] + 1), np.log(y[:k] + 1))[0, 1]))
        return best

    def medir(self, ins, con_env=False):
        """(la correlación del croma en los tramos de este instrumento, la de la canción entera) con este parche; con
        con_env, además la de la envolvente de la canción (log RMS cada 0,1 s)"""
        if not self.ok:
            return (None, None, None) if con_env else (None, None)
        instrs = dict(self.instrs)
        ins = copy.copy(ins)
        ins.nivel = getattr(self.base, "nivel", {})
        ins.vol = self.base.vol                         # (la sonoridad: la de hoy, abajo)
        instrs[self.srcn] = ins
        solo = self._tocar(self.st_este, instrs)
        g = 10 ** ((self.son_base - self._son(solo)) / 20) if np.any(solo) else 1.0
        mix = self.resto + solo * g
        cg = croma_rapido(mix)
        if con_env:
            return self._r(cg, self.lag, self.mask), self._r(cg, self.lag, None), self._e(mix)
        return self._r(cg, self.lag, self.mask), self._r(cg, self.lag, None)


# cuánto pesa la armonía de la canción en el costo: (1 - correlación del croma en los tramos del instrumento) en
# unidades de 0,15 (del 0,88 al 0,69 del órgano del título son 3,6 puntos de costo), con tope 16. No cuenta si con el
# parche de hoy la correlación ya es menor que 0,3 (una canción sin notas: el retumbo de la sala de Ceres)
PESO_ARMONIA = (0.15, 1.0, 16.0)


# y la envolvente de la canción entera (estilos.py): solo cuenta lo que baja contra el parche de hoy, en unidades de
# 0,05 (un bajo más brillante de la huida la bajaba de 0,53 a 0,34: son 14 puntos de costo), con tope 16
PESO_ENV_CANCION = (0.05, 1.0, 16.0)


def costo_armonia(r, r_hoy, e=None, e_hoy=None):
    c = 0.0
    if r is not None and r_hoy is not None and r_hoy >= 0.3:
        u, w, tope = PESO_ARMONIA
        c += w * min(((1 - r) / u) ** 2, tope)
    if e is not None and e_hoy is not None:
        u, w, tope = PESO_ENV_CANCION
        c += w * min((max(0.0, e_hoy - e) / u) ** 2, tope)
    return c


# ------------------------------------------------------------------------------------------------ ajustar
# el parche como vector: fb, y por operador mul dt tl ar d1r sl d2r rr ks; además el LFO (fms, ams). El algoritmo se
# prueba uno por uno (el del estilo B y los que tienen la misma cantidad de portadores o una más o una menos)
RANGOS = [("mul", 0, 15), ("dt", 0, 7), ("tl", 0, 127), ("ks", 0, 3), ("ar", 0, 31), ("d1r", 0, 31), ("sl", 0, 15),
          ("d2r", 0, 31), ("rr", 0, 15)]
ORDEN = {"dt": 0, "mul": 1, "tl": 2, "ks": 3, "ar": 4, "d1r": 5, "sl": 6, "d2r": 7, "rr": 8}


def a_vector(ins):
    v = [ins.fb]
    for o in ins.ops:
        for k, lo, hi in RANGOS:
            v.append(o[ORDEN[k]])
    v += [ins.lfo & 7, (ins.lfo >> 4) & 3]
    return np.array(v, dtype=np.float64)


def de_vector(base, v, alg):
    ins = copy.copy(base)
    ins.alg = int(alg)
    ins.fb = int(np.clip(round(v[0]), 0, 7))
    ops = []
    for j in range(4):
        o = [0] * 9
        for i, (k, lo, hi) in enumerate(RANGOS):
            o[ORDEN[k]] = int(np.clip(round(v[1 + 9 * j + i]), lo, hi))
        ops.append(tuple(o))
    ins.ops = ops
    fms = int(np.clip(round(v[37]), 0, 7))
    ams = int(np.clip(round(v[38]), 0, 3))
    ins.lfo = (ams << 4) | fms
    return ins


ESCALA = np.array([2.0] + [3.0, 1.5, 12.0, 0.8, 5.0, 5.0, 3.0, 5.0, 3.0] * 4 + [1.5, 0.8])


def parche_txt(ins):
    ops = ",".join(":".join(str(x) for x in o) for o in ins.ops)
    # (lfo= y am= siempre: reemplazan los del parche del estilo)
    return f"parche={ins.alg},{ins.fb},{ops} lfo={ins.lfo & 7}:{(ins.lfo >> 4) & 3} am=" + \
        ",".join(str(int(x)) for x in ins.am)


def portadores(alg):
    return len({7: [0, 1, 2, 3], 6: [1, 2, 3], 5: [1, 2, 3], 4: [2, 3]}.get(alg, [3]))


def afinar(filas):
    """la corrección de la altura de un instrumento (si todas sus notas suenan corridas igual): (octavas, f0 nueva)"""
    cs = [d["afinacion_cents"] for f in filas for d in f["ds"] if d["afinacion_cents"]]
    base = filas[0]["ins"]
    if len(cs) < 3:
        return 0, base.f0
    med = float(np.median(cs))
    octs = int(round(med / 1200.0))
    rest = med - 1200 * octs
    spread = float(np.median(np.abs(np.array(cs) - med)))
    f0 = base.f0
    if abs(rest) >= 6 and spread < 10:                  # (corrida pareja, no el ruido de la medida)
        f0 = base.f0 * 2 ** (-rest / 1200.0)
    return -octs, f0


def ajustar_caso(filas, evals=600, seed=1, lams=(("fiel", 0.1), ("media", 0.45), ("sega", 0.8)), armonias=None,
                 semillas=None, semillas_fm=None):
    """las variantes de un instrumento (sus notas en todas las canciones que lo tocan). armonias: una Armonia por fila
    (la canción entera: el croma entra en el costo) o None. Devuelve {variante: dict(ins, vol, costo, nota...)}.
    Una variante "env" (lam None) deja el timbre del parche B tal cual (algoritmo, realimentación, MUL, DT, TL, KS y
    los moduladores) y busca solo la envolvente de los portadores (AR D1R SL D2R RR): el sonido B con la forma de la
    nota del SNES. semillas: otros puntos de partida (vectores como a_vector) para "env": de ellos se toma la
    envolvente de los portadores (la de la variante fiel, por ejemplo). semillas_fm: [(algoritmo, vector)] de
    tools/snd/semillas_b.txt, parches pensados a mano desde donde también se busca (fiel, media y sega)"""
    import cma
    base = copy.copy(filas[0]["ins"])
    if base.kind != "fm" or base.ops is None:
        return None
    doct, f0 = afinar(filas)
    base.oct += doct
    base.f0 = f0
    cache = {}
    armonias = armonias or [None] * len(filas)

    def evaluar(ins, lam, rapido=True):
        key = (parche_txt(ins), ins.vol, lam, rapido)
        if key in cache:
            return cache[key]
        c, todo = 0.0, []
        for f, A in zip(filas, armonias):
            caso = f["caso"]
            gens = caso.genesis(ins)
            mg = caso.medir(gens, ins, rapido)
            ds = [distancias(a, b, w) for a, b, w in zip(caso.m_snes, mg, caso.m_eco)]
            dsb = [distancias(a, b) for a, b in zip(f["m_gen"], mg)]   # (el timbre del estilo B: el carácter Sega)
            # la sonoridad se arregla después con el volumen (vol=): no cuenta en la búsqueda del timbre
            r = A.medir(ins, con_env=True) if A is not None and A.ok else (None, None, None)
            ok = A is not None and A.ok
            ca = costo_armonia(r[0], A.r_hoy if ok else None, r[2], A.e_hoy if ok else None)
            c += (costo(ds, lam or 0.0, dsb, off=None) + ca) / len(filas)
            if not rapido:
                todo.append((ds, mg, gens, r, ca))
        if rapido:
            cache[key] = (c, None)                      # (en la búsqueda solo se guarda el costo)
            return cache[key]
        return c, todo

    x0 = a_vector(base)
    out = {}
    algs = [base.alg] + [a for a in range(8) if a != base.alg and abs(portadores(a) - portadores(base.alg)) <= 1]
    lo_b = [0] + [lo for _ in range(4) for _, lo, _ in RANGOS] + [0, 0]
    hi_b = [7] + [hi for _ in range(4) for _, _, hi in RANGOS] + [7, 3]
    car_b = base.carriers()
    # "b_env": la envolvente de los portadores y cuánto modula cada modulador (su TL: el brillo); el algoritmo, la
    # realimentación, los MUL y DT (las armónicas y el carácter) y la envolvente de los moduladores quedan los del B
    env_idx = [1 + 9 * o + i for o in car_b for i, (k, _, _) in enumerate(RANGOS) if k in ("ar", "d1r", "sl", "d2r", "rr")]
    env_idx += [1 + 9 * o + i for o in range(4) if o not in car_b for i, (k, _, _) in enumerate(RANGOS) if k == "tl"]
    env_idx = sorted(env_idx)
    for nombre, lam in lams:
        best = None
        if lam is None:                                 # "env": solo la envolvente de los portadores del parche B
            sub = np.array(env_idx)

            def fobj_env(u):
                v = x0.copy()
                v[sub] = u
                c, _ = evaluar(de_vector(base, v, base.alg), None)
                return c
            pts = [x0[sub]] + [np.asarray(sv, dtype=np.float64)[sub] for sv in (semillas or [])]
            for k_, u0 in enumerate(pts):
                es = cma.CMAEvolutionStrategy(list(np.clip(u0, np.array(lo_b)[sub], np.array(hi_b)[sub])), 0.8, {
                    "CMA_stds": list(ESCALA[sub]), "seed": seed + k_, "verbose": -9,
                    "maxfevals": max(60, evals // len(pts)), "popsize": 10,
                    "bounds": [list(np.array(lo_b)[sub]), list(np.array(hi_b)[sub])]})
                es.optimize(fobj_env)
                for u in (es.result.xbest, u0):
                    c = fobj_env(np.asarray(u, dtype=np.float64))
                    if best is None or c < best[0]:
                        v = x0.copy()
                        v[sub] = np.asarray(u, dtype=np.float64)
                        best = (c, de_vector(base, v, base.alg))
            c_b = fobj_env(x0[sub])
            if c_b <= best[0]:
                best = (c_b, de_vector(base, x0, base.alg))
        tries = [] if lam is None else algs[:3] if nombre.startswith("fiel") else algs[:2] \
            if nombre.startswith("media") else algs[:1]
        tries = [(a, x0) for a in tries] + ([] if lam is None else list(semillas_fm or []))
        reg = 0.05 + 3.0 * (lam or 0) ** 2              # (cuánto cuesta alejarse de los números del parche B)
        sigma = 1.0 - 0.7 * (lam or 0)                  # (y cuánto se aleja la búsqueda al empezar)
        for alg, xs in tries:
            # (la envolvente de los portadores es la de la nota: un defecto si no es la del SNES, no el carácter;
            # alejarse de la de B cuesta poco. El timbre son los moduladores, el algoritmo y la realimentación)
            wreg = np.ones(len(x0))
            for o in {7: [0, 1, 2, 3], 6: [1, 2, 3], 5: [1, 2, 3], 4: [2, 3]}.get(alg, [3]):
                for i, (k, _, _) in enumerate(RANGOS):
                    if k in ("ar", "d1r", "sl", "d2r", "rr"):
                        wreg[1 + 9 * o + i] = 0.1

            def fobj(v):
                ins = de_vector(base, v, alg)
                c, _ = evaluar(ins, lam)
                return c + reg * float(np.mean(wreg * ((v - x0) / ESCALA) ** 2)) + (0.3 if alg != base.alg else 0.0)
            es = cma.CMAEvolutionStrategy(list(np.clip(xs, lo_b, hi_b)), sigma, {
                "CMA_stds": list(ESCALA), "seed": seed, "verbose": -9, "maxfevals": max(60, evals // len(tries)),
                "popsize": 12, "bounds": [lo_b, hi_b]})
            es.optimize(fobj)
            for v in (es.result.xbest, x0 if alg == base.alg else None, xs):   # (nunca peor que el parche B)
                if v is None:
                    continue
                c = fobj(np.asarray(v, dtype=np.float64))
                if best is None or c < best[0]:
                    best = (c, de_vector(base, v, alg))
        ins = best[1]
        # el volumen: cada nota tan fuerte como con el parche B (la mezcla la arregla después --equilibrar)
        _, todo = evaluar(ins, lam, rapido=False)
        dif = [d["sonoridad_db"] - db["sonoridad_db"] for f, t in zip(filas, todo)
               for d, db in zip(t[0], f["ds"])]
        ins.vol = round(float(base.vol - np.median(dif)) * 2) / 2
        _, todo = evaluar(ins, lam, rapido=False)
        cs = float(np.mean([costo(t[0], off=f["off"]) + t[4] for f, t in zip(filas, todo)]))
        res = [resumen(f["caso"].m_snes, t[1], f["caso"].m_eco)[1] for f, t in zip(filas, todo)]
        croma = [t[3] for t in todo]
        out[nombre] = dict(ins=ins, vol=ins.vol, costo=cs, nota=nota100(cs), todo=todo, res=res,
                           oct=base.oct, f0=base.f0, croma=croma)
        nb = float(np.mean([f["nota"] for f in filas]))
        log(f"    {nombre}: nota {nota100(cs):.1f} (B {nb:.1f}), alg {ins.alg}, vol {ins.vol:+.1f}, croma " +
            ", ".join(f"{r[0]:.3f}" for r in croma if r[0] is not None))
    return out


LAMS = (("fiel", 0.1), ("media", 0.45), ("sega", 0.8))
# con la armonía en el costo (--croma): otros nombres, para no tocar las variantes de B2 (la elección aprobada)
LAMS_CROMA = (("fiel_croma", 0.1), ("media_croma", 0.45), ("sega_croma", 0.8), ("b_env", None))
VARIANTES = ("fiel", "media", "sega", "fiel_croma", "media_croma", "sega_croma", "b_env")
SEGA_ANTES = ("b_env", "sega_croma", "sega", "media_croma", "media", "fiel_croma", "fiel")   # (de más a menos B)


def semillas_env(key, base):
    """los puntos de partida de "b_env": el parche B con la envolvente de los portadores de cada variante de B2 (fiel,
    media, sega) puesta en los portadores del B (el promedio de los suyos, si tiene otra cantidad)"""
    tab = {}
    for v in ("fiel", "media", "sega"):
        kv = mksnd.read_variants("b").get((key[0], key[1], v))
        if not kv or "parche" not in kv:
            continue
        x = copy.copy(base)
        mksnd.set_patch(x, kv)
        env = np.mean([[x.ops[o][ORDEN[k]] for k in ("ar", "d1r", "sl", "d2r", "rr")] for o in x.carriers()], 0)
        ops = [list(o) for o in base.ops]
        for o in base.carriers():
            for j, k in enumerate(("ar", "d1r", "sl", "d2r", "rr")):
                ops[o][ORDEN[k]] = int(round(env[j]))
        y = copy.copy(base)
        y.ops = [tuple(o) for o in ops]
        tab[v] = a_vector(y)
    return list(tab.values())


def semillas_archivo(key, base, path=None):
    """tools/snd/semillas_b.txt: CONJ SRCN parche=... [lfo=] [am=]: parches pensados a mano (nuestros) desde donde
    también empieza la búsqueda de ese instrumento, cuando el del B está lejos (el bajo de Ridley: el SNES tiene la 2ª,
    la 5ª y la 7ª armónicas fuertes y el B casi solo la fundamental). Devuelve [(algoritmo, vector)]"""
    path = path or HERE / "semillas_b.txt"
    out = []
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        p = line.split("#")[0].split()
        if len(p) >= 3 and (int(p[0], 0), int(p[1], 0)) == tuple(key):
            x = copy.copy(base)
            mksnd.set_patch(x, dict(t.split("=", 1) for t in p[2:]))
            out.append((x.alg, a_vector(x)))
    return out


def _ajustar_job(args):
    """un instrumento (sin --croma: sus tres variantes, en work/snd/timbres/ajuste/CONJ_SRCN.pkl) o, con --croma, una
    variante de un instrumento (work/snd/timbres/ajuste_croma/CONJ_SRCN_variante.pkl). Lo que ya está guardado no se
    vuelve a buscar (se retoma)"""
    key, filas, evals, cuales, croma, rom = args[:6]
    nombres = args[6] if len(args) > 6 else None
    import pickle
    import shutil
    d = WORK / ("ajuste_croma" if croma else "ajuste")
    d.mkdir(parents=True, exist_ok=True)
    if not croma:
        f = d / f"{key[0]:02X}_{key[1]:02d}.pkl"
        old = pickle.loads(f.read_bytes()) if f.exists() else {}
        falta = tuple((n, l) for n, l in LAMS if n in cuales or n not in (old or {}))
        if falta:
            r = ajustar_caso(filas, evals, lams=falta)
            if r:
                for v in r.values():
                    v.pop("todo", None)                 # (los audios no se guardan)
                old = dict(old or {}, **r)
            f.write_bytes(pickle.dumps(old))
        return key, old
    out = {}
    lams = [(n, l) for n, l in LAMS_CROMA if nombres is None or n in nombres]
    spc, arms = None, None
    try:
        for n, l in lams:
            f = d / f"{key[0]:02X}_{key[1]:02d}_{n}.pkl"
            if f.exists() and n not in cuales:
                out.update(pickle.loads(f.read_bytes()))
                continue
            if arms is None:
                spc = mksnd.Spc(rom, WORK / f"spc_ar{os.getpid()}")
                arms = [Armonia(rom, fl["song"], fl["track"], key[1], spc=spc) for fl in filas]
                for fl, A in zip(filas, arms):          # (la nota del B, también con la armonía: así se comparan)
                    r = A.medir(fl["ins"], con_env=True) if A.ok else (None, None, None)
                    fl["croma_b"] = r
                    fl["costo"] = costo(fl["ds"], off=fl["off"]) + costo_armonia(
                        r[0], A.r_hoy if A.ok else None, r[2], A.e_hoy if A.ok else None)
                    fl["nota"] = nota100(fl["costo"])
                bb = dict(nota=float(np.mean([fl["nota"] for fl in filas])), croma=[fl["croma_b"] for fl in filas])
                (d / f"{key[0]:02X}_{key[1]:02d}__b.pkl").write_bytes(pickle.dumps({"_b": bb}))
            r = ajustar_caso(filas, evals, lams=((n, l),), armonias=arms,
                             semillas=semillas_env(key, filas[0]["ins"]) if l is None else None,
                             semillas_fm=semillas_archivo(key, filas[0]["ins"])) or {}
            for v in r.values():
                v.pop("todo", None)
            f.write_bytes(pickle.dumps(r))              # (cada variante se guarda apenas termina)
            out.update(r)
    finally:
        if spc is not None:
            shutil.rmtree(spc.work, ignore_errors=True)
    fb = d / f"{key[0]:02X}_{key[1]:02d}__b.pkl"
    if fb.exists():
        out.update(pickle.loads(fb.read_bytes()))
    return key, out


def ordenar_variantes(resultados):
    """fiel tiene que ser la que más se parece: si la búsqueda de media (que también vale para fiel: fiel solo pide
    menos carácter Sega) dio un parche más parecido, fiel es ese"""
    for r in resultados.values():
        for fi, me in (("fiel", "media"), ("fiel_croma", "media_croma")):
            if r and fi in r and me in r and r[me]["nota"] > r[fi]["nota"]:
                r[fi] = dict(r[me])
    return resultados


def escribir_variantes(path, grupos, resultados):
    """tools/snd/variantes_b.txt: las líneas nuevas reemplazan las del mismo instrumento y variante"""
    ordenar_variantes(resultados)
    old = {}
    if path.exists():
        for line in path.read_text().splitlines():
            p = line.split("#")[0].split()
            if len(p) >= 3:
                old[(int(p[0], 0), int(p[1], 0), p[2])] = line
    for key, r in resultados.items():
        if not r:
            continue
        filas = grupos[key]
        nb = r["_b"]["nota"] if "_b" in r else float(np.mean([f["nota"] for f in filas]))
        donde = ", ".join(sorted({f["cancion"] for f in filas}))
        base = filas[0]["ins"]
        for nombre, v in r.items():
            if nombre.startswith("_"):
                continue
            ins = v["ins"]
            line = f"0x{key[0]:02X} {key[1]} {nombre} {parche_txt(ins)} vol={v['vol']:+.1f}"
            if abs(v["f0"] - base.f0) > 1e-6:
                line += f" f0={v['f0']:.3f}"
            if v["oct"] != base.oct:
                line += f" oct={v['oct']}"
            line += f"   # nota {v['nota']:.0f} (B {nb:.0f}); {filas[0]['parche']}; {donde}"
            if v.get("croma") and any(x[0] is not None for x in v["croma"]):
                cb = r.get("_b", {}).get("croma") or [(None, None)] * len(v["croma"])
                line += "; croma " + ", ".join(f"{x[0]:.2f}" + (f" (B {y[0]:.2f})" if y[0] is not None else "")
                                               for x, y in zip(v["croma"], cb) if x[0] is not None)
            prev = old.get((key[0], key[1], nombre), "").split("#")[0].split()
            keep = [t for t in prev[3:] if t.startswith("nivel")]      # (los niveles de --equilibrar siguen)
            if keep:
                body, _, com = line.partition("   #")
                line = body + " " + " ".join(keep) + "   #" + com
            old[(key[0], key[1], nombre)] = line
    head = ["# MegaMetroid — variantes de los instrumentos del estilo B (docs/55, \"Timbres\"), que buscó",
            "# tools/snd/timbres.py --ajustar: el parche FM que más se parece a cada instrumento del SNES, empezando por el",
            "# del estilo B, y el volumen que deja la mezcla como la del SNES. Son números nuestros (parches FM), nada del SNES.",
            "#   fiel   lo más parecido al SNES (el timbre del estilo B casi no pesa)",
            "#   media  a medio camino",
            "#   sega   el timbre del estilo B; se arreglan sobre todo el volumen, la altura y la envolvente",
            "#   fiel_croma, media_croma, sega_croma   lo mismo, con la armonía de la canción entera en la medida (--croma)",
            "#   b_env  el parche B tal cual, con otra envolvente de los portadores y otro brillo (TL de los moduladores)",
            "# Se eligen con tools/snd/eleccion_b.txt (CONJ SRCN variante) o con MM_SND_VARIANTE=fiel|media|sega|eleccion",
            "# (make snd MM_SND_ESTILO=b MM_SND_VARIANTE=media). Sin MM_SND_VARIANTE, el estilo B de siempre.",
            "# CONJ SRCN VARIANTE clave=valor...  (como estilo_b.txt: parche=, lfo=, am=, vol=, f0=, oct=; lo demás de la línea",
            "# de estilo_b.txt sigue igual). La nota (0-100) es el parecido al SNES que midió timbres.py."]
    path.write_text("\n".join(head + [old[k] for k in sorted(old)]) + "\n")


def elegir_variantes(path, notas, margen=5.0):
    """tools/snd/eleccion_b.txt: la variante de cada instrumento. La de nota más alta, pero si una con más carácter
    Sega (media antes que fiel, sega antes que media) queda a menos de `margen` puntos, esa; y el B de hoy si ninguna
    le gana por `margen`"""
    L = ["# MegaMetroid — la variante de cada instrumento del estilo B (tools/snd/timbres.py --elegir; docs/55 \"Timbres\").",
         "# Se usa con MM_SND_VARIANTE=eleccion (make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion). Se puede cambiar a mano:",
         "# CONJ SRCN fiel|media|sega|b   (b: el parche del estilo B tal cual)"]
    for key in sorted(notas):
        notas_k, nb, parche = notas[key]
        best = max(notas_k.values())
        pick = "b"
        if best >= nb + margen:
            pick = max(notas_k, key=notas_k.get)
            for n in ("sega", "media", "fiel"):
                if n in notas_k and notas_k[n] >= best - margen:
                    pick = n
                    break
        L.append(f"0x{key[0]:02X} {key[1]:2d} {pick:6s}   # B {nb:.0f}; " +
                 ", ".join(f"{n} {v:.0f}" for n, v in notas_k.items()) + f"; {parche}")
    path.write_text("\n".join(L) + "\n")


def leer_notas(path, variantes=("fiel", "media", "sega")):
    """las notas de cada variante, de los comentarios de variantes_b.txt: {(conj, srcn): ({variante: nota}, nota B, parche)}"""
    import re
    out = {}
    for line in path.read_text().splitlines():
        p = line.split("#")[0].split()
        m = re.search(r"# nota (\d+) \(B (\d+)\); ([^;\s]+)", line)
        if len(p) >= 3 and m and p[2] in variantes:
            k = (int(p[0], 0), int(p[1], 0))
            d, _, _ = out.setdefault(k, ({}, float(m.group(2)), m.group(3)))
            d[p[2]] = float(m.group(1))
            out[k] = (d, float(m.group(2)), m.group(3))
    return out


def unir_variantes(path, otro):
    """de dos corridas del ajuste, cada variante de cada instrumento con la nota más alta (la búsqueda es al azar:
    dos corridas no dan lo mismo)"""
    import re

    def lineas(f):
        d = {}
        for line in f.read_text().splitlines():
            p = line.split("#")[0].split()
            m = re.search(r"# nota (\d+)", line)
            if len(p) >= 3 and not line.startswith("#"):
                d[(int(p[0], 0), int(p[1], 0), p[2])] = (line, float(m.group(1)) if m else None)
        return d
    a, b = lineas(path), lineas(otro)
    for k, (line, n) in b.items():
        if k not in a or (n is not None and a[k][1] is not None and n > a[k][1]):
            keep = [t for t in a.get(k, ("",))[0].split("#")[0].split()[3:] if t.startswith("nivel")]
            if keep:
                body, _, com = line.partition("   #")
                line = " ".join(t for t in body.split() if not t.startswith("nivel")) + " " + " ".join(keep) + \
                    "   #" + com
            a[k] = (line, n)
    head = [l for l in path.read_text().splitlines() if l.startswith("#")]
    path.write_text("\n".join(head + [a[k][0] for k in sorted(a)]) + "\n")


def agrupar(filas, max_notas=8):
    """las filas de cada instrumento (CONJ SRCN) en todas las canciones; si son muchas notas, menos por canción"""
    g = {}
    for f in filas:
        g.setdefault((f["song"], f["srcn"]), []).append(f)
    for key, fs_ in g.items():
        per = max(2, max_notas // len(fs_))
        for f in fs_:
            if len(f["caso"].notas) > per:
                idx = np.linspace(0, len(f["caso"].notas) - 1, per).round().astype(int)
                c = f["caso"]
                for attr in ("notas", "snes", "snes_eco", "m_snes", "m_eco"):
                    setattr(c, attr, [getattr(c, attr)[i] for i in idx])
                f["m_gen"] = [f["m_gen"][i] for i in idx]
                f["gens"] = [f["gens"][i] for i in idx]
                f["ds"] = [f["ds"][i] for i in idx]
    return g


def entrega(rom, canciones, carpeta, variantes=("b", "fiel", "media", "sega", "eleccion"), spc=None):
    """los audios de cada instrumento (SNES y Genesis) con cada variante, las tablas de peor a mejor y el índice"""
    carpeta.mkdir(parents=True, exist_ok=True)
    resumen_v = {}
    for var in variantes:
        sub = carpeta / ("antes_estilo_b" if var == "b" else f"variante_{var}")
        if sub.exists():
            for f in sub.glob("*"):
                f.unlink()
        filas, eq = medir_todo(rom, canciones, var, sub, spc=spc)
        txt = tabla_texto(filas, f"instrumentos: {'el estilo B de hoy' if var == 'b' else 'variante ' + var}")
        (carpeta / f"tabla_{sub.name}.txt").write_text(txt)
        mz = []
        for song, track in canciones:
            m, (fs_, fg), c = mezcla(rom, song, track, "b", var, spc=spc)
            mz.append(f"# {song:02X}/{track} {c.nombre()}: la canción entera contra el SNES {fg - fs_:+.1f} dB")
            tab, _, _ = tablas("b", var)
            for s_, (x, y) in sorted(m.items()):
                kv = tab.get((song, s_), {})
                what = kv.get("usa") or kv.get("perc") or kv.get("tipo", "auto")
                mz.append(f"   muestra {s_:2d} {what:16s} dentro de la mezcla: SNES {x:+6.1f} dB, Genesis {y:+6.1f} dB"
                          f"   -> {y - x:+5.1f} dB")
        (carpeta / f"mezcla_{sub.name}.txt").write_text("\n".join(mz) + "\n")
        import json
        ligero = [dict(song=f["song"], track=f["track"], srcn=f["srcn"], nota=float(f["nota"]),
                       cancion=f["cancion"], parche=str(f["parche"])) for f in filas]
        (carpeta / f"resumen_{sub.name}.json").write_text(json.dumps(ligero))
        del filas                                       # (los audios ocupan mucha memoria)
    import json
    for var in ("b", "fiel", "media", "sega", "eleccion"):
        name = "antes_estilo_b" if var == "b" else f"variante_{var}"
        f = carpeta / f"resumen_{name}.json"
        if f.exists():
            resumen_v[var] = (json.loads(f.read_text()), carpeta / name)
    variantes = [v for v in ("b", "fiel", "media", "sega", "eleccion") if v in resumen_v]
    # el índice
    L = ["MegaMetroid — los instrumentos de la música, SNES contra Genesis (tools/snd/timbres.py, docs/55 \"Timbres\")",
         "",
         "Cada instrumento del SNES (conjunto y muestra) de las canciones de la prueba, en notas que el SNES toca de verdad",
         "en esa canción (la más grave, la más aguda, la del medio, la más larga, la más corta, la más fuerte y una suave),",
         "cada nota sola. Dos archivos por instrumento:",
         "  *_1_snes_luego_genesis.mp3    cada nota en el SNES y después en la Genesis",
         "  *_2_snes_izq_genesis_der.mp3  a la vez: el SNES a la izquierda y la Genesis a la derecha",
         "El SNES va seco (sin eco) para oír el timbre; la Genesis con lo que la ROM le pone (el LFO y la cola del estilo).",
         "La Genesis va con el volumen de su mezcla contra el SNES ya quitado: lo que suena más fuerte o más suave es el",
         "instrumento, no la canción.",
         "",
         "Carpetas:",
         "  antes_estilo_b/      el estilo B de hoy (el que eligió Edwin)",
         "  variante_fiel/       el parche que más se parece al SNES (el timbre del estilo B casi no pesa)",
         "  variante_media/      a medio camino",
         "  variante_sega/       el timbre del estilo B; arreglados el volumen, la altura y la envolvente",
         "  variante_eleccion/   la elegida de cada instrumento (tools/snd/eleccion_b.txt): la ROM MUSICA_B2",
         "tabla_*.txt: cada instrumento de peor a mejor, con su nota (0-100) y las medidas. mezcla_*.txt: cuánto suena cada",
         "muestra dentro de la canción (SNES y Genesis; 0 dB = como en el SNES).",
         "",
         "Para elegir: tools/snd/eleccion_b.txt (una línea por instrumento: CONJ SRCN fiel|media|sega|b) y",
         "make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion. Sin MM_SND_VARIANTE suena el estilo B de siempre.",
         ""]
    filas_b = {(f["song"], f["track"], f["srcn"]): f for f in resumen_v.get("b", ([], None))[0]}
    L.append(f"{'canción':24s} {'instrumento':26s} " + " ".join(f"{v:>6s}" for v in variantes))
    keys = sorted(filas_b, key=lambda k: filas_b[k]["nota"])
    for k in keys:
        f = filas_b[k]
        notas = []
        for v in variantes:
            fv = {(g["song"], g["track"], g["srcn"]): g for g in resumen_v[v][0]}.get(k)
            notas.append(f"{fv['nota']:6.0f}" if fv else "     -")
        L.append(f"{f['cancion']:24s} {k[0]:02X} {k[2]:2d} {str(f['parche']):20s} " + " ".join(notas))
    L += ["", "(la nota: parecido al SNES de 0 a 100; los archivos se llaman CONJ_MUESTRA_canción_variante_*.mp3)"]
    (carpeta / "LEEME.txt").write_text("\n".join(L) + "\n")


def croma_cancion(rom, song, track, elec, secs=90.0, spc=None, _cache={}):
    """el parecido de las notas de la canción entera con el SNES: la correlación del croma (12 notas, cada 0,1 s;
    sndcmp.chroma) con la elección `elec` {srcn: variante} y los niveles de "eleccion". Mide lo que la nota por nota
    no ve: armónicas que caen en otra nota (la 3ª y la 5ª de un órgano aditivo) y que en un acorde ensucian la armonía"""
    from sndcmp import chroma
    import bateria
    key = (song, track)
    if key not in _cache:
        c = Cancion(rom, song, track, spc)
        frames = min(c.end, int(secs * 60))
        a, _, _ = c.spc.run(f"f 1\nup {song}\nf 2\np 0 {track}\nf {frames + 2}\n")
        a = a[2 * 534:][:int(frames / 60 * FS)]
        _cache[key] = (c, frames, chroma(a.mean(1), FS))
    c, frames, ca = _cache[key]
    te, pat, reglas = tablas("b", "eleccion")
    tab = {}
    for s_ in c.used:
        v = elec.get(s_, "b")
        t, _, _ = tablas("b", v)
        line = {k: x for k, x in t.get((song, s_), {}).items() if not k.startswith("nivel")}
        line.update({k: x for k, x in te.get((song, s_), {}).items() if k.startswith("nivel")})
        tab[(song, s_)] = line
    full = dict(te)
    full.update(tab)
    instrs = {s_: mksnd.make_instr(c.ram, song, s_, full, pat) for s_ in c.used}
    mksnd.apply_track_level(instrs, track)
    want = {m for i in instrs.values() if i.kind == "bateria" for _, m in i.golpes} | \
        {i.pcm for i in instrs.values() if i.kind == "bateria" and i.pcm}
    drums = {k: b for k, b in bateria.kit("b").items() if k in want} or None
    vg = mksnd.convert_track(c.st[:frames], instrs, None, frames, mksnd.MIX,
                             rules=mksnd.Rules(reglas[(song, track)], pat), drums=drums)
    g = to_fs(render_vgm(vg.bytes(), frames / 60 + 0.5, pcm=True), GEN_RATE)[:int(frames / 60 * FS)]
    cg = chroma(g.mean(1), FS)
    n = min(len(ca), len(cg))
    best = -1.0
    for lag in range(-3, 4):                            # (la Genesis corrida unas muestras: hasta 0,3 s)
        x, y = ca[max(0, lag):n], cg[max(0, -lag):n]
        k = min(len(x), len(y))
        r = [np.corrcoef(u, v)[0, 1] for u, v in zip(x[:k], y[:k]) if u.std() > 0 and v.std() > 0]
        best = max(best, float(np.mean(r)) if r else -1.0)
    return best


def revisar_croma(rom, canciones, umbral=0.015):
    """eleccion_b.txt revisada con la canción entera: para cada instrumento elegido, si otra variante (o el B) deja
    las notas de sus canciones más parecidas al SNES (croma) por más de `umbral`, esa. Devuelve las líneas cambiadas"""
    path = HERE / "eleccion_b.txt"
    elec = mksnd.read_choice("b")
    por = {}
    for song, track in canciones:
        for (cs, s_), v in elec.items():
            if cs == song:
                por.setdefault((cs, s_), []).append((song, track))
    base = {k: croma_cancion(rom, k[0], k[1], {s_: v for (cs, s_), v in elec.items() if cs == k[0]})
            for k in canciones}
    log("croma con la elección: " + ", ".join(f"{s:02X}/{t} {v:.3f}" for (s, t), v in base.items()))
    cambios = []
    for (cs, s_), tracks in sorted(por.items()):
        prueba = {}
        for v in ("b", "fiel", "media", "sega"):
            e2 = {x: y for (c2, x), y in elec.items() if c2 == cs}
            e2[s_] = v
            prueba[v] = float(np.mean([croma_cancion(rom, so, tr, e2) if v != elec[(cs, s_)] else base[(so, tr)]
                                       for so, tr in tracks]))
        ahora = prueba[elec[(cs, s_)]]
        mejor = max(prueba, key=prueba.get)
        log(f"  {cs:02X} {s_}: " + ", ".join(f"{v} {x:.3f}" for v, x in prueba.items()) + f" (elegida {elec[(cs, s_)]})")
        if prueba[mejor] > ahora + umbral:
            cambios.append((cs, s_, elec[(cs, s_)], mejor, ahora, prueba[mejor]))
            elec[(cs, s_)] = mejor
            for so, tr in tracks:
                base[(so, tr)] = croma_cancion(rom, so, tr, {x: y for (c2, x), y in elec.items() if c2 == so})
    lines = path.read_text().splitlines()
    for cs, s_, old, new, x0, x1 in cambios:
        for i, line in enumerate(lines):
            p = line.split("#")[0].split()
            if len(p) >= 3 and int(p[0], 0) == cs and int(p[1], 0) == s_:
                com = line.partition("#")[2].strip()
                lines[i] = f"0x{cs:02X} {s_:2d} {new:6s}   # {com}; croma de la canción {x0:.2f} con {old}, {x1:.2f} con {new}"
    path.write_text("\n".join(lines) + "\n")
    return cambios


def comparar_croma(rom, canciones, variantes, spc=None, margen=5.0):
    """cada instrumento de esas canciones con cada variante, el resto de la canción como en la elección de hoy, con la
    armonía (Armonia) en la nota. Devuelve el texto de la tabla y las propuestas: los instrumentos en que otra variante
    le gana a la elegida por `margen` puntos sin bajar el croma de la canción"""
    elec = mksnd.read_choice("b")
    var_ok = mksnd.read_variants("b")
    res = {}
    for v in variantes:
        filas, _ = medir_todo(rom, canciones, v, spc=spc, armonia="eleccion")
        for f in filas:
            if f["ins"].kind != "fm":
                continue
            tiene = v in ("b", "eleccion") or (f["song"], f["srcn"], v) in var_ok
            res.setdefault((f["song"], f["srcn"]), {}).setdefault(v, []).append(
                (f["track"], f["nota"], f["croma"][0], f["res"]["croma_nota"], tiene, f["parche"]))
        del filas
    L = ["# cada instrumento con cada variante (timbres.py --comparar-croma): nota (0-100, con la armonía de la canción",
         "# entera en el costo) / croma de la canción en los tramos del instrumento; el resto de la canción como en la",
         "# elección de hoy. * la elegida hoy; - la variante no tiene ese instrumento (suena el B)",
         f"{'CONJ':4s} {'mues':4s} {'instrumento':12s} " + " ".join(f"{v:>13s}" for v in variantes) + "  propuesta"]
    props = []
    for key in sorted(res):
        r = res[key]
        hoy = elec.get(key, "b")
        cel = []
        for v in variantes:
            x = r.get(v)
            if not x or not x[0][4]:
                cel.append(f"{'-':>13s}")
                continue
            n = np.mean([t[1] for t in x])
            c = [t[2] for t in x if t[2] is not None]
            cel.append(f"{('*' if v == hoy or (v == 'eleccion') else '')}{n:5.1f}/" +
                       (f"{np.mean(c):.3f}" if c else "  -  "))
        def nota(v):
            return np.mean([t[1] for t in r[v]]) if v in r and r[v][0][4] else -1

        def cr(v):
            c = [t[2] for t in r.get(v, []) if t[2] is not None]
            return np.mean(c) if c else None
        base = nota("eleccion")
        cands = [v for v in variantes if v not in ("eleccion",) and nota(v) >= base + margen and
                 (cr(v) is None or cr("eleccion") is None or cr(v) >= cr("eleccion") - 0.005)]
        pick = max(cands, key=nota) if cands else ""
        if pick:
            props.append((key, hoy, pick, base, nota(pick), cr("eleccion"), cr(pick)))
        parche = r[variantes[0]][0][5] if variantes[0] in r else ""
        L.append(f"{key[0]:02X}   {key[1]:4d} {str(parche)[:12]:12s} " + " ".join(cel) + f"  {pick}")
    return "\n".join(L) + "\n", props


def main():
    args = sys.argv[1:]
    rom = args[0]

    def opt(name, default=None):
        return args[args.index(name) + 1] if name in args else default
    canciones = canciones_de(opt("--canciones"), rom)
    # (una carpeta por proceso: spcrun escribe sus guiones y grabaciones ahí; dos timbres.py a la vez no se pisan)
    import atexit
    import shutil
    spc = mksnd.Spc(rom, WORK / f"spc_{os.getpid()}")
    atexit.register(shutil.rmtree, spc.work, True)
    filtro = None
    if opt("--solo"):
        filtro = {(int(a, 16), int(b)) for a, b in (x.split(":") for x in opt("--solo").split(","))}
    if "--medir" in args:
        var = opt("--variante", "b")
        audio = Path(opt("--audio")) if opt("--audio") else None
        filas, eq = medir_todo(rom, canciones, var, audio, spc=spc, filtro=filtro)
        txt = tabla_texto(filas, f"instrumentos, estilo B, variante {var}")
        txt += "\n# la mezcla de la Genesis contra el SNES (sonoridad, dB): " + ", ".join(
            f"{NOMBRES.get(k, k)} {v:+.1f}" for k, v in sorted(eq.items())) + "\n"
        print(txt)
        if opt("--tabla"):
            Path(opt("--tabla")).write_text(txt)
        return 0
    if "--mezcla" in args:
        var = opt("--variante", "b")
        tab, pat, _ = tablas("b", var)
        lines = []
        for song, track in canciones:
            m, (fs_, fg), c = mezcla(rom, song, track, "b", var, spc=spc)
            lines.append(f"# {song:02X}/{track} {c.nombre()}: la canción entera, sonoridad K: SNES {fs_:.1f} dB, "
                         f"Genesis {fg:.1f} dB ({fg - fs_:+.1f})")
            for s_, (a, b) in sorted(m.items(), key=lambda kv: -(kv[1][1] - kv[1][0])):
                kv = tab.get((song, s_), {})
                what = kv.get("usa") or kv.get("perc") or kv.get("tipo", "auto")
                lines.append(f"   muestra {s_:2d} {what:16s} dentro de la mezcla: SNES {a:+6.1f} dB, Genesis {b:+6.1f} dB"
                             f"   -> {b - a:+5.1f} dB")
            print("\n".join(lines[-len(m) - 1:]), flush=True)
        if opt("--tabla"):
            Path(opt("--tabla")).write_text("\n".join(lines) + "\n")
        return 0
    if "--entrega" in args:
        entrega(rom, canciones, Path(opt("--entrega")), spc=spc,
                variantes=tuple(opt("--variante", "b,fiel,media,sega,eleccion").split(",")))
        return 0
    if "--nivel-cancion" in args:                     # (después de --equilibrar --solo: la canción entera al objetivo)
        var = opt("--variante", "eleccion")
        niveles = {(s_, t): nivel_cancion(rom, s_, t, var, float(opt("--objetivo", -3.9)), spc=spc)
                   for s_, t in canciones}
        escribir_niveles(HERE / "variantes_b.txt", niveles, var)
        return 0
    if "--equilibrar" in args:
        objetivo = float(opt("--objetivo", -3.9))
        from multiprocessing import Pool
        for var in opt("--variante", "fiel,media,sega").split(","):
            # (--solo CONJ:SRCN: solo el nivel de esos instrumentos; los demás de la canción quedan como están)
            jobs = [(rom, s_, t, var, objetivo, float(opt("--umbral-perc", 2.0)),
                     {x for c_, x in filtro if c_ == s_} if filtro else None) for s_, t in canciones]
            with Pool(int(opt("--procesos", os.cpu_count() or 1))) as pool:
                niveles = dict(pool.imap_unordered(_equilibrar_job, jobs))
            escribir_niveles(HERE / "variantes_b.txt", niveles, var)
            log(f"variante {var}: niveles escritos")
        return 0
    if "--ajustar" in args:
        evals = int(opt("--evals", 600))
        filas, eq = medir_todo(rom, canciones, "b", spc=spc, filtro=filtro)
        grupos = agrupar([f for f in filas if f["ins"].kind == "fm"])
        croma = "--croma" in args                       # (la armonía en el costo: variantes *_croma y b_env)
        dd = WORK / ("ajuste_croma" if croma else "ajuste")
        dd.mkdir(parents=True, exist_ok=True)
        if "--de-nuevo" in args:
            for f in dd.glob("*.pkl"):
                f.unlink()
        cuales = tuple(opt("--rehacer", "").split(",")) if opt("--rehacer") else ()
        orden = sorted(grupos.items(), key=lambda kv: np.mean([f["nota"] for f in kv[1]]))
        if croma:                                       # (un trabajo por instrumento y variante: los 4 núcleos)
            quiero = opt("--variantes", ",".join(n for n, _ in LAMS_CROMA)).split(",")
            jobs = [(k, g, evals, cuales, True, rom, (n,)) for n in quiero for k, g in orden]
        else:
            jobs = [(k, g, evals, cuales, False, rom) for k, g in orden]
        for k, g in orden:
            log(f"ajusto {k[0]:02X} {k[1]} ({g[0]['parche']}; {', '.join(f['cancion'] for f in g)}): nota "
                f"{np.mean([f['nota'] for f in g]):.1f}")
        res = {}
        from multiprocessing import Pool
        with Pool(int(opt("--procesos", os.cpu_count() or 1)), maxtasksperchild=1) as pool:
            for k, r in pool.imap_unordered(_ajustar_job, jobs):
                res.setdefault(k, {}).update(r or {})
                log(f"listo {k[0]:02X} {k[1]}: " + ", ".join(f"{n} {v['nota']:.0f}" for n, v in (r or {}).items()))
        escribir_variantes(HERE / "variantes_b.txt", grupos, res)
        if not croma:                                   # (con --croma la elección se decide aparte: --comparar)
            elegir_variantes(HERE / "eleccion_b.txt", leer_notas(HERE / "variantes_b.txt"))
        return 0
    if "--unir" in args:
        unir_variantes(HERE / "variantes_b.txt", Path(opt("--unir")))
        elegir_variantes(HERE / "eleccion_b.txt", leer_notas(HERE / "variantes_b.txt"))
        return 0
    if "--revisar-croma" in args:
        for c_ in revisar_croma(rom, canciones, float(opt("--umbral", 0.015))):
            log(f"{c_[0]:02X} {c_[1]}: {c_[2]} -> {c_[3]} (croma {c_[4]:.3f} -> {c_[5]:.3f})")
        return 0
    if "--escuchar" in args:
        a, d = opt("--antes", "b"), opt("--despues", "eleccion")
        print(escuchar(rom, canciones, filtro, a, d, Path(opt("--escuchar")), spc=spc,
                       nombres=tuple(opt("--nombres", f"{a},{d}").split(","))))
        return 0
    if "--comparar-croma" in args:
        vs = opt("--variantes", "b,eleccion," + ",".join(VARIANTES)).split(",")
        txt, props = comparar_croma(rom, canciones, vs, spc=spc, margen=float(opt("--margen", 5)))
        txt += "\n# propuestas (le ganan a la elegida por el margen sin bajar el croma):\n" + "".join(
            f"#   {k[0]:02X} {k[1]:2d}: {hoy} -> {v} (nota {a:.1f} -> {b:.1f}, croma "
            f"{'-' if c0 is None else f'{c0:.3f}'} -> {'-' if c1 is None else f'{c1:.3f}'})\n"
            for k, hoy, v, a, b, c0, c1 in props)
        print(txt)
        if opt("--tabla"):
            Path(opt("--tabla")).write_text(txt)
        return 0
    if "--elegir" in args:
        elegir_variantes(HERE / "eleccion_b.txt", leer_notas(HERE / "variantes_b.txt"), float(opt("--margen", 5)))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
