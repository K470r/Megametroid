#!/usr/bin/env python3
"""MegaMetroid — las familias de instrumentos del SNES: qué es cada muestra BRR (docs/55, "Familias de instrumentos").

En B3 había muestras del SNES con un instrumento Genesis de otra familia (el piano del prólogo como bajo de cuerdas y
órgano, el timbal como un bajo FM, el coro como flauta, el plato del título como ruido). Esta herramienta da para cada
muestra (CONJ SRCN) de las 37 canciones una familia, con su confianza y sus razones, sin escuchar:

  1. las reglas (primera opinión): rasgos de la muestra tocada por el N-SPC con su envolvente ADSR/GAIN y sus alturas
     de verdad (lazo, ataque, caída, armonicidad, inarmonicidad de los parciales, planitud del espectro, brillo,
     formantes, vibrato, rango de alturas) y rasgos del uso en la secuencia (duración de las notas, cuántas alturas,
     redobles y ostinatos, acordes, voces a la vez, ruido del DSP);
  2. LAION CLAP (segunda opinión, opcional: solo si los pesos de laion/clap-htsat-unfused están en la caché de Hugging
     Face y hay torch y transformers): zero-shot con una frase en inglés por familia, sobre notas tocadas por el N-SPC
     y fragmentos de la canción con la muestra sola; y la similitud audio-audio de cada variante Genesis (genrender)
     contra el SNES;
  3. las dos juntas: si coinciden, "segura"; si no (o sin CLAP), lo de las reglas solas: "probable" con 80 % o más,
     si no "a escuchar" (CLAP solo confirma: acertó 2 de los 6 casos de oído);
  4. tools/snd/familias_confirmadas.txt (CONJ SRCN familia  # nota: lo que se confirmó de oído) manda sobre todo;
  5. la coherencia: la familia de cada muestra contra la del instrumento Genesis que le da B3 (estilo_b.txt y la
     elección de eleccion_b.txt), de lo que más suena en su canción a lo que menos (también estilos.py --familias).

Familias: piano, cuerdas, voz (coro), viento, organo, bajo, pad, campana (celesta, mazos), timbal (y toms), bombo,
caja, plato, hihat, ruido (ambiente, efectos), otro.

Uso:
  familias.py sm.smc --rasgos [--canciones todas|03/5,36/5] [--rehacer]   mide y guarda (work/snd/familias/)
  familias.py sm.smc --clasificar [--sin-confirmadas] [--tabla archivo]    la familia de cada muestra
  familias.py sm.smc --aceptacion           los casos confirmados de oído, sin usar familias_confirmadas.txt
  familias.py sm.smc --clap                 la segunda opinión (si están los pesos) y la similitud de las variantes
  familias.py sm.smc --coherencia [--tabla archivo]   los desajustes con B3, por canción y de lo que más suena
  familias.py sm.smc --entrega out/entrega/familias   cada muestra sola (una nota y un fragmento), la planilla y el
                                                       LEEME, para clasificar de oído
Todo lo que mide o graba sale de tu ROM y va a work/snd/familias/ o a out/: no va a git. A git van esta herramienta y
familias_confirmadas.txt (etiquetas nuestras)."""
import hashlib
import os
import pickle
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import brr                                             # noqa: E402
import mksnd                                           # noqa: E402
import timbres as T                                    # noqa: E402

WORK = T.ROOT / "work" / "snd" / "familias"
FS = T.FS
FPS = 60.0                                             # (los estados de run_track: un cuadro de la consola)
CONFIRMADAS = HERE / "familias_confirmadas.txt"
FAMILIAS = ["piano", "cuerdas", "voz", "viento", "organo", "bajo", "pad", "campana", "timbal", "bombo", "caja",
            "plato", "hihat", "ruido", "otro"]
PERCUSION = {"timbal", "bombo", "caja", "plato", "hihat"}
NOMBRE_FAM = {"piano": "piano", "cuerdas": "cuerdas", "voz": "voz/coro", "viento": "viento (metal, madera)",
              "organo": "órgano", "bajo": "bajo", "pad": "pad (sintetizador)", "campana": "campana/celesta/mazos",
              "timbal": "timbal/tom", "bombo": "bombo", "caja": "caja", "plato": "plato", "hihat": "hi-hat",
              "ruido": "ruido/ambiente", "otro": "otro"}
# los casos que confirmó Edwin de oído (2026-12-30): la prueba de aceptación (sin usar familias_confirmadas.txt)
ACEPTACION = {(0x03, 28): "plato", (0x36, 24): "piano", (0x36, 25): "piano", (0x36, 27): "piano",
              (0x36, 31): "timbal", (0x36, 36): "voz"}
NOTAS_RENDER = 3
PESO_GEMELAS = 0.6                                     # (lo que pesa lo que dicen las gemelas)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ------------------------------------------------------------------------------------------------ las canciones
def canciones(arg=None):
    """las 37 pistas de música del juego (musica.txt, tipo xgm2), o las que se piden (03/5,36/5)"""
    if arg and arg != "todas":
        return [(int(a, 16), int(b)) for a, b in (x.split("/") for x in arg.split(","))]
    return [(s, t) for s, t, tipo, _ in mksnd.read_music(HERE / "musica.txt") if tipo == "xgm2"]


def nombre_cancion(song, track):
    for line in (HERE / "musica.txt").read_text().splitlines():
        p = line.split("#", 1)
        q = p[0].split()
        if len(q) >= 2 and (int(q[0], 0), int(q[1], 0)) == (song, track):
            return p[1].strip() if len(p) > 1 else f"{song:02X}/{track}"
    return f"{song:02X}/{track}"


# ------------------------------------------------------------------------------------------------ el uso
def uso(c, srcn, f0):
    """los rasgos del uso de una muestra en la secuencia de una canción (de los estados del SPC, sin grabar)"""
    V, n = c.V, c.end
    nt = c.notas(srcn)
    ruido = int((V["kon"][:n] & (V["srcn"][:n] == srcn) & V["noise"][:n]).sum())
    sel = (V["srcn"][:n] == srcn) & (V["env"][:n] > 0)
    # lo que suena: (envolvente * volumen)^2 por cuadro, contra todas las voces (la parte de la canción)
    a = (V["env"][:n] / 2047.0) * np.maximum(np.abs(V["volL"][:n]), np.abs(V["volR"][:n])) / 127.0
    e_s = float((a[sel] ** 2).sum())
    e_t = float((a ** 2).sum()) + 1e-12
    r = dict(n=len(nt), ruido_dsp=ruido, cuadros=int(sel.any(1).sum()), parte=e_s / e_t, energia=e_s)
    if not nt:
        return r
    semis = np.array([12 * np.log2(max(x["pitch"], 1) / 4096.0) for x in nt])
    q = np.round(semis).astype(int)
    durs = np.array([(x["fin"] - x["on"]) / FPS for x in nt])
    r.update(alturas=int(len(set(q.tolist()))), rango=float(semis.max() - semis.min()),
             semi_med=float(np.median(semis)), dur_med=float(np.median(durs)), dur_p90=float(np.percentile(durs, 90)),
             dur_max=float(durs.max()), voces=sorted({x["voz"] for x in nt}))
    if f0:
        hz = f0 * 2 ** (semis / 12)
        r.update(hz_min=float(hz.min()), hz_med=float(np.median(hz)), hz_max=float(hz.max()))
    # entre notas: por voz, cada cuánto entra (IOI) y si repite la altura (redobles y ostinatos)
    iois, rep = [], []
    by_v = {}
    for x, qq in zip(nt, q):
        by_v.setdefault(x["voz"], []).append((x["on"], qq))
    for lst in by_v.values():
        lst.sort()
        for (o1, q1), (o2, q2) in zip(lst, lst[1:]):
            iois.append((o2 - o1) / FPS)
            rep.append(q1 == q2)
    # entre voces: los KON de esta muestra que caen juntos (a 1 cuadro) y con alturas distintas: acordes
    ons = {}
    for x, qq in zip(nt, q):
        ons.setdefault(x["on"], set()).add(qq)
    allons = sorted(ons)
    grupos, acordes = 0, 0
    i = 0
    while i < len(allons):
        g = set(ons[allons[i]])
        j = i + 1
        while j < len(allons) and allons[j] - allons[i] <= 1:
            g |= ons[allons[j]]
            j += 1
        grupos += 1
        acordes += len(g) >= 2
        i = j
    simult = np.zeros(n, int)
    for x in nt:
        simult[x["on"]:x["fin"]] += 1
    todos = sorted(x["on"] for x in nt)
    ioi_all = np.diff(todos) / FPS if len(todos) > 1 else np.array([])
    ioi_all = ioi_all[ioi_all > 0]
    r.update(ioi_med=float(np.median(iois)) if iois else float("nan"),
             ioi_corto=float(np.mean(np.array(iois) <= 0.2)) if iois else 0.0,
             ioi_todos=float(np.median(ioi_all)) if len(ioi_all) else float("nan"),
             redoble=float(np.mean(ioi_all <= 0.17)) if len(ioi_all) else 0.0,
             repite=float(np.mean(rep)) if rep else 0.0,
             acordes=acordes / max(grupos, 1), simult_max=int(simult.max()),
             simult_med=float(np.mean(simult[simult > 0])) if (simult > 0).any() else 0.0)
    # los redobles: los KON seguidos (en cualquier voz) a 0,2 s o menos y a la misma altura
    seq = sorted(zip([x["on"] for x in nt], q.tolist()))
    pares = [(b[0] - a[0]) / FPS <= 0.2 and a[1] == b[1] for a, b in zip(seq, seq[1:]) if b[0] > a[0]]
    r["redoble_mismo"] = float(np.mean(pares)) if pares else 0.0
    # el vibrato y los deslizamientos de la secuencia: la altura del DSP que se mueve dentro de la nota
    vib, desl = 0, 0
    for x in nt:
        p = V["pitch"][x["on"]:x["fin"], x["voz"]].astype(float)
        if len(p) > 6 and p.min() > 0:
            c_ = 1200 * np.log2(p / p[0])
            d = np.diff(np.sign(np.diff(c_)))
            if np.ptp(c_) > 8 and (d != 0).sum() >= 3:
                vib += 1
            elif np.ptp(c_) > 50:
                desl += 1
    r.update(vib_seq=vib / len(nt), desl_seq=desl / len(nt))
    # la envolvente del DSP (ENVX: el ADSR o el GAIN de verdad) y la que se oye: ENVX por el volumen de la voz (los
    # fundidos de la secuencia: un piano que se apaga con el volumen, unas voces que entran despacio)
    atk, pend, sost, sola, atk_t, pend_t, sube_t = [], [], [], [], [], [], []
    for x in nt:
        e = V["env"][x["on"]:x["fin"] + 1, x["voz"]]
        vol = np.maximum(np.abs(V["volL"][x["on"]:x["fin"] + 1, x["voz"]]), np.abs(V["volR"][x["on"]:x["fin"] + 1, x["voz"]]))
        if len(e) < 2 or e.max() <= 0:
            continue
        fin_hold = (x["rel"] if x["rel"] else x["fin"]) - x["on"]
        sola.append(x["rel"] is None or x["fin"] < x["rel"])     # (se apagó antes de soltarla)
        for ee, A, P, S in ((e, atk, pend, sost), (e * vol, atk_t, pend_t, None)):
            if ee.max() <= 0:
                continue
            ip = int(np.argmax(ee >= 0.9 * ee.max()))
            A.append(ip / FPS * 1000)
            if fin_hold - ip >= 0.5 * FPS:
                seg = ee[ip:fin_hold]
                seg = seg[seg > 0]
                if len(seg) >= 8:
                    db = 20 * np.log10(seg / seg[0])
                    P.append(float(-np.polyfit(np.arange(len(db)) / FPS, db, 1)[0]))
                    if S is not None:
                        S.append(float(db[-1]))
        ev = e * vol
        if ev.max() > 0 and len(ev) > 6:
            sube_t.append(float(20 * np.log10(ev.max() / max(ev[1], 1e-3))) > 6)
    r.update(env_atk_ms=float(np.median(atk)) if atk else float("nan"),
             env_atk_p90=float(np.percentile(atk, 90)) if atk else float("nan"),
             env_pend=float(np.median(pend)) if pend else float("nan"),
             env_sost=float(np.median(sost)) if sost else float("nan"),
             env_largas=len(pend), env_sola=float(np.mean(sola)) if sola else 0.0,
             tot_atk_ms=float(np.median(atk_t)) if atk_t else float("nan"),
             tot_atk_p90=float(np.percentile(atk_t, 90)) if atk_t else float("nan"),
             tot_pend=float(np.median(pend_t)) if pend_t else float("nan"),
             tot_largas=len(pend_t), tot_sube=float(np.mean(sube_t)) if sube_t else 0.0)
    return r


# ------------------------------------------------------------------------------------------------ la muestra
def rasgos_brr(ram, srcn):
    """la muestra misma, a su altura natural (pitch $1000): lazo, cuántos ciclos tiene el lazo, el tramo antes del lazo
    (el golpe), cuánto cambia dentro del lazo (batidos), cómo se apaga si no tiene lazo y sus armónicas"""
    x, lp = brr.decode(ram, srcn)
    f0 = brr.fundamental(x, lp) if len(x) > 64 else None
    f0_lazo = False
    if not f0 and lp is not None and 16 <= len(x) - lp <= 2048:
        f0, f0_lazo = 32000.0 / (len(x) - lp), True     # (el lazo es un ciclo: el órgano del título, 320 muestras)
    r = dict(f0_lazo=f0_lazo, largo=len(x), largo_ms=len(x) / 32.0, lazo=lp is not None, lazo_largo=(len(x) - lp) if lp is not None else 0,
             f0=f0, antes_ms=(lp if lp is not None else len(x)) / 32.0)
    r["ciclos_lazo"] = r["lazo_largo"] * f0 / 32000.0 if f0 and lp is not None else 0.0
    # el volumen a lo largo de la muestra (RMS cada 256 muestras, 8 ms): cuánto baja y cuánto ondula
    b = 256
    rms = np.array([np.sqrt(np.mean(x[i:i + b] ** 2)) for i in range(0, max(1, len(x) - b + 1), b)] or [0.0]) + 1e-3
    db = 20 * np.log10(rms / rms.max())
    r["brr_baja_db"] = float(-db[-1]) if len(db) else 0.0
    r["brr_pico_ms"] = float(np.argmax(db) * b / 32.0)
    if lp is not None and len(x) - lp >= 4 * b:
        dl = db[lp // b:]
        t = np.arange(len(dl))
        r["lazo_ondula_db"] = float(np.std(dl - np.polyval(np.polyfit(t, dl, 1), t)))
        r["lazo_baja_db"] = float(dl[0] - dl[-1])
    else:
        r["lazo_ondula_db"], r["lazo_baja_db"] = 0.0, 0.0
    if f0:
        h = brr.harmonics(x, lp, f0, n=16)
        r["armonicas"] = h
        p = h ** 2
        k = np.arange(1, len(h) + 1)
        r["brillo_h"] = float((k * p).sum() / max(p.sum(), 1e-12))           # (la armónica media, pesada)
        r["fund_db"] = float(20 * np.log10(max(h[0], 1e-4)))                 # (la 1ª contra la más fuerte)
        r["n_arm20"] = int((h > 0.1).sum())                                    # (armónicas a menos de 20 dB)
        imp, par = p[0::2][1:].sum(), p[1::2].sum()                            # (3, 5, 7... contra 2, 4, 6...)
        r["impares"] = float(10 * np.log10((imp + 1e-9) / (par + 1e-9)))
    return r, x, lp


def _env(m, hop=160):
    nf = max(1, len(m) // hop)
    e = np.array([np.mean(m[i * hop:(i + 1) * hop] ** 2) for i in range(nf)]) + 1e-12
    return 10 * np.log10(e)


def _picos(sp, frq, fmin, fmax, prom=10.0, k=10):
    """los parciales: máximos locales del espectro (dB) a más de prom dB del piso local, los k más fuertes"""
    from scipy.signal import find_peaks
    sel = (frq >= fmin) & (frq <= fmax)
    s = sp[sel]
    f = frq[sel]
    if len(s) < 8:
        return np.array([]), np.array([])
    pk, pr = find_peaks(s, prominence=prom, distance=max(1, int(len(s) / 400)))
    if not len(pk):
        return np.array([]), np.array([])
    o = np.argsort(-s[pk])[:k]
    return f[pk][o], s[pk][o]


def rasgos_nota(a, hz, rel_s):
    """los rasgos del sonido de una nota sola del SNES (seca, desde el KON): envolvente, espectro, parciales"""
    m = a.mean(1) if a.ndim == 2 else a
    r = {}
    edb = _env(m)
    pk = float(edb.max())
    if pk < -10:                                         # (no suena)
        return None
    ipk = int(np.argmax(edb))
    a20 = np.nonzero(edb > pk - 20)[0]
    a3 = np.nonzero(edb > pk - 3)[0]
    r["ataque_ms"] = (a3[0] - a20[0]) * 5.0 if len(a20) and len(a3) else 0.0
    r["pico_ms"] = ipk * 5.0
    rf = int(rel_s * 200) if rel_s else len(edb)
    rf = min(rf, len(edb))
    cuerpo = edb[ipk:rf]
    # la caída en el cuerpo (antes de soltar): dB por segundo (recta en los primeros 0,8 s) y lo que bajó a 0,25/0,5 s
    def baja(t):
        i = ipk + int(t * 200)
        return float(pk - edb[i]) if i < rf else float("nan")
    r["baja_100"], r["baja_250"], r["baja_500"], r["baja_1000"] = baja(0.1), baja(0.25), baja(0.5), baja(1.0)
    if len(cuerpo) >= 8:
        L = min(len(cuerpo), 160)
        t = np.arange(L) / 200.0
        r["pendiente"] = float(-np.polyfit(t, cuerpo[:L], 1)[0])       # dB/s que baja
        r["cuerpo_s"] = len(cuerpo) / 200.0
    else:
        r["pendiente"], r["cuerpo_s"] = float("nan"), len(cuerpo) / 200.0
    d30 = np.nonzero(edb > pk - 30)[0]
    r["dura30_ms"] = (d30[-1] + 1) * 5.0 if len(d30) else 0.0
    # el espectro del cuerpo: lo que está a menos de 20 dB del pico, hasta la suelta
    act = np.nonzero(edb[:rf] > pk - 20)[0]
    i0, i1 = (act[0] * 160, (act[-1] + 1) * 160) if len(act) else (0, len(m))
    seg = m[i0:i1]
    if len(seg) < 1024:
        seg = np.concatenate([seg, np.zeros(1024 - len(seg))])
    nfft = 2048
    hops = list(range(0, max(1, len(seg) - nfft), 512)) or [0]
    win = np.hanning(nfft)
    P = np.array([np.abs(np.fft.rfft(np.pad(seg[i:i + nfft], (0, max(0, nfft - len(seg[i:i + nfft])))) * win)) ** 2
                  for i in hops]) + 1e-9
    frq = np.fft.rfftfreq(nfft, 1 / FS)
    ltas = P.mean(0)
    band = (frq > 60) & (frq < 12000)
    pb = ltas[band]
    r["planitud"] = float(np.exp(np.mean(np.log(pb))) / np.mean(pb))
    # la planitud de cada ventana (un tono limpio que sube y baja también aplana el promedio)
    fl = [float(np.exp(np.mean(np.log(p[band]))) / np.mean(p[band])) for p in P]
    r["planitud_med"] = float(np.median(fl))
    ldb = 10 * np.log10(ltas)
    w = np.where(ldb > ldb.max() - 40, ltas, 0)
    r["centroide"] = float((w * frq).sum() / max(w.sum(), 1e-12))
    c = np.cumsum(w)
    r["rolloff85"] = float(frq[np.searchsorted(c, 0.85 * c[-1])]) if c[-1] > 0 else 0.0
    # la parte de energía por debajo de 200 Hz y por encima de 4 kHz
    r["graves"] = float(ltas[frq < 200].sum() / ltas.sum())
    r["agudos"] = float(ltas[frq > 4000].sum() / ltas.sum())
    # la armonicidad: YIN en el cuerpo (aperiodicidad; 0 un tono perfecto, ~1 ruido)
    aps = []
    fmin, fmax = (hz / 2.2, hz * 2.2) if hz and hz > 25 else (30.0, 4000.0)
    wl = int(max(0.04, 3.0 / max(fmin, 30.0)) * FS)
    for i in range(i0, max(i0 + 1, i1 - wl), max(wl // 2, 400)):
        if i + wl > len(m):
            break
        f, ap = T._yin(m[i:i + wl], FS, max(fmin, 25.0), min(fmax, FS / 4))
        aps.append(ap)
    r["aperiodicidad"] = float(np.median(aps)) if aps else 1.0
    # los parciales (espectro de alta resolución del principio del cuerpo): ¿caen en múltiplos de la altura?
    N = 1 << 14
    s0 = m[i0:i0 + N]
    s0 = np.concatenate([s0, np.zeros(N - len(s0))]) if len(s0) < N else s0
    sp = 20 * np.log10(np.abs(np.fft.rfft(s0 * np.hanning(N))) + 1e-9)
    fr = np.fft.rfftfreq(N, 1 / FS)
    pf, pa = _picos(sp, fr, 25, 10000, prom=12, k=12)
    r["n_parciales"] = int(len(pf))
    r["inarmonia"] = float("nan")
    r["parciales"] = list(zip(pf.tolist(), (pa - pa.max()).tolist())) if len(pf) else []
    if len(pf) >= 3:
        fuertes = pf[pa > pa.max() - 25]
        if len(fuertes) >= 3:
            base = hz if hz and hz > 25 else fuertes.min()
            # la altura de la que mejor salen: la que pide el SNES, o su mitad o tercio (los modos del timbal)
            dev = []
            for b in (base, base / 2, fuertes.min()):
                rr = fuertes / b
                ok = rr >= 0.9
                if ok.sum() >= 3:
                    dev.append(float(np.mean(np.abs(rr[ok] - np.round(rr[ok])) / np.maximum(np.round(rr[ok]), 1) * 12)))
            if dev:
                r["inarmonia"] = min(dev)
            # el más fuerte contra la altura que pide el SNES (los timbales y las campanas no tienen el 1)
            r["parcial_1"] = float(pf[0] / base) if base else float("nan")
    # los formantes: la envolvente del espectro (cepstro liftrado) entre 200 y 4000 Hz
    cep = np.fft.irfft(np.log(ltas + 1e-9))
    lift = max(8, int(FS / 2 / 600))                     # (lo más fino: ~600 Hz de ancho)
    cep[lift:-lift] = 0
    envs = np.fft.rfft(cep).real * 10 / np.log(10)
    sel = (frq > 200) & (frq < 4000)
    from scipy.signal import find_peaks
    fp, pr = find_peaks(envs[sel], prominence=3)
    r["formantes"] = sorted(frq[sel][fp][np.argsort(-pr["prominences"])[:4]].tolist()) if len(fp) else []
    r["formante_prom"] = float(pr["prominences"].max()) if len(fp) else 0.0
    # el vibrato y el trémolo de la nota (las medidas del comparador)
    if hz and hz > 25:
        md = T.medidas(a if a.ndim == 2 else np.stack([a, a], 1), hz, rel_s)
        r["vib_cents"], r["vib_hz"], r["trem_db"] = md["vib_cents"], md["vib_hz"], md["trem_db"]
        r["f0_med"] = md["f0"]
    # el ensemble (varias voces desafinadas): el volumen que sube y baja en el sostén
    if len(cuerpo) > 60:
        cc = cuerpo[10:]
        t = np.arange(len(cc))
        p = np.polyfit(t, cc, 1)
        r["ondula_db"] = float(np.std(cc - np.polyval(p, t)))
    else:
        r["ondula_db"] = 0.0
    return r


def notas_para_rasgos(c, srcn, k=NOTAS_RENDER):
    """las notas que se graban: la de altura mediana, la más larga y la más fuerte (las que terminan solas mejor)"""
    nt = c.notas(srcn)
    if not nt:
        return []
    top = max(x["vel"] for x in nt)
    ok = [x for x in nt if x["vel"] >= top * 0.2 and x["fin"] - x["on"] >= 3] or nt
    ok_nat = [x for x in ok if x["natural"]] or ok

    def dur(x):
        return x["fin"] - x["on"]
    cands = [max(ok, key=dur), sorted(ok, key=lambda x: x["pitch"])[len(ok) // 2], max(ok, key=lambda x: x["vel"]),
             max(ok_nat, key=dur)]
    out, seen = [], set()
    for x in cands:
        if (x["voz"], x["on"]) not in seen:
            seen.add((x["voz"], x["on"]))
            out.append(x)
    return sorted(out[:k], key=lambda x: x["on"])


def fragmento(c, srcn, secs=6.0):
    """(cuadro de inicio, cuadros) del tramo de la canción donde más suena la muestra"""
    V, n = c.V, c.end
    a = (V["env"][:n] / 2047.0) * np.maximum(np.abs(V["volL"][:n]), np.abs(V["volR"][:n])) / 127.0
    e = ((a ** 2) * (V["srcn"][:n] == srcn)).sum(1)
    L = int(secs * FPS)
    if n <= L:
        return 0, n
    cs = np.concatenate([[0], np.cumsum(e)])
    w = cs[L:] - cs[:-L]
    i = int(np.argmax(w))
    return max(0, i - int(0.3 * FPS)), L


def medir_cancion(rom, song, track, spc, audio=True):
    """los rasgos de cada muestra de una canción: {srcn: dict(brr, uso, notas, audios)}"""
    c = T.Cancion(rom, song, track, spc)
    out = {}
    for s in c.used:
        rb, x, lp = rasgos_brr(c.ram, s)
        u = uso(c, s, rb["f0"])
        notas, auds = [], []
        for nt in notas_para_rasgos(c, s):
            try:
                a = T.snes_nota(c, nt, eco=False)
            except Exception as e:                       # noqa: BLE001
                log(f"  {song:02X}/{track} {s}: la nota no se grabó ({e})")
                continue
            hz = rb["f0"] * nt["pitch"] / 4096.0 if rb["f0"] else None
            rel = (nt["rel"] - nt["on"]) / FPS if nt["rel"] else (nt["fin"] - nt["on"]) / FPS
            rn = rasgos_nota(a, hz, rel)
            if rn is None:
                continue
            rn.update(pitch=nt["pitch"], hz=hz, dur_s=(nt["fin"] - nt["on"]) / FPS, rel_s=rel, on=nt["on"])
            notas.append(rn)
            if audio:
                auds.append(a.astype(np.float32))
        frag = fragmento(c, s)
        out[s] = dict(brr=rb, uso=u, notas=notas, audios=auds, frag=frag, used=c.used, end=c.end,
                      brr_hash=hashlib.md5(x.astype(np.int16).tobytes()).hexdigest()[:12])
    return out


def cache_path(song, track):
    return WORK / "rasgos" / f"{song:02X}_{track}.pkl"


def rasgos_todas(rom, lista, rehacer=False):
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "rasgos").mkdir(exist_ok=True)
    spc = mksnd.Spc(rom, WORK / "spc")
    R = {}
    for song, track in lista:
        p = cache_path(song, track)
        if p.exists() and not rehacer:
            R[(song, track)] = pickle.loads(p.read_bytes())
            continue
        log(f"{song:02X}/{track} {nombre_cancion(song, track)}")
        R[(song, track)] = medir_cancion(rom, song, track, spc)
        p.write_bytes(pickle.dumps(R[(song, track)]))
    return R


def por_muestra(R):
    """las canciones juntas por muestra (CONJ SRCN): {(conj, srcn): dict(pistas=[...], brr, usos, notas)}"""
    M = {}
    for (song, track), d in R.items():
        for s, r in d.items():
            m = M.setdefault((song, s), dict(pistas=[], brr=r["brr"], usos={}, notas=[], frags={}, audios=[]))
            m["pistas"].append(track)
            m["usos"][track] = r["uso"]
            m["notas"] += r["notas"]
            m["audios"] += r["audios"]
            m["frags"][track] = r["frag"]
    for m in M.values():
        m["uso"] = uso_junto(m["usos"])
    return M


def uso_junto(usos):
    """el uso de una muestra en todas sus pistas: sumas y el de la pista donde más suena"""
    us = [u for u in usos.values() if u.get("n")]
    if not us:
        u0 = dict(next(iter(usos.values())))
        return u0
    main = max(us, key=lambda u: u["energia"])
    r = dict(main)
    r["n"] = sum(u["n"] for u in us)
    r["alturas"] = max(u["alturas"] for u in us)
    r["rango"] = max(u["rango"] for u in us)
    r["parte"] = max(u["parte"] for u in usos.values())
    r["ruido_dsp"] = sum(u["ruido_dsp"] for u in usos.values())
    for k in ("hz_min", "hz_max"):
        v = [u[k] for u in us if k in u]
        if v:
            r[k] = (min if k == "hz_min" else max)(v)
    return r


# ------------------------------------------------------------------------------------------------ las reglas
def cargar():
    """los rasgos guardados de todas las canciones (familias.py --rasgos)"""
    R = {}
    for p in sorted((WORK / "rasgos").glob("*.pkl")):
        a, b = p.stem.split("_")
        R[(int(a, 16), int(b))] = pickle.loads(p.read_bytes())
    if not R:
        raise SystemExit("familias: no hay rasgos; corre primero familias.py sm.smc --rasgos")
    return R


def _med(notas, k, f=np.median):
    v = [n.get(k) for n in notas]
    v = [float(x) for x in v if x is not None and np.isfinite(float(x))]
    return float(f(v)) if v else float("nan")


def _doble(notas):
    """el ensemble (un coro, unas cuerdas de varios): un parcial fuerte partido en dos picos juntos (1-6 %) de la
    misma armónica, a menos de 8 dB uno del otro; la parte de las notas donde pasa"""
    k = 0
    for n in notas:
        hz = n.get("hz")
        ps = [(f, a) for f, a in n.get("parciales", []) if a > -12]
        hit = False
        for i in range(len(ps)):
            for j in range(i + 1, len(ps)):
                (f1, a1), (f2, a2) = ps[i], ps[j]
                r = max(f1, f2) / min(f1, f2)
                if 1.01 < r < 1.06 and abs(a1 - a2) < 8:
                    if not hz or round(f1 / hz) == round(f2 / hz):
                        hit = True
        k += hit
    return k / len(notas) if notas else 0.0


def grupos(R):
    """las muestras iguales (los mismos datos BRR) en todos los conjuntos: {hash: [(conj, srcn)]}"""
    G = {}
    for (song, track), d in R.items():
        for s, r in d.items():
            lst = G.setdefault(r["brr_hash"], [])
            if (song, s) not in lst:
                lst.append((song, s))
    return G


def rasgos_muestra(M, G, R):
    """los rasgos que usan las reglas, por muestra: el timbre con todas las notas de la misma BRR (en cualquier
    conjunto) y el uso de esta muestra y de sus gemelas"""
    hash_de = {}
    for (song, track), d in R.items():
        for s, r in d.items():
            hash_de[(song, s)] = r["brr_hash"]
    out = {}
    for k, m in M.items():
        b, u = m["brr"], m["uso"]
        gem = [g for g in G[hash_de[k]] if g != k]
        notas_g = list(m["notas"]) + [n for g in gem for n in M[g]["notas"]]
        usos_g = [u] + [M[g]["uso"] for g in gem]
        x = dict(b)
        x.update({kk: v for kk, v in u.items()})
        x["gemelas"] = gem
        x["n_notas_audio"] = len(m["notas"])
        ns = m["notas"] or notas_g
        for kk in ("aperiodicidad", "inarmonia", "centroide", "planitud", "dura30_ms", "pendiente", "baja_1000",
                   "vib_cents", "formante_prom", "ataque_ms", "agudos", "graves"):
            x[kk] = _med(notas_g if kk in ("aperiodicidad", "inarmonia", "planitud", "formante_prom") else ns, kk)
        x["dura30_max"] = _med(ns, "dura30_ms", np.max)
        x["planitud_db"] = 10 * np.log10(x["planitud"] + 1e-12) if np.isfinite(x["planitud"]) else -60.0
        x["doble"] = _doble(notas_g)
        # la pendiente del sonido en las notas largas (más de 0,6 s): la de la nota grabada
        largas = [n for n in ns if n.get("dur_s", 0) >= 0.6 and np.isfinite(n.get("pendiente", np.nan))]
        x["pend_larga"] = float(np.median([n["pendiente"] for n in largas])) if largas else float("nan")
        # el uso de las gemelas: acordes, notas largas que se apagan
        x["acordes_g"] = max(v.get("acordes", 0) for v in usos_g)
        x["simult_g"] = max(v.get("simult_max", 0) for v in usos_g)
        tp = [v.get("tot_pend") for v in usos_g if v.get("tot_largas", 0) >= 2 and np.isfinite(v.get("tot_pend", np.nan))]
        x["tot_pend_g"] = float(max(tp)) if tp else float("nan")
        x["dur_med_g"] = float(max(v.get("dur_med", 0) for v in usos_g))
        out[k] = x
    return out


def _f(x, k, d=float("nan")):
    v = x.get(k, d)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return v if np.isfinite(v) else d


def reglas(x):
    """la primera opinión: puntos por familia con sus razones. Devuelve (puntos, razones)"""
    P = {f: 0.0 for f in FAMILIAS}
    W = {f: [] for f in FAMILIAS}

    def dar(f, p, por):
        P[f] += p
        W[f].append(f"{'+' if p >= 0 else ''}{p:g} {por}")
    if not x.get("n"):
        dar("otro", 1, "no suena en las canciones medidas")
        return P, W
    aper = _f(x, "aperiodicidad", 1.0)
    inarm = _f(x, "inarmonia", 0.0)
    cent = _f(x, "centroide", 0.0)
    dur30 = _f(x, "dura30_ms", 0.0)
    lazo = bool(x.get("lazo"))
    f0 = x.get("f0")
    hz = _f(x, "hz_med", 0.0)
    alt = int(x.get("alturas", 0))
    durm = _f(x, "dur_med", 0.0)
    acor = _f(x, "acordes", 0.0)
    acor_g = _f(x, "acordes_g", acor)
    natk = _f(x, "tot_atk_ms", _f(x, "env_atk_ms", 0.0))
    natk90 = _f(x, "tot_atk_p90", natk)
    rep = _f(x, "repite", 0.0)
    redo = _f(x, "redoble_mismo", 0.0)
    narm = int(x.get("n_arm20", 0) or 0)
    fund = _f(x, "fund_db", 0.0)
    pend = _f(x, "tot_pend_g", float("nan"))
    pend_a = _f(x, "pend_larga", float("nan"))
    baja_brr = _f(x, "brr_baja_db", 0.0)
    fl = _f(x, "planitud_db", -60.0)
    if x.get("f0_lazo") and aper > 0.3:
        f0 = None                                       # (el lazo corto de un ruido no es una altura)
    if x.get("n_notas_audio", 0) == 0 and not np.isfinite(_f(x, "aperiodicidad")):
        dar("otro", 1, "no se pudo grabar ninguna nota")
        return P, W
    sint = lazo and (_f(x, "largo_ms", 1e9) < 60 or 0 < _f(x, "ciclos_lazo", 0) <= 4)
    ruidoso = (not f0) or aper > 0.35 or fl > -20
    if x.get("ruido_dsp", 0) > 0 and x.get("ruido_dsp", 0) >= 0.5 * x.get("n", 1):
        dar("ruido", 3, "el SNES la toca con el ruido del DSP")
    # ---------------------------------------------------------------- lo que no tiene altura (o casi)
    if ruidoso:
        why = "sin altura clara" if not f0 else f"aperiódica ({aper:.2f})"
        if dur30 <= 160 and cent >= 2500:
            dar("hihat", 3, f"{why}, corta ({dur30:.0f} ms) y brillante ({cent:.0f} Hz)")
        if dur30 <= 160 and fl > -12:
            dar("hihat", 1, f"espectro plano ({fl:.0f} dB)")
        if dur30 <= 400 and 700 <= cent < 2500:
            dar("caja", 2.5, f"{why}, corta ({dur30:.0f} ms), brillo medio ({cent:.0f} Hz)")
        if dur30 <= 450 and cent < 450:
            dar("bombo", 2.5, f"{why}, corta ({dur30:.0f} ms) y grave ({cent:.0f} Hz)")
        if dur30 >= 700 and cent >= 450:
            dar("plato", 2, f"{why}, larga ({dur30:.0f} ms) y brillante ({cent:.0f} Hz)")
            if inarm >= 0.5:
                dar("plato", 1, f"parciales sin orden armónico, muy juntos (inarmonía {inarm:.2f})")
            if not lazo:
                dar("plato", 0.5, "sin lazo: se apaga sola")
            if alt <= 3:
                dar("plato", 0.5, f"{alt} alturas")
            if rep >= 0.8:
                dar("plato", 0.5, "repite la misma altura")
        if dur30 >= 700 and cent < 450:
            dar("ruido", 2, f"{why}, larga ({dur30:.0f} ms) y grave/oscura ({cent:.0f} Hz): retumbo o ambiente")
        if lazo and not (durm >= 2 or dur30 >= 1500) and dur30 > 160:
            dar("ruido", 1.5, f"{why} con lazo: un ruido que se sostiene (sirena, viento, motor)")
        if lazo and (durm >= 2 or dur30 >= 1500):
            dar("ruido", 1.5, f"{why} con lazo y notas largas ({durm:.1f} s): un ambiente sostenido")
        if alt >= 6 and aper > 0.35:
            dar("ruido", 0.5, f"{alt} alturas sin altura clara: un efecto")
        if lazo and dur30 >= 700:
            dar("plato", -1, "con lazo: un plato se apaga solo")
        dar("otro", 0.3, why)
        if f0 and aper <= 0.5:                          # (un poco de altura: puede ser un tono raro)
            pass
        else:
            return P, W
    # ---------------------------------------------------------------- con altura
    grave = hz and hz < 140
    # timbal y toms: grave, se apaga sola, la fundamental débil (los modos del parche), repite la altura
    if not lazo or baja_brr > 20:
        if grave:
            dar("timbal", 1.5, f"grave ({hz:.0f} Hz) y sin lazo: se apaga sola")
        if fund < -20:
            dar("timbal", 2, f"la fundamental muy débil ({fund:.0f} dB): los modos de un parche")
        if inarm >= 0.15:
            dar("timbal", 1, f"parciales algo inarmónicos ({inarm:.2f})")
        if rep >= 0.4 or redo >= 0.25:
            dar("timbal", 1, f"repite la altura ({100 * rep:.0f} %) o redobla ({100 * redo:.0f} %)")
        if alt <= 8 and grave:
            dar("timbal", 0.5, f"pocas alturas ({alt})")
        if not grave and dur30 <= 400 and inarm >= 0.3:
            dar("campana", 1.5, f"sin lazo, corta e inarmónica ({inarm:.2f})")
    if not lazo and not grave and dur30 < 600 and inarm < 0.3:
        dar("campana", 1, f"con altura ({hz:.0f} Hz), sin lazo y corta: un golpe con altura (mazo, punteado)")
    if inarm >= 0.3 and aper < 0.35 and hz >= 250:
        dar("campana", 2, f"parciales inarmónicos ({inarm:.2f}) con altura ({hz:.0f} Hz): metal o mazo")
        if dur30 < 1200:
            dar("campana", 0.5, "se apaga sola")
    # piano: ataque rápido, se apaga (o notas cortas), rico en armónicas, acordes y un registro ancho
    if lazo:
        if sint:
            for f_ in ("organo", "viento"):
                dar(f_, 0.75, f"una forma de onda fija (muestra de {_f(x, 'largo_ms', 0):.0f} ms, lazo de "
                    f"{_f(x, 'ciclos_lazo', 0):.0f} ciclos): sintética")
            dar("piano", -1.5, "sintética: un piano es una grabación larga")
            dar("cuerdas", -0.5, "sintética")
            dar("voz", -0.5, "sintética")
            if narm <= 4:
                dar("viento", 0.5, "sintética y con pocas armónicas")
            if hz >= 800 and durm <= 0.4:
                dar("campana", 1.5, f"sintética, aguda ({hz:.0f} Hz) y de notas cortas")
        elif _f(x, "largo_ms", 0) >= 80:
            dar("piano", 0.5, f"una grabación larga ({_f(x, 'largo_ms', 0):.0f} ms)")
        if np.isfinite(pend) and 2 <= pend <= 20:
            dar("piano", 2, f"en las notas largas se apaga {pend:.0f} dB/s (envolvente y volumen del SNES, ella o la "
                "misma muestra en otra canción)")
        elif np.isfinite(pend_a) and 4 <= pend_a <= 20:
            dar("piano", 1, f"la nota larga grabada se apaga {pend_a:.1f} dB/s")
        if durm <= 0.35 and alt >= 5:
            dar("piano", 0.5, f"notas cortas ({durm:.2f} s) en {alt} alturas")
        if narm >= 5:
            dar("piano", 1, f"rica en armónicas ({narm} a menos de 20 dB)")
        if acor_g >= 0.3:
            dar("piano", 1, f"acordes ({100 * acor_g:.0f} % de los ataques, ella o la misma muestra en otra canción)")
            dar("cuerdas", 0.5, "acordes")
            dar("organo", 0.5, "acordes")
            dar("pad", 0.5, "acordes")
        if _f(x, "rango", 0) >= 12:
            dar("piano", 0.5, f"registro ancho ({_f(x, 'rango', 0):.0f} semitonos)")
        # órgano: sin caída
        if np.isfinite(pend) and abs(pend) < 1 and _f(x, "dur_med_g", 0) >= 1:
            dar("organo", 1.5, f"notas largas ({_f(x, 'dur_med_g', 0):.1f} s) sin caída")
            dar("cuerdas", 0.5, "notas largas sin caída")
            dar("pad", 0.5, "notas largas sin caída")
            dar("piano", -1.5, "notas largas que no se apagan")
        if x.get("f0") is None and not ruidoso:
            pass
        # cuerdas, pad, voz: entrada lenta y notas largas
        if natk >= 150 or _f(x, "tot_sube", 0) >= 0.3:
            for f_, p_ in (("cuerdas", 1.5), ("pad", 1.5), ("voz", 1.5)):
                dar(f_, p_, f"entra despacio ({natk:.0f} ms)" if natk >= 150 else
                    f"entra con un fundido del volumen ({100 * _f(x, 'tot_sube', 0):.0f} % de las notas)")
            dar("piano", -1, "entra despacio")
            dar("organo", -0.5, "entra despacio")
        elif natk90 >= 400:
            for f_ in ("cuerdas", "pad", "voz"):
                dar(f_, 0.75, f"algunas notas entran despacio ({natk90:.0f} ms)")
        if durm >= 1.5:
            for f_, p_ in (("cuerdas", 1), ("pad", 1), ("voz", 1), ("organo", 0.5)):
                dar(f_, p_, f"notas largas ({durm:.1f} s)")
        if narm <= 3:
            dar("voz", 1, f"pocas armónicas ({narm}): oscura")
            dar("viento", 1, f"pocas armónicas ({narm})")
            dar("pad", 0.5, f"pocas armónicas ({narm})")
            dar("cuerdas", -0.5, "pocas armónicas para unas cuerdas")
        elif narm >= 6:
            dar("cuerdas", 1, f"rica en armónicas ({narm})")
            dar("viento", 0.5, f"rica en armónicas ({narm}): metal")
        if _f(x, "doble", 0) >= 0.3:
            dar("voz", 1.5, f"el parcial principal partido (varias voces desafinadas) en {100 * _f(x, 'doble', 0):.0f} % de las notas")
            dar("cuerdas", 0.5, "ensemble")
            dar("pad", 0.5, "ensemble")
        if 180 <= hz <= 900 and durm >= 1:
            dar("voz", 0.5, f"registro de voz ({hz:.0f} Hz)")
        if hz < 180 and durm >= 1:
            dar("pad", 0.5, f"grave y sostenido ({hz:.0f} Hz)")
        # viento: melodía de una voz
        if acor_g < 0.15 and alt >= 4 and natk90 < 250 and durm >= 0.15:
            dar("viento", 1, f"melodía de una voz ({alt} alturas, sin acordes)")
        if _f(x, "vib_cents", 0) >= 4 or _f(x, "vib_seq", 0) >= 0.2:
            dar("viento", 0.5, "vibrato")
            dar("voz", 0.5, "vibrato")
            dar("cuerdas", 0.5, "vibrato")
        # bajo: grave, una voz, sin acordes (ni la misma muestra en otra parte), varias alturas
        if grave and acor_g < 0.15 and alt >= 3 and fund > -20 and _f(x, "hz_max", 0) > 350:
            dar("bajo", 0.5, f"grave en la mediana ({hz:.0f} Hz) pero sube hasta {_f(x, 'hz_max', 0):.0f} Hz")
        elif grave and acor_g < 0.15 and alt >= 3 and fund > -20:
            dar("bajo", 2.5, f"grave ({hz:.0f} Hz, hasta {_f(x, 'hz_max', 0):.0f}), de una voz, {alt} alturas")
            if durm <= 1:
                dar("bajo", 0.5, "notas cortas o medias")
        elif grave and acor_g >= 0.3:
            dar("bajo", -1, "la misma muestra hace acordes")
    return P, W


def decidir(P, W):
    o = sorted(P.items(), key=lambda kv: -kv[1])
    (f1, s1), (f2, s2) = o[0], o[1]
    if s1 <= 0:
        return "otro", 0.0, ["ninguna regla dio puntos"], o
    conf = float(1 / (1 + np.exp(-(s1 - s2))))          # (0,5: empate; 0,95: 3 puntos de ventaja)
    return f1, conf, [r for r in W[f1] if r.startswith("+")] + [f"(segunda: {f2}, {s2:.1f} puntos)"], o


def leer_confirmadas(path=CONFIRMADAS):
    """tools/snd/familias_confirmadas.txt: CONJ SRCN familia  # nota"""
    out = {}
    if not Path(path).exists():
        return out
    for line in Path(path).read_text().splitlines():
        p = line.split("#", 1)
        q = p[0].split()
        if len(q) >= 3:
            if q[2] not in FAMILIAS:
                raise SystemExit(f"familias_confirmadas.txt: familia desconocida {q[2]} ({', '.join(FAMILIAS)})")
            out[(int(q[0], 0), int(q[1], 0))] = (q[2], p[1].strip() if len(p) > 1 else "")
    return out


def clasificar(R=None, usar_confirmadas=True, clap=None):
    """{(conj, srcn): fila} con la familia de las reglas, la de CLAP (si hay), la final y por qué"""
    R = R or cargar()
    M = por_muestra(R)
    G = grupos(R)
    X = rasgos_muestra(M, G, R)
    conf = leer_confirmadas() if usar_confirmadas else {}
    clap = clap if clap is not None else leer_clap()
    filas = {}
    PW = {k: reglas(X[k]) for k in X}
    for k in sorted(X):
        x = X[k]
        P, W = PW[k]
        P, W = dict(P), {f: list(v) for f, v in W.items()}
        gem = [g for g in x["gemelas"] if g in PW and PW[g][1].get("otro") != ["+1 no suena en las canciones medidas"]]
        if gem:                                         # (la misma muestra en otras canciones: lo que dicen ellas)
            for f in FAMILIAS:
                m_ = float(np.mean([PW[g][0][f] for g in gem]))
                if abs(m_) >= 0.05:
                    P[f] += PESO_GEMELAS * m_
                    W[f].append(f"{'+' if m_ >= 0 else ''}{PESO_GEMELAS * m_:.1f} la misma muestra en "
                                f"{', '.join(f'{g[0]:02X}/{g[1]}' for g in gem[:4])}{'...' if len(gem) > 4 else ''}")
        fam, c, why, orden = decidir(P, W)
        fila = dict(conj=k[0], srcn=k[1], pistas=M[k]["pistas"], reglas=fam, conf_reglas=c, razones=why,
                    puntos=orden, rasgos=x, gemelas=x["gemelas"])
        cl = clap.get(k)
        fila["clap"], fila["conf_clap"] = (cl["familia"], cl["prob"]) if cl else (None, None)
        if k in conf:
            fila["familia"], fila["estado"], fila["nota"] = conf[k][0], "confirmada", conf[k][1]
        elif cl and cl["familia"] == fam:               # (CLAP solo confirma: 2 de 6 en los casos de oído)
            fila["familia"], fila["estado"] = fam, "segura"
        else:
            fila["familia"], fila["estado"] = fam, ("probable" if c >= 0.8 else "a escuchar")
        filas[k] = fila
    # la misma muestra (BRR) que una confirmada: se avisa
    for k, f in filas.items():
        for g in f["gemelas"]:
            if g in conf and k not in conf:
                f.setdefault("avisos", []).append(f"es la misma muestra que {g[0]:02X} {g[1]} ({conf[g][0]}, confirmada)")
                if conf[g][0] != f["familia"]:
                    f["estado"] = "a escuchar"
    return filas


def leer_clap():
    p = WORK / "clap.pkl"
    return pickle.loads(p.read_bytes()) if p.exists() else {}


def aceptacion(filas):
    ok = 0
    L = ["# Prueba de aceptación: los casos que Edwin confirmó de oído, sin familias_confirmadas.txt", ""]
    for k, want in ACEPTACION.items():
        f = filas.get(k)
        got = f["reglas"] if f else "(no está)"
        ok += got == want
        L.append(f"{k[0]:02X} {k[1]:2d}  esperada {want:8s} reglas {got:8s} ({100 * f['conf_reglas']:.0f} %)  "
                 f"{'BIEN' if got == want else 'MAL'}   " + "; ".join(f["razones"][:4]))
        if f and f.get("clap"):
            L[-1] += f"   CLAP: {f['clap']}"
    L.append("")
    L.append(f"acierto: {ok} de {len(ACEPTACION)} ({100 * ok / len(ACEPTACION):.0f} %)")
    return "\n".join(L) + "\n", ok


def tabla_familias(filas):
    L = ["# Las familias de las muestras del SNES (tools/snd/familias.py --clasificar)",
         "# CONJ SRCN pistas | reglas (confianza) | CLAP | final (estado) | las razones de las reglas", ""]
    for k, f in filas.items():
        cl = f"{f['clap']} {100 * f['conf_clap']:.0f}%" if f.get("clap") else "-"
        L.append(f"{k[0]:02X} {k[1]:2d} {','.join(map(str, f['pistas'])):8s} {f['reglas']:8s} {100 * f['conf_reglas']:3.0f}%  "
                 f"{cl:12s} {f['familia']:8s} {f['estado']:11s} " + "; ".join(f["razones"]))
        for a in f.get("avisos", []):
            L.append(f"{'':16s}aviso: {a}")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ fragmentos de canción
def fragmento_audio(rom, song, track, srcn, frag, solo, spc=None):
    """el tramo de la canción donde más suena la muestra (6 s), entero o con la muestra sola (orden solo de spcrun),
    con el eco del SNES; int16 estéreo a 32 040 Hz (se guarda en work/snd/familias/frag/)"""
    d = WORK / "frag"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{song:02X}_{track}_{srcn}_{'solo' if solo else 'mezcla'}.npy"
    if p.exists():
        return np.load(p)
    spc = spc or mksnd.Spc(rom, WORK / "spc")
    a0, n = frag
    so = f"solo {srcn}\n" if solo else ""
    a, _, _ = spc.run(f"{so}f 1\nup {song}\nf 2\np 0 {track}\nf {a0 + n + 2}\n")
    y = a[(a0 + 2) * 534:(a0 + n + 2) * 534]
    y = np.clip(np.round(y), -32767, 32767).astype(np.int16)
    np.save(p, y)
    return y


# ------------------------------------------------------------------------------------------------ CLAP (la segunda opinión)
CLAP_MODELO = "laion/clap-htsat-unfused"
# una frase en inglés por familia (zero-shot): la que mejor se parece al audio gana
CLAP_TEXTOS = {
    "piano": ["the sound of a piano", "a piano chord"],
    "cuerdas": ["a string section playing", "violins and cellos, orchestral strings"],
    "voz": ["a choir singing ooh", "human voices singing"],
    "viento": ["a flute or a wind instrument", "a brass instrument, trumpet or horn"],
    "organo": ["a pipe organ", "an electric organ"],
    "bajo": ["a bass guitar", "a synth bass line"],
    "pad": ["a soft synthesizer pad", "an ambient synth pad"],
    "campana": ["bells, celesta or glockenspiel", "a marimba or a mallet instrument"],
    "timbal": ["timpani drum roll", "a tom drum hit"],
    "bombo": ["a bass drum kick", "a kick drum"],
    "caja": ["a snare drum hit", "a snare drum"],
    "plato": ["a crash cymbal", "a suspended cymbal swell"],
    "hihat": ["a closed hi-hat", "a hi-hat cymbal tick"],
    "ruido": ["noise, wind or an ambient sound effect", "a rumbling sound effect"],
}


class Clap:
    """LAION CLAP con transformers en la CPU. Solo con los pesos en la caché de Hugging Face (no se baja nada: si
    huggingface.co no deja, no hay CLAP). MM_CLAP_ALEATORIO=1: pesos al azar, solo para probar esta herramienta"""

    def __init__(self):
        self.ok, self.porque = False, ""
        if os.environ.get("MM_CLAP_BAJAR") != "1":
            os.environ.setdefault("HF_HUB_OFFLINE", "1")   # (sin la red: los pesos, de la caché o nada)
        try:
            import torch
            import transformers as tr
        except ImportError as e:
            self.porque = f"falta {e.name} (pip install torch transformers)"
            return
        self.torch = torch
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        self.aleatorio = os.environ.get("MM_CLAP_ALEATORIO") == "1"
        try:
            if self.aleatorio:
                self.model = tr.ClapModel(tr.ClapConfig()).eval()
                self.fe = tr.ClapFeatureExtractor(truncation="rand_trunc")
                self.tok = None
            else:
                solo_cache = os.environ.get("MM_CLAP_BAJAR") != "1"
                self.model = tr.ClapModel.from_pretrained(CLAP_MODELO, local_files_only=solo_cache).eval()
                proc = tr.ClapProcessor.from_pretrained(CLAP_MODELO, local_files_only=solo_cache)
                self.fe, self.tok = proc.feature_extractor, proc.tokenizer
        except Exception as e:                          # noqa: BLE001
            self.porque = (f"los pesos de {CLAP_MODELO} no están en la caché de Hugging Face (~/.cache/huggingface): "
                           f"hay que bajarlos de huggingface.co ({type(e).__name__})")
            return
        self.ok = True

    @staticmethod
    def _emb(o):
        return o if hasattr(o, "shape") else o.pooler_output

    def audio(self, xs):
        """embeddings (normalizados) de audios estéreo o mono a 32 040 Hz"""
        from scipy.signal import resample_poly
        ys = []
        for x in xs:
            m = x.mean(1) if x.ndim == 2 else x
            m = resample_poly(m.astype(np.float64), 400, 267)          # (32 040 -> 48 000 Hz)
            m = m / (np.abs(m).max() + 1e-9) * 0.7
            ys.append(m.astype(np.float32))
        out = []
        with self.torch.no_grad():
            for i in range(0, len(ys), 8):
                inp = self.fe(ys[i:i + 8], sampling_rate=48000, return_tensors="pt")
                e = self._emb(self.model.get_audio_features(**inp))
                out.append(self.torch.nn.functional.normalize(e, dim=-1).numpy())
        return np.concatenate(out) if out else np.zeros((0, 512))

    def texto(self, frases):
        with self.torch.no_grad():
            if self.tok is None:
                ids = self.torch.randint(5, 1000, (len(frases), 12))
                e = self._emb(self.model.get_text_features(input_ids=ids, attention_mask=self.torch.ones_like(ids)))
            else:
                inp = self.tok(frases, padding=True, return_tensors="pt")
                e = self._emb(self.model.get_text_features(**inp))
            return self.torch.nn.functional.normalize(e, dim=-1).numpy()


def clap_clasificar(rom, R=None):
    """la familia según CLAP (zero-shot) de cada muestra: las notas grabadas y el fragmento con la muestra sola;
    guarda work/snd/familias/clap.pkl. Devuelve (resultado, por qué no)"""
    cl = Clap()
    if not cl.ok:
        return {}, cl.porque
    R = R or cargar()
    M = por_muestra(R)
    fams = list(CLAP_TEXTOS)
    frases = [t for f in fams for t in CLAP_TEXTOS[f]]
    T_ = cl.texto(frases)
    idx = np.repeat(np.arange(len(fams)), [len(CLAP_TEXTOS[f]) for f in fams])
    scale = float(cl.model.logit_scale_a.exp()) if hasattr(cl.model, "logit_scale_a") else 100.0
    spc = mksnd.Spc(rom, WORK / "spc")
    out = {}
    for k, m in sorted(M.items()):
        xs = [np.asarray(a, dtype=np.float64) for a in m["audios"]]
        tr = max(m["frags"], key=lambda t: m["usos"][t].get("energia", 0))
        try:
            xs.append(fragmento_audio(rom, k[0], tr, k[1], m["frags"][tr], True, spc).astype(np.float64))
        except Exception as e:                          # noqa: BLE001
            log(f"  {k[0]:02X} {k[1]}: sin fragmento ({e})")
        xs = [x for x in xs if np.abs(x).max() > 50]
        if not xs:
            continue
        A = cl.audio(xs)
        lg = A @ T_.T * scale
        # (cada familia: la mejor de sus frases; las probabilidades, el promedio de las de cada audio)
        lf = np.stack([lg[:, idx == j].max(1) for j in range(len(fams))], 1)
        pr = np.exp(lf - lf.max(1, keepdims=True))
        pr /= pr.sum(1, keepdims=True)
        p = pr.mean(0)
        j = int(np.argmax(p))
        out[k] = dict(familia=fams[j], prob=float(p[j]), probs=dict(zip(fams, p.tolist())), aleatorio=cl.aleatorio)
        log(f"{k[0]:02X} {k[1]:2d}  CLAP {fams[j]:8s} {100 * p[j]:.0f} %")
    if not cl.aleatorio:
        (WORK / "clap.pkl").write_bytes(pickle.dumps(out))
    return out, ""


def clap_variantes(rom, R=None, notas=2):
    """la similitud audio-audio (CLAP) de cada variante Genesis (genrender, como en el juego) contra el SNES, nota por
    nota, en las pistas con estilo: la de la elección de hoy y las otras de variantes_b.txt"""
    cl = Clap()
    if not cl.ok:
        return "", cl.porque
    R = R or cargar()
    rules = mksnd.read_rules("b")
    var = mksnd.read_variants("b")
    choice = mksnd.read_choice("b")
    spc = mksnd.Spc(rom, WORK / "spc")
    L = ["# CLAP: la similitud (coseno de los embeddings, 1 igual) de cada variante Genesis contra el SNES, nota por nota",
         "# (tools/snd/familias.py --clap). elección: la de eleccion_b.txt", ""]
    for (song, track) in sorted(R):
        if (song, track) not in rules:
            continue
        c = T.Cancion(rom, song, track, spc)
        for s in c.used:
            vs = ["b"] + sorted({v for (a, b, v) in var if (a, b) == (song, s) and v not in ("eleccion",)})
            nts = T.elegir(c.notas(s), notas)
            if not nts:
                continue
            sn = cl.audio([T.snes_nota(c, nt, eco=False) for nt in nts])
            fila = []
            for v in vs:
                tab, pat, reg = T.tablas("b", v)
                try:
                    ins = T.instrumento(c, s, tab, pat)
                except SystemExit:
                    continue
                if not T.melodico(ins):
                    continue
                g = cl.audio([T.gen_nota(c, nt, ins, reg.get((song, track)), pat) for nt in nts])
                sim = float(np.mean(np.sum(sn * g, 1)))
                fila.append((v, sim))
            if fila:
                el = choice.get((song, s), "b")
                L.append(f"{song:02X}/{track} muestra {s:2d}: " + "  ".join(
                    f"{v}{'*' if v == el else ''} {sim:.3f}" for v, sim in sorted(fila, key=lambda t: -t[1])))
    return "\n".join(L) + "\n", ""


# ------------------------------------------------------------------------------------------------ la coherencia con B3
# la familia de cada parche de estilo_b.txt (nuestros) y de cada tipo de golpe (perc=)
PARCHE_FAM = {"b_bajo": "bajo", "b_pizz": "bajo", "b_trompeta": "viento", "b_trompas": "viento", "b_cuerdas": "cuerdas",
              "b_pad": "pad", "b_catedral": "organo", "b_coro": "voz", "b_flauta": "viento", "b_celesta": "campana",
              "b_timbal": "timbal", "b_viento": "ruido", "b_brisa": "ruido", "b_arpa": "campana", "b_plato": "plato",
              "b_plato_cuerpo": "plato", "b_piano": "piano", "b_timbal_golpe": "timbal"}
CONTRA = None                                          # (--contra COMMIT: estilo_b/eleccion_b de otra versión)
PERC_FAM = {"ruido_sostenido": "ruido", "hihat_cerrado": "hihat", "timbal": "timbal", "explosion_grave": "bombo", "golpe_grande": "ruido",
            "plato_suspendido": "plato", "ambiente": "ruido", "caja": "caja", "bombo": "bombo"}
# las variantes de eleccion_b.txt que cambian de instrumento (las demás afinan el parche B de la misma familia)
VARIANTE_FAM = (("piano", "piano"), ("coro", "voz"), ("timbal", "timbal"), ("plato", "plato"))
# las familias vecinas: un desajuste entre ellas pesa la mitad
VECINAS = [{"pad", "cuerdas"}, {"pad", "organo"}, {"campana", "piano"}, {"timbal", "bombo"}, {"hihat", "caja"}]


def _fam_kv(kv):
    if not kv:
        return None, ""
    if kv.get("perc") in PERC_FAM:
        return PERC_FAM[kv["perc"]], f"perc={kv['perc']}"
    if "usa" in kv:
        return PARCHE_FAM.get(kv["usa"]), kv["usa"]
    capa = kv.get("capa", "")
    if capa.startswith("@"):
        return PARCHE_FAM.get(capa[1:]), capa
    if kv.get("tipo") == "ruido":
        return "ruido", "ruido del PSG"
    return None, ""


def familia_b3(song, track, srcn, _cache={}):
    """(familia, qué toca, con elección, qué toca) del instrumento Genesis que B3 le da a la muestra en esa pista: el de
    estilo_b.txt tal cual y el de la elección de eleccion_b.txt. Sin estilo en la pista: None y lo que toca hoy"""
    if "t" not in _cache:
        nombre = CONTRA or "b"
        tab, _ = mksnd.read_style(nombre)
        _cache.update(t=tab, r=mksnd.read_rules("b"), c=mksnd.read_choice(nombre),
                      hoy=mksnd.read_instr_table(HERE / "instrumentos.txt"))
    tab, rules, choice, hoy = _cache["t"], _cache["r"], _cache["c"], _cache["hoy"]
    if (song, track) not in rules or (song, srcn) not in tab:
        kv = dict(hoy.get((None, srcn), {}))
        kv.update(hoy.get((song, srcn), {}))
        t = kv.get("tipo", "auto")
        if t == "auto" and "f0" not in kv and sin_altura(song, srcn):
            t = "ruido"                                 # (auto_instr: sin altura, el ruido del PSG)
        return None, f"sin estilo (hoy: {'FM aditiva' if t in ('auto', 'fm') else t})", None, ""
    kv = tab[(song, srcn)]
    f_b, que_b = _fam_kv(kv)
    v = choice.get((song, srcn), "b")
    f_e, que_e = f_b, f"{que_b} ({v})"
    for pre, fam in VARIANTE_FAM:
        if v.startswith(pre):
            f_e, que_e = fam, f"{v} (variante)"
    return f_b, que_b, f_e, que_e


_SIN_ALTURA = {}


def sin_altura(song, srcn):
    """si mksnd (auto_instr) la toma como ruido: brr.fundamental no le encuentra altura"""
    return _SIN_ALTURA.get((song, srcn), False)


def peso_desajuste(a, b):
    if a is None or b is None or a == b:
        return 0.0
    if {a, b} in VECINAS:
        return 0.5
    return 1.0


def coherencia(filas=None, R=None):
    """los desajustes entre la familia de cada muestra y la del instrumento Genesis que le da B3, pista por pista, de
    lo que más suena (la parte de la energía de la canción que lleva la muestra) a lo que menos"""
    R = R or cargar()
    filas = filas or clasificar(R)
    for (song, track), d in R.items():
        for s, r in d.items():
            _SIN_ALTURA[(song, s)] = (not r["brr"]["f0"]) or bool(r["brr"].get("f0_lazo"))
    out = []
    for (song, track), d in sorted(R.items()):
        for s in sorted(d):
            f = filas.get((song, s))
            if not f:
                continue
            fb, qb, fe, qe = familia_b3(song, track, s)
            parte = d[s]["uso"].get("parte", 0.0)
            fam = f["familia"]
            fila = dict(song=song, track=track, srcn=s, familia=fam, estado=f["estado"], reglas=f["reglas"],
                        clap=f.get("clap"), b3=fb, que_b3=qb, eleccion=fe, que_eleccion=qe, parte=parte,
                        nombre=nombre_cancion(song, track))
            if fb is None:                              # (sin estilo: solo lo grueso, un tono como ruido o al revés)
                tono_hoy = "ruido" not in qb and "no" not in qb.split("hoy: ")[-1]
                perc = fam in PERCUSION or fam == "ruido"
                fila["peso"] = 0.0
                fila["desajuste"] = "n/a"
                if tono_hoy and fam in ("hihat", "caja", "plato"):
                    fila["desajuste"] = "sin estilo: percusión tocada como nota FM"
                    fila["peso"] = 0.5
                elif not tono_hoy and not perc:
                    fila["desajuste"] = "sin estilo: una nota tocada como ruido"
                    fila["peso"] = 0.5
            else:
                w_b, w_e = peso_desajuste(fam, fb), peso_desajuste(fam, fe)
                fila["peso"] = w_e
                fila["peso_b3"] = w_b
                fila["desajuste"] = "sí" if w_e >= 1 else ("vecina" if w_e > 0 else "no")
            # la importancia: cuánto suena (la parte de la energía) por lo seguro que está la familia
            seg = {"confirmada": 1.0, "segura": 0.9, "probable": 0.7}.get(f["estado"], 0.4)
            fila["importancia"] = fila["peso"] * parte * seg
            out.append(fila)
    return out


def tabla_coherencia(cs, todo=False):
    L = ["# Coherencia de las familias con B3 (tools/snd/familias.py --coherencia; también estilos.py --familias)",
         "# por canción, de lo que más suena a lo que menos: la familia de la muestra (confirmada > CLAP+reglas > reglas)",
         "# contra la del instrumento Genesis de B3 (estilo_b.txt) y de la elección de hoy (eleccion_b.txt).",
         "# parte: la parte de la energía de la canción que lleva la muestra (envolvente x volumen del SNES)", ""]
    mal = [c for c in cs if c["peso"] > 0]
    mal.sort(key=lambda c: -c["importancia"])
    L.append(f"## Los desajustes de la elección de hoy ({len([c for c in mal if c.get('b3') is not None])} en las pistas "
             f"con estilo, {len([c for c in mal if c.get('b3') is None])} gruesos en las pistas sin estilo), de más a menos importante")
    for c in mal:
        L.append(f"{c['song']:02X}/{c['track']} {c['nombre'][:28]:28s} muestra {c['srcn']:2d}  {c['familia']:8s} "
                 f"({c['estado']:10s}) parte {100 * c['parte']:5.1f} %  B3 {c['b3'] or '-':8s} hoy {c['que_eleccion'] or c['que_b3']}"
                 f"  -> {c['desajuste']}")
    # lo que B3 tenía mal y la elección ya arregló
    arr = [c for c in cs if c.get("peso_b3", 0) > 0 and c["peso"] == 0]
    if arr:
        L += ["", "## Lo que B3 (estilo_b.txt) tenía de otra familia y la elección de hoy ya arregló"]
        for c in arr:
            L.append(f"{c['song']:02X}/{c['track']} muestra {c['srcn']:2d}  {c['familia']:8s} B3 {c['b3']} ({c['que_b3']}) "
                     f"-> hoy {c['eleccion']} ({c['que_eleccion']})")
    if todo:
        L += ["", "## Todas"]
        for c in cs:
            L.append(f"{c['song']:02X}/{c['track']} muestra {c['srcn']:2d} {c['familia']:8s} {c['estado']:10s} "
                     f"parte {100 * c['parte']:5.1f} % B3 {c['b3'] or '-':8s} elección {c['eleccion'] or '-':8s} "
                     f"{c['que_eleccion'] or c['que_b3']}  {c['desajuste']}")
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------------------------------------ la entrega
LEEME = """MegaMetroid — las familias de los instrumentos del SNES, para clasificarlas de oído ({version})

Cada muestra del SNES (un instrumento: el conjunto de música y su número, CONJ_SRCN) está sola en muestras/:
  CONJ_SRCN_1_nota.mp3       una nota tocada por el SNES (con su envolvente y su altura de verdad, sin eco)
  CONJ_SRCN_2_sola.mp3       6 segundos de la canción donde más suena, solo esa muestra (con el eco del SNES)
  CONJ_SRCN_3_cancion.mp3    los mismos 6 segundos con toda la canción
(La pista de cada fragmento está en la planilla, columna fragmento.)

La planilla (planilla.csv para la hoja de cálculo, separada por punto y coma; planilla.txt para leer):
  conjunto, srcn          la muestra
  canciones               dónde suena
  reglas, confianza       lo que dice el clasificador por reglas (tools/snd/familias.py)
  clap, confianza_clap    lo que dice LAION CLAP (vacío si no se pudo usar)
  estado                  confirmada: ya la confirmaste de oído (familias_confirmadas.txt)
                          segura: las reglas y CLAP dicen lo mismo
                          probable: las reglas solas, con 80 % de confianza o más (CLAP dice otra cosa o no está)
                          a escuchar: las reglas con menos de 80 %
                          CLAP solo confirma, no decide: en los 6 casos confirmados de oído acertó 2 (las reglas, 6)
  b3, hoy                 la familia del instrumento Genesis que le da hoy el estilo B (B3 y la elección); "-": esa
                          canción todavía no tiene estilo (suena como siempre)
  desajuste               sí: la familia de la muestra no es la del instrumento de la Genesis
  misma_muestra           la misma grabación en otros conjuntos (suena igual, salvo la envolvente)
  familia_segun_oido      VACÍA: para llenar

Cómo llenarla: escucha primero las de "a escuchar" y las de desajuste "sí" (la planilla va en ese orden). En
familia_segun_oido escribe una de estas: {familias}. Si no estás seguro, déjala vacía o escribe "?" y una nota.
Después se pasa cada fila llena a tools/snd/familias_confirmadas.txt (CONJ SRCN familia  # nota), que manda sobre
el clasificador. Recién entonces se cambian los instrumentos de la Genesis que no coinciden.

Los audios salen de tu ROM: no se comparten ni van a git.
"""


def entrega(rom, carpeta):
    import csv
    import subprocess
    R = cargar()
    M = por_muestra(R)
    filas = clasificar(R)
    cs = coherencia(filas, R)
    carpeta = Path(carpeta).resolve()
    mu = carpeta / "muestras"
    mu.mkdir(parents=True, exist_ok=True)
    spc = mksnd.Spc(rom, WORK / "spc")
    por = {}
    for c in cs:
        por.setdefault((c["song"], c["srcn"]), []).append(c)
    orden = sorted(filas, key=lambda k: (filas[k]["estado"] not in ("a escuchar",),
                                         not any(c["peso"] >= 1 for c in por.get(k, [])),
                                         -max([c["parte"] for c in por.get(k, [])] or [0]), k))
    tabla = []
    for k in orden:
        f, m = filas[k], M[k]
        tag = f"{k[0]:02X}_{k[1]:02d}"
        tr = max(m["frags"], key=lambda t: m["usos"][t].get("energia", 0))
        if m["audios"]:
            a = max(m["audios"], key=len).astype(np.float64)
            T.guardar_audio(mu / f"{tag}_1_nota", a * (0.8 * 32767 / max(np.abs(a).max(), 1)))
        for i, solo in ((2, True), (3, False)):
            try:
                y = fragmento_audio(rom, k[0], tr, k[1], m["frags"][tr], solo, spc).astype(np.float64)
            except Exception as e:                      # noqa: BLE001
                log(f"{tag}: sin fragmento ({e})")
                continue
            if np.abs(y).max() > 0:
                T.guardar_audio(mu / f"{tag}_{i}_{'sola' if solo else 'cancion'}", y * (0.8 * 32767 / np.abs(y).max()))
        cc = por.get(k, [])
        b3 = sorted({c["b3"] for c in cc if c["b3"]})
        hoy = sorted({c["que_eleccion"] for c in cc if c["que_eleccion"]}) or sorted({c["que_b3"] for c in cc})
        des = "sí" if any(c["peso"] >= 1 for c in cc) else ("vecina" if any(c["peso"] > 0 for c in cc) else
                                                               ("n/a" if all(c["b3"] is None for c in cc) else "no"))
        tabla.append(dict(
            conjunto=f"{k[0]:02X}", srcn=k[1],
            canciones=", ".join(f"{k[0]:02X}/{t} {nombre_cancion(k[0], t)}" for t in m["pistas"]),
            fragmento=f"{k[0]:02X}/{tr} desde {m['frags'][tr][0] / FPS:.1f} s",
            reglas=f["reglas"], confianza=f"{100 * f['conf_reglas']:.0f}",
            clap=f.get("clap") or "", confianza_clap=f"{100 * f['conf_clap']:.0f}" if f.get("clap") else "",
            estado=f["estado"], b3=", ".join(b3) or "-", hoy="; ".join(hoy), desajuste=des,
            parte=f"{100 * max([c['parte'] for c in cc] or [0]):.1f}",
            misma_muestra=", ".join(f"{g[0]:02X} {g[1]}" for g in f["gemelas"]),
            razones="; ".join(f["razones"]), familia_segun_oido=""))
    cols = list(tabla[0])
    with open(carpeta / "planilla.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, cols, delimiter=";")
        w.writeheader()
        w.writerows(tabla)
    L = [f"{'mu':6s} {'reglas':8s} {'conf':>4s} {'clap':8s} {'estado':11s} {'b3':10s} {'desaj':6s} {'parte':>5s} "
         f"{'misma muestra':20s} {'oído':6s} canciones"]
    for t in tabla:
        L.append(f"{t['conjunto']} {t['srcn']:2d}  {t['reglas']:8s} {t['confianza']:>3s}% {t['clap'] or '-':8s} "
                 f"{t['estado']:11s} {t['b3'][:10]:10s} {t['desajuste']:6s} {t['parte']:>5s} {t['misma_muestra'][:20]:20s} "
                 f"______ {t['canciones'][:70]}")
        L.append(f"{'':9s}por qué: {t['razones'][:300]}")
    (carpeta / "planilla.txt").write_text("# Las familias de las muestras del SNES: planilla para clasificar de oído "
                                          "(LEEME.txt)\n# parte: % de la energía de la canción donde más suena\n\n"
                                          + "\n".join(L) + "\n")
    version = subprocess.run(["sh", str(T.ROOT / "tools" / "version.sh")], capture_output=True, text=True).stdout.strip()
    (carpeta / "LEEME.txt").write_text(LEEME.format(version=version, familias=", ".join(FAMILIAS)))
    (carpeta / "coherencia.txt").write_text(tabla_coherencia(cs, todo=True))
    (carpeta / "familias.txt").write_text(tabla_familias(filas))
    (carpeta / "aceptacion.txt").write_text(aceptacion(clasificar(R, usar_confirmadas=False))[0])
    zp = carpeta.parent / f"Megametroid_{version}_FAMILIAS.zip"
    if zp.exists():
        zp.unlink()
    subprocess.run(["zip", "-qr", str(zp), carpeta.name], cwd=str(carpeta.parent), check=True)
    log(f"{len(tabla)} muestras; {zp}")
    return zp


# ------------------------------------------------------------------------------------------------ main
def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        print(__doc__)
        return 2
    rom = Path(args[0])

    def opt(name, default=None):
        return args[args.index(name) + 1] if name in args else default
    lista = canciones(opt("--canciones"))
    if "--rasgos" in args:
        rasgos_todas(rom, lista, "--rehacer" in args)
        return 0
    if "--aceptacion" in args:
        txt, ok = aceptacion(clasificar(usar_confirmadas=False))
        print(txt, end="")
        return 0 if ok == len(ACEPTACION) else 1
    if "--clap" in args:
        res, porque = clap_clasificar(rom)
        if porque:
            print(f"CLAP no disponible: {porque}. Sigue con las reglas.")
            return 1
        txt, _ = clap_variantes(rom)
        (WORK / "clap_variantes.txt").write_text(txt)
        print(txt, end="")
        return 0
    if "--entrega" in args:
        entrega(rom, opt("--entrega"))
        return 0
    if "--coherencia" in args and opt("--contra"):
        # la coherencia con el estilo B de otra versión (git show COMMIT:...): para ver que encuentra lo que estaba mal
        import subprocess
        global CONTRA
        tmp = []
        try:
            for f in ("estilo", "eleccion"):
                q = subprocess.run(["git", "show", f"{opt('--contra')}:tools/snd/{f}_b.txt"], capture_output=True,
                                   cwd=str(T.ROOT))
                t = HERE / f"{f}_viejo_prueba.txt"
                t.write_bytes(q.stdout if q.returncode == 0 else b"")
                tmp.append(t)
            CONTRA = "viejo_prueba"
            txt = tabla_coherencia(coherencia(clasificar(usar_confirmadas="--sin-confirmadas" not in args)))
        finally:
            for t in tmp:
                t.unlink()
        print(f"# contra estilo_b.txt y eleccion_b.txt de {opt('--contra')}")
        print(txt, end="")
        return 0
    if "--coherencia" in args:
        txt = tabla_coherencia(coherencia(clasificar(usar_confirmadas="--sin-confirmadas" not in args)), "--todo" in args)
        if opt("--tabla"):
            Path(opt("--tabla")).write_text(txt)
        print(txt, end="")
        return 0
    if "--clasificar" in args:
        txt = tabla_familias(clasificar(usar_confirmadas="--sin-confirmadas" not in args))
        if opt("--tabla"):
            Path(opt("--tabla")).write_text(txt)
        print(txt, end="")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
