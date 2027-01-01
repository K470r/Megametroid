#!/usr/bin/env python3
"""MegaMetroid — escuchar y medir los estilos de música (docs/55, "Estilos").

Para cada canción: el SNES (el N-SPC del decomp con tu ROM: tools/snd/spcrun.c, con su eco) y la Genesis con una o
más ROM "rocola" (EXPFL=-DMD_SND_ROCOLA: sin el juego, toca el conjunto y la pista que se escriben en md_rocola;
retrorun con RR_WAV). Corta el mismo tramo en todas (la Genesis alineada al SNES por la envolvente), las deja al mismo
volumen (RMS de lo que suena) y las guarda en MP3 (ffmpeg) o WAV. Mide contra el SNES:
  - la altura: croma de 12 notas cada 0,1 s (ventanas de 0,4 s; sndcmp.chroma) y de todo el tramo, y en qué
    transposición da el máximo (0 = las notas no cambiaron);
  - la envolvente: correlación del volumen (dB) cada 0,1 s.

Uso: estilos.py sm.smc carpeta nombre=rocola.bin [nombre=rocola.bin ...]
     estilos.py sm.smc --percusion b carpeta todo=rocola.bin solo=rocola_solo.bin
                                      la percusión sola del SNES y de la Genesis (la rocola armada con
                                      MM_SND_SOLO=percusion), su nivel contra la mezcla, la duración de cada tipo de
                                      golpe y la tabla de cada golpe: segundo, qué es en el SNES y qué suena en la
                                      Genesis (percusion_<canción>.txt)
     estilos.py sm.smc --coherencia b [tabla]  sin grabar: por qué camino va cada golpe de percusión del SNES (un
                                      tipo de golpe siempre por el mismo; ninguno sin nada). tabla: otra versión de
                                      estilo_b.txt (git show 5bdbd36:tools/snd/estilo_b.txt > vieja.txt)
     estilos.py sm.smc --familias [--todo]   la familia de cada muestra del SNES (tools/snd/familias.py: reglas,
                                      CLAP si está, lo confirmado en familias_confirmadas.txt) contra la del
                                      instrumento Genesis de B3 y de la elección, en las 37 canciones: los desajustes
                                      de lo que más suena a lo que menos (antes: familias.py sm.smc --rasgos)
     estilos.py sm.smc --notas a|b    las notas de cada voz del SNES con el estilo contra las de hoy (las mismas
                                      alturas en los mismos cuadros: lo que cambia es solo el instrumento)
  (las ROM se arman con `EXPFL=-DMD_SND_ROCOLA make rom` después de `make snd [MM_SND_ESTILO=a|b]`)
Nada de lo que escribe va a git: son grabaciones del juego."""
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import mksnd                                           # noqa: E402
from sndcmp import MD_FPS, chroma, read_wav            # noqa: E402

# (conjunto, pista, nombre, desde s, segundos): el tramo de cada una (60-90 s o la pista entera)
CANCIONES = [
    (0x03, 5, "titulo", 0, 90),
    (0x36, 5, "prologo", 0, 90),
    (0x2D, 5, "ceres_vuelo", 0, 12),
    (0x2D, 6, "ceres_sala", 0, 30),
    (0x24, 5, "ceres_ridley", 0, 64),
    (0x24, 7, "ceres_huida", 0, 63),
    (0x2D, 7, "ceres_explosion_viaje", 0, 30),
    (0x2D, 8, "ceres_explosion_samus", 0, 11),
    (0x06, 5, "crateria", 0, 86),                      # (docs/55, "Crateria antes de despertar")
    (0x06, 6, "crateria_lluvia", 0, 86),
    (0x06, 7, "crateria_brinstar", 0, 86),
]
RATE = 44100


def resample(x, rin, rout):
    n = int(len(x) * rout / rin)
    return np.interp(np.arange(n) * rin / rout, np.arange(len(x)), x)


def env10(x, r):
    """volumen (RMS) cada 0,1 s"""
    h = int(r * 0.1)
    return np.array([np.sqrt(np.mean(x[i:i + h] ** 2) + 1e-9) for i in range(0, len(x) - h, h)])


def snes(rom, song, track, secs, work, solo=None):
    spc = mksnd.Spc(rom, work)
    frames = int(secs * 60) + 120
    so = f"solo {','.join(str(x) for x in solo)}\n" if solo else ""
    a, _, _ = spc.run(f"{so}f 1\nup {song}\nf 2\np 0 {track}\nf {frames + 2}\n")
    return a[2 * 534:], mksnd.RATE_IN


def genesis(rom, song, track, secs, work):
    sym = subprocess.run(["m68k-linux-gnu-nm", str(Path(rom).with_suffix(".out"))], capture_output=True,
                         text=True).stdout
    addr = [l.split()[0] for l in sym.splitlines() if l.endswith(" md_rocola.0")][0]
    g = Path(work) / "rocola.txt"
    w = Path(work) / "rocola.wav"
    g.write_text(f"hold 30 -\npoke {int(addr, 16) & 0xFFFF:X} {song << 8 | track:X} 2\nhold {int(secs * 60) + 240} -\n")
    subprocess.run([str(ROOT / "tools/bin/retrorun"), str(ROOT / "tools/bin/genesis_plus_gx_libretro.so"), str(rom),
                    str(g)], env=dict(__import__("os").environ, RR_WAV=str(w)), capture_output=True)
    x = np.frombuffer(wave.open(str(w)).readframes(10 ** 9), np.int16).reshape(-1, 2).astype(np.float64)
    return x[int(30 / MD_FPS * RATE):], RATE


def onset(x, r):
    """la primera muestra que suena (1 % del pico de los primeros 8 s): la música empieza desde el silencio"""
    m = np.abs(x.mean(1))[:8 * r]
    return int(np.argmax(m > m.max() * 0.01)) if m.max() > 0 else 0


def align(ref, x, r):
    """corrimiento de x (en muestras) para que empiece donde empieza el SNES"""
    return max(0, onset(x, r) - onset(ref, r))


def level(x):
    m = np.abs(x).mean(1)
    on = m > m.max() * 0.02
    return np.sqrt(np.mean(x[on] ** 2)) if on.any() else 1.0


def save(path, x, r):
    y = np.clip(np.round(x), -32767, 32767).astype("<i2")
    wv = path.with_suffix(".wav")
    with wave.open(str(wv), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(r)
        w.writeframes(y.tobytes())
    mp3 = path.with_suffix(".mp3")
    if subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wv), "-b:a", "192k", str(mp3)]).returncode == 0:
        wv.unlink()
        return mp3
    return wv


def measure(ref, x, r):
    a, b = ref.mean(1), x.mean(1)
    ca, cb = chroma(a, r), chroma(b, r)
    k = min(len(ca), len(cb))
    ea = env10(a, r)
    loud = ea[:k] > ea.max() * 0.05 if len(ea) >= k else np.ones(k, bool)
    cc = [np.corrcoef(ca[i], cb[i])[0, 1] for i in range(k) if loud[min(i, len(loud) - 1)]]
    ma, mb = ca[:k].mean(0), cb[:k].mean(0)
    rot = [np.corrcoef(ma, np.roll(mb, s))[0, 1] for s in range(12)]
    best = int(np.argmax(rot))
    eb = env10(b, r)
    m = min(len(ea), len(eb))
    ce = np.corrcoef(np.log(ea[:m] + 1), np.log(eb[:m] + 1))[0, 1]
    return np.nanmean(cc), rot[0], (best if best <= 6 else best - 12), ce


def bands(x, r):
    """reparto de la energía (dB del total): graves < 250 Hz, medios 250-2000, agudos > 2000"""
    sp = np.abs(np.fft.rfft(x.mean(1)[:r * 60])) ** 2
    fr = np.fft.rfftfreq(min(len(x), r * 60), 1 / r)
    tot = sp.sum() + 1e-9
    return [10 * np.log10(sp[(fr >= a) & (fr < b)].sum() / tot + 1e-9) for a, b in ((20, 250), (250, 2000), (2000, 16000))]


def notas(rom, est):
    """cada nota que toca cada voz del SNES (cuadro, voz, Hz) con el estilo contra hoy"""
    import bateria
    table = mksnd.read_instr_table(HERE / "instrumentos.txt")
    rules = mksnd.read_rules(est)
    tab, pat = mksnd.read_style(est)
    st_tab = dict(table)
    st_tab.update(tab)
    st_tab = mksnd.apply_variant(st_tab, est, mksnd.VARIANTE)   # (MM_SND_VARIANTE: las de tools/snd/timbres.py)
    work = ROOT / "work" / "snd" / "estilos"            # (no la de mksnd.py: se pueden correr a la vez)
    spc = mksnd.Spc(rom, work)
    for song, track, name, _, _ in CANCIONES:
        _, st = mksnd.run_track(spc, song, track, mksnd.MAX_FRAMES, work / f"ram{song:02X}.bin")
        loop = mksnd.find_loop(st)
        play = np.nonzero(st[:, 98])[0]
        end = loop[1] if loop else (int(play[-1]) + 2 if len(play) and play[-1] < len(st) - 2 else len(st))
        ram = (work / f"ram{song:02X}.bin").read_bytes()
        v = st[:end, :96].reshape(-1, 8, 12)
        used = sorted(set(v[:, :, 0][v[:, :, 9] > 0].tolist()))
        res = []
        for T, P, R in ((table, None, None), (st_tab, pat, rules.get((song, track)))):
            instrs = {s: mksnd.make_instr(ram, song, s, T, P) for s in used}
            if R:
                mksnd.apply_track_level(instrs, track)
            want = {m for ins in instrs.values() if ins.kind == "bateria" for _, m in ins.golpes} | \
                {ins.pcm for ins in instrs.values() if ins.kind == "bateria" and ins.pcm}
            drums = {k: b for k, b in bateria.kit(est).items() if k in want} or None
            nt = []
            mksnd.convert_track(st, instrs, loop, end, mksnd.MIX, rules=mksnd.Rules(R, P) if R else None,
                                drums=drums if R else None, notes=nt)
            res.append({(f, vo): (hz, pl) for f, vo, hz, pl in nt if vo < 8})
        h, e = res
        both = set(h) & set(e)
        same = sum(1 for k in both if abs(12 * np.log2(e[k][0] / h[k][0])) < 0.02)
        # (las variantes de timbres.py pueden corregir la afinación de un instrumento unos cents: misma nota)
        cerca = sum(1 for k in both if abs(12 * np.log2(e[k][0] / h[k][0])) < 0.5)
        octava = sum(1 for k in both if abs(12 * np.log2(e[k][0] / h[k][0])) >= 0.5)

        def off(d):                                 # notas que suenan a más de medio semitono de la del SNES
            return sum(1 for hz, pl in d.values() if abs(12 * np.log2(pl / hz)) > 0.5)
        extra = f", la misma nota con la afinación corregida {cerca}, otra nota {octava}" if cerca != same else ""
        print(f"{song:02X}/{track} {name:24s} notas de las voces del SNES: hoy {len(h)}, {est} {len(e)} (en las dos "
              f"{len(both)}, la misma nota del SNES {same}{extra}); fuera de altura (PSG): hoy {off(h)}, {est} {off(e)}")


def golpes(rom, est):
    """las muestras de percusión de cada canción (perc= en estilo_<x>.txt) y sus golpes en el SNES"""
    table = mksnd.read_instr_table(HERE / "instrumentos.txt")
    tab, pat = mksnd.read_style(est)
    st_tab = dict(table)
    st_tab.update(tab)
    work = ROOT / "work" / "snd" / "estilos"
    spc = mksnd.Spc(rom, work)
    out = {}
    for song, track, name, t0, secs in CANCIONES:
        _, st = mksnd.run_track(spc, song, track, int((t0 + secs) * 60) + 10, work / f"ram{song:02X}.bin")
        ram = (work / f"ram{song:02X}.bin").read_bytes()
        V = mksnd.voice_arrays(st)
        used = sorted(set(V["srcn"][V["kon"]].tolist()))
        per = {}
        for s in used:
            kv = st_tab.get((song, s), {})
            if "perc" not in kv:
                continue
            ins = mksnd.make_instr(ram, song, s, st_tab, pat)
            if ins.kind == "bateria" and ins.pcm:
                capa = kv.get("capa", "0")
                cam = f"PCM {ins.pcm}" + (f" + FM {capa[1:]}" if capa.startswith("@") else
                                          " + ruido del PSG" if capa == "1" else "")
            elif ins.kind == "ruido" and ins.noise == 3:
                cam = f"ruido del PSG brillante (al ritmo del cuadrado 3, N={ins.noise_n})"
            elif ins.kind == "ruido":
                cam = f"ruido del PSG (velocidad {ins.noise if ins.noise >= 0 else 'según el brillo'})"
            elif ins.kind == "bateria" and str(kv.get("capa", "")).startswith("@"):
                cam = f"FM {kv['capa'][1:]} (con la envolvente de la muestra)"
            else:
                cam = f"FM {kv.get('usa', ins.kind)}"
            per[s] = (kv["perc"], cam, ins)
        hits = []
        fs, vs = np.nonzero(V["kon"])
        for f, v in zip(fs, vs):
            s = int(V["srcn"][f, v])
            if s in per:
                a = V["envmax"][f, v] / 2047.0 * max(abs(V["volL"][f, v]), abs(V["volR"][f, v])) / 127.0
                hits.append((f, v, s, a))
        out[(song, track)] = (per, hits)
    return out


def duraciones(hs, per, recs):
    """cuánto dura cada golpe (ms desde su pico hasta 20 dB menos), por tipo, en cada grabación: solo los golpes con
    100 ms libres después y que no son casi silencio; el hi-hat, solo lo de arriba de 3 kHz (sin el timbal de al lado)"""
    on = sorted(t for t, _, _, am in hs if am > 1e-4)
    w = int(0.005 * RATE)
    out = {}
    for lab, x in recs.items():
        m0 = x.mean(1)
        top = np.abs(m0).max() or 1.0
        for t, v, s, am in hs:
            nxt = [u for u in on if u > t + 0.001]
            end = min(nxt[0] if nxt else t + 0.6, t + 0.6)
            if am <= 1e-4 or end - t < 0.1:
                continue
            m = m0[int(t * RATE):int(end * RATE)]
            if per[s][0].startswith("hihat"):
                sp = np.fft.rfft(m)
                sp[np.fft.rfftfreq(len(m), 1 / RATE) < 3000] = 0
                m = np.fft.irfft(sp, len(m))
            e = np.array([np.sqrt(np.mean(m[k:k + w] ** 2)) for k in range(0, len(m) - w + 1, w)])
            if not len(e) or e[:10].max() < top * 0.01:
                continue
            pk = int(np.argmax(e if per[s][0] in ("ruido_sostenido", "plato_suspendido", "golpe_grande") else e[:10]))
            lo = np.nonzero(e[pk:] < e[pk] * 0.1)[0]
            out.setdefault((per[s][0], lab), []).append((lo[0] if len(lo) else len(e) - pk) * 5.0)
    return out


def percusion(rom, est, out, roms):
    """la percusión sola, SNES contra la Genesis (docs/55, "Estilos": la percusión, segunda vuelta)"""
    full, solo = roms["todo"], roms["solo"]
    out.mkdir(parents=True, exist_ok=True)
    work = ROOT / "work" / "snd" / "estilos"
    G = golpes(rom, est)
    rep = []
    for song, track, name, t0, secs in CANCIONES:
        per, hits = G[(song, track)]
        tag = f"{song:02X}_{track}_{name}"
        if not [x for x in per.values() if x[0] != "ambiente"]:
            continue                                    # (sin golpes: el ambiente no es percusión)
        a, ra = snes(rom, song, track, t0 + secs, work)
        p, _ = snes(rom, song, track, t0 + secs, work, solo=sorted(s for s in per if per[s][0] != "ambiente"))
        ref = np.stack([resample(a[:, 0], ra, RATE), resample(a[:, 1], ra, RATE)], 1)[:int(secs * RATE)]
        refp = np.stack([resample(p[:, 0], ra, RATE), resample(p[:, 1], ra, RATE)], 1)[:int(secs * RATE)]
        g, _ = genesis(full, song, track, secs + 3, work)
        gp, _ = genesis(solo, song, track, secs + 3, work)
        sh = align(ref, g, RATE)
        g, gp = g[sh:sh + len(ref)], gp[sh:sh + len(ref)]
        k1, k2 = 2500.0 / level(ref), 2500.0 / level(g)          # (la misma ganancia que la mezcla entera)
        save(out / f"{tag}_5_percusion_snes", refp * k1, RATE)
        save(out / f"{tag}_6_percusion_{est}", gp * k2, RATE)
        save(out / f"{tag}_7_percusion_snes_izq_{est}_der", np.stack([refp.mean(1) * k1, gp.mean(1) * k2], 1), RATE)
        # nivel de la percusión contra la mezcla y la duración de los golpes (hasta -20 dB del pico del golpe)
        lv = [20 * np.log10(np.sqrt(np.mean(x ** 2)) / np.sqrt(np.mean(y ** 2)) + 1e-9) for x, y in ((refp, ref), (gp, g))]
        sec0 = mksnd.RATE_IN / 534.0                            # cuadros del SNES por segundo
        hs = [(f / sec0, v, s, am) for f, v, s, am in hits if f / sec0 < secs]
        dur = duraciones(hs, per, {"snes": refp, est: gp})
        line = (f"{tag:32s} percusión contra la mezcla: SNES {lv[0]:+.1f} dB, {est} {lv[1]:+.1f} dB; duración de cada "
                f"golpe (ms hasta 20 dB debajo de su pico, mediana de los golpes solos): " + ", ".join(
                    f"{t} SNES {np.median(dur.get((t, 'snes'), [0])):.0f} / {est} {np.median(dur.get((t, est), [0])):.0f}"
                    for t in sorted({x[0] for x in per.values() if x[0] != 'ambiente'})))
        rep.append(line)
        print(line, flush=True)
        # la tabla de los golpes
        ref_a = {s: max([am for _, _, ss, am in hits if ss == s] or [1.0]) for s in per}
        tl = [f"# {tag}: la percusión, golpe por golpe ({secs} s desde que empieza la pista). Las muestras:"]
        for s, (tp, cam, _) in sorted(per.items()):
            tl.append(f"#   muestra {s:2d}: {tp:16s} -> {cam}")
        tl.append("# segundo  voz  muestra  en el SNES        nivel (dB del más fuerte)  en la Genesis")
        seen = set()
        for t, v, s, am in hs:
            tp, cam, ins = per[s]
            if am > 1e-4 and (round(t, 3), tp) in seen:   # (otra voz con el mismo golpe en el mismo cuadro)
                tl.append(f"{t:7.2f}  {v}    {s:3d}      {tp:16s}  (el mismo golpe en otra voz)  suena con el de arriba")
                continue
            if am > 1e-4:
                seen.add((round(t, 3), tp))
            if am <= 1e-4:
                tl.append(f"{t:7.2f}  {v}    {s:3d}      {tp:16s}  (volumen 0: no suena)      nada")
                continue
            db = 20 * np.log10(am / ref_a[s])
            what = cam
            if ins.kind == "bateria" and ins.pcm:
                what = cam.replace(f"PCM {ins.pcm}", f"PCM {ins.pcm} a {mksnd.pcm_level(am * 10 ** (ins.pcm_db / 20), ref_a[s])} dB")
            tl.append(f"{t:7.2f}  {v}    {s:3d}      {tp:16s}  {db:6.1f}                     {what}")
        (out / f"percusion_{tag}.txt").write_text("\n".join(tl) + "\n")
    (out / f"percusion_medidas.txt").write_text("\n".join(rep) + "\n")


def coherencia(rom, est, estilo_txt=None):
    """golpes fuera de lugar, sin grabar: por cada golpe del SNES de cada muestra de percusión, qué camino suena en la
    Genesis (PCM y cuál, capa FM o de ruido, nada). Un tipo de golpe tiene que ir siempre por el mismo camino y ningún
    golpe que suena en el SNES puede quedar sin nada. estilo_txt: otra tabla del estilo (por ejemplo la de una versión
    vieja, sacada con git show) para probar que la medida encuentra lo que estaba mal. Devuelve los problemas."""
    table = mksnd.read_instr_table(HERE / "instrumentos.txt")
    if estilo_txt:
        import shutil
        tmp = HERE / f"estilo_{est}_prueba.txt"
        shutil.copy(estilo_txt, tmp)
        try:
            tab, pat = mksnd.read_style(f"{est}_prueba")
        finally:
            tmp.unlink()
    else:
        tab, pat = mksnd.read_style(est)
    st_tab = dict(table)
    st_tab.update(tab)
    if not estilo_txt:
        st_tab = mksnd.apply_variant(st_tab, est, mksnd.VARIANTE)
    work = ROOT / "work" / "snd" / "estilos"
    spc = mksnd.Spc(rom, work)
    malos = []
    for song, track, name, _, _ in CANCIONES:
        _, st = mksnd.run_track(spc, song, track, mksnd.MAX_FRAMES, work / f"ram{song:02X}.bin")
        loop = mksnd.find_loop(st)
        play = np.nonzero(st[:, 98])[0]
        end = loop[1] if loop else (int(play[-1]) + 2 if len(play) and play[-1] < len(st) - 2 else len(st))
        ram = (work / f"ram{song:02X}.bin").read_bytes()
        V = mksnd.voice_arrays(st[:end])
        hit = V["envmax"] / 2047.0 * np.maximum(abs(V["volL"]), abs(V["volR"])) / 127.0
        for s in sorted(set(V["srcn"][V["kon"]].tolist())):
            kv = dict(st_tab.get((song, s), {}))
            ins = mksnd.make_instr(ram, song, s, st_tab, pat)
            if ins.kind not in ("bateria", "ruido"):
                continue
            fs, vs = np.nonzero(V["kon"] & (V["srcn"] == s))
            hs = [hit[f, v] for f, v in zip(fs, vs) if hit[f, v] > 1e-4]
            if not hs:
                continue
            ref = max(hs)
            piso = 0
            if getattr(ins, "pcm_alto", False):         # (el plato del título: los golpes más suaves que pcm_min,
                piso = len([a for a in hs if 20 * np.log10(a / ref) < ins.pcm_min])   # debajo del piso de 8 bits)
                hs = [a for a in hs if 20 * np.log10(a / ref) >= ins.pcm_min]
            caminos = {}
            for a in hs:
                if ins.kind == "ruido":
                    c = "ruido"
                else:
                    ins.ref = 1.0                       # (golpes=: el umbral contra el golpe más fuerte, como mksnd)
                    pcm = ins.pcm or (ins.pick(a / ref) if ins.golpes else None)
                    capa = {"fm": "FM", "ruido": "ruido"}.get(ins.capa, "")
                    c = "+".join(x for x in (f"PCM {pcm}" if pcm else "", capa) if x) or "nada"
                caminos[c] = caminos.get(c, 0) + 1
            tipo = kv.get("perc", "?")
            txt = ", ".join(f"{c}: {n}" for c, n in sorted(caminos.items(), key=lambda x: -x[1]))
            mal = len(caminos) > 1 or "nada" in caminos
            if piso:
                txt += f" (y {piso} debajo de pcm_min: en el SNES a menos de {-ins.pcm_min:.0f} dB, en 8 bits no suenan)"
            print(f"{song:02X}/{track} {name:24s} muestra {s:2d} ({tipo}): {len(hs)} golpes -> {txt}"
                  + ("   <- FUERA DE LUGAR: el mismo golpe por caminos distintos" if len(caminos) > 1 else "")
                  + ("   <- golpes del SNES sin nada" if "nada" in caminos else ""))
            if mal:
                malos.append((song, track, s, txt))
    print(f"{len(malos)} muestras con golpes fuera de lugar")
    return malos


def main():
    if sys.argv[2] == "--coherencia":
        return 1 if coherencia(sys.argv[1], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None) else 0
    if sys.argv[2] == "--familias":
        import familias
        cs = familias.coherencia()
        print(familias.tabla_coherencia(cs, "--todo" in sys.argv), end="")
        return 1 if any(c["peso"] >= 1 and c["estado"] in ("confirmada", "segura") for c in cs) else 0
    if sys.argv[2] == "--notas":
        return notas(sys.argv[1], sys.argv[3])
    if sys.argv[2] == "--percusion":
        return percusion(sys.argv[1], sys.argv[3], Path(sys.argv[4]), dict(a.split("=", 1) for a in sys.argv[5:]))
    rom, out = sys.argv[1], Path(sys.argv[2])
    roms = [a.split("=", 1) for a in sys.argv[3:]]
    out.mkdir(parents=True, exist_ok=True)
    work = ROOT / "work" / "snd" / "estilos"
    work.mkdir(parents=True, exist_ok=True)
    rep = []
    for song, track, name, t0, secs in CANCIONES:
        a, ra = snes(rom, song, track, t0 + secs, work)
        ref = np.stack([resample(a[:, 0], ra, RATE), resample(a[:, 1], ra, RATE)], 1)
        ref = ref[int(t0 * RATE):int((t0 + secs) * RATE)]
        tag = f"{song:02X}_{track}_{name}"
        files = [(f"{tag}_1_snes", ref)]
        for i, (lab, rb) in enumerate(roms):
            g, _ = genesis(rb, song, track, t0 + secs + 3, work)
            sh = align(np.concatenate([np.zeros((int(t0 * RATE), 2)), ref]) if t0 else ref, g, RATE) + int(t0 * RATE)
            g = g[sh:sh + len(ref)]
            if len(g) < len(ref):
                g = np.concatenate([g, np.zeros((len(ref) - len(g), 2))])
            files.append((f"{tag}_{i + 2}_genesis_{lab}", g))
            c, c0, tr, ce = measure(ref, g, RATE)
            b0, b1 = bands(ref, RATE), bands(g, RATE)
            rep.append(f"{tag:32s} {lab:4s} corrida {sh / RATE:5.2f} s  croma {c:.2f} cada 0,1 s, {c0:.2f} en el tramo "
                       f"(máximo con {tr:+d} semitonos)  envolvente {ce:.2f}  volumen {20 * np.log10(level(g) / level(ref)):+.1f} dB"
                       f"  graves/medios/agudos {b1[0]:.0f}/{b1[1]:.0f}/{b1[2]:.0f} dB (SNES {b0[0]:.0f}/{b0[1]:.0f}/{b0[2]:.0f})"
                       f"  pico {np.abs(g).max():.0f}")
            print(rep[-1], flush=True)
        target = 2500.0                                # el mismo volumen (RMS de lo que suena) en todas
        for fn, x in files:
            save(out / fn, x * (target / level(x)), RATE)
    (out / "medidas.txt").write_text("\n".join(rep) + "\n")


if __name__ == "__main__":
    main()
