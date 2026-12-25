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
]
RATE = 44100


def resample(x, rin, rout):
    n = int(len(x) * rout / rin)
    return np.interp(np.arange(n) * rin / rout, np.arange(len(x)), x)


def env10(x, r):
    """volumen (RMS) cada 0,1 s"""
    h = int(r * 0.1)
    return np.array([np.sqrt(np.mean(x[i:i + h] ** 2) + 1e-9) for i in range(0, len(x) - h, h)])


def snes(rom, song, track, secs, work):
    spc = mksnd.Spc(rom, work)
    frames = int(secs * 60) + 120
    a, _, _ = spc.run(f"f 1\nup {song}\nf 2\np 0 {track}\nf {frames + 2}\n")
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
            want = {m for ins in instrs.values() if ins.kind == "bateria" for _, m in ins.golpes}
            drums = {k: b for k, b in bateria.kit(est).items() if k in want} or None
            nt = []
            mksnd.convert_track(st, instrs, loop, end, mksnd.MIX, rules=mksnd.Rules(R, P) if R else None,
                                drums=drums if R else None, notes=nt)
            res.append({(f, vo): (hz, pl) for f, vo, hz, pl in nt if vo < 8})
        h, e = res
        both = set(h) & set(e)
        same = sum(1 for k in both if abs(12 * np.log2(e[k][0] / h[k][0])) < 0.02)

        def off(d):                                 # notas que suenan a más de medio semitono de la del SNES
            return sum(1 for hz, pl in d.values() if abs(12 * np.log2(pl / hz)) > 0.5)
        print(f"{song:02X}/{track} {name:24s} notas de las voces del SNES: hoy {len(h)}, {est} {len(e)} (en las dos "
              f"{len(both)}, la misma nota del SNES {same}); fuera de altura (PSG): hoy {off(h)}, {est} {off(e)}")


def main():
    if sys.argv[2] == "--notas":
        return notas(sys.argv[1], sys.argv[3])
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
