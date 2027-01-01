#!/usr/bin/env python3
"""MegaMetroid — una canción instrumento por instrumento contra el SNES: el prólogo, el diario de la intro ($36/5;
docs/55, "El prólogo"), y el título ($03/5; docs/55, "El título, repaso completo") con --cancion 0x03/5.

Cada instrumento del SNES de la canción (una muestra BRR, CONJ SRCN) con lo que tiene B3 y con cada variante
(tools/snd/variantes_b.txt), medido contra el SNES con las medidas de tools/snd/plato.py (timbres.medidas: la
sonoridad K dentro de la mezcla, la envolvente de cada golpe o nota, el brillo, el espectro, la armonía de la canción
entera) y además el paneo (la diferencia derecha-izquierda cada 0,1 s del instrumento solo).

Las muestras del SNES (las midió `--inventario`; docs/55):
  24  piano grave, el ostinato del principio (0-23,4 s y 50,3-72,5 s): la misma muestra que la 25
  25  piano grave sostenido: los golpes grandes de 5,47, 14,4, 54,6 y 63,6 s (tres voces, 4,6 s, con un fundido)
  27  piano, los acordes cortos desde 23,5 s
  31  timbal (un timbal de orquesta de verdad: modos 1, 1,5, 2): el golpe de 5,47 y 14,4 s y los redobles desde 23,5 s
  36  voces (un "uh" de coro), desde 7,6 s
  11  pad, desde 23,5 s
  34  hi-hat cerrado

Las del título (--cancion 0x03/5; en el juego suena 0-39 s por vuelta: la línea de tiempo del título):
  30  el "sonar": una nota fija ($533) a la izquierda y 8 cuadros después a la derecha, cada 1,1 s (0-20 s)
  31  la misma muestra que 29/30 (una grabación de 205 ms con lazo), acordes que se abren con fundidos (2,9-23,8 s)
  29  la misma muestra, un arpegio de 4 notas (14,6-15,4 s)
  24  el acorde sostenido del lazo (desde 24,6 s; voces 1-6, 1,6 s)
  25, 26  el lead (voces 0, 1, con eco): 25 una nota corta y 0,39 s después la 26, cada 2 s desde 25,2 s
  28  el plato suspendido (aprobado: plato_pcm)

Uso (--cancion 0x03/5 antes de lo demás para el título; sin él, el prólogo):
  prologo.py sm.smc --inventario                       las voces del SNES: muestra, tiempos, volumen, paneo, eco
  prologo.py sm.smc --medir [--solo 24,31] [--variantes b,piano] [--audio carpeta]   la tabla (y los instrumentos
                                                       solos en la carpeta); --variantes: solo esas y la de hoy
  prologo.py sm.smc --cancion 0x24/7 --inventario      cualquier otra canción (Ceres: 2D/5-8, 24/5, 24/7): las muestras
                                                       con la variante de eleccion_b.txt y las de variantes_b.txt
  prologo.py sm.smc --cancion 0x03/5 --snes-titulo snes.wav      el título en el SNES como en el juego (con los
                                                                      chillidos del bebé), la pista en el cuadro 2
  prologo.py sm.smc --alinear snes.wav genesis.wav     el cuadro de la consola en que empieza la pista en la Genesis
  prologo.py sm.smc --juego snes.wav etiqueta=genesis.wav[:cuadro] ... [--audio carpeta] [--snes-desde 23] [--dur 112]
                                                       la canción grabada en el
                                                                      juego, contra el SNES (y los audios)
Todo lo que graba va a work/snd/prologo/ y a la carpeta: son grabaciones del juego, no van a git."""
import io
import contextlib
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mksnd                                           # noqa: E402
import plato                                           # noqa: E402
import timbres as T                                    # noqa: E402

SONG, TRACK = 0x36, 5
WORK = T.ROOT / "work" / "snd" / "prologo"
NOMBRE, PREFIJO, CUADRO = "El prólogo ($36/5)", "prologo", 703
PCM_SRCN = 31                                          # (la muestra que va por el PCM: sus KB en la tabla)
FS = T.FS
ROM_ACTUAL = None
FPS = 32000.0 / 534                                    # (un cuadro del SPC: 534 muestras a 32 kHz)

# muestra: (qué es, la variante de B3 antes del 2026-12-30, las variantes para elegir)
INSTR = {
    24: ("piano grave (el ostinato)", "media", ["piano", "piano_fiel"]),
    25: ("piano grave sostenido (los golpes grandes)", "media", ["b_env", "piano", "piano_fiel", "piano2"]),
    27: ("piano (los acordes cortos)", "media", ["piano", "piano_fiel"]),
    31: ("timbal", "b", ["timbal_pcm", "timbal_snes", "timbal_fm"]),
    36: ("voces (coro)", "sega", ["coro", "coro_fiel"]),
    11: ("pad", "fiel", []),
    34: ("hi-hat cerrado", "b", []),
}
NOMBRE_B3 = {24: "b_pizz", 25: "b_catedral", 27: "b_cuerdas", 31: "b_timbal (FM)", 36: "b_flauta", 11: "b_pad",
             34: "ruido del PSG"}

# el título ($03/5): (qué es, la variante de hoy en eleccion_b.txt antes del repaso, las variantes para elegir)
INSTR_TITULO = {
    30: ("el sonar (nota fija L y R, 0-20 s)", "media", ["media_d", "fiel_s", "fiel", "psg"]),
    31: ("acordes con fundidos (2,9-23,8 s)", "fiel", ["b_env_s", "b_env", "media"]),
    29: ("arpegio (14,6-15,4 s)", "media", ["b_env_s", "b_env"]),
    25: ("lead, la nota corta (desde 25,2 s)", "media", ["media_s", "b_env"]),
    26: ("lead, la nota larga (desde 25,6 s)", "media", ["media_s", "b_env"]),
    24: ("acorde sostenido (desde 24,6 s)", "b_env", ["b_env_d", "b_env_d_bajo", "b"]),
    28: ("plato suspendido (aprobado)", "plato_pcm", []),
}
NOMBRE_B3_TITULO = {30: "b_celesta", 31: "b_coro", 29: "b_coro", 24: "b_catedral", 25: "b_flauta", 26: "b_flauta",
                    28: "plato_pcm"}
TRAMOS_TITULO = [(0.0, 2.8, "el sonar solo"), (2.8, 8.4, "entran los acordes"), (8.4, 14.5, "el plato agudo y los acordes"),
                 (14.5, 20.3, "el arpegio y el sonar que se apaga"), (20.3, 25.2, "los acordes del final de la entrada"),
                 (25.2, 39.0, "el lazo: acorde, lead y plato grave")]


def usar(cancion):
    """--cancion 0xSS/T: el título ($03/5) o el prólogo ($36/5)"""
    global SONG, TRACK, WORK, NOMBRE, PREFIJO, CUADRO, INSTR, NOMBRE_B3, TRAMOS, PCM_SRCN
    song, track = (int(x, 0) for x in cancion.split("/"))
    if (song, track) == (0x03, 5):
        SONG, TRACK, NOMBRE, PREFIJO, CUADRO, PCM_SRCN = song, track, "El título ($03/5)", "titulo", 407, 28
        WORK = T.ROOT / "work" / "snd" / "titulo"
        INSTR, NOMBRE_B3, TRAMOS = INSTR_TITULO, NOMBRE_B3_TITULO, TRAMOS_TITULO
    elif (song, track) != (0x36, 5):
        SONG, TRACK, CUADRO = song, track, 0
        NOMBRE = CANCIONES.get((song, track), (f"${song:02X}/{track}", None))[0]
        PREFIJO = f"{song:02x}_{track}"
        WORK = T.ROOT / "work" / "snd" / "ceres" / PREFIJO
        INSTR, NOMBRE_B3 = instr_generico(song, track)
        TRAMOS = CANCIONES.get((song, track), (None, None))[1] or [(t, t + 10.0, f"{t:.0f}-{t + 10:.0f} s")
                                                                    for t in range(0, 120, 10)]
        PCM_SRCN = -1


# las demás canciones (Ceres; docs/55, "Ceres, repaso completo"): el nombre y los tramos para --juego
CANCIONES = {
    (0x2D, 5): ("El vuelo a Ceres ($2D/5)", None),
    (0x2D, 6): ("Ceres, la estación ($2D/6)", None),
    (0x2D, 7): ("Ceres explota y el viaje a Zebes ($2D/7)", None),
    (0x2D, 8): ("Ceres explota con Samus dentro ($2D/8)", None),
    (0x24, 5): ("La pelea con Ridley ($24/5)", None),
    (0x24, 7): ("La huida de Ceres ($24/7)", None),
}


def instr_generico(song, track):
    """las muestras de la canción en el SNES, cada una con la variante de hoy (eleccion_b.txt; b si no está) y las
    demás de variantes_b.txt; qué es: el instrumento del estilo B (estilo_b.txt)"""
    tab, _ = mksnd.read_style("b")
    choice = mksnd.read_choice("b")
    var = mksnd.read_variants("b")
    c = T.Cancion(ROM_ACTUAL, song, track, mksnd.Spc(ROM_ACTUAL, WORK / "spc"))
    V = c.V
    instr, nombre = {}, {}
    for s in sorted(set(V["srcn"][V["kon"]].tolist())):
        if not c.notas(s):
            continue
        line = tab.get((song, s), {})
        b = line.get("usa") or line.get("pcm") or line.get("tipo") or "?"
        hoy = choice.get((song, s), "b")
        vs = sorted({n for (cj, sr, n) in var if cj == song and sr == s and n not in ("eleccion", hoy)})
        if hoy != "b":
            vs = ["b"] + vs
        instr[s] = (f"{b}", hoy, vs)
        nombre[s] = b
    return instr, nombre


def _contexto(srcn):
    plato.SONG, plato.TRACK, plato.SRCN = SONG, TRACK, srcn
    plato.WORK = WORK / f"{srcn}"


def inventario(rom):
    """las voces del SNES de la canción, muestra por muestra"""
    c = T.Cancion(rom, SONG, TRACK, mksnd.Spc(rom, WORK / "spc"))
    V, n = c.V, c.end
    L = [f"# {NOMBRE} en el SNES: {n} cuadros hasta el lazo ({n / FPS:.1f} s; vuelve al cuadro "
         f"{c.loop[0] if c.loop else 0}, {c.loop[0] / FPS if c.loop else 0:.2f} s)",
         "# volumen: el del DSP de la voz (de 127); paneo: derecha contra izquierda (dB); eco: la parte del tiempo con EON"]
    for s in sorted(set(V["srcn"][V["kon"]].tolist())):
        nt = [x for x in c.notas(s)]
        if not nt:
            continue
        ons = sorted({x["on"] for x in nt})
        segs, a, p = [], ons[0], ons[0]
        for x in ons[1:]:
            if x - p > 120:
                segs.append((a, p))
                a = x
            p = x
        segs.append((a, p))
        m = (V["srcn"][:n] == s) & (V["env"][:n] > 0)
        Lv, Rv = np.abs(V["volL"][:n][m]), np.abs(V["volR"][:n][m])
        pdb = 20 * np.log10((Rv + 1) / (Lv + 1))
        eco = float(V["eon"][:n][m].mean()) if m.any() else 0.0
        voces = sorted({x["voz"] for x in nt})
        dur = np.median([(x["fin"] - x["on"]) / FPS for x in nt])
        L.append(f"muestra {s:2d}: {INSTR.get(s, ('?',))[0]}; {len(nt)} notas en las voces {voces}; dura (mediana) "
                 f"{dur:.2f} s; volumen {Lv.min():.0f}-{max(Lv.max(), Rv.max()):.0f}; paneo {np.percentile(pdb, 5):+.1f} a "
                 f"{np.percentile(pdb, 95):+.1f} dB; eco {100 * eco:.0f} %; alturas ${min(x['pitch'] for x in nt):03X}-"
                 f"${max(x['pitch'] for x in nt):03X}")
        L.append("    suena: " + ", ".join(f"{a / FPS:.2f}-{(b + 1) / FPS:.2f} s" for a, b in segs))
        # (los deslizamientos de volumen y paneo: cambios de volL/volR dentro de una nota)
        sl = 0
        for x in nt:
            vl = V["volL"][x["on"]:x["fin"], x["voz"]]
            vr = V["volR"][x["on"]:x["fin"], x["voz"]]
            if len(vl) > 1 and (np.ptp(vl) > 2 or np.ptp(vr) > 2):
                sl += 1
        if sl:
            L.append(f"    {sl} notas con el volumen o el paneo que se mueve dentro de la nota (fundidos)")
    return "\n".join(L) + "\n"


def paneo(x, h=None):
    """la diferencia derecha-izquierda (dB) cada 0,1 s donde suena (40 dB debajo del máximo): (curva, máscara)"""
    h = h or int(FS * 0.1)
    k = len(x) // h
    e = np.mean(x[:k * h].reshape(k, h, 2) ** 2, axis=1) + 1e-6
    tot = 10 * np.log10(e.sum(1))
    d = 10 * np.log10(e[:, 1] / e[:, 0])
    return d, tot > tot.max() - 40


def medir(rom, solo=None, audio=None, solo_var=None):
    filas_todas, textos = [], []
    for s, (que, b3, vs) in INSTR.items():
        if solo and s not in solo:
            continue
        if solo_var is not None:                       # (--variantes: solo esas, además de la de hoy)
            vs = [v for v in vs if v in solo_var]
        _contexto(s)
        guard = {}
        real = plato.escribir_audios
        plato.escribir_audios = lambda carpeta, t, s_todo, s_solo, audios, gs: guard.update(
            t=t, s_todo=s_todo, s_solo=s_solo, audios=audios, gs=gs)
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                filas, _ = plato.medir(rom, [b3] + vs, None, audio=Path("."))
        finally:
            plato.escribir_audios = real
        ds, ms = paneo(guard["s_solo"])
        for f in filas:
            g_solo = guard["audios"][f["v"]][1]
            dg, mg = paneo(g_solo)
            k = min(len(ds), len(dg))
            m = ms[:k] & mg[:k]
            f["pan"] = float(np.mean(np.abs(ds[:k][m] - dg[:k][m]))) if m.any() else 0.0
            f["pan_cor"] = float(np.corrcoef(ds[:k][m], dg[:k][m])[0, 1]) if m.sum() > 3 and np.std(dg[:k][m]) > 0 \
                else float("nan")
            f["srcn"], f["que"], f["b3"] = s, que, f["v"] == b3
        filas_todas += filas
        if audio:
            audios_instrumento(Path(audio), s, que, b3, guard)
            (Path(audio) / f"tiempos_{s}.txt").write_text(tiempos(s, guard["gs"]))
    return filas_todas


def tabla(filas):
    L = [f"# {NOMBRE}, cada instrumento contra el SNES (tools/snd/prologo.py --medir); de lo peor a lo mejor (B3)",
         "# mezcla: la sonoridad K del instrumento solo contra la canción entera, Genesis (SNES); nota 0-100 (timbres.py);",
         "# env: la envolvente de cada nota o golpe (dB); sube/cuerpo/dura: ms (Genesis/SNES); brillo: centroide (Hz) y la",
         "# diferencia en octavas; espectro: bandas mel (dB); canal: la parte del tiempo en que tiene canal; croma: la armonía",
         "# de la canción entera contra el SNES; paneo: la diferencia media de la curva derecha-izquierda (dB) y su correlación",
         ""]
    b3 = sorted([f for f in filas if f["b3"]], key=lambda f: f["nota"])
    L.append(f"{'muestra':8s} {'qué es':42s} {'variante':28s} {'mezcla':>13s} {'nota':>4s} {'env':>5s} {'sube':>9s} "
             f"{'cuerpo':>10s} {'dura':>10s} {'brillo Hz':>16s} {'espectro':>8s} {'canal':>5s} {'croma':>5s} {'paneo':>11s}")
    for f0 in b3:
        for f in [f0] + [x for x in filas if x["srcn"] == f0["srcn"] and not x["b3"]]:
            nombre = f"B3 {f['v']} ({NOMBRE_B3.get(f['srcn'], '')})" if f["b3"] else f["v"]
            L.append(f"{f['srcn']:<8d} {f['que'] if f['b3'] else '':42s} {nombre[:28]:28s} {f['mezcla_g']:+5.1f} "
                     f"({f['mezcla_s']:+5.1f}) {f['nota']:4.0f} {f['envolvente_db']:5.1f} {f['at_g']:4.0f}/{f['at_s']:<4.0f} "
                     f"{f['c6_g']:5.0f}/{f['c6_s']:<4.0f} {f['du_g']:5.0f}/{f['du_s']:<4.0f} "
                     f"{f['cent_g']:5.0f}/{f['cent_s']:<4.0f}{f['brillo_oct']:+5.2f} {f['espectro_db']:8.1f} "
                     f"{100 * f['cob']:4.0f}% {f['croma']:5.3f} {f['pan']:4.1f} {f['pan_cor']:+5.2f}"
                     + (f"  PCM {f['pcm'] // 1024} KB" if f["pcm"] and f["srcn"] == PCM_SRCN else ""))   # (el de la pista: el del timbal)
        L.append("")
    return "\n".join(L) + "\n"


def tiempos(s, gs):
    L = [f"Cuándo suena la muestra {s} ({INSTR[s][0]}) en el SNES: segundos desde que empieza la canción ({NOMBRE})",
         "(la voz, la altura del DSP, el nivel contra la nota más fuerte y lo que dura).", ""]
    for g in gs:
        L.append(f"  {g['on'] / FPS:7.2f} s  voz {g['voz']}  altura ${g['pitch']:03X}  {g['db']:6.1f} dB  "
                 f"dura {(g['fin'] - g['on']) / FPS:.2f} s")
    return "\n".join(L) + "\n"


def _norm(*xs):
    top = max(np.abs(x).max() for x in xs)
    return 0.9 * 32767 / top if top > 0.9 * 32767 else 1.0


def audios_instrumento(carpeta, s, que, b3, guard):
    """el instrumento solo: SNES, B3 y cada variante (cada uno tan fuerte como su canción contra el SNES), y cada uno
    con el SNES a la izquierda y la Genesis a la derecha"""
    d = carpeta / "instrumentos"
    d.mkdir(parents=True, exist_ok=True)
    s_solo = guard["s_solo"]
    k = _norm(guard["s_todo"])
    T.guardar_audio(d / f"{s}_0_snes", s_solo * k)
    for i, (v, (g_todo, g_solo, off)) in enumerate(guard["audios"].items(), 1):
        g = 10 ** (-off / 20)
        nombre = "b3" if v == b3 else v
        T.guardar_audio(d / f"{s}_{i}_{nombre}", g_solo * g * k)
        T.guardar_audio(d / f"{s}_{i}_{nombre}_snes_izq_genesis_der",
                        np.stack([s_solo.mean(1), (g_solo * g)[:len(s_solo)].mean(1)], 1) * k)


# ---------------------------------------------------------------- la canción en el juego
def leer(p):
    with wave.open(str(p)) as w:
        r = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, w.getnchannels()).astype(float)
    return x, r


MD_FPS = 53693175 / (3420 * 262)
TRAMOS = TRAMOS_PROLOGO = [(0.0, 5.4, "el piano grave solo"), (5.4, 7.5, "el golpe grande (piano sostenido y timbal)"),
          (7.5, 23.4, "entran las voces"), (23.4, 50.2, "los acordes de piano, el pad y los redobles del timbal"),
          (50.2, 72.6, "vuelve el ostinato del piano grave"), (72.6, 108.0, "otra vez los acordes y los redobles")]


def por_tramos(a, b, f, bloque=100, lags=6):
    """la medida f cada 10 s (bloques de 0,1 s), con el mejor desfase de hasta 0,6 s en cada bloque: el reloj del
    SNES y el de la Genesis no van igual (en 100 s se corren unas décimas), y un redoble cada 8 cuadros se ve muy
    distinto con 0,1 s de desfase; el promedio de los bloques"""
    n = min(len(a), len(b))
    out = []
    for i in range(lags, n - bloque - lags, bloque):
        out.append(max(f(a[i:i + bloque], b[i + l:i + l + bloque]) for l in range(-lags, lags + 1)))
    return float(np.mean(out))


def juego(snes_wav, gens, snes_desde=23, dur=112.0, carpeta=None):
    """las grabaciones del juego: el SNES (snesref.py, la pista pedida `snes_desde` cuadros después del principio) y
    cada Genesis (retrorun, desde el cuadro de consola en que pide la pista). Todo a 32 040 Hz"""
    s, r = leer(snes_wav)
    s = T.to_fs(s[int(snes_desde * 534 / 32000.0 * r):], r)[:int(dur * FS)]
    L = [f"# {NOMBRE} grabado en el juego (el SNES: el motor del PC con el N-SPC del decomp, con los efectos; la Genesis:",
         "# la ROM de prueba de la intro en Genesis Plus GX), desde que se pide la pista. sonoridad: la canción entera",
         "# contra el SNES; tramos: cada tramo contra la canción entera, Genesis menos SNES (dB); croma: la armonía cada",
         "# 0,1 s (1 igual); env: el volumen cada 0,1 s (correlación del log); las dos cada 10 s, con el mejor desfase de",
         "# hasta 0,6 s (los relojes no van igual); paneo: la diferencia media de la curva",
         "# derecha-izquierda (dB); agudos: lo de arriba de 4 kHz contra todo, Genesis menos SNES (dB)", ""]
    ks = plato.son(s)
    cs = T.croma_rapido(s.mean(1))
    es = np.log(T.env_rapido(s.mean(1)))
    ds, ms = paneo(s)
    out = {}
    if carpeta:
        carpeta = Path(carpeta)
        carpeta.mkdir(parents=True, exist_ok=True)
        k = 0.9 * 32767 / max(np.abs(s).max(), 1)
        T.guardar_audio(carpeta / f"{PREFIJO}_0_snes", s * k)
    for i, (name, (p, cuadro)) in enumerate(gens.items(), 1):
        g, r = leer(p)
        g = T.to_fs(g[int(cuadro / MD_FPS * r):], r)[:int(dur * FS)]
        n = min(len(s), len(g))
        a, b = s[:n], g[:n]
        kg = plato.son(b)
        cg = T.croma_rapido(b.mean(1))
        cr = por_tramos(cs, cg, lambda a_, b_: float(np.nanmean(T.corr_filas(a_, b_))))
        eg = np.log(T.env_rapido(b.mean(1)))
        ev = por_tramos(es, eg, lambda a_, b_: float(np.corrcoef(a_, b_)[0, 1]))
        dg, mg = paneo(b)
        k3 = min(len(ds), len(dg))
        m = ms[:k3] & mg[:k3]
        pan = float(np.mean(np.abs(ds[:k3][m] - dg[:k3][m])))

        def agudos(x):
            X = np.abs(np.fft.rfft(x.mean(1)[:FS * 60])) ** 2
            f = np.fft.rfftfreq(min(len(x), FS * 60), 1 / FS)
            return 10 * np.log10(X[f > 4000].sum() / X.sum())
        tr = []
        for t0, t1, _ in TRAMOS:
            i0, i1 = int(t0 * FS), int(t1 * FS)
            tr.append((plato.son(b[i0:i1]) - kg) - (plato.son(a[i0:i1]) - ks))
        if carpeta:                                   # (la Genesis tan fuerte como el SNES)
            gg = b * 10 ** (-(kg - ks) / 20) * k
            T.guardar_audio(carpeta / f"{PREFIJO}_{i}_{name}", gg)
            T.guardar_audio(carpeta / f"{PREFIJO}_{i}_{name}_snes_izq_genesis_der", np.stack([a.mean(1) * k, gg.mean(1)], 1))
        out[name] = dict(son=kg - ks, croma=cr, env=ev, pan=pan, agudos=agudos(b) - agudos(a), tramos=tr)
        L.append(f"{name:24s} sonoridad {kg - ks:+5.1f} dB  croma {cr:.3f}  env {ev:.3f}  paneo {pan:4.1f} dB  agudos "
                 f"{out[name]['agudos']:+5.1f} dB  tramos " + " ".join(f"{x:+5.1f}" for x in tr))
    L += ["", "# los tramos (segundos desde que empieza la canción): " +
          "; ".join(f"{a:.1f}-{b:.1f} {t}" for a, b, t in TRAMOS)]
    return "\n".join(L) + "\n", out


def snes_titulo(rom, salida, cola_s=3.0):
    """el título en el SNES como en el juego: la pista 5 del $03 y los chillidos del bebé (sfx de la biblioteca 3) en
    los cuadros de la línea de tiempo del título (res/gen/md/front/title_data.c, de tu ROM), hasta que la secuencia
    vuelve a empezar. La pista se pide en el cuadro 2 del SPC (--snes-desde 2)"""
    import re
    src = (T.ROOT / "res" / "gen" / "md" / "front" / "title_data.c").read_text()

    def val(name):
        return re.search(rf"{name}\s*=\s*(\d+)", src).group(1)

    def arr(name):
        return [int(x, 0) for x in re.search(rf"{name}\[\]\s*=\s*\{{([^}}]*)\}}", src).group(1).split(",")]
    m0, total = int(val("g_title_music_frame")), int(val("g_title_frames"))
    lines = ["f 1", f"up {SONG:#04x}", "f 2", f"p 0 {TRACK}"]
    for fr, sx in zip(arr("g_title_cry_frame"), arr("g_title_cry_sfx")):
        if fr >= m0:
            lines += [f"f {2 + fr - m0}", f"p 3 {sx:#04x}"]
    lines.append(f"f {2 + total - m0 + int(cola_s * 60)}")
    spc = mksnd.Spc(rom, WORK / "spc")
    g = Path(salida).with_suffix(".txt")
    g.parent.mkdir(parents=True, exist_ok=True)
    g.write_text("\n".join(lines) + "\n")
    import subprocess
    subprocess.run([str(spc.exe), rom, str(g), str(salida), "-"], check=True)
    return (total - m0) / 60.0


def alinear_juego(snes_wav, gen_wav, snes_desde=2, buscar=(0, 40)):
    """el cuadro de la consola en que empieza la pista en la grabación de la Genesis (cuando la traza no lo dice, como en
    el título): la correlación de la envolvente (cada cuadro) de los primeros 20 s"""
    s, r = leer(snes_wav)
    s = T.to_fs(s[int(snes_desde * 534 / 32000.0 * r):], r)
    g, rg = leer(gen_wav)
    g = T.to_fs(g, rg)
    h = FS / MD_FPS

    def env(x):
        k = int(len(x) / h)
        m = x.mean(1)
        return np.log(np.array([np.sqrt(np.mean(m[int(i * h):int((i + 1) * h)] ** 2)) for i in range(k)]) + 1)
    es, eg = env(s[:int(20 * FS)]), env(g[:int((buscar[1] + 25) * FS)])
    best = max(range(int(buscar[0] * MD_FPS), int(buscar[1] * MD_FPS)),
               key=lambda c: np.corrcoef(es, eg[c:c + len(es)])[0, 1] if c + len(es) <= len(eg) else -1)
    return best


def main():
    global ROM_ACTUAL
    a = sys.argv[1:]
    rom = ROM_ACTUAL = a[0]

    def opt(k, d=None):
        return a[a.index(k) + 1] if k in a else d
    if "--cancion" in a:
        usar(opt("--cancion"))
    if "--inventario" in a:
        print(inventario(rom))
    if "--snes-titulo" in a:
        print(f"{snes_titulo(rom, opt('--snes-titulo')):.1f} s")
    if "--alinear" in a:
        i = a.index("--alinear")
        print(alinear_juego(a[i + 1], a[i + 2]))
    if "--medir" in a:
        solo = [int(x) for x in opt("--solo").split(",")] if opt("--solo") else None
        carpeta = opt("--audio")
        sv = opt("--variantes").split(",") if opt("--variantes") else None
        txt = tabla(medir(rom, solo, carpeta, sv))
        print(txt)
        if carpeta:
            (Path(carpeta) / "medidas_instrumentos.txt").write_text(txt)
    if "--juego" in a:
        i = a.index("--juego")
        snes = a[i + 1]
        gens = {}
        for x in a[i + 2:]:
            if "=" not in x:
                break
            k, v = x.split("=", 1)
            p, _, c = v.partition(":")
            gens[k] = (p, float(c or CUADRO))
        txt = juego(snes, gens, snes_desde=int(opt("--snes-desde", 23)), dur=float(opt("--dur", 112.0)),
                    carpeta=opt("--audio"))[0]
        print(txt)
        if opt("--audio"):
            (Path(opt("--audio")) / "medidas_juego.txt").write_text(txt)


if __name__ == "__main__":
    main()
