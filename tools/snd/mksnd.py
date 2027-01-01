#!/usr/bin/env python3
"""MegaMetroid — el sonido del cartucho desde tu ROM (docs/55).

Corre el motor de sonido del SNES (N-SPC, sm/src/spc_player.c del decomp: tools/snd/spcrun.c) en el PC y arma:
  - los efectos de sonido como PCM de 8 bits a 13 300 Hz (el controlador XGM2 de SGDK), con su lazo si no terminan;
  - la música: cada voz del SPC pasada a FM/PSG con la tabla de instrumentos (tools/snd/instrumentos.txt), en VGM, y
    de ahí a XGM2 con xgm2tool; las pistas marcadas "pcm" (las voces de la intro) como PCM.
Escribe res/gen/md/md_snd_data.s y md_snd_data.h. Nada de lo que escribe va a git (docs/43).

Uso: mksnd.py sm.smc salida_md [trabajo]"""
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import brr                                          # noqa: E402
import banco                                           # noqa: E402
import sfxlist                                      # noqa: E402

RATE_IN = 32040                                     # 534 muestras por cuadro (RtlRenderAudio)
RATE_OUT = 13300                                    # XGM2: PCM a ~13,3 kHz
SMSRC = Path(os.environ.get("SMSRC", ROOT / "sm" / "src"))
GDK = Path(os.environ.get("GDK", ROOT / "third_party" / "SGDK"))


def log(*a):
    print(*a, file=sys.stderr)


class Spc:
    """spcrun: compila el N-SPC del decomp y lo corre con un guion"""

    def __init__(self, rom, work, exe=None):
        self.rom, self.work = rom, Path(work)
        self.work.mkdir(parents=True, exist_ok=True)
        self.exe = Path(exe) if exe else self.work / "spcrun"
        src = HERE / "spcrun.c"
        if not exe and (not self.exe.exists() or self.exe.stat().st_mtime < src.stat().st_mtime):
            subprocess.run(["gcc", "-O2", "-w", "-iquote", str(SMSRC), "-iquote", str(SMSRC / "snes"), "-o",
                            str(self.exe), str(src), str(SMSRC / "snes" / "dsp.c"), "-lm"], check=True)
        self.n = 0

    def run(self, script, want_states=False, want_sfxst=False):
        """devuelve (audio estéreo float [n,2], estados [cuadros,104] o None, sfxst o None)"""
        self.n += 1
        g, wav, st, sx = (self.work / f"_{self.n % 4}{e}" for e in (".txt", ".wav", ".st", ".sx"))
        if want_sfxst:
            script = f"sfxst {sx}\n" + script
        g.write_text(script)
        subprocess.run([str(self.exe), str(self.rom), str(g), str(wav), str(st) if want_states else "-"], check=True)
        a = np.frombuffer(wav.read_bytes()[44:], dtype=np.int16).reshape(-1, 2).astype(np.float64)
        s = np.fromfile(st, dtype=np.uint8).reshape(-1, 104) if want_states else None
        x = None
        if want_sfxst:
            raw = sx.read_bytes()
            rec = 4 + 88
            x = [(int.from_bytes(raw[i:i + 4], "little"), raw[i + 4:i + rec]) for i in range(0, len(raw), rec)]
        return a, s, x


# ---------------------------------------------------------------- PCM
def lowpass_resample(x, rin, rout, n_out=None):
    """remuestreo con un filtro pasabajos (sinc con ventana de Kaiser) e interpolación lineal"""
    fc = 0.45 * rout / rin
    taps = 129
    t = np.arange(taps) - (taps - 1) / 2
    h = 2 * fc * np.sinc(2 * fc * t) * np.kaiser(taps, 8.0)
    h /= h.sum()
    # (el tramo centrado de la convolución entera: lo mismo que mode="same", que con menos muestras que el filtro
    # devuelve el largo del filtro)
    y = np.convolve(x, h, mode="full")[(taps - 1) // 2:(taps - 1) // 2 + len(x)]
    if n_out is None:
        n_out = max(1, int(round(len(x) * rout / rin)))
    pos = np.arange(n_out) * (len(x) / n_out)
    return np.interp(pos, np.arange(len(x)), y)


def to_s8(x, gain):
    return np.clip(np.round(x * gain / 256.0), -127, 127).astype(np.int8)


def pad64(b, fill=0):
    """XGM2: largo múltiplo de 64 (el controlador cuenta de a 64) y la siguiente en un múltiplo de 256"""
    n = (-len(b)) % 64
    return b + bytes([fill & 0xFF]) * n


# ---------------------------------------------------------------- efectos
def sfx_conf():
    """kSfxNConf del decomp: con qué prioridad queda cada efecto (Sfx1/2/3_HandleCmdFromSnes)"""
    s = (SMSRC / "spc_player.c").read_text()
    out = {}
    for n in (1, 2, 3):
        body = re.search(r"kSfx%dConf\[\] = \{(.*?)\};" % n, s, re.S).group(1)
        out[n] = [int(v) for v in re.findall(r"\d+", body)]
    return out


def sfx_flags(lib, i, conf):
    """bit 0: deja la prioridad puesta; bit 1 (biblioteca 3): some_value = 2 (solo el 1 la corta);
    bit 2 (biblioteca 3): some_value = 0; bit 3: suena en Zebes (Samus y puertas); bit 4: a media velocidad"""
    c = conf[lib][i - 1] if i - 1 < len(conf[lib]) else 0
    if lib in (1, 2):
        return 1 if c in (1, 3) else 0
    f = {0: 1 | 4, 1: 2, 2: 0, 3: 0, 4: 1, 5: 1}.get(c, 0)
    return f


def is_dull(x):
    """casi sin agudos (menos del 2 % de la energía arriba de 3 kHz): alcanza con media velocidad (6650 Hz)"""
    if len(x) < 256:
        return False
    sp = np.abs(np.fft.rfft(x - x.mean())) ** 2
    fr = np.fft.rfftfreq(len(x), 1 / RATE_IN)
    tot = sp.sum()
    return tot > 0 and sp[fr > 3000].sum() / tot < 0.02


def render_sfx(spc, lib, i, song, gain):
    """graba un efecto; devuelve (pcm s8 sin lazo, pcm s8 del lazo o b'', cuadros de la parte sin lazo, media)"""
    up = f"up {song}\n" if song else ""
    frames = 1300
    a, st, sx = spc.run(f"noecho\nf 1\n{up}f 2\np {lib} {i}\nf {frames}\n", want_states=True, want_sfxst=True)
    cur = st[:, 96 + 2 + lib]
    on = np.nonzero(cur)[0]
    mono = a.mean(axis=1)
    if not len(on):
        return b"", b"", 0, False                      # no suena (los de silencio: 1/2, 0x71...)
    start_frame = on[0]
    looped = on[-1] >= frames - 2
    chans = {1: range(0, 4), 2: range(4, 6), 3: range(6, 8)}[lib]
    loop = None
    if looped:                                         # el lazo (0xFB): el primer estado que se repite
        ticks = [(at, raw) for at, raw in sx if at >= start_frame * 534]
        per = []                                       # (inicio, período) de cada canal, en ticks de efectos
        for c in chans:
            seen = {}
            for k, (at, raw) in enumerate(ticks):
                key = raw[11 * c:11 * c + 11]
                if key in seen:
                    if raw[11 * c + 10] != 0xFF:       # (un canal apagado no cuenta)
                        per.append((seen[key], k - seen[key]))
                    break
                seen[key] = k
        if per:
            k0 = max(p[0] for p in per)
            P = int(np.lcm.reduce([p[1] for p in per]))
            if P * 512 > 3 * RATE_IN:                  # canales con lazos de distinto largo: el del más largo
                k0, P = max(per, key=lambda p: p[1])
                log(f"  efecto {lib}/{i:#x}: lazos de {sorted(set(p[1] for p in per))} ticks; se toma {P}")
            if k0 + P < len(ticks):
                loop = (ticks[k0][0], ticks[k0 + P][0])
        if loop is None:
            log(f"  efecto {lib}/{i:#x}: no encuentro el lazo")
            looped = False
    if looped:
        s0, s1 = loop
        x0 = mono[:s0]
        nz = np.nonzero(np.abs(x0) > 8)[0]
        b0 = nz[0] if len(nz) else s0
        intro = x0[b0:]
        body = mono[s0:s1]
        half = is_dull(mono[b0:s1])
        ro = RATE_OUT // 2 if half else RATE_OUT
        n_body = max(64, int(round(len(body) * ro / RATE_IN / 64)) * 64)
        body8 = to_s8(lowpass_resample(np.tile(body, 3), RATE_IN, ro, 3 * n_body)[n_body:2 * n_body], gain)
        intro8 = to_s8(lowpass_resample(intro, RATE_IN, ro), gain) if len(intro) > 64 else np.zeros(0, np.int8)
        n_intro = int(np.ceil(len(intro8) / 64)) * 64
        intro_b = intro8.tobytes() + bytes(n_intro - len(intro8))
        return intro_b, body8.tobytes(), int(np.ceil(n_intro / ro * 60)), half
    end = (on[-1] + 2) * 534
    x = mono[:end]
    peak = np.abs(x).max()
    # bordes: lo que queda 40 dB debajo del pico (o debajo de lo que se oye en 8 bits) no se guarda
    thr = max(peak * 0.01, 1.5 * 256 / gain)
    nz = np.nonzero(np.abs(x) > thr)[0]
    if not len(nz):
        return b"", b"", 0, False
    x = x[nz[0]:nz[-1] + 1]
    fade = min(len(x), int(0.01 * RATE_IN))            # sin chasquido al cortar
    x[len(x) - fade:] *= np.linspace(1, 0, fade)
    half = is_dull(x)
    ro = RATE_OUT // 2 if half else RATE_OUT
    y = to_s8(lowpass_resample(x, RATE_IN, ro), gain)
    b = pad64(y.tobytes())
    return b, b"", int(np.ceil(len(b) / ro * 60)), half


def read_list(path):
    out = []
    for line in Path(path).read_text().splitlines():
        line = line.split("#")[0].split()
        if line:
            out.append((int(line[0], 0), int(line[1], 0), int(line[2], 0) if len(line) > 2 else 0))
    return out


# ---------------------------------------------------------------- música: instrumentos
YM_CLOCK, PSG_CLOCK = 7670453, 3579545
YM_RATE = YM_CLOCK / 144.0                          # 53 267 Hz


class Instr:
    """cómo suena en la Genesis un instrumento (muestra BRR) del SNES"""

    def __init__(self, kind, f0=None, ops=None, alg=7, fb=0, oct=0, vol=0.0, noise=0):
        self.kind = kind                            # "fm", "psg", "ruido", "no"
        self.f0, self.alg, self.fb, self.oct, self.vol, self.noise = f0, alg, fb, oct, vol, noise
        # ops: 4 operadores (orden de los registros: S1, S3, S2, S4) (dt, mul, tl, ks, ar, d1r, sl, d2r, rr)
        self.ops = ops
        self.lfo = 0                                # $B4: AMS << 4 | FMS (el LFO del YM2612; 0 = sin LFO)
        self.am = (0, 0, 0, 0)                      # AM de cada operador ($60, bit 7)
        self.capa = False                           # batería: además del golpe, la capa de ruido del PSG
        self.golpes = []                            # batería: [(umbral dB, muestra)] del más fuerte al más suave
        self.noise_n = 8                            # ruido=3: el período del cuadrado 3 del PSG
        self.pcm_db = 0.0
        self.pcm = None                             # batería: la muestra de cada golpe, al nivel del golpe del SNES
        self.perc = None                            # qué golpe es en el SNES (hihat_cerrado, caja, bombo...)
        self.eco = True                             # el eco falso de arreglos.txt lo toca (eco=0: no)
        self.dac9 = True                            # con estilo, la corrección del DAC de 9 bits (dac9=0: no)
        self.doblar = True                          # la regla "doblar" de arreglos.txt lo copia (doblar=0: no)
        self.calla = None                           # calla=TL: la nota FM más suave que esto no suena (el piso del DAC)
        self.techo = None                           # techo=TL: la nota FM más fuerte no pasa de ese TL (no satura)
        self.coro = []                              # coro=: copias de cada nota en otros canales (cents, dB, cuadros)
        self.coro_kv = None                         # coro_parche=: el parche de las copias (None: el mismo)
        self.vib = None                             # vibrato=: (cents, Hz) de la altura, cuadro a cuadro
        self.pcm_nota = None                        # pcm_nota=: las notas con la muestra del SNES en el canal PCM 1
        self.vivo = None                            # vivo=: cada portador sigue su armónica de la muestra del SNES
        self.lfohz = None                           # lfohz=: el LFO del YM2612 si la pista no lo pone

    def pick(self, a):
        """batería: la muestra para un golpe de amplitud a (relativa al más fuerte de la pista, self.ref)"""
        db = 20 * np.log10(max(a, 1e-6) / max(getattr(self, "ref", 1.0), 1e-6))
        for umbral, name in self.golpes:
            if db >= umbral:
                return name
        return None

    def carriers(self):
        return {7: [0, 1, 2, 3], 6: [1, 2, 3], 5: [1, 2, 3], 4: [2, 3]}.get(self.alg, [3])

    def regs(self):
        """los 28 bytes de los operadores + B0 (algoritmo, realimentación), en el orden del XGM2 ($2x)"""
        out = []
        for base in (0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90):
            for o in self.ops:
                dt, mul, tl, ks, ar, d1r, sl, d2r, rr = o
                am = self.am[len(out) % 4]
                out.append({0x30: (dt << 4) | mul, 0x40: tl, 0x50: (ks << 6) | ar, 0x60: (am << 7) | d1r, 0x70: d2r,
                            0x80: (sl << 4) | rr, 0x90: 0}[base])
        return out


def auto_instr(x, loopidx, f0=None):
    """FM aditiva: las 4 armónicas más fuertes de la muestra, una por operador (algoritmo 7, todos portadores)"""
    f0 = f0 or brr.fundamental(x, loopidx)
    if f0 is None:
        return Instr("ruido")
    h = brr.harmonics(x, loopidx, f0, n=15)
    ks = [k for k in np.argsort(-h)[:4] if h[k] > 0.05]
    ops = []
    for k in sorted(ks):
        tl = int(round(-20 * np.log10(h[k]) / 0.75))
        ops.append((0, k + 1, min(127, tl), 0, 31, 0, 0, 0, 15))
    while len(ops) < 4:
        ops.append((0, 1, 127, 0, 31, 0, 0, 0, 15))   # apagado
    return Instr("fm", f0=f0, ops=ops)


VIVO_H = 64                                         # armonicas_vivas: una intensidad cada 64 muestras (2 ms a $1000)


def armonicas_vivas(x, loopidx, f0, muls):
    """vivo=: {MUL: dB cada VIVO_H muestras contra la media de su lazo} y el bloque en que empieza el lazo. La envolvente
    de la banda de cada armónica (f0 * MUL, hasta media separación) en la muestra, con su lazo repetido"""
    x = np.asarray(x, dtype=np.float64)
    lz = x[loopidx:] if loopidx is not None else x[len(x) // 2:]
    vueltas = max(2, int(np.ceil(8192 / len(lz)))) if loopidx is not None else 0
    y = np.concatenate([x] + [lz] * (vueltas + 1))
    Y, f = np.fft.fft(y), np.fft.fftfreq(len(y), 1 / 32000.0)
    out = {}
    for m in muls:
        d = np.abs(f - m * f0) / (0.5 * f0)           # (señal analítica: solo las frecuencias positivas de la banda)
        e = np.abs(np.fft.ifft(Y * np.where(d < 1, np.cos(0.5 * np.pi * np.minimum(d, 1)) ** 2, 0) * 2)) ** 2
        fin = len(x) + (len(lz) * vueltas if loopidx is not None else 0)
        k = fin // VIVO_H
        e = e[:k * VIVO_H].reshape(k, VIVO_H).mean(1)
        ref = e[len(x) // VIVO_H:].mean() if loopidx is not None else e.max()
        out[m] = 10 * np.log10(np.maximum(e / max(ref, 1e-9), 1e-5))
    return out, (len(x) if loopidx is not None else None), (len(lz) * vueltas if loopidx is not None else 0)


def canal_vivo(x, loopidx, f0, muls, guia, cents):
    """resint=: (parche, tabla de armonicas_vivas, cents cada VIVO_H muestras) de un canal FM con las armónicas `muls`
    (hasta cuatro portadores). Los cents son la altura instantánea de la armónica `guia` en la muestra (la derivada de la
    fase de su banda, pesada con su intensidad), hasta ±`cents`: con la intensidad y la altura de una banda angosta
    cuadro a cuadro, un seno es esa banda (un racimo de voces de un coro, no un seno quieto)"""
    tab, t0, per = armonicas_vivas(x, loopidx, f0, muls)
    x = np.asarray(x, dtype=np.float64)
    fin = len(next(iter(tab.values()))) * VIVO_H
    lz = x[loopidx:] if loopidx is not None else np.zeros(8192)
    y = np.concatenate([x] + [lz] * (2 + (fin - len(x)) // len(lz)))
    Y, f = np.fft.fft(y), np.fft.fftfreq(len(y), 1 / 32000.0)
    d = np.abs(f - guia * f0) / (0.5 * f0)
    z = np.fft.ifft(Y * np.where(d < 1, np.cos(0.5 * np.pi * np.minimum(d, 1)) ** 2, 0) * 2)
    c = z[1:] * np.conj(z[:-1])                       # (el producto: la altura, pesada con la intensidad)
    c = np.concatenate([c, c[-1:]])
    w = np.hanning(9 * VIVO_H)
    c = np.convolve(c.real, w, "same") + 1j * np.convolve(c.imag, w, "same")
    hz = np.angle(c[VIVO_H // 2:fin:VIVO_H]) * 32000.0 / (2 * np.pi)
    ct = np.clip(1200 * np.log2(np.maximum(hz, 1.0) / (guia * f0)), -cents, cents)
    return tab, t0, per, ct


def nivel_armonica(x, loopidx, f0, m):
    """la intensidad media (dB) de la armónica m en el lazo de la muestra"""
    x = np.asarray(x, dtype=np.float64)
    lz = x[loopidx:] if loopidx is not None else x
    y = np.tile(lz, max(1, int(np.ceil(32768 / len(lz)))))
    P, f = np.abs(np.fft.rfft(y)) ** 2, np.fft.rfftfreq(len(y), 1 / 32000.0)
    return 10 * np.log10(P[np.abs(f - m * f0) < 0.5 * f0].sum() / len(y) ** 2 + 1e-9)


def read_instr_table(path):
    """tools/snd/instrumentos.txt: CONJ SRCN clave=valor..."""
    tab = {}
    for line in Path(path).read_text().splitlines():
        line = line.split("#")[0].split()
        if len(line) < 2:
            continue
        key = (int(line[0], 0) if line[0] != "*" else None, int(line[1], 0))
        kv = dict(t.split("=", 1) for t in line[2:])
        tab[key] = kv
    return tab


def make_instr(ram, song, srcn, table, patches=None):
    x, loopidx = brr.decode(ram, srcn)
    kv = dict(table.get((None, srcn), {}))
    kv.update(table.get((song, srcn), {}))
    if "usa" in kv:                                 # un parche con nombre de la paleta de un estilo (@nombre)
        pd = (patches or {}).get(kv["usa"])
        if pd is None:
            raise SystemExit(f"instrumentos: no hay un parche @{kv['usa']}")
        kv = dict(pd, **{k: v for k, v in kv.items() if k != "usa"})
        kv.setdefault("tipo", "fm")
    tipo = kv.get("tipo", "auto")
    f0 = float(kv["f0"]) if "f0" in kv else None   # (las armónicas se miden con esta altura)
    if tipo == "auto":
        ins = auto_instr(x, loopidx, f0)
    elif tipo == "fm":
        ins = auto_instr(x, loopidx, f0)
        if ins.f0 is None:
            ins = Instr("fm", f0=float(kv.get("f0", 440)))
        if "parche" in kv:                          # alg,fb,op1(dt:mul:tl:ks:ar:d1r:sl:d2r:rr),op2,op3,op4
            set_patch(ins, kv)
    elif tipo == "psg":
        ins = auto_instr(x, loopidx, f0)
        ins.kind = "psg" if ins.f0 else "ruido"
    elif tipo == "ruido":
        ins = Instr("ruido")
    elif tipo == "bateria":                         # estilos: un golpe en el DAC (tools/snd/bateria.py) + ruido
        ins = Instr("bateria")
        ins.golpes = sorted(((float(u), m) for m, u in (g.split(":") for g in kv.get("golpes", "").split(",") if g)),
                            reverse=True)
        capa = kv.get("capa", "0")
        if capa.startswith("@"):                    # la capa es un parche FM con la altura de la muestra (timbal)
            pd = (patches or {}).get(capa[1:])
            if pd is None:
                raise SystemExit(f"instrumentos: no hay un parche {capa}")
            fm = auto_instr(x, loopidx, f0)
            ins.f0 = fm.f0 or float(kv.get("f0", 440))
            set_patch(ins, pd)
            ins.kind, ins.capa = "bateria", "fm"
            ins.vol = float(pd.get("vol", 0))
        else:
            ins.capa = "ruido" if capa == "1" else False
    else:
        ins = Instr("no")
    if "f0" in kv:
        ins.f0 = float(kv["f0"])
    ins.oct = int(kv.get("oct", 0))
    # caida=ST:N (el timbal FM del prólogo, docs/55 "El prólogo"): la nota FM empieza ST semitonos más aguda y baja
    # a su altura en N cuadros (el golpe del macillo en el parche del timbal)
    ins.caida = tuple(float(v) for v in kv["caida"].split(":")) if "caida" in kv else None
    ins.vol = float(kv.get("vol", 0)) + (ins.vol if ins.kind == "bateria" else 0)
    ins.noise = int(kv.get("ruido", -1))            # -1: la velocidad sale de la altura (noise_rate)
    ins.noise_n = int(kv.get("ruido_n", 8))         # ruido=3: el período del cuadrado 3 (reloj/32/N por paso)
    ins.name = kv.get("nombre")
    ins.perc = kv.get("perc")
    # eco=0 (el título, docs/55 "El título, repaso completo"): el eco falso de arreglos.txt no toca este instrumento. El
    # eco del SNES (EDL 2: 32 ms, con realimentación) es una cola pegada a la nota; una copia 10 cuadros después es
    # otro ataque, que en una nota corta se oye como un golpe de más
    ins.eco = kv.get("eco", "1") != "0"
    # dac9=0 (el título): sin la corrección del DAC de 9 bits (DAC9): en una nota suave el TL que pide el SNES, no el
    # del piso (TL 64), que la deja en el escalón del DAC (una onda cuadrada) y ensucia la armonía
    ins.dac9 = kv.get("dac9", "1") != "0"
    # doblar=0 (el ambiente de Ceres): la regla "doblar" de arreglos.txt no copia las voces de este instrumento
    ins.doblar = kv.get("doblar", "1") != "0"
    # calla=TL (Brinstar azul dormido, docs/55 "Brinstar dormido, segundo intento"): cuando el SNES pide una nota FM
    # más suave que ese TL (en el portador más fuerte, antes de DAC9) el canal se calla (TL 127). El DAC de 9 bits del
    # YM2612 no baja de -34 dB: lo que el SNES toca muy suave (el principio y el final de un fundido) sale como una
    # onda cuadrada de un escalón del DAC, un zumbido que en una canción callada se oye
    ins.calla = int(kv["calla"]) if "calla" in kv else None
    # techo=TL (lo mismo): el portador más fuerte no baja de ese TL. La salida de un canal del YM2612 se recorta (14
    # bits): con varios portadores a la vez (algoritmos 5-7) la suma pasa del máximo antes que cada uno; con la canción
    # más fuerte (contra el piso del DAC), los pocos cuadros más fuertes se quedan en el techo en lugar de saturar
    ins.techo = int(kv["techo"]) if "techo" in kv else None
    # coro=C:DB[:N[:LADO]],... (Brinstar azul dormido, docs/55 "Brinstar dormido, tercer intento: el coro"): cada nota
    # de este instrumento suena también en otro canal FM, C cents más aguda (o más grave), DB dB más suave, N cuadros
    # después y de ese LADO (izq, der, centro): voces de mentira que baten con la del SNES, como las de un coro (la
    # muestra del SNES es un coro grabado: cada armónica es un racimo de parciales). vibrato=C:HZ: la altura sube y
    # baja C cents HZ veces por segundo (cada copia a otra velocidad y fase); lfohz=N: el LFO del YM2612 a esa
    # velocidad (0-7) si la pista no lo pone (para el lfo=FMS:AMS del parche). coro_parche=P: las copias, con ese
    # parche (como parche=; p. ej. dos pares de portadores desafinados con DT: el doble de voces). Sin estas claves
    # nada cambia
    ins.coro = [tuple(c.split(":")) for c in kv["coro"].split(",") if c] if "coro" in kv else []
    ins.coro_kv = {"parche": kv["coro_parche"]} if "coro_parche" in kv else None
    ins.vib = tuple(float(v) for v in kv["vibrato"].split(":")) if "vibrato" in kv else None
    ins.lfohz = int(kv["lfohz"]) if "lfohz" in kv else None
    # vivo=PASO (Crateria despierta, docs/55 "Crateria despierta"): la intensidad de cada portador FM sigue la de su
    # armónica (MUL por f0) en la muestra del SNES, cuadro a cuadro y a la altura de la nota: el ataque (las armónicas de
    # un metal entran después de la fundamental) y el batido de un conjunto grabado, sin gastar otro canal. PASO: los
    # pasos de TL (0,75 dB) que tiene que cambiar para escribirlo (2: menos datos)
    if "vivo" in kv:
        ins.vivo = armonicas_vivas(x, loopidx, ins.f0, sorted({ins.ops[o][1] for o in ins.carriers()}))
        ins.vivo_paso = int(kv["vivo"])
    # resint=M+M+..,M+M+..[:CENTS] (docs/48, "Lo tonal en FM"): un canal FM por grupo, cada uno con hasta cuatro armónicas
    # de la muestra del SNES (MUL 1-15) en portadores sueltos: los niveles salen de la muestra, y la intensidad de cada
    # una (como vivo=) y la altura del canal (la de la primera del grupo, hasta ±CENTS) la siguen cuadro a cuadro. Es un
    # coro o un conjunto grabado vuelto a armar con senos. Los canales de más son voces de mentira (coro=): si no hay
    # lugar, no suenan; el grupo principal va primero. vivo=PASO: los pasos de TL (1)
    if "resint" in kv:
        gs, _, ct = kv["resint"].partition(":")
        grupos = [[int(m) for m in g.split("+")] for g in gs.split(",")]
        db = {m: nivel_armonica(x, loopidx, ins.f0, m) for g in grupos for m in g}
        top = max(db.values())
        inc = float(kv.get("brillo", 0))              # (brillo=dB: cuánto más fuerte cada octava de armónicas)
        ins.resint = []
        for g in grupos:
            ops = [(0, m, min(127, max(0, int(round(8 + (top - db[m] - inc * np.log2(m)) / 0.75)))), 0, 31, 0, 0, 0, 15) for m in g]
            ops += [(0, 1, 127, 0, 31, 0, 0, 0, 15)] * (4 - len(ops))
            ins.resint.append((ops, canal_vivo(x, loopidx, ins.f0, g, g[0], float(ct or 100))))
        ins.alg, ins.fb, ins.kind = 7, 0, "fm"
        ins.ops, ins.vivo = ins.resint[0]
        ins.vivo_paso = int(kv.get("vivo", 1))
        ins.vol += 6.0                                # (los 8 pasos de TL de lugar para las subidas)
        ins.coro = [("0", "0")] * (len(grupos) - 1)
    # pcm_nota=PICO:CORTE:CRUCE[:JUNTA[:CENTRO[:MEDIA]]] (Brinstar azul dormido, docs/55 "Brinstar dormido, tercer intento: el
    # coro"): un instrumento FM cuyas notas suenan con la muestra del SNES en el canal PCM 1 (con su lazo, a su altura
    # y con su volumen cuadro a cuadro), solo la parte de cada nota a menos de CORTE dB de la nota más fuerte de la
    # pista (CORTE=a/b: a al entrar y b al salir); el principio y el final, más suaves, los toca el FM (con su coro=) y se cruzan en CRUCE cuadros. PICO: el
    # pico de la copia más fuerte (de 127; con más de 122, los picos que pasan se limitan). Las notas de la misma altura con el máximo a menos de JUNTA dB y el mismo
    # largo (un 25 %) comparten la copia. CENTRO: la muestra se corre hasta CENTRO escalones sobre el cero, siguiendo
    # su volumen (lo suave no cruza el cero, donde el DAC del YM2612 tiene un escalón de más). MEDIA: las puntas de la
    # nota a más de MEDIA dB de su máximo van a 6650 Hz (la mitad de ROM; Xgc), en muestras aparte que
    # se empalman con la del medio con un hueco de 10 ms (como los valles del coro). Con tipo=no, las puntas que no
    # entran quedan calladas
    if "pcm_nota" in kv:
        ins.pcm_nota = tuple(float(v) for c in kv["pcm_nota"].split(":") for v in (c + "/" + c).split("/")[:2])
        ins.pcm_brr, ins.sloop = np.asarray(x, dtype=np.float64), loopidx
    if "peso" in kv:                                # (para quedarse con un canal, por encima de las notas más suaves)
        ins.peso = float(kv["peso"])
    # nivelN=dB (las variantes de tools/snd/timbres.py): el instrumento más fuerte o más suave solo en la pista N del
    # conjunto, para que la mezcla de esa canción quede como la del SNES (apply_track_level)
    ins.nivel = {int(k[5:]): float(v) for k, v in kv.items() if k.startswith("nivel") and k[5:].isdigit()}
    # panN=U (la nave del modo 7, docs/55 "El paneo de la nave"): en la pista N el DAC (el canal 6 del YM2612, todo el
    # PCM) sigue el paneo de las voces del SNES que tocan este golpe: izquierda o derecha cuando una supera a la otra en
    # U dB, si no al centro. pansinN=a-b,c-d: cuadros de la pista sin paneo (un efecto PCM suena ahí: la superbomba)
    ins.pan = {int(k[3:]): float(v) for k, v in kv.items() if k.startswith("pan") and k[3:].isdigit()}
    # sueltaN=RR (las cuerdas de Ridley y la huida, docs/55 "Ceres, repaso completo"): en la pista N los portadores se
    # sueltan con ese RR (0-15): la misma muestra con eco en una pista (la cola) y seca en otra (corta)
    ins.suelta = {int(k[6:]): int(v) for k, v in kv.items() if k.startswith("suelta") and k[6:].isdigit()}
    ins.pansin = {int(k[6:]): [tuple(int(x) for x in r.split("-")) for r in v.split(",") if r]
                  for k, v in kv.items() if k.startswith("pansin") and k[6:].isdigit()}
    # banco=TIPO[:SEMITONOS] (docs/55, "El banco de percusión"): los golpes, con la muestra de ese tipo del banco común
    # (banco.txt), a la altura de cada uno (y SEMITONOS más aguda) y pcm_db más suave
    # fondo=1: un ruido sostenido (viento, lluvia): una vuelta del banco detrás de otra mientras suena y sin otro golpe
    ins.banco = kv.get("banco") if ins.kind == "bateria" else None
    ins.fondo = kv.get("fondo", "0") == "1"
    if ins.banco:
        ins.pcm, ins.pcm_db, ins.pcm_min = None, float(kv.get("pcm_db", 0)), float(kv.get("pcm_min", -30))
    if ins.kind == "bateria" and "pcm" in kv:
        ins.pcm = kv["pcm"]
        ins.pcm_db = float(kv.get("pcm_db", 0))     # (el PCM más suave: dB que se restan a cada golpe)
        # el plato del título (docs/55, "El plato del título"): la muestra suena a la altura de cada golpe, como en el
        # SNES. pcm=snes: la muestra BRR misma, sacada de la RAM del SPC al compilar (va a res/gen, nunca a git);
        # pcm=NOMBRE pcm_altura=P: una muestra nuestra de bateria.py hecha para la altura P del DSP. Los golpes del
        # mismo cuadro se mezclan en una sola copia (el canal PCM de la música toca uno a la vez) y cada copia dura lo
        # que la nota del SNES. pcm_hz: 13300 o 6650; pcm_min: los golpes más suaves que esto (dB del más fuerte) no
        # suenan en el PCM; pcm_pico: el pico de la copia del golpe más fuerte (de 127), antes de pcm_db (exacto)
        if kv["pcm"] == "snes" or "pcm_altura" in kv:
            ins.pcm_alto = True
            ins.pcm_brr = np.asarray(x, dtype=np.float64) if kv["pcm"] == "snes" else None
            ins.pcm_altura = int(kv.get("pcm_altura", "0x1000"), 0)
            ins.pcm_hz = int(kv.get("pcm_hz", 13300))
            # (6650 en una pista no: el Z80 del XGM2 toca a media velocidad solo la primera mitad de la muestra; el
            # 68000 dobla el largo para los efectos, XGM2_playPCMEx, pero el comando PCM de la música no. Docs/55,
            # "Crateria antes de despertar")
            ins.pcm_min = float(kv.get("pcm_min", -60))
            ins.pcm_pico = float(kv.get("pcm_pico", 120))
            ins.pcm_forma = float(kv.get("pcm_forma", 0))
            ins.pcm_corte = kv.get("pcm_corte", "0") == "1"
            ins.pcm_cola = int(kv.get("pcm_cola", "0"))          # (cuántos golpes que siguen sonando lleva cada copia)
            ins.pcm_largo = int(kv.get("pcm_largo", "0"))        # (y cuántos cuadros como mucho suena cada golpe; 0: entero)
            # pcm_vol=1 (el ambiente de Ceres, docs/55 "Ceres, repaso completo"): cada copia sigue el volumen de su
            # voz del SNES cuadro a cuadro (los fundidos dentro de la nota: la voz que crece y se apaga en 4,6 s), y
            # una muestra con lazo se repite hasta el final de la nota (pcm=snes)
            ins.pcm_vol = kv.get("pcm_vol", "0") == "1"
            ins.pcm_junta = int(kv.get("pcm_junta", "0"))
            # pcm_mezcla=1 (la lluvia de Crateria, docs/55 "Crateria antes de despertar"): las muestras de la pista con
            # esta clave suenan juntas en el canal PCM 1 (que toca una a la vez): cada copia es lo que suena de todas
            # entre dos entradas, con el volumen de cada voz cuadro a cuadro, y las copias iguales se comparten.
            # pcm_trozo=N (una muestra con lazo, sostenida: un ruido de fondo): sin otra nota encima, cada N cuadros
            # vuelve al principio de la muestra (la copia se repite: con N cerca del largo del lazo no se nota); y
            # también donde entra una nota de las otras sin otra sonando (las ráfagas que se repiten, iguales).
            # pcm_paso=dB: el nivel de cada nota y de cada parte de la copia en pasos de dB (más copias iguales).
            # pcm_calla=1 (un fondo): no va en las copias con otra nota (las ráfagas se comparten aunque el fondo
            # esté o no; el fondo, más suave, queda tapado) y vuelve al principio cuando se calla la otra
            ins.pcm_mezcla = kv.get("pcm_mezcla", "0") == "1"
            ins.pcm_trozo = -1 if kv.get("pcm_trozo") == "lazo" else int(kv.get("pcm_trozo", "0"))   # (lazo: lo que dura el lazo)
            ins.pcm_paso = float(kv.get("pcm_paso", "0"))       # (pcm_mezcla: el nivel de cada nota en pasos de N dB)
            ins.pcm_calla = kv.get("pcm_calla", "0") == "1"      # (pcm_mezcla, un fondo: calla mientras suena otra nota)
            # pcm_medio=dB (las copias de Crateria despierta): una copia va a 6650 Hz (la mitad de ROM; Xgc) si la
            # imagen que agrega la media velocidad queda a más de dB debajo de ella (pesada como el oído: _imagen).
            # pcm_recorta=1: cada nota termina cuando queda más suave que pcm_min (un pad que se va en segundos)
            ins.pcm_recorta = kv.get("pcm_recorta", "0") == "1"
            # pcm_tapa=dB (docs/48, "El sonido B3 más chico"): una nota que ya sonaba y queda a más de dB por debajo de las
            # otras de la copia no va en ella (la cola de un timbal debajo del coro: la copia del coro es siempre la misma)
            ins.pcm_tapa = float(kv.get("pcm_tapa", "0"))
            # pcm_banco=1 (el banco común, docs/48): una nota sola se guarda entera (hasta que se apaga o pcm_largo
            # cuadros), sin la envolvente si es pareja y con el nivel en pasos fijos de pcm_paso contra el tope del DAC,
            # no contra la canción: la misma altura da la misma copia en cualquier canción, y las que están en una
            # página la comparten
            ins.pcm_banco = kv.get("pcm_banco", "0") == "1"
            # pcm_centro=N: las copias, corridas hasta N escalones sobre el cero (_centra)
            ins.pcm_medio = float(kv.get("pcm_medio", "0"))
            ins.pcm_centro = float(kv.get("pcm_centro", "0"))
    # pista=N en una variante (variantes_<x>.txt; Brinstar azul dormido, docs/55 "Brinstar dormido, segundo intento"):
    # la variante vale solo en la pista N del conjunto (apply_variant la guarda en "@pistaN"): otro instrumento para esa
    # pista, con la línea de la tabla y la variante encima; apply_track_level lo pone en su lugar
    ins.otra = {}
    for k, v in kv.items():
        if k.startswith("@pista") and k[6:].isdigit():
            base = {a: b for a, b in table.get((song, srcn), {}).items() if not a.startswith("@")}
            base.update(v)
            t2 = dict(table)
            t2[(song, srcn)] = base
            ins.otra[int(k[6:])] = make_instr(ram, song, srcn, t2, patches)
    if ins.kind in ("ruido", "bateria"):
        # la percusión es una grabación (un platillo...) que se apaga sola y, sin lazo, el DSP corta la voz al final:
        # su volumen a lo largo de la muestra (RMS cada 64 muestras) y su brillo (centroide del espectro)
        xs = np.asarray(x, dtype=np.float64)
        blk = np.array([np.sqrt(np.mean(xs[i:i + 64] ** 2)) for i in range(0, len(xs), 64)] or [0.0])
        ins.senv = blk / blk.max() if blk.max() > 0 else blk
        ins.sloop = loopidx
        sp = np.abs(np.fft.rfft((xs - xs.mean()) * np.hanning(len(xs)))) if len(xs) > 1 else np.zeros(2)
        fr = np.fft.rfftfreq(len(xs), 1 / 32000.0) if len(xs) > 1 else np.zeros(2)
        ins.cent = float((sp * fr).sum() / sp.sum()) if sp.sum() > 0 else 4000.0
        if "decae" in kv:                           # la capa de ruido se apaga antes (dB por bloque de 64 muestras)
            ins.senv = ins.senv * 10 ** (-float(kv["decae"]) * np.arange(len(ins.senv)) / 20)
    return ins


def apply_track_level(instrs, track):
    """el nivel de cada instrumento en esta pista (nivelN=dB de la tabla): el volumen de las notas FM, PSG y ruido y el
    de los golpes PCM (pcm_db: las copias de la muestra cada 4 dB). Un instrumento con otro para esta pista (una
    variante con pista=N) se cambia por ese"""
    for s, ins in list(instrs.items()):
        if track in getattr(ins, "otra", {}):
            instrs[s] = ins.otra[track]
    for ins in instrs.values():
        ins.pan_u = getattr(ins, "pan", {}).get(track)
        ins.pan_sin = getattr(ins, "pansin", {}).get(track, [])
        rr = getattr(ins, "suelta", {}).get(track)
        if rr is not None and ins.ops:
            car = ins.carriers()
            ins.ops = [o[:8] + (rr,) if i in car else o for i, o in enumerate(ins.ops)]
        d = getattr(ins, "nivel", {}).get(track)
        if d:
            ins.vol += d
            if ins.kind == "bateria" and (ins.pcm or ins.banco):
                ins.pcm_db += d
    return instrs


def set_patch(ins, kv):
    """el parche (y el LFO) de una línea de la tabla: parche=alg,fb,op1..op4 [lfo=fms:ams] [am=a,b,c,d]"""
    p = kv["parche"].split(",")
    ins.alg, ins.fb = int(p[0]), int(p[1])
    ins.ops = [tuple(int(v) for v in o.split(":")) for o in p[2:6]]
    if "lfo" in kv:
        fms, ams = (int(v) for v in kv["lfo"].split(":"))
        ins.lfo = (ams & 3) << 4 | (fms & 7)
    if "am" in kv:
        ins.am = tuple(int(v) for v in kv["am"].split(","))
    ins.kind = "fm"


# ---------------------------------------------------------------- estilos (docs/55, "Estilos")
# MM_SND_ESTILO=a|b (make snd MM_SND_ESTILO=a): las pistas que tools/snd/arreglos.txt nombra para ese estilo se
# convierten con su paleta (tools/snd/estilo_<x>.txt, encima de instrumentos.txt), sus reglas de arreglo y su
# batería (tools/snd/bateria.py). Las demás pistas, y todo sin MM_SND_ESTILO, salen como hoy.
ESTILO = os.environ.get("MM_SND_ESTILO", "").strip().lower()
if ESTILO in ("", "hoy", "0"):
    ESTILO = ""


# MM_SND_SOLO=percusion (medir, tools/snd/estilos.py --percusion): en las pistas con estilo suenan solo los golpes
SOLO = os.environ.get("MM_SND_SOLO", "").strip().lower()


class Rules:
    """los arreglos de una pista con un estilo y su paleta (para crear instrumentos con nombre)"""

    def __init__(self, lines, patches):
        self.lines, self.patches = lines, patches

    def instr(self, name, base):
        pd = self.patches.get(name)
        if pd is None:
            raise SystemExit(f"arreglos: no hay un parche @{name}")
        ins = Instr(pd.get("tipo", "fm"), f0=base.f0)
        if ins.kind == "fm":
            set_patch(ins, pd)
        ins.oct, ins.vol, ins.noise = base.oct, base.vol + float(pd.get("vol", 0)), -1
        return ins


def read_style(estilo):
    """(tabla, parches) del estilo: tools/snd/estilo_<x>.txt. "@nombre clave=valor..." define un parche de la
    paleta; "CONJ SRCN usa=nombre ..." (o cualquier línea como las de instrumentos.txt) reemplaza la de la tabla."""
    tab, patches = {}, {}
    for line in (HERE / f"estilo_{estilo}.txt").read_text().splitlines():
        p = line.split("#")[0].split()
        if not p:
            continue
        if p[0].startswith("@"):
            patches[p[0][1:]] = dict(t.split("=", 1) for t in p[1:])
            continue
        key = (int(p[0], 0) if p[0] != "*" else None, int(p[1], 0))
        tab[key] = dict(t.split("=", 1) for t in p[2:])
    return tab, patches


# MM_SND_VARIANTE=fiel|media|sega|eleccion (docs/55, "Timbres"): con un estilo, los instrumentos que ajustó
# tools/snd/timbres.py (tools/snd/variantes_<x>.txt); "eleccion" toma la de cada instrumento de eleccion_<x>.txt. Sin
# la variable (o con "b"), el estilo de siempre.
VARIANTE = os.environ.get("MM_SND_VARIANTE", "").strip().lower()


def read_variants(estilo):
    """tools/snd/variantes_<x>.txt: CONJ SRCN VARIANTE clave=valor... -> {(conj, srcn, variante): claves}"""
    out = {}
    f = HERE / f"variantes_{estilo}.txt"
    if not f.exists():
        return out
    for line in f.read_text().splitlines():
        p = line.split("#")[0].split()
        if len(p) >= 3:
            out[(int(p[0], 0), int(p[1], 0), p[2])] = dict(t.split("=", 1) for t in p[3:])
    return out


def read_choice(estilo):
    """tools/snd/eleccion_<x>.txt: CONJ SRCN variante (fiel, media, sega o b) -> {(conj, srcn): variante}"""
    out = {}
    # MM_SND_AHORRO=1: encima, las alternativas que ahorran de eleccion_<x>_fm.txt
    for f in [HERE / f"eleccion_{estilo}.txt"] + [HERE / f"eleccion_{estilo}_fm.txt"] * (os.environ.get("MM_SND_AHORRO") == "1"):
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            p = line.split("#")[0].split()
            if len(p) >= 3:
                out[(int(p[0], 0), int(p[1], 0))] = p[2]
    return out


def apply_variant(tab, estilo, variante):
    """la tabla del estilo con las variantes de tools/snd/timbres.py: cada línea de la variante reemplaza el parche
    (parche, lfo, am) y el volumen de la del estilo; lo demás (usa=, f0, perc...) sigue como estaba"""
    if not variante or variante == "b":
        return tab
    var = read_variants(estilo)
    choice = read_choice(estilo) if variante == "eleccion" else {}
    out = dict(tab)
    for (song, srcn, name), kv in var.items():
        want = choice.get((song, srcn), "b") if variante == "eleccion" else variante
        if name != want:
            continue
        line = dict(out.get((song, srcn), {}))
        kv = {k: v for k, v in kv.items() if variante != "eleccion" or not k.startswith("nivel")}
        if "pista" in kv:                               # (solo en esa pista: make_instr, "@pistaN")
            n = kv.pop("pista")
            line[f"@pista{n}"] = kv
        else:
            line.update(kv)
        out[(song, srcn)] = line
    if variante == "eleccion":                          # (los niveles de la mezcla con lo elegido: variante "eleccion")
        for (song, srcn, name), kv in var.items():
            if name == "eleccion":
                line = dict(out.get((song, srcn), {}))
                line.update(kv)
                out[(song, srcn)] = line
    return out


def read_rules(estilo):
    """tools/snd/arreglos.txt: ESTILO CONJ PISTA REGLA clave=valor... -> {(conj, pista): [(regla, claves)]}. Una
    pista lleva el estilo si tiene al menos una línea para él (la regla "estilo" sola alcanza)."""
    out = {}
    for line in (HERE / "arreglos.txt").read_text().splitlines():
        p = line.split("#")[0].split()
        if not p:
            continue
        if estilo not in p[0].split(","):
            continue
        out.setdefault((int(p[1], 0), int(p[2])), []).append((p[3], dict(t.split("=", 1) for t in p[4:])))
    return out


def _noise_centroids():
    """centroide del ruido blanco del PSG en sus 3 velocidades (el registro se corre a reloj/16/N, N = 16, 32, 64): el
    espectro es |sinc(f/fs)|, medido hasta 16 kHz (lo que da el DSP del SNES a 32 kHz)"""
    f = np.linspace(1, 16000, 4000)
    out = []
    for n in (16, 32, 64):
        fs = PSG_CLOCK / 16.0 / n
        m = np.abs(np.sinc(f / fs))
        out.append(float((m * f).sum() / m.sum()))
    return out


NOISE_CENT = None


def noise_rate(ins, pitch):
    """la velocidad del ruido (0 la más aguda) cuyo brillo se parece más al de la muestra tocada a esa altura"""
    global NOISE_CENT
    if ins.noise >= 0:
        return ins.noise
    if NOISE_CENT is None:
        NOISE_CENT = _noise_centroids()
    played = getattr(ins, "cent", 4000.0) * pitch / 4096.0
    return int(np.argmin([abs(np.log(max(played, 1.0) / c)) for c in NOISE_CENT]))


# ---------------------------------------------------------------- música: del SPC a la Genesis
def find_loop(st):
    """(inicio, fin) del lazo en cuadros, o None si la pista termina. 1) la lista de patrones vuelve atrás
    (music_ptr_toplevel); 2) si no cambia (un patrón que se repite), el período de las notas desde la primera nota
    o, si no, desde el último patrón (el título: una entrada que no se repite y un patrón que repite solo)"""
    tp = st[:, 96].astype(int) | st[:, 97].astype(int) << 8
    play = st[:, 98]
    first = {}
    for f in range(1, len(tp)):
        if not play[f]:
            continue
        t = tp[f]
        if t not in first:
            first[t] = f
        elif t != tp[f - 1] and first[t] > 0:
            return int(first[t]), int(f)
    on = np.nonzero(play)[0]
    if len(on) and on[-1] < len(tp) - 2:
        return None                                  # terminó
    v = st[:, :96].reshape(-1, 8, 12)
    sig = (v[:, :, 9] > 0).astype(np.int64) * (1 + v[:, :, 0].astype(np.int64) + 256 * v[:, :, 2].astype(np.int64))
    kon_f = np.nonzero(sig.any(axis=1))[0]
    if not len(kon_f):
        return None
    n = len(sig)
    last = max(f for f in range(1, len(tp)) if tp[f] != tp[f - 1])
    for s in dict.fromkeys((int(kon_f[0]), last)):
        for P in range(30, (n - s) // 2):
            a, b = sig[s:n - P], sig[s + P:]
            same = (a == b).all(axis=1)
            # el tick del SPC no cae justo en el cuadro: se acepta una diferencia de un cuadro
            if same.mean() > 0.995:
                return int(s), int(s + P)
    return None


def ym_freq(f):
    """(bloque, fnum) del YM2612 para f Hz"""
    if f <= 0:
        return 0, 0
    for blk in range(8):
        fn = f * (1 << 20) / (YM_RATE * (1 << max(0, blk - 1))) if blk else f * (1 << 21) / YM_RATE
        if fn < 2048:
            return blk, max(1, int(round(fn)))
    return 7, 2047


class Vgm:
    def __init__(self):
        self.d = bytearray()
        self.samples = 0
        self.loop_off = None
        self.loop_samples = 0
        self.pcm_hits = 0                              # golpes en el DAC (la pista usa el canal PCM 1 del XGM2)
        self.pcm_medias = False                        # toca alguna muestra a 6650 Hz (main: Xgc)

    def ym(self, port, reg, val):
        self.d += bytes([0x52 + port, reg & 0xFF, val & 0xFF])

    def psg(self, val):
        self.d += bytes([0x50, val & 0xFF])

    def wait(self):
        self.d += b"\x62"
        self.samples += 735

    def pcm_bank(self, drums):
        """la batería (estilos, docs/55): las muestras en un bloque de datos (0x67, YM2612 PCM, sin signo) y el flujo 0
        al DAC (0x90-0x92). xgm2tool las pasa a muestras del XGM2 (canal PCM 1, prioridad de la música)"""
        data, self.pcm_at = bytearray(), {}
        for name, (b, rate) in drums.items():
            self.pcm_at[name] = (len(data), len(b), rate)
            data += bytes((x + 128) & 0xFF for x in b)
        self.d += b"\x67\x66\x00" + len(data).to_bytes(4, "little") + bytes(data)
        self.d += b"\x90\x00\x02\x00\x2A" + b"\x91\x00\x00\x01\x00"
        self.pcm_rate = None

    def pcm_play(self, drums, name):
        at, ln, rate = self.pcm_at[name]
        if rate != self.pcm_rate:
            self.d += b"\x92\x00" + rate.to_bytes(4, "little")
            self.pcm_rate = rate
        self.d += b"\x93\x00" + at.to_bytes(4, "little") + b"\x01" + ln.to_bytes(4, "little")
        self.pcm_hits += 1
        self.pcm_medias |= rate < RATE_OUT

    def mark_loop(self):
        self.loop_off = len(self.d)
        self.loop_at = self.samples

    def bytes(self):
        body = bytes(self.d) + b"\x66"
        h = bytearray(0x100)
        h[0:4] = b"Vgm "
        h[0x08:0x0C] = (0x170).to_bytes(4, "little")
        h[0x0C:0x10] = PSG_CLOCK.to_bytes(4, "little")
        h[0x18:0x1C] = self.samples.to_bytes(4, "little")
        if self.loop_off is not None:
            h[0x1C:0x20] = (0x100 + self.loop_off - 0x1C).to_bytes(4, "little")
            h[0x20:0x24] = (self.samples - self.loop_at).to_bytes(4, "little")
        h[0x24:0x28] = (60).to_bytes(4, "little")
        h[0x28:0x2A] = (0x0009).to_bytes(2, "little")
        h[0x2A] = 16
        h[0x2C:0x30] = YM_CLOCK.to_bytes(4, "little")
        h[0x34:0x38] = (0x100 - 0x34).to_bytes(4, "little")
        out = bytes(h) + body
        out = out[:4] + (len(out) - 4).to_bytes(4, "little") + out[8:]
        return out


def voice_arrays(st):
    """los estados del SPC por cuadro, voz por voz (8 voces): lo que lee convert_track. Los arreglos
    (tools/snd/arreglos.txt, apply_rules) agregan voces de mentira (eco, doblado, arpegio) a estas mismas tablas."""
    v = st[:, :96].reshape(-1, 8, 12)
    V = dict(srcn=v[:, :, 0].astype(np.int64),
             pitch=v[:, :, 1].astype(np.int64) | v[:, :, 2].astype(np.int64) << 8,
             volL=v[:, :, 3].astype(np.int8).astype(np.float64),
             volR=v[:, :, 4].astype(np.int8).astype(np.float64),
             env=(v[:, :, 5].astype(np.int64) | v[:, :, 6].astype(np.int64) << 8).astype(np.float64),
             envmax=(v[:, :, 7].astype(np.int64) | v[:, :, 8].astype(np.int64) << 8).astype(np.float64),
             kon=v[:, :, 9] > 0, kof=v[:, :, 10] > 0, noise=v[:, :, 11] > 0)
    V["eon"] = (st[:, 103:104].astype(np.int64) >> np.arange(8)) & 1 > 0 if st.shape[1] > 103 else \
        np.zeros_like(V["kon"])
    # por voz: peso para quedarse con un canal (1 las del SNES), de mentira (no le quita el canal a una del SNES),
    # clase de canal a la fuerza (None: la del instrumento), paneo fijo (None: el del SNES), cola al soltar
    V["meta"] = [dict(peso=1.0, virtual=False, clase=None, pan=None, cola=False) for _ in range(8)]
    return V


PANS = {"izq": 0x80, "der": 0x40, "centro": 0xC0}
PAN_MIN = 6                                           # cuadros que dura como poco un lado del DAC (panN=)


def _voices(x):
    return [int(t) for t in str(x).split(",") if t != ""]


def _add_voice(V, src, shift=0, gain=1.0, swap=False, **meta):
    """una voz de mentira: la voz `src` corrida `shift` cuadros, con el volumen por `gain` (y L/R cambiados)"""
    def sh(a, fill=0):
        col = a[:, src].copy()
        if shift:
            col = np.concatenate([np.full(shift, fill, dtype=col.dtype), col[:-shift]])
        return col
    cols = {k: sh(V[k]) for k in ("srcn", "pitch", "volL", "volR", "env", "envmax", "kon", "kof", "noise", "eon")}
    cols["volL"], cols["volR"] = cols["volL"] * gain, cols["volR"] * gain
    if swap:
        cols["volL"], cols["volR"] = cols["volR"], cols["volL"]
    for k, col in cols.items():
        V[k] = np.concatenate([V[k], col[:, None]], axis=1)
    m = dict(peso=0.3, virtual=True, clase=None, pan=None, cola=False)
    m.update(meta)
    V["meta"].append(m)
    return V["srcn"].shape[1] - 1


def _coro(V, instrs, glob):
    """coro= de un instrumento (docs/55, "Brinstar dormido, tercer intento: el coro"): cada voz del SNES que lo toca
    tiene una voz de mentira por copia (otro canal FM, desafinada C cents, DB dB más suave, N cuadros después) que
    solo suena con las notas de ese instrumento; y lfohz= enciende el LFO si la pista no lo pone"""
    import copy
    if glob.get("lfo") is None:
        hz = [ins.lfohz for ins in instrs.values() if getattr(ins, "lfohz", None) is not None]
        if hz:
            glob["lfo"] = hz[0] & 7
    con = {s: ins.coro for s, ins in instrs.items() if getattr(ins, "coro", None)}
    if not con:
        return
    for vo in range(8):
        tocadas = set(V["srcn"][V["kon"][:, vo], vo].tolist()) & set(con)
        for s in sorted(tocadas):
            for k, c in enumerate(con[s], 1):
                cents, db = float(c[0]), float(c[1]) if len(c) > 1 else 0.0
                shift = int(c[2]) if len(c) > 2 else 0
                pan = PANS[c[3]] if len(c) > 3 else None
                nv = _add_voice(V, vo, shift, 10 ** (db / 20), clase="fm", cents=cents, coro=k, pan=pan)
                otra = V["srcn"][:, nv] != s
                for key in ("env", "envmax"):
                    V[key][otra, nv] = 0
                V["kon"][otra, nv] = False
                if getattr(instrs[s], "resint", None):   # (resint=: cada canal, su grupo de armónicas)
                    ins = copy.copy(instrs[s])
                    ins.ops, ins.vivo = instrs[s].resint[k]
                    instrs[1000 * nv + s] = ins
                    V["srcn"][~otra, nv] = 1000 * nv + s
                elif instrs[s].coro_kv:               # (coro_parche=: las copias, con su parche)
                    ins = copy.copy(instrs[s])
                    set_patch(ins, instrs[s].coro_kv)
                    instrs[1000 * nv + s] = ins
                    V["srcn"][~otra, nv] = 1000 * nv + s


def apply_rules(V, rules, instrs):
    """los arreglos de un estilo (tools/snd/arreglos.txt) sobre las voces del SNES. Solo cambian la orquestación:
    las notas, el ritmo y los lazos son los del SPC. Devuelve lo global (el LFO, la cola del PSG)."""
    glob = {"psg_min": 110.0}                      # (con estilo: una nota más grave no va al PSG)
    nreal = 8
    for name, kv in rules.lines:
        db = 10 ** (float(kv.get("db", 0)) / 20)
        meta = {k: kv[k] for k in ("clase",) if k in kv}
        if "peso" in kv:
            meta["peso"] = float(kv["peso"])
        if "pan" in kv and kv["pan"] in PANS:
            meta["pan"] = PANS[kv["pan"]]
        if name == "lfo":
            glob["lfo"] = int(kv.get("hz", 3)) & 7
        elif name == "cola":
            glob["cola_psg"] = int(kv.get("psg", 1))
            if "rr" in kv:                         # (al soltar, los portadores con ese RR: solo en esas voces)
                glob["cola_rr"] = int(kv["rr"])
            sel = kv.get("voces", "eco")
            for vo in range(nreal):
                if sel == "todas" or (sel == "eco" and V["eon"][:, vo].mean() > 0.5) or \
                        (sel not in ("todas", "eco") and vo in _voices(sel)):
                    V["meta"][vo]["cola"] = True
        elif name == "eco":
            for vo in _voices(kv["voz"]):
                nv = _add_voice(V, vo, int(kv.get("cuadros", 8)), db, kv.get("pan") == "opuesto", eco=True, **meta)
                if "usa" in kv or "oct" in kv:
                    _remap(V, nv, instrs, rules, kv)
        elif name == "doblar":
            for vo in _voices(kv["voz"]):
                ss = set(V["srcn"][V["kon"][:, vo], vo].tolist())
                if ss and all(not getattr(instrs.get(x), "doblar", True) for x in ss):
                    continue                           # (doblar=0: el instrumento no se dobla; el ambiente PCM)
                nv = _add_voice(V, vo, 0, db, kv.get("pan") == "opuesto", **meta)
                _remap(V, nv, instrs, rules, kv)
        elif name == "vol":
            for vo in _voices(kv["voz"]):
                V["volL"][:, vo] *= db
                V["volR"][:, vo] *= db
        elif name == "quitar":
            a, b = int(kv.get("desde", 0)), int(kv.get("hasta", len(V["env"])))
            for vo in _voices(kv["voz"]):
                V["env"][a:b, vo] = 0
                V["envmax"][a:b, vo] = 0
                V["kon"][a:b, vo] = False
        elif name in ("peso", "clase", "pan"):
            for vo in _voices(kv["voz"]):
                V["meta"][vo].update(meta)
                if name == "peso":
                    V["meta"][vo]["peso"] = float(kv.get("w", kv.get("peso", 1)))
        elif name == "arpegio":
            _arpeggio(V, _voices(kv["voces"]), int(kv.get("cuadros", 2)), int(kv.get("minimo", 12)), db, instrs,
                      rules, kv, meta)
        elif name != "estilo":
            raise SystemExit(f"arreglos.txt: no conozco la regla {name}")
    return glob


def _remap(V, nv, instrs, rules, kv):
    """la voz nv con otro instrumento: el parche `usa` del estilo y/o `oct` octavas más (cada muestra que toca)"""
    import copy
    col = V["srcn"][:, nv]
    for s in sorted(set(col[V["kon"][:, nv]].tolist())):
        base = instrs.get(s)
        if base is None:
            continue
        key = 1000 * nv + s
        ins = rules.instr(kv["usa"], base) if "usa" in kv else copy.copy(base)
        ins.oct = base.oct + int(kv.get("oct", 0))
        ins.vol = base.vol + float(kv.get("vol", 0))
        instrs[key] = ins
        col[col == s] = key


def _arpeggio(V, voices, step, minimo, gain, instrs, rules, kv, meta):
    """un acorde largo de esas voces pasa a un arpegio en una voz (por omisión en el PSG): mientras al menos dos de
    ellas sostienen la misma nota desde hace `minimo` cuadros, las voces callan y la de mentira recorre sus alturas
    cada `step` cuadros (de la más grave a la más aguda). El ataque del acorde se oye como en el SNES."""
    n = len(V["env"])
    lastk = {vo: -10 ** 6 for vo in voices}
    nv = _add_voice(V, voices[0], 0, gain, **dict(meta, peso=float(kv.get("peso", 0.6))))
    for k in ("env", "envmax", "pitch", "volL", "volR"):
        V[k][:, nv] = 0
    V["kon"][:, nv] = False
    V["kof"][:, nv] = False
    V["noise"][:, nv] = False
    arp = Instr("psg", f0=440.0) if "usa" not in kv else rules.instr(kv["usa"], Instr("psg", f0=440.0))
    arp.f0 = 440.0
    key = 1000 * nv + 999
    instrs[key] = arp
    V["srcn"][:, nv] = key
    on_prev, k = False, 0
    for f in range(n):
        for vo in voices:
            if V["kon"][f, vo]:
                lastk[vo] = f
        held = [vo for vo in voices if V["env"][f, vo] > 0 and f - lastk[vo] >= minimo
                and instrs.get(int(V["srcn"][f, vo])) is not None and instrs[int(V["srcn"][f, vo])].f0]
        if len(held) < 2:
            on_prev = False
            continue
        hz = sorted(instrs[int(V["srcn"][f, vo])].f0 * V["pitch"][f, vo] / 4096 *
                    2 ** instrs[int(V["srcn"][f, vo])].oct for vo in held)
        loud = max(held, key=lambda vo: V["env"][f, vo] * max(abs(V["volL"][f, vo]), abs(V["volR"][f, vo])))
        if not on_prev:
            V["kon"][f, nv] = True
            k = 0
        V["pitch"][f, nv] = int(round(hz[(k // step) % len(hz)] * 4096 / 440.0))
        V["env"][f, nv] = V["env"][f, loud]
        V["envmax"][f, nv] = V["env"][f, loud]
        V["volL"][f, nv] = V["volL"][f, loud] * gain
        V["volR"][f, nv] = V["volR"][f, loud] * gain
        k += 1
        on_prev = True
        for vo in held:                             # las del acorde callan (sueltan su canal)
            V["env"][f, vo] = 0
            V["envmax"][f, vo] = 0


PCM_PASO, PCM_MIN = 4, -24                         # pcm=: niveles de 4 dB, hasta 24 dB debajo del golpe más fuerte


def pcm_level(a, ref):
    """pcm=: el nivel (dB, múltiplo de PCM_PASO) de un golpe de amplitud a contra el más fuerte de la pista; None si
    en el SNES no suena (volumen 0). El XGM2 no tiene volumen para el PCM: cada nivel es una copia de la muestra."""
    if a <= 1e-4:
        return None
    db = 20 * np.log10(a / max(ref, 1e-6))
    return int(max(PCM_MIN, min(0, PCM_PASO * round(db / PCM_PASO))))


def _scaled(drum, db):
    b, rate = drum
    x = np.frombuffer(b, dtype=np.int8).astype(np.float64) * 10 ** (db / 20)
    return np.clip(np.round(x), -127, 127).astype(np.int8).tobytes(), rate


def _resample(x, ratio):
    """x remuestreada: `ratio` muestras de x por cada muestra nueva (ratio < 1: más grave y más larga; por FFT, sin
    imágenes)"""
    n = max(1, int(round(len(x) / ratio)))
    X = np.fft.rfft(x)
    k = n // 2 + 1
    Y = np.zeros(k, dtype=complex)
    m = min(k, len(X))
    Y[:m] = X[:m]
    if ratio > 1:                                     # (más aguda: lo que pasa de la mitad nueva se pierde)
        Y[m - 1:] = 0
    return np.fft.irfft(Y, n) * (n / len(x))


def _a8(y, forma=0.0):
    """a 8 bits con signo. forma: el error de cada muestra pasa a la siguiente (e[n-1] * forma): el ruido del
    redondeo baja arriba (cerca de la mitad de la frecuencia de muestreo, donde el plato no tiene nada) y sube abajo,
    donde lo tapa el plato"""
    if not forma:
        return np.clip(np.round(y), -127, 127).astype(np.int8).tobytes()
    out = np.empty(len(y), dtype=np.int8)
    e = 0.0
    for i, v in enumerate(y):
        w = v + forma * e
        q = min(127, max(-127, int(round(w))))
        e = w - q
        out[i] = q
    return out.tobytes()


def pcm_alto_plan(V, instrs, n, drums, hit, pcm_db_of=None):
    """pcm_alto (el plato del título): {cuadro: nombre} de los golpes y {nombre: (bytes s8, Hz)} de sus copias. Cada
    copia es la muestra a la altura de cada golpe de ese cuadro (mezclados), al nivel del golpe (cada 4 dB contra el
    más fuerte) y del largo de la nota del SNES (hasta el siguiente KON de la voz o el silencio)"""
    srcn, pitch, kon, env = V["srcn"], V["pitch"], V["kon"], V["env"]
    plan, bank = {}, {}
    for sk, ins in instrs.items():
        if not getattr(ins, "pcm_alto", False) or getattr(ins, "pcm_mezcla", False):
            continue
        if ins.pcm_brr is not None:
            src, rate0, base = ins.pcm_brr, 32000.0, 4096.0
        else:
            b, r = (drums or {})[ins.pcm]
            src, rate0, base = np.frombuffer(b, dtype=np.int8).astype(np.float64), float(r), float(ins.pcm_altura)
        fs, vs = np.nonzero(kon[:n] & (srcn[:n] == sk))
        golpes = {}
        for f, vo in zip(fs.tolist(), vs.tolist()):
            if V["meta"][vo].get("virtual"):         # (un eco o un doblado del estilo no vuelve a dar el golpe: el
                continue                              # canal PCM lo empezaría de nuevo; docs/55 "segundo repaso")
            a = hit(vo, f)
            if a <= 1e-4:
                continue
            db = 20 * np.log10(a / max(ins.ref, 1e-6))
            if db < ins.pcm_min:
                continue
            nx = np.nonzero(kon[f + 1:n, vo])[0]
            fin = f + 1 + int(nx[0]) if len(nx) else n
            q = np.nonzero(env[f + 1:fin, vo] == 0)[0]
            fin = f + 1 + int(q[0]) if len(q) else fin
            golpes.setdefault(f, []).append((int(pitch[f, vo]), int(PCM_PASO * round(db / PCM_PASO)), fin - f))
        cache = {}
        if getattr(ins, "pcm_vol", False) and ins.pcm_brr is not None and ins.sloop is not None and golpes:
            dmax = max((d for g in golpes.values() for _, _, d in g), default=1)
            need = int(dmax / 60.0 * max(p for g in golpes.values() for p, _, _ in g) / base * rate0) + 64
            lz = src[ins.sloop:]
            if len(lz) and len(src) < need:           # (el lazo de la muestra, hasta el final de la nota)
                src = np.concatenate([src] + [lz] * int(np.ceil((need - len(src)) / len(lz))))

        def una(p):
            if p not in cache:
                cache[p] = _resample(src, p / base * rate0 / ins.pcm_hz)
            return cache[p]
        if getattr(ins, "pcm_vol", False):
            import hashlib
            fr = ins.pcm_hz / 60.0
            por = {}
            for f, vo in zip(fs.tolist(), vs.tolist()):
                if V["meta"][vo].get("virtual"):
                    continue
                nx = np.nonzero(kon[f + 1:n, vo])[0]
                fin = f + 1 + int(nx[0]) if len(nx) else n
                q = np.nonzero(env[f + 1:fin, vo] == 0)[0]
                fin = f + 1 + int(q[0]) if len(q) else fin
                cv = np.array([hit(vo, x) for x in range(f, fin)]) / max(ins.ref, 1e-6)
                if cv.max() <= 10 ** (ins.pcm_min / 20):
                    continue
                # pcm_junta=N: una nota que empieza N cuadros o menos después de otra va en la copia de esa (el canal
                # toca una muestra a la vez: la segunda cortaba a la primera; el ruido de la huida, voces 2 y 0)
                f0 = max([x for x in por if 0 <= f - x <= ins.pcm_junta] or [f])
                por.setdefault(f0, []).append((int(pitch[f, vo]), f - f0, np.round(cv, 3)))
            ys = {}
            for f, g in sorted(por.items()):
                # (2 cuadros de más: la copia siguiente, la vuelta de la pista, entra antes de que esta termine y
                # no queda un hueco; al final se apaga en 4 ms)
                L = int((max(o + len(cv) for _, o, cv in g) + 2) * fr)
                y = np.zeros(L)
                for p_, o, cv in g:
                    seg = np.concatenate([np.zeros(int(o * fr)), una(p_)])[:L]
                    t = np.arange(len(seg)) / fr - o
                    y[:len(seg)] += seg * np.interp(t, np.arange(len(cv)) + 0.5, cv, left=0.0)
                fade = min(len(y), int(0.004 * ins.pcm_hz))
                y[len(y) - fade:] *= np.linspace(1, 0, fade)
                key = hashlib.md5(repr([(p_, o, cv.tolist()) for p_, o, cv in g]).encode()).hexdigest()[:10]
                ys[key] = y
                plan[f] = f"{ins.pcm}@v{key}"
            top = max((np.abs(y).max() for y in ys.values()), default=1.0)
            gain = ins.pcm_pico / max(top, 1e-9) * 10 ** (ins.pcm_db / 20)
            for key, y in ys.items():
                bank[f"{ins.pcm}@v{key}"] = (_a8(y * gain, ins.pcm_forma), ins.pcm_hz)
            continue
        top = max((np.abs(una(p)).max() for g in golpes.values() for p, lv, _ in g if lv == 0), default=1.0)
        gain = ins.pcm_pico / max(top, 1e-9) * 10 ** (ins.pcm_db / 20)
        hits = sorted(golpes)

        def largo(p, d, f):
            """la nota entera o, si el SNES la corta antes (KOF) y el golpe siguiente no la corta igual (0,25 s
            después o menos: el canal toca la muestra nueva en lugar de esta), cortada cada 0,1 s: pocas copias"""
            nat = len(una(p))
            nxt = [h for h in hits if h > f]
            gap = (nxt[0] if nxt else n) - (f + d)
            cut = int(round(d / 6.0)) * 6 / 60.0 * ins.pcm_hz
            return nat if cut >= nat - 0.1 * ins.pcm_hz or gap <= 15 else int(cut)
        def hasta(f, L):
            """pcm_corte=1 (los timbales del prólogo, que repiten cada 8 cuadros): la copia dura solo lo que suena
            hasta el golpe PCM siguiente (que la reemplaza) y un cuadro más, en pasos de 2 cuadros: muchas menos muestras"""
            if not ins.pcm_corte:
                return L
            nxt = [h for h in hits if h > f]
            if not nxt:
                return L
            span = int(np.ceil((nxt[0] - f + 1) / 2.0)) * 2 / 60.0 * ins.pcm_hz
            return min(L, int(span))
        if ins.pcm_cola:
            # pcm_cola=K (el redoble de los timbales del prólogo): en el SNES cada golpe sigue sonando mientras entra
            # el siguiente (dos o tres voces a la vez); el canal PCM toca una muestra a la vez, así que cada copia
            # lleva el golpe nuevo y lo que les queda a los que siguen sonando, desde donde van, hasta el golpe
            # siguiente (y un cuadro más). K: los K golpes más recientes; pcm_largo=N: cada golpe que se monta con el
            # siguiente suena N cuadros como mucho (sin eso no caben: el XGM2 lleva 123 muestras por pista)
            fr = ins.pcm_hz / 60.0
            notas = [(f0, p, lv, d) for f0, g in golpes.items() for p, lv, d in g]
            sig = dict(zip(hits, hits[1:]))

            def suelto(f0, d):
                """un golpe que acaba antes del siguiente (el de 5,5 s del prólogo, o los de 31 cuadros de los redobles)"""
                return sig.get(f0, n) >= f0 + d
            for i, f in enumerate(hits):
                nxt = hits[i + 1] if i + 1 < len(hits) else None
                partes = set()
                for f0, p, lv, d in notas:
                    if ins.pcm_largo and not suelto(f0, d):    # (N cuadros como mucho; los golpes sueltos, enteros)
                        d = min(d, ins.pcm_largo)
                    if f0 <= f < f0 + d:
                        # (desde dónde y cuánto, en pasos de 2 cuadros: la mitad de copias; el XGM2 lleva 123 como mucho)
                        o = 2 * int(round((f - f0) / 2.0))
                        resto = d - o
                        if resto <= 0:
                            continue
                        L = min(resto, 2 * int(np.ceil((nxt - f + 1) / 2.0))) if nxt is not None else resto
                        partes.add((p, lv, o, L, int(L >= resto)))     # (1: la nota termina en esta copia)
                partes = sorted(partes, key=lambda x: x[2])[:ins.pcm_cola]    # (los golpes más recientes)
                partes = sorted(partes)
                name = f"{ins.pcm}@" + "+".join(f"{p:x}:{lv}:{o}:{L}:{r}" for p, lv, o, L, r in partes)
                if name not in bank:
                    y = np.zeros(int(max(L for _, _, _, L, _ in partes) * fr) + 1)
                    for p, lv, o, L, r in partes:
                        seg = una(p)[int(o * fr):int(o * fr) + int(L * fr)].copy()
                        if r:                         # (la nota termina en esta copia: sin chasquido)
                            fade = min(len(seg), int(0.012 * ins.pcm_hz))
                            seg[len(seg) - fade:] *= np.linspace(1, 0, fade)
                        y[:len(seg)] += seg * 10 ** (lv / 20)
                    fade = min(len(y), int(0.004 * ins.pcm_hz))
                    y[len(y) - fade:] *= np.linspace(1, 0, fade)
                    bank[name] = (_a8(y * gain, ins.pcm_forma), ins.pcm_hz)
                plan[f] = name
            continue
        for f, g in sorted(golpes.items()):
            g = sorted({(p, lv, hasta(f, largo(p, d, f))) for p, lv, d in g})
            name = f"{ins.pcm}@" + "+".join(f"{p:x}:{lv}:{L}" for p, lv, L in g)
            if name not in bank:
                y = np.zeros(max(L for _, _, L in g))
                for p, lv, L in g:
                    y[:L] += una(p)[:L] * 10 ** (lv / 20)
                fade = min(len(y), int(0.012 * ins.pcm_hz))     # (sin chasquido al cortar la nota)
                y[len(y) - fade:] *= np.linspace(1, 0, fade)
                bank[name] = (_a8(y * gain, ins.pcm_forma), ins.pcm_hz)
            plan[f] = name
    return plan, bank


def pcm_nota_plan(V, instrs, n, oir=None, hz=13300):
    """pcm_nota= (docs/55, "Brinstar dormido, tercer intento: el coro"): {cuadro: nombre} y {nombre: (bytes s8, Hz)} de
    las notas que van al canal PCM 1, y baja el FM de esas voces mientras suena la copia (queda a -60 dB, con su
    canal, para volver al final de la nota). Va antes de _coro: las copias del coro heredan el cruce"""
    import hashlib
    plan, bank = {}, {}
    for sk, ins in list(instrs.items()):
        if not getattr(ins, "pcm_nota", None):
            continue
        pico, corte, cruce, junta, centro, media = (ins.pcm_nota[0::2] + (0.0,) * 4)[:6]
        corte2 = ins.pcm_nota[3]                      # (CORTE=a/b: a al entrar y b al salir)
        cruce = int(cruce)
        notas = []
        for vo in range(8):
            for f in np.nonzero(V["kon"][:n, vo] & (V["srcn"][:n, vo] == sk))[0].tolist():
                nx = np.nonzero(V["kon"][f + 1:n, vo])[0]
                fin = f + 1 + int(nx[0]) if len(nx) else n
                q = np.nonzero(V["env"][f + 1:fin, vo] == 0)[0]
                fin = f + 1 + int(q[0]) if len(q) else fin
                e = np.maximum(V["env"][f:fin, vo], [V["envmax"][f, vo]] + [0] * (fin - f - 1)) / 2047.0
                cv = e * np.maximum(np.abs(V["volL"][f:fin, vo]), np.abs(V["volR"][f:fin, vo])) / 127.0
                # (el volumen del DSP va en pasos enteros, 1/16 en las notas suaves: un escalón por paso; alisado)
                w = np.hanning(15)
                cv = np.convolve(np.pad(cv, 7, mode="edge"), w / w.sum(), "valid")
                if cv.max() > 0:
                    notas.append(dict(vo=vo, f=f, p=int(V["pitch"][f, vo]), cv=cv))
        if not notas:
            continue
        ref = max(x["cv"].max() for x in notas)
        grupos = []
        for x in sorted(notas, key=lambda x: (-len(x["cv"]), x["f"])):
            for g in grupos:
                y = g[0]
                if y["p"] == x["p"] and len(x["cv"]) >= 0.75 * len(y["cv"]) and \
                        abs(20 * np.log10(x["cv"].max() / y["cv"].max())) <= junta:
                    g.append(x)
                    break
            else:
                grupos.append([x])
        src0, ys = ins.pcm_brr, {}
        for g in grupos:
            y0 = g[0]
            niv = np.exp(np.mean([np.log(x["cv"].max()) for x in g])) / y0["cv"].max()
            cv = y0["cv"] * niv / ref
            ok = np.nonzero(cv >= 10 ** (-corte / 20))[0]
            if not len(ok):
                continue
            a, b = int(ok[0]), int(np.nonzero(cv >= 10 ** (-min(corte2, corte) / 20))[0][-1]) + 1
            a, b = (0 if a < 8 else a), (len(cv) if len(cv) - b < 8 else b)
            if b - a < 3 * cruce:
                continue                              # (demasiado suave: toda en el FM)
            gs = np.zeros(len(cv))                    # (lo que suena del PCM en cada cuadro: 0 el FM solo, 1 el PCM)
            gs[a:b] = 1.0
            if cruce:
                sube = np.sin(0.5 * np.pi * (np.arange(cruce) + 0.5) / cruce)
                if a:
                    gs[a:a + cruce] = sube
                if b < len(cv):
                    gs[b - cruce:b] = sube[::-1]
            tr = [(a, b, hz)]                         # (los tramos: las puntas a media velocidad y el medio)
            if media:
                m = np.nonzero(cv >= cv.max() * 10 ** (-media / 20))[0]
                if not len(m):
                    tr = [(a, b, hz // 2)]
                else:
                    c0, c1 = int(m[0]), int(m[-1]) + 1
                    c0, c1 = (a if c0 - a < 20 else c0), (b if b - c1 < 20 else c1)
                    tr = [t for t in ((a, c0, hz // 2), (c0, c1, hz), (c1, b, hz // 2)) if t[1] > t[0]]
            if ins.sloop is not None:
                need = int(len(cv) / 60.0 * y0["p"] / 4096.0 * 32000.0) + 64
                lz = src0[ins.sloop:]
                src = np.concatenate([src0] + [lz] * int(np.ceil(max(0, need - len(src0)) / len(lz))))
            else:
                src = src0
            for i, (c0, c1, r) in enumerate(tr):
                fr = r / 60.0
                # (2 cuadros de más en un empalme: la muestra siguiente la corta; si no, quedaría un hueco sin CENTRO)
                fin = c1 + (2 if i + 1 < len(tr) else 0)
                y = _resample(src, y0["p"] / 4096.0 * 32000.0 / r)[int(c0 * fr):int(fin * fr)]
                t = np.arange(len(y)) / fr + c0
                vol = np.interp(t, np.arange(len(cv)) + 0.5, cv * gs)
                onda = vol.copy()
                m = int((0.004 if len(tr) == 1 else 0.005) * r)
                onda[:m] *= np.linspace(0, 1, m)
                e = min(len(y), int(c1 * fr) - int(c0 * fr))
                onda[e - m:e] *= np.linspace(1, 0, m)
                onda[e:] = 0
                if i == 0:
                    vol[:m] *= np.linspace(0, 1, m)
                if i + 1 == len(tr):
                    vol[e - m:e] *= np.linspace(1, 0, m)
                key = hashlib.md5(repr((y0["p"], c0, c1, r, np.round(cv, 3).tolist())).encode()).hexdigest()[:10]
                ys[key] = (y * onda, vol, r)
                for x in g:
                    if (oir is None or sk in oir) and c0 < len(x["cv"]):
                        plan[x["f"] + c0] = f"{sk}@n{key}"
            for x in g:
                f, L = x["f"], len(x["cv"])
                k = gs[:L] if len(gs) >= L else np.concatenate([gs, np.full(L - len(gs), gs[-1])])
                fm = np.maximum(np.sqrt(np.maximum(0.0, 1.0 - k ** 2)), 1e-3)
                for v in ("volL", "volR"):
                    V[v][f:f + L, x["vo"]] = V[v][f:f + L, x["vo"]] * fm
        top = max((np.abs(y).max() for y, _, _ in ys.values()), default=1.0)
        # (el pico que tendría cada volumen: CENTRO lo sigue igual en todos los tramos)
        por = max((np.abs(y).max() / max(v.max(), 1e-9) for y, v, _ in ys.values()), default=1.0) * pico / top
        for key, (y, vol, r) in ys.items():
            y = y * pico / top
            if np.abs(y).max() > 122:                 # (PICO de más de 122: los picos de la nota fuerte, limitados
                k = int(0.03 * r) | 1                 # en 30 ms; las demás notas, más fuertes contra el piso del DAC)
                from scipy.ndimage import maximum_filter1d
                w = np.hanning(k + 2)[1:-1]
                g = np.minimum(1.0, 122.0 / np.maximum(maximum_filter1d(np.abs(y), 2 * k + 1), 1e-9))
                y = y * np.convolve(np.pad(g, k // 2, mode="edge"), w / w.sum(), "valid")
            if centro:                                # (lo que sobre hasta 126: la nota fuerte, casi nada)
                e = vol * por * 1.05
                y = y + np.clip(np.minimum(e, 126 - e), 0, centro)
            bank[f"{sk}@n{key}"] = (_a8(y), r)
    return plan, bank


_mezcla_gain = [1.0]


def _imagen(y, hz):
    """lo que agrega tocar y (a hz) a media velocidad: cada muestra dos veces, una imagen de cada parcial en hz/2 - f. En
    dB contra la copia, las dos con el peso A del oído (un grave de 60 Hz casi no se oye y su imagen a 6,6 kHz sí)"""
    n = len(y)
    Y = np.abs(np.fft.rfft(y * np.hanning(n))) ** 2
    f = np.maximum(np.fft.rfftfreq(n, 1.0 / hz), 1.0)

    def pa(f):
        f2 = f ** 2
        return (12194.0 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) *
                                          (f2 + 12194.0 ** 2))) ** 2
    m = f < hz / 4.0
    g = np.maximum(hz / 2.0 - f, 1.0)
    img = Y[m] * (np.sinc(g[m] * 2.0 / hz) / np.maximum(np.sinc(f[m] * 2.0 / hz), 1e-6)) ** 2
    alto = (Y[~m] * pa(f[~m])).sum()                  # (y lo que se pierde: lo de arriba de hz/4)
    return 10 * np.log10(((img * pa(g[m])).sum() + alto) / max((Y * pa(f)).sum(), 1e-9) + 1e-9)


def _centra(y, centro, hz):
    """y corrida sobre el cero hasta `centro` escalones, siguiendo su volumen (como CENTRO en pcm_nota): lo suave no
    cruza el cero, donde el DAC del YM2612 tiene un escalón de más (una sinusoide suave sale cuadrada)"""
    from scipy.ndimage import maximum_filter1d
    k = int(0.05 * hz) | 1
    w = np.hanning(k + 2)[1:-1]
    e = maximum_filter1d(np.abs(y), 2 * k + 1)
    e = np.convolve(np.pad(e, k // 2, mode="edge"), w / w.sum(), "valid")
    return y + np.clip(np.minimum(e * 1.05, 126 - e), 0, centro)


def pcm_mezcla_plan(V, instrs, n, hit, loop=None, oir=None):
    """pcm_mezcla (la lluvia de Crateria): {cuadro: nombre} y {nombre: (bytes s8, Hz)}. Las notas de las muestras
    con pcm_mezcla=1 (pcm=snes) se tocan juntas en el canal PCM 1: entre dos entradas (una nota nueva, la vuelta de un
    fondo con pcm_trozo, el principio del lazo de la pista) la copia lleva todo lo que suena, cada voz con su volumen
    del SNES cuadro a cuadro (en pasos de 0,5 dB) y su altura; las copias iguales se guardan una vez. El nivel: el
    pico de la copia más fuerte en pcm_pico, menos el pcm_db más alto; cada muestra, con su pcm_db contra ese"""
    import hashlib
    srcn, pitch, kon, env = V["srcn"], V["pitch"], V["kon"], V["env"]
    mz = {sk: ins for sk, ins in instrs.items() if getattr(ins, "pcm_mezcla", False) and ins.pcm_brr is not None
          and (oir is None or sk in oir)}
    if not mz:
        return {}, {}
    if oir is not None and len(mz) < sum(1 for x in instrs.values() if getattr(x, "pcm_mezcla", False)):
        # (una sola para medir: con el nivel de la mezcla entera)
        _, todo = pcm_mezcla_plan(V, instrs, n, hit, loop, None)
        pico_todo = bool(todo)
    else:
        pico_todo = None
    hz = next(iter(mz.values())).pcm_hz
    fr = hz / 60.0
    dbmax = max(x.pcm_db for x in instrs.values() if getattr(x, "pcm_mezcla", False) and x.pcm_brr is not None)
    notas = []
    for sk, ins in mz.items():
        top = None
        fs, vs = np.nonzero(kon[:n] & (srcn[:n] == sk))
        for f, vo in zip(fs.tolist(), vs.tolist()):
            if V["meta"][vo].get("virtual"):
                continue
            nx = np.nonzero(kon[f + 1:n, vo])[0]
            fin = f + 1 + int(nx[0]) if len(nx) else n
            q = np.nonzero(env[f + 1:fin, vo] == 0)[0]
            fin = f + 1 + int(q[0]) if len(q) else fin
            cv = np.array([hit(vo, x) for x in range(f, fin)])
            notas.append(dict(sk=sk, on=f, fin=fin, p=int(pitch[f, vo]), cv=cv, fondo=ins.pcm_trozo != 0,
                              calla=getattr(ins, "pcm_calla", False)))
        top = max([x["cv"].max() for x in notas if x["sk"] == sk] or [1e-9])
        for x in notas:
            if x["sk"] == sk:
                x["ok"] = x["cv"].max() > top * 10 ** (ins.pcm_min / 20)
                if ins.pcm_recorta and x["ok"]:       # (el final que no se oye: no pide copias)
                    b0 = int(np.nonzero(x["cv"] > top * 10 ** (ins.pcm_min / 20))[0][-1]) + 1
                    x["fin"], x["cv"] = x["on"] + b0, x["cv"][:b0]
                if ins.pcm_paso and x["ok"]:      # (las notas que difieren menos que el paso, en la misma copia)
                    lv = 20 * np.log10(x["cv"].max() / top)
                    x["cv"] = x["cv"] * 10 ** ((ins.pcm_paso * round(lv / ins.pcm_paso) - lv) / 20)
    notas = [x for x in notas if x["ok"] and x["cv"].max() > 0]
    if not notas:
        return {}, {}

    def suena(x, f):
        return x["on"] <= f < x["fin"]
    # las vueltas de los fondos (pcm_trozo): al entrar, cada N cuadros sin otra nota encima y donde entra una nota de
    # las otras sin otra sonando
    reset = {id(x): [x["on"]] for x in notas if x["fondo"]}
    ons = sorted({x["on"] for x in notas} | ({loop[0]} if loop and loop[0] < n else set()))
    otras = [x for x in notas if not x["fondo"]]
    for x in notas:
        if not x["fondo"]:
            continue
        N = mz[x["sk"]].pcm_trozo
        if N < 0:                                     # (pcm_trozo=lazo: cada vuelta del lazo de la muestra a esa altura)
            sl = mz[x["sk"]].sloop or 0
            N = max(8, int(round((len(mz[x["sk"]].pcm_brr) - sl) / (x["p"] * 32000.0 / 4096.0) * 60)))
        r = x["on"]
        for f in range(x["on"] + 1, x["fin"]):
            arriba = [y for y in otras if suena(y, f)]
            if any(y["on"] == f for y in arriba) and not any(y["on"] < f for y in arriba):
                r = f
                reset[id(x)].append(f)
            elif x["calla"] and any(y["fin"] == f for y in otras) and not arriba:
                r = f                                 # (pcm_calla: vuelve a empezar cuando se calla la otra)
                reset[id(x)].append(f)
            elif f - r >= N and not arriba:
                r = f
                reset[id(x)].append(f)
            elif loop and f == loop[0]:
                r = f
                reset[id(x)].append(f)
    bnd = sorted(set(ons) | {f for v in reset.values() for f in v})
    cache = {}
    dmax = {}
    for x in notas:
        dmax[(x["sk"], x["p"])] = max(dmax.get((x["sk"], x["p"]), 0), x["fin"] - x["on"])

    def una(x):
        k = (x["sk"], x["p"])
        if k not in cache:
            ins = mz[x["sk"]]
            src = ins.pcm_brr
            need = int((dmax[k] + 4) / 60.0 * x["p"] / 4096.0 * 32000.0) + 64
            if ins.sloop is not None and len(src) < need and len(src[ins.sloop:]):
                lz = src[ins.sloop:]
                src = np.concatenate([src] + [lz] * int(np.ceil((need - len(src)) / len(lz))))
            cache[k] = _resample(src, x["p"] / 4096.0 * 32000.0 / hz)
        return cache[k]
    # las copias: la clave es lo que suena, con los cuadros en pasos de 2 y el nivel de cada parte (mediana y
    # principio, en pasos de 1 dB), sin el largo: el N-SPC corre las notas un cuadro de una vez a otra y la misma
    # ráfaga daba otra copia (con pcm_paso, el nivel en esos pasos; y si las partes están corridas 2 cuadros más,
    # la misma copia). Cada copia dura lo que la vez más larga (la entrada siguiente la corta)
    plan, segs = {}, {}
    for i, b in enumerate(bnd):
        e = bnd[i + 1] if i + 1 < len(bnd) else n
        if e <= b:
            continue
        partes = []
        for x in notas:
            if not (x["on"] < e and x["fin"] > b):
                continue
            if x["calla"] and any(y["on"] < e and y["fin"] > b for y in otras):
                continue                              # (pcm_calla: con otra nota en la copia, el fondo no va)
            if x["fondo"]:
                r = max(v for v in reset[id(x)] if v <= b) if x["on"] <= b else x["on"]
            else:
                r = x["on"]
            o = max(b, x["on"]) - r                   # (cuadros desde el principio de la muestra)
            d0 = max(0, x["on"] - b)                  # (cuadros desde el principio de la copia)
            L = min(x["fin"], e + 2) - max(b, x["on"])
            cv = x["cv"][max(b, x["on"]) - x["on"]:][:L]
            db = 20 * np.log10(np.maximum(cv, 1e-6))
            rel = mz[x["sk"]].pcm_db - dbmax
            q = mz[x["sk"]].pcm_paso or 1.0           # (con pcm_paso, el nivel de cada parte en esos pasos)
            db0 = float(db[0])
            if mz[x["sk"]].pcm_recorta:               # (un pad que entra desde el silencio: su primer cuadro, 1 o 2 de
                db0 = max(db0, float(np.median(db)) - 12.0)   # volumen, no hace otra copia)
            k = (x["sk"], x["p"], 2 * round(o / 2), 2 * round(d0 / 2), rel, q * round(float(np.median(db)) / q),
                 q * round(db0 / q))
            partes.append((k, o, d0, L, cv * 10 ** (rel / 20)))
        if not partes:
            continue
        tapa = min((mz[x["sk"]].pcm_tapa for x in notas if mz[x["sk"]].pcm_tapa), default=0.0)
        if tapa and len(partes) > 1:                  # (pcm_tapa: la cola que queda tapada por las otras no pide copia)
            def fuerza(q):
                (sk, p, *_), o, d0, L, cv = q
                y = una(dict(sk=sk, p=p))[int(round(o * fr)):][:int(L * fr)]
                t = np.arange(len(y)) / fr
                return np.sqrt(np.mean((y * np.interp(t, np.arange(len(cv)) + 0.5, cv)) ** 2)) if len(y) else 0.0
            fz = [fuerza(q) for q in partes]
            partes = [q for q, v in zip(partes, fz) if q[1] == 0 or v > max(fz) * 10 ** (-tapa / 20)]
        key = hashlib.md5(repr(sorted(k for k, *_ in partes)).encode()).hexdigest()[:10]
        if key not in segs:                           # (una copia que ya está, con las partes corridas 2 cuadros)
            ks = sorted(k for k, *_ in partes)
            for k2, p2 in segs.items():
                ks2 = sorted(k for k, *_ in p2)
                if len(ks2) == len(ks) and all(
                        a[:2] == c[:2] and a[4] == c[4] and abs(a[2] - c[2]) <= 2 and abs(a[3] - c[3]) <= 2 and
                        (a[5:] == c[5:] or mz[a[0]].pcm_recorta and max(abs(a[5] - c[5]), abs(a[6] - c[6])) <=
                         mz[a[0]].pcm_paso) for a, c in zip(ks, ks2)):
                    key = k2
                    break
        plan[b] = key
        if key not in segs or max(d0 + L for _, _, d0, L, _ in partes) > max(d0 + L for _, _, d0, L, _ in segs[key]):
            segs[key] = partes
    ys = {}
    for key, partes in segs.items():
        Lc = max(d0 + L for _, _, d0, L, _ in partes)
        y = np.zeros(int(Lc * fr) + 1)
        for (sk, p, *_), o, d0, L, cv in partes:
            src = una(dict(sk=sk, p=p))
            a0 = int(round(o * fr))
            seg = src[a0:a0 + int(L * fr)]
            if len(seg) < int(L * fr):                # (más larga que la muestra sin lazo: termina ahí)
                seg = np.concatenate([seg, np.zeros(int(L * fr) - len(seg))])
            t = np.arange(len(seg)) / fr
            i0 = int(round(d0 * fr))
            y[i0:i0 + len(seg)] += seg[:len(y) - i0] * np.interp(t, np.arange(len(cv)) + 0.5, cv)[:len(y) - i0]
        fade = min(len(y), int(0.004 * hz))
        y[len(y) - fade:] *= np.linspace(1, 0, fade)
        ys[key] = y
    ref = next(iter(mz.values()))
    top = max(np.abs(y).max() for y in ys.values())
    gain = ref.pcm_pico / max(top, 1e-9) * 10 ** (dbmax / 20)
    if pico_todo is not None:                         # (la ganancia de la mezcla entera)
        gain = _mezcla_gain[0]
    _mezcla_gain[0] = gain
    bank, nombre = {}, {k: f"mezcla@{k}" for k in ys}
    for k, partes in segs.items():
        (sk, p, *_), o, d0, L, cv = partes[0]
        ins = mz[sk]
        if len(partes) > 1 or not ins.pcm_banco or o or d0:
            continue
        q = ins.pcm_paso or 3.0
        med = float(np.median(cv))
        forma = np.ones(2) if cv.max() < 1.3 * med and cv.min() > med / 1.3 else cv / med
        nv = 10 ** (q * round(20 * np.log10(med * gain) / q) / 20)
        y = una(dict(sk=sk, p=p))
        y = y[:int((ins.pcm_largo if len(forma) == 2 and ins.pcm_largo else L) * fr)]
        y = y * np.interp(np.arange(len(y)) / fr, np.arange(len(forma)) + 0.5, forma)
        oye = np.nonzero(np.abs(y) > np.abs(y).max() * 0.01)[0]
        y = y[:int(oye[-1]) + 1]
        fade = min(len(y), int(0.02 * hz))
        y[len(y) - fade:] *= np.linspace(1, 0, fade)
        ys[k] = y * nv / gain
        nombre[k] = "banco@" + hashlib.md5(ys[k].tobytes()).hexdigest()[:10]
    medio = min([m for m in (mz[x["sk"]].pcm_medio for x in notas) if m] or [0.0])   # (el de las muestras de la pista)
    for k, y in ys.items():
        y, r = y * gain, hz
        if medio and hz == RATE_OUT and _imagen(y, hz) < -medio:
            y, r = _resample(y, 2.0), hz // 2
        if ref.pcm_centro:
            y = _centra(y, ref.pcm_centro, r)
        bank[nombre[k]] = (_a8(y, ref.pcm_forma), r)
    return {f: nombre[k] for f, k in plan.items()}, bank


# el YM2612 sale por un DAC de 9 bits: una nota FM suave no baja como pide el TL (0,75 dB por paso) sino que se queda
# arriba (el escalón más chico del DAC), y desde TL 64 ya no baja más (-34 dB). Medido con genrender (MAME y Nuked
# igual; Genesis Plus GX en el juego, lo mismo): un operador solo, (TL, dB contra TL 0). Sin corregir, un fundido de
# entrada del SNES (el volumen maestro del N-SPC que sube, como al principio del prólogo) sonaba con la mitad de la
# subida: las notas del principio, 3-5 dB de más (docs/55 "El timbal del prólogo, segundo repaso")
DAC9 = ((0, 0.0), (4, -2.95), (8, -5.88), (12, -8.76), (16, -11.61), (20, -14.38), (24, -17.09), (28, -19.65),
        (32, -22.13), (36, -24.33), (40, -26.49), (44, -28.21), (48, -29.95), (52, -31.18), (56, -32.46),
        (60, -32.76), (64, -34.15))


def dac9_tl(tl):
    """el TL que suena como pide `tl` (a 0,75 dB por paso) a la salida del DAC de 9 bits; lo que pide menos de lo que
    da el DAC (-34 dB) queda en TL 64, que suena igual que más"""
    if tl <= 0 or tl >= DAC9[-1][0]:
        return tl
    want = -0.75 * tl
    t = np.array([x for x, _ in DAC9], dtype=float)
    d = np.array([y for _, y in DAC9])
    if want <= d[-1]:
        return DAC9[-1][0]
    return max(tl, int(round(float(np.interp(-want, -d, t)))))


def convert_track(st, instrs, loop, end, mix, trace=None, rules=None, drums=None, stats=None, notes=None, oir=None):
    """estados del SPC por cuadro -> VGM (YM2612: canales 0-4; PSG: 0-2 tono, 3 ruido). Con `trace` (una lista)
    anota además lo que suena en cada canal y cuadro, para el proyecto de Furnace (mkfur.py):
    (cuadro, canal, instrumento, Hz, atenuación (pasos del TL o del PSG), paneo, nota nueva, ruido) o
    (cuadro, canal, None, ...) al soltarlo.
    rules: los arreglos de un estilo (tools/snd/arreglos.txt, docs/55 "Estilos"); drums: las muestras de batería del
    estilo (tools/snd/bateria.py) por nombre. Sin ellos sale lo de hoy, byte a byte. oir (medir, tools/snd/plato.py):
    solo suenan esas muestras, pero los canales se reparten como con todas (lo que suena de verdad en la mezcla)."""
    V = voice_arrays(st)
    glob = {}
    if rules:
        glob = apply_rules(V, rules, instrs)
    nota_plan, nota_bank = pcm_nota_plan(V, instrs, len(V["srcn"]) if end is None else end, oir)
    _coro(V, instrs, glob)
    NV = V["srcn"].shape[1]
    meta = V["meta"]
    n = len(V["srcn"]) if end is None else end
    srcn, pitch, volL, volR = V["srcn"], V["pitch"], V["volL"], V["volR"]
    env, envmax, kon, kof, noise_dsp = V["env"], V["envmax"], V["kon"], V["kof"], V["noise"]
    vg = Vgm()
    # canales de la Genesis: ("fm", 0..4), ("psg", 0..2), ("ruido", 3)
    chans = [("fm", i) for i in range(5)] + [("psg", i) for i in range(3)] + [("ruido", 3)]
    brillo = [x.noise_n for x in instrs.values() if x.noise == 3]
    if brillo:                                        # ruido=3: el ruido se corre al ritmo del cuadrado 3 del PSG,
        chans.remove(("psg", 2))                      # que queda para eso (en silencio, con su período fijo)
    owner = {c: None for c in chans}                  # voz del SNES que lo usa
    patch = {c: None for c in chans}
    last = {c: {} for c in chans}
    tail = {}                                         # PSG con cola: canal -> atenuación (sube de a poco al soltar)
    vchan = [None] * NV                               # canal de cada voz del SNES
    vlast = [None] * NV                               # el último canal que usó (para volver al mismo)
    master = mix.get("musica_db", 0.0)
    dac9 = bool(rules) and os.environ.get("MM_SND_DAC9", "1") != "0"   # (con estilo; docs/55 "segundo repaso")
    # inicio: LFO apagado, canal 3 normal, todo en silencio
    vg.ym(0, 0x22, 0)
    vg.ym(0, 0x27, 0)
    for c in range(5):
        port, ch = (0, c) if c < 3 else (1, c - 3)
        vg.ym(0, 0x28, (port << 2) | ch)
        for r in (0x40, 0x44, 0x48, 0x4C):
            vg.ym(port, r + ch, 127)
    for c in range(4):
        vg.psg(0x9F | (c << 5))
    if brillo:
        nn = brillo[0]
        vg.psg(0x80 | (2 << 5) | (nn & 15))
        vg.psg(nn >> 4)
        vg.psg(0x9F | (2 << 5))
    if glob.get("lfo") is not None:                   # el LFO del YM2612 (vibrato y trémolo de los parches)
        vg.ym(0, 0x22, 0x08 | glob["lfo"])

    def cls(ins, voice, f):
        if ins.kind == "ruido" or noise_dsp[f, voice]:
            return "ruido"
        if ins.kind == "bateria":
            return "fm" if ins.capa == "fm" else "ruido"   # (la capa de un golpe de batería)
        return meta[voice]["clase"] or ins.kind

    vpos = [0.0] * NV                                 # dónde va cada voz en su muestra (muestras de 32 kHz)
    kon_at = [0] * NV                                 # (el cuadro del último KON de cada voz: caida=)

    def amp(voice, f):
        e = max(env[f, voice], envmax[f, voice] if kon[f, voice] else 0)
        a = e / 2047.0 * max(abs(volL[f, voice]), abs(volR[f, voice])) / 127.0
        ins = instrs.get(int(srcn[f, voice]))
        senv = getattr(ins, "senv", None)
        if senv is not None and not noise_dsp[f, voice]:   # la percusión: lo que suena de la grabación
            k = int(vpos[voice] / 64)
            if ins.perc and k < len(senv):            # (un golpe: lo más fuerte de lo que suena en este cuadro)
                k1 = int((vpos[voice] + pitch[f, voice] * 32000.0 / 4096.0 / 60.0) / 64)
                a *= senv[k:max(k + 1, min(k1, len(senv)))].max()
                return a
            if k >= len(senv):
                lp = ins.sloop
                if lp is None:
                    return 0.0                        # sin lazo: el DSP corta la voz al final de la muestra
                k = lp // 64 + (k - lp // 64) % max(1, len(senv) - lp // 64)
            a *= senv[min(k, len(senv) - 1)]
        return a

    def rank(voice, f):                               # para quedarse con un canal (peso= del instrumento: el plato FM)
        ins = instrs.get(int(srcn[f, voice]))
        return amp(voice, f) * meta[voice]["peso"] * getattr(ins, "peso", 1.0)

    def release(c, keep=False):
        kind, i = c
        if kind == "fm":
            port, ch = (0, i) if i < 3 else (1, i - 3)
            if keep and "cola_rr" in glob and patch[c] is not None:
                for o in patch[c].carriers():
                    vg.ym(port, 0x80 + 4 * o + ch, patch[c].ops[o][6] << 4 | glob["cola_rr"])
                patch[c] = None                       # (la nota siguiente escribe su parche entero)
            vg.ym(0, 0x28, (port << 2) | ch)
        elif keep and kind != "ruido" and last[c].get("att") is not None:
            tail[c] = last[c]["att"]                  # PSG con cola: baja sola (abajo)
        else:
            vg.psg(0x9F | (i << 5))
        last[c].pop("att", None)
        owner[c] = None
        if trace is not None:
            trace.append((f, c, None, 0, 0, 0, False, 0))

    def hit(voice, f):                                # la fuerza de un golpe (sin la grabación)
        return envmax[f, voice] / 2047.0 * max(abs(volL[f, voice]), abs(volR[f, voice])) / 127.0

    for ins in instrs.values():                       # el golpe más fuerte de cada batería en la pista
        if ins.kind == "bateria":
            m = kon[:n] & (srcn[:n] == [k for k, x in instrs.items() if x is ins][0])
            fs, vs = np.nonzero(m)
            ins.ref = max([hit(vo, ff) for ff, vo in zip(fs, vs)] or [1.0])
    pcm_last = -1                                     # (un golpe de batería por cuadro)
    alto_plan, alto_bank = pcm_alto_plan(V, instrs, n, drums, hit)
    mezcla_plan, mezcla_bank = pcm_mezcla_plan(V, instrs, n, hit, loop, oir)
    banco_plan, banco_bank = banco.plan(V, instrs, n, hit, oir)
    mezcla_plan.update(banco_plan)
    mezcla_bank.update(banco_bank)
    mezcla_plan.update(nota_plan)                     # (pcm_nota: también en cualquier cuadro)
    mezcla_bank.update(nota_bank)
    alto_bank.update(mezcla_bank)
    if alto_bank and not drums:                       # (el plato del título: la muestra a la altura de cada golpe)
        drums = {}
    if drums is not None and (drums or alto_bank):    # pcm=: una copia de la muestra por nivel que se usa
        drums = dict(drums)
        for ins in instrs.values():
            if ins.kind == "bateria" and ins.pcm and not getattr(ins, "pcm_alto", False):
                sk = [k for k, x in instrs.items() if x is ins][0]
                fs, vs = np.nonzero(kon[:n] & (srcn[:n] == sk))
                for ff, vo in zip(fs, vs):
                    if meta[vo]["virtual"]:           # (los ecos del estilo no tocan el PCM)
                        continue
                    lv = pcm_level(hit(vo, ff) * 10 ** (ins.pcm_db / 20), ins.ref)
                    if lv is not None:
                        drums.setdefault(f"{ins.pcm}@{lv}", _scaled(drums[ins.pcm], lv))
        drums = {k: v for k, v in drums.items() if "@" in k or any(
            x.kind == "bateria" and not x.pcm and k in [m for _, m in x.golpes] for x in instrs.values())}
        drums.update(alto_bank)
        vg.pcm_bank(drums)                            # la batería: las muestras en un bloque y un flujo al DAC
    # el paneo del DAC (panN= de un golpe PCM, docs/55 "El paneo de la nave"): el canal 6 del YM2612 (todo el PCM) a
    # la izquierda, al centro o a la derecha, como las voces del SNES que tocan ese golpe
    pan_sk = {sk for sk, x in instrs.items() if x.kind == "bateria" and x.pcm and getattr(x, "pan_u", None)}
    otro_pcm = {sk for sk, x in instrs.items() if x.kind == "bateria" and x.pcm and sk not in pan_sk}
    dac = dict(pan=None)

    def dac_pan(f):
        Lw = Rw = 0.0
        u, sin = 0.0, []
        for voice in range(NV):
            sk = int(srcn[f, voice])
            if sk in pan_sk:
                a = amp(voice, f)
                L, R = abs(volL[f, voice]), abs(volR[f, voice])
                if a > 0 and max(L, R) > 0:
                    Lw += a * L / max(L, R)
                    Rw += a * R / max(L, R)
                u, sin = instrs[sk].pan_u, instrs[sk].pan_sin
            elif sk in otro_pcm and env[f, voice] > 0:   # (otro golpe en el DAC: se movería con la nave)
                return 0xC0, True
        if any(a <= f <= b for a, b in sin):            # (un efecto PCM suena ahí: también se movería)
            return 0xC0, True
        if Lw + Rw < 1e-4:
            return 0xC0, False
        d = 20 * np.log10(max(Rw, 1e-6) / max(Lw, 1e-6))
        return (0x40 if d > u else 0x80 if d < -u else 0xC0), False

    pan_plan = None
    if pan_sk:                                        # el lado de cada cuadro, mirando la pista entera: un lado que
        want = []                                     # dura menos de PAN_MIN cuadros queda al centro (sin retraso)
        for f in range(n):
            for voice in range(NV):
                vpos[voice] = 0.0 if kon[f, voice] else vpos[voice] + pitch[f - 1, voice] * 32000.0 / 4096.0 / 60.0
            want.append(dac_pan(f))
        pan_plan = [w for w, _ in want]

        def runs(p):
            i = 0
            while i < n:
                j = i
                while j < n and p[j] == p[i]:
                    j += 1
                yield i, j
                i = j
        for i, j in list(runs(pan_plan)):
            if pan_plan[i] != 0xC0 and j - i < PAN_MIN:
                pan_plan[i:j] = [0xC0] * (j - i)
        for i, j in list(runs(pan_plan)):             # (y un centro corto entre dos veces el mismo lado, si no es a
            if pan_plan[i] == 0xC0 and 0 < i and j < n and j - i < PAN_MIN and \
                    pan_plan[i - 1] == pan_plan[j] and not any(want[k][1] for k in range(i, j)):   # la fuerza)
                pan_plan[i:j] = [pan_plan[j]] * (j - i)
        vpos = [0.0] * NV

    for f in range(n):
        for voice in range(NV):                       # avance de cada voz en su muestra
            vpos[voice] = 0.0 if kon[f, voice] else vpos[voice] + pitch[f - 1, voice] * 32000.0 / 4096.0 / 60.0
        if loop and f == loop[0]:
            vg.mark_loop()
            for c in chans:                          # al volver, todo se escribe de nuevo
                last[c] = {}
                patch[c] = None
            dac["pan"] = None
        if f in mezcla_plan and drums is not None and pcm_last != f:   # (pcm_mezcla: también sin nota nueva)
            vg.pcm_play(drums, mezcla_plan[f])
            pcm_last = f
        # notas nuevas
        for voice in range(NV):
            if not kon[f, voice]:
                continue
            ins = instrs.get(int(srcn[f, voice]))
            if ins is not None and meta[voice].get("eco") and (ins.perc or ins.kind == "bateria" or
                                                               not getattr(ins, "eco", True)):
                ins = None                            # (el eco falso de un estilo es para las notas: el de un golpe
                                                      # es otro golpe, que el SNES no da; docs/55 "segundo repaso")
            if ins is None or ins.kind == "no":
                if vchan[voice]:
                    release(vchan[voice])
                    vchan[voice] = None
                continue
            if ins.kind == "bateria":                # el golpe: la muestra en el DAC (y su capa de ruido, si tiene)
                if ins.pcm and meta[voice]["virtual"]:
                    name = None                       # (el eco de un estilo no da otro golpe PCM: cortaría el primero)
                elif getattr(ins, "pcm_alto", False):   # (a la altura del golpe; None: más suave que pcm_min)
                    name = alto_plan.get(f)
                elif ins.pcm:                         # (cada golpe, al nivel del SNES)
                    lv = pcm_level(hit(voice, f) * 10 ** (ins.pcm_db / 20), ins.ref)
                    name = None if lv is None else f"{ins.pcm}@{lv}"
                else:
                    name = ins.pick(hit(voice, f))
                if name and drums and pcm_last != f and (oir is None or int(srcn[f, voice]) in oir):
                    vg.pcm_play(drums, name)
                    pcm_last = f
                if not ins.capa:
                    continue
            k = cls(ins, voice, f)
            c = vchan[voice]
            if c is None or c[0] != k:
                if c is not None:
                    release(c)
                cand = [x for x in chans if x[0] == k]
                if k == "psg" or k == "fm":
                    cand = [x for x in chans if x[0] == k] + [x for x in chans if x[0] == ("psg" if k == "fm" else "fm")]
                if meta[voice]["virtual"] and meta[voice]["clase"]:
                    cand = [x for x in chans if x[0] == k]   # (una voz de mentira solo va a su clase)
                if glob.get("psg_min") and ins.f0 and \
                        ins.f0 * pitch[f, voice] / 4096.0 * 2.0 ** ins.oct < glob["psg_min"]:
                    cand = [x for x in cand if x[0] != "psg"]   # (el PSG no baja de 109 Hz: no cambia la nota)
                if not cand:
                    continue
                free = [x for x in cand if owner[x] is None]
                pref = [x for x in free if x == vlast[voice]]
                if pref:
                    c = pref[0]
                elif free:
                    c = free[0]
                elif not meta[voice]["virtual"] and any(meta[owner[x]]["virtual"] for x in cand):
                    # (una voz del SNES le quita el canal a una de mentira antes que a otra del SNES)
                    c = min((x for x in cand if meta[owner[x]]["virtual"]), key=lambda x: rank(owner[x], f))
                    vchan[owner[c]] = None
                    release(c)
                else:                                 # se le quita a la voz más baja si es más baja que esta
                    same = [x for x in cand if x[0] == cand[0][0]] or cand
                    if meta[voice]["virtual"]:        # (una de mentira solo se lo quita a otra de mentira)
                        same = [x for x in same if meta[owner[x]]["virtual"]]
                        if not same:
                            continue
                    c = min(same, key=lambda x: rank(owner[x], f))
                    if rank(owner[c], f) > rank(voice, f):
                        continue
                    vchan[owner[c]] = None
                    release(c)
                owner[c] = voice
                vchan[voice] = c
                vlast[voice] = c
                tail.pop(c, None)
            # cambio de instrumento (FM): parche
            kind, i = c
            if kind == "fm":
                port, ch = (0, i) if i < 3 else (1, i - 3)
                if patch[c] is not ins:
                    vg.ym(0, 0x28, (port << 2) | ch)
                    regs = ins.regs()
                    car = ins.carriers()
                    for j, base in enumerate((0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90)):
                        for o in range(4):
                            # el TL de los portadores lo pone después la envolvente del SNES (att); los moduladores
                            # llevan el suyo (si no, un parche con algoritmo 0-6 suena sin modulación)
                            vg.ym(port, base + 4 * o + ch, 127 if base == 0x40 and o in car else regs[j * 4 + o])
                    vg.ym(port, 0xB0 + ch, (ins.fb << 3) | ins.alg)
                    patch[c] = ins
                    last[c].pop("att", None)
            last[c]["kon"] = True
            last[c]["ins"] = ins
        # estado de cada canal en uso
        for c in chans:
            voice = owner[c]
            if voice is None:
                if c in tail:                         # cola del PSG: baja de a poco (el eco del SNES)
                    t = tail[c] + glob.get("cola_psg", 1)
                    if t >= 15:
                        del tail[c]
                        vg.psg(0x9F | (c[1] << 5))
                    else:
                        tail[c] = t
                        vg.psg(0x90 | (c[1] << 5) | t)
                continue
            ins = last[c].get("ins")
            if ins is None:                           # (la cola de una copia de coro=, atrasada, que cruza el lazo)
                vchan[voice] = None
                release(c)
                continue
            a = amp(voice, f)
            cola = meta[voice]["cola"] and kof[f, voice] and not kon[f, voice]
            if a <= 0 and env[f, voice] > 0 and getattr(ins, "resint", None) and not cola:
                a = 1e-5                              # (resint=: una nota que entra desde volumen 0 guarda su canal)
            if (env[f, voice] == 0 and not kon[f, voice]) or a <= 0 or cola:
                vchan[voice] = None
                release(c, keep=cola)
                continue
            att_db = -20 * np.log10(max(a, 1e-5)) - ins.vol - master
            sk = int(srcn[f, voice])
            callada = oir is not None and (sk % 1000 if meta[voice].get("coro") else sk) not in oir
            if callada:
                att_db = 300.0                        # (medir: callada, con su canal)
            kind, i = c
            hz = (ins.f0 or 0) * pitch[f, voice] / 4096.0 * (2.0 ** ins.oct)
            if kon[f, voice]:
                kon_at[voice] = f
            if getattr(ins, "caida", None) and f - kon_at[voice] < ins.caida[1]:
                hz *= 2.0 ** (ins.caida[0] * (1.0 - (f - kon_at[voice]) / ins.caida[1]) / 12.0)
            if meta[voice].get("cents"):              # (coro=: la copia desafinada)
                hz *= 2.0 ** (meta[voice]["cents"] / 1200.0)
            if ins.vivo is not None and len(ins.vivo) > 3:   # (resint=: la altura del racimo en la muestra)
                z, t0, per = vpos[voice] + 0.5 * pitch[f, voice] * 32000.0 / 4096.0 / 60.0, ins.vivo[1], ins.vivo[2]
                if t0 is not None and z >= t0:
                    z = t0 + (z - t0) % per
                hz *= 2.0 ** (ins.vivo[3][min(int(z / VIVO_H), len(ins.vivo[3]) - 1)] / 1200.0)
            if getattr(ins, "vib", None):              # (vibrato=: cada copia del coro a otra velocidad y fase)
                k = meta[voice].get("coro", 0)
                t = (f - kon_at[voice]) / 60.0
                hz *= 2.0 ** (ins.vib[0] * np.sin(2 * np.pi * ins.vib[1] * (1.0 + 0.23 * k) * t + 2.1 * k) / 1200.0)
            L, R = abs(volL[f, voice]), abs(volR[f, voice])
            pan = 0xC0 if min(L, R) >= 0.4 * max(L, R) else (0x80 if L > R else 0x40)
            if meta[voice]["pan"] is not None:
                pan = meta[voice]["pan"]
            kon_now = last[c].pop("kon", False)
            if kind == "fm":
                port, ch = (0, i) if i < 3 else (1, i - 3)
                b4 = pan | ins.lfo
                if last[c].get("pan") != b4:
                    vg.ym(port, 0xB4 + ch, b4)
                    last[c]["pan"] = b4
                blk, fn = ym_freq(hz)
                fr = (blk << 11) | fn
                if kon_now:
                    vg.ym(0, 0x28, (port << 2) | ch)
                if last[c].get("fr") != fr or kon_now:
                    vg.ym(port, 0xA4 + ch, fr >> 8)
                    vg.ym(port, 0xA0 + ch, fr & 0xFF)
                    last[c]["fr"] = fr
                att = int(round(att_db / 0.75))
                if ins.calla is not None and min(ins.ops[o][2] for o in ins.carriers()) + att > ins.calla:
                    att = 127                         # (calla=TL: más suave que el piso, callada)
                else:
                    if ins.techo is not None:         # (techo=TL: no satura)
                        att = max(att, ins.techo - min(ins.ops[o][2] for o in ins.carriers()))
                    if dac9 and ins.dac9:             # (el DAC de 9 bits del YM2612: lo suave suena de más)
                        tl0 = min(ins.ops[o][2] for o in ins.carriers()) + att
                        att += dac9_tl(tl0) - tl0
                if ins.vivo is not None:              # (vivo=: cada portador con su armónica del SNES)
                    tab, t0, per = ins.vivo[:3]
                    z = vpos[voice] + 0.5 * pitch[f, voice] * 32000.0 / 4096.0 / 60.0
                    if t0 is not None and z >= t0:
                        z = t0 + (z - t0) % per
                    tls = last[c].setdefault("tls", {})
                    for o in ins.carriers():
                        if ins.ops[o][2] >= 127:      # (resint=: un operador sin armónica)
                            continue
                        e = tab[ins.ops[o][1]]
                        tl = ins.ops[o][2] + att - e[min(int(z / VIVO_H), len(e) - 1)] / 0.75
                        tl = 127 if att >= 127 else min(127, max(ins.techo or 0, int(round(tl))))
                        if kon_now or last[c].get("att") is None or o not in tls or \
                                abs(tl - tls[o]) >= ins.vivo_paso:
                            vg.ym(port, 0x40 + 4 * o + ch, tl)
                            tls[o] = tl
                    last[c]["att"] = att
                elif last[c].get("att") is None or abs(att - last[c]["att"]) >= 1:
                    for o in ins.carriers():
                        tl = min(127, max(0, ins.ops[o][2] + att))
                        vg.ym(port, 0x40 + 4 * o + ch, tl)
                    last[c]["att"] = att
                if kon_now:
                    vg.ym(0, 0x28, 0xF0 | (port << 2) | ch)
                if notes is not None and kon_now:     # (medir: la altura de cada nota de cada voz)
                    notes.append((f, voice, hz, hz))
                if trace is not None:
                    trace.append((f, c, ins, hz, att, pan, kon_now, 0))
            elif kind == "psg":
                nn = int(round(PSG_CLOCK / (32 * hz))) if hz > 0 else 1023
                nn = min(1023, max(1, nn))
                if last[c].get("n") != nn:
                    vg.psg(0x80 | (i << 5) | (nn & 15))
                    vg.psg(nn >> 4)
                    last[c]["n"] = nn
                att = min(15, max(0, int(round(att_db / 2.0)) + mix.get("psg_extra", 0)))
                if last[c].get("att") != att:
                    vg.psg(0x90 | (i << 5) | att)
                    last[c]["att"] = att
                if notes is not None and kon_now:
                    notes.append((f, voice, hz, PSG_CLOCK / (32 * nn)))
                if trace is not None:
                    trace.append((f, c, ins, hz, att, pan, kon_now, 0))
            else:                                    # ruido: blanco, la velocidad según la altura
                rate = noise_rate(ins, pitch[f, voice])
                if last[c].get("n") != rate:
                    vg.psg(0xE0 | 4 | rate)
                    last[c]["n"] = rate
                att = min(15, max(0, int(round(att_db / 2.0)) + mix.get("ruido_extra", 0)))
                if ins.perc and att >= 15 and not callada:
                    att = 14                          # (un golpe del SNES se oye entero mientras suena la muestra,
                                                      # aunque sea muy suave: el PSG no baja de -28 dB)
                if last[c].get("att") != att:
                    vg.psg(0xF0 | att)
                    last[c]["att"] = att
                if trace is not None:
                    trace.append((f, c, ins, hz, att, pan, kon_now, rate))
        if pan_plan is not None:
            want = pan_plan[f]
            if want != dac["pan"]:
                vg.ym(1, 0xB6, want)
                dac["pan"] = want
                if stats is not None:
                    stats.setdefault("pan", []).append((f, want))
        if stats is not None:                         # (medir: cuántos cuadros tuvo canal cada voz)
            for c in chans:
                if owner[c] is not None:
                    stats[owner[c]] = stats.get(owner[c], 0) + 1
            stats.setdefault("cuadros", []).append({owner[c] for c in chans if owner[c] is not None})
        vg.wait()
    for c in chans:
        if owner[c] is not None:
            release(c)
    if pan_sk and dac["pan"] != 0xC0:                 # (al terminar, el DAC al centro: los efectos que siguen)
        vg.ym(1, 0xB6, 0xC0)
    if stats is not None:
        stats["meta"] = meta
        stats["sonando"] = [int(((env[:n, vo] > 0) | kon[:n, vo]).sum()) for vo in range(NV)]
    return vg


# ---------------------------------------------------------------- todo junto
# mezcla (medida contra el SNES, docs/55): la música FM y PSG un poco más baja que el SNES a todo volumen para dejar
# lugar a los efectos PCM, que van a 8 bits.
MIX = {"musica_db": float(os.environ.get("MM_MUS_DB", -4.0)), "psg_extra": 0, "ruido_extra": 2}
SFX_GAIN = float(os.environ.get("MM_SFX_GAIN", 3.0))      # 16 bits del SNES -> 8 bits: x * SFX_GAIN / 256
# lugar de las voces en la ROM: el mismo que tenían antes (docs/40), para no correr las direcciones de lo que sigue
VOICE_RESERVE = {"kVoiceCaptivity": 37632, "kVoicePeace": 28160}
MAX_FRAMES = 16000


def read_music(path, estilo=None):
    """musica.txt: (conjunto, pista, tipo, cuadros). Una línea con estilo=a,b solo va con esos estilos (la pista 7
    de Crateria, docs/55 "Crateria antes de despertar": sin estilo la pista no se convierte, como antes)"""
    out = []
    for line in Path(path).read_text().splitlines():
        p = line.split("#")[0].split()
        if not p:
            continue
        es = [x.split("=", 1)[1].split(",") for x in p[3:] if x.startswith("estilo=")]
        if es and (not estilo or estilo not in es[0]):
            continue
        q = [x for x in p[3:] if not x.startswith("estilo=")]
        out.append((int(p[0], 0), int(p[1], 0), p[2], int(q[0]) if q else MAX_FRAMES))
    return out


def write_sample(path, x, loopidx, secs=2.0):
    """la muestra del SNES sola (--analizar): a su altura natural (32 kHz, pitch $1000), con su lazo hasta `secs`"""
    import wave
    x = np.asarray(x, dtype=np.int16)
    n = int(32000 * secs)
    if loopidx is not None and loopidx < len(x):
        y = list(x)
        while len(y) < n:
            y += list(x[loopidx:])
        x = np.array(y[:n], dtype=np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(32000)
        w.writeframes(x.astype("<i2").tobytes())


def run_track(spc, song, track, frames, ram_path=None):
    ram = f"ram {ram_path}\n" if ram_path else ""
    a, st, _ = spc.run(f"f 1\nup {song}\n{ram}f 2\np 0 {track}\nf {frames + 2}\n", want_states=True)
    return a[2 * 534:], st[2:]


def pcm_track(a, gain):
    """una pista grabada tal cual (las voces): mono, sin el silencio de los bordes, 13 300 Hz"""
    x = a.mean(axis=1)
    nz = np.nonzero(np.abs(x) > max(np.abs(x).max() * 0.02, 1.5 * 256 / gain))[0]
    if not len(nz):
        return b""
    x = x[nz[0]:nz[-1] + 1].copy()
    fade = min(len(x), int(0.02 * RATE_IN))
    x[len(x) - fade:] *= np.linspace(1, 0, fade)
    y = to_s8(lowpass_resample(x, RATE_IN, RATE_OUT), gain)
    return y.tobytes()


# ---------------------------------------------------------------- páginas (docs/55)
PAGES = [6, 26, 27, 28, 29, 30, 31]                   # páginas de sonido del SSF2 (md_ssf2.ld: .snd6, .snd26...)
# antes que la 26: las que Zebes deja vacías (mkzebes.py corre antes y las anota): la ROM termina antes (docs/48)
_pf = Path(__file__).resolve().parents[2] / "res" / "gen" / "md" / "pages_free.txt"
if _pf.exists():
    PAGES = [6] + sorted(int(x) for x in _pf.read_text().split() if 8 <= int(x) <= 25) + PAGES[1:]
PAGE_SIZE = 0x80000
PAGE_MARGEN = 4096                                    # (las tablas de cada página)
ANY_SET = 0xFF                                        # en las tablas: el efecto suena igual con cualquier conjunto


def sfx_cache_key(rom_bytes):
    """lo que cambia una grabación: la ROM, el N-SPC y el código de grabación de este archivo"""
    import hashlib
    import inspect
    h = hashlib.sha1(rom_bytes)
    h.update((HERE / "spcrun.c").read_bytes())
    for f in (render_sfx, lowpass_resample, to_s8, is_dull, pad64):
        h.update(inspect.getsource(f).encode())
    h.update(str((SFX_GAIN, RATE_OUT, RATE_IN)).encode())
    return h.hexdigest()[:12]


def _render_job(args):
    rom, work, exe, lib, i, song, cache = args
    import pickle
    f = Path(cache) / f"{lib}_{i:02X}_{song:02X}.pkl"
    if f.exists():
        return (lib, i, song), pickle.loads(f.read_bytes())
    spc = Spc(rom, Path(work) / f"spc{os.getpid()}", exe)   # (una carpeta por proceso)
    r = render_sfx(spc, lib, i, song, SFX_GAIN)
    f.write_bytes(pickle.dumps(r))
    return (lib, i, song), r


def render_many(rom, work, jobs):
    """graba los efectos (biblioteca, efecto, conjunto) en paralelo, con caché en work/sfxcache/<clave>"""
    from multiprocessing import Pool
    romb = open(rom, "rb").read()
    cache = Path(work) / "sfxcache" / sfx_cache_key(romb)
    cache.mkdir(parents=True, exist_ok=True)
    n = max(1, os.cpu_count() or 1)
    exe = str(Spc(rom, work).exe)
    args = [(rom, str(work), exe, lib, i, song, str(cache)) for lib, i, song in jobs]
    out = {}
    with Pool(n) as pool:
        for k, r in pool.imap_unordered(_render_job, args):
            out[k] = r
    return out


def pack_pages(sets, size_of):
    """reparte los conjuntos en páginas: cada uno va a la página donde suma menos (lo que ya está no se repite)"""
    pages = []                                        # [conjuntos, claves de lo que lleva]
    for st in sorted(sets, key=lambda x: -size_of({x}, set())):
        best = None
        for pg in pages:
            add = size_of(pg[0] | {st}, pg[1]) - size_of(pg[0], pg[1])
            if size_of(pg[0] | {st}, pg[1]) <= PAGE_SIZE and (best is None or add < best[0]):
                best = (add, pg)
        if best is None:
            pages.append([{st}, set()])
        else:
            best[1][0].add(st)
    res = [pg[0] for pg in pages]
    # (una página menos si se puede: órdenes al azar, cada conjunto donde suma menos; la ROM termina antes, docs/48)
    import random
    rnd = random.Random(1)
    order = sorted(sets, key=lambda x: -size_of({x}, set()))
    for _ in range(3000):
        if len(res) <= 1:
            break
        o = list(order)
        if _:
            for i in range(len(o)):                   # (desordena un poco el orden por tamaño)
                j = min(len(o) - 1, i + rnd.randrange(4))
                o[i], o[j] = o[j], o[i]
        pgs, ok = [], True
        for st in o:
            best = None
            for pg in pgs:
                tot = size_of(pg | {st}, set())
                if tot <= PAGE_SIZE:
                    add = tot - size_of(pg, set())
                    if best is None or add < best[0]:
                        best = (add, pg)
            if best is None:
                if len(pgs) >= len(res) - 1:
                    ok = False
                    break
                pgs.append({st})
            else:
                best[1].add(st)
        if ok:
            return pgs
    return res


def empaca(items, maximo):
    """el reparto en páginas del sonido con estilo (docs/48, "El sonido B3 más chico"): items {conjunto: {cosa: bytes}};
    lo que comparten los conjuntos de una página va una vez. Recocido: mueve o cambia de página un conjunto y acepta lo
    que baja los bytes repetidos (o lo que los sube poco, al principio). Devuelve el reparto con menos páginas y, de
    esos, el que menos ocupa"""
    sets = sorted(items)
    cosas = sorted({k for s in sets for k in items[s]}, key=repr)
    pos = {k: i for i, k in enumerate(cosas)}
    tam = np.zeros(len(cosas))
    tiene = np.zeros((len(sets), len(cosas)), dtype=np.int32)
    for i, s in enumerate(sets):
        for k, n in items[s].items():
            tiene[i, pos[k]] = 1
            tam[pos[k]] = n
    tope = PAGE_SIZE - PAGE_MARGEN

    def pag(cuenta):
        return float(tam[cuenta > 0].sum())
    for n in range(max(1, int(np.ceil(tam.sum() / tope))), maximo + 1):
        mejor = None
        for semilla in range(4):
            r = np.random.default_rng(semilla)
            en = r.integers(0, n, len(sets))
            cu = np.stack([tiene[en == p].sum(0) for p in range(n)])
            oc = [pag(c) for c in cu]

            def costo(x):
                return x + 6.0 * max(0.0, x - tope)
            pasos = 30000
            for it in range(pasos):
                T = 60000.0 * (1 - it / pasos) ** 2 + 50
                i = int(r.integers(len(sets)))
                a, b = int(en[i]), int(r.integers(n))
                if a == b:
                    continue
                j = -1
                if r.random() < 0.5:                  # (o se cambian dos)
                    otros = np.nonzero(en == b)[0]
                    if len(otros):
                        j = int(r.choice(otros))
                ca, cb = cu[a] - tiene[i], cu[b] + tiene[i]
                if j >= 0:
                    ca, cb = ca + tiene[j], cb - tiene[j]
                oa, ob = pag(ca), pag(cb)
                dif = costo(oa) + costo(ob) - costo(oc[a]) - costo(oc[b])
                if dif <= 0 or r.random() < np.exp(-dif / T):
                    en[i] = b
                    if j >= 0:
                        en[j] = a
                    cu[a], cu[b], oc[a], oc[b] = ca, cb, oa, ob
                    if max(oc) <= tope and (mejor is None or sum(oc) < mejor[0]):
                        mejor = (sum(oc), en.copy())
        if mejor:
            return [{s for s, e in zip(sets, mejor[1]) if e == p} for p in range(n)]
    raise SystemExit(f"mksnd: el sonido no cabe en {maximo} páginas")


def xgc_abre(z):
    """los datos FM de un .xgc, comprimidos por XGCPacker (third_party/SGDK/tools/xgm2tool): bloques de literales << 5 |
    largo de la copia, los literales y la distancia; 0: fin de tramo (el Z80 abre un tramo por vez); largo 1: fin de una
    página de 256 bytes. Devuelve los tramos abiertos y dónde empieza cada uno en z"""
    buf, tramos, ini, p, desde = bytearray(), [], [0], 0, 0
    while True:
        h = z[p]
        n, m = h >> 5, h & 31
        buf += z[p + 1:p + 1 + n]
        p += 1 + n
        if m > 1:
            d = 256 - z[p]                                # (0: 256)
            p += 1
            for _ in range(m):
                buf.append(buf[-d])
        elif h == 0:
            tramos.append(bytes(buf[desde:]))
            t, desde = tramos[-1], len(buf)
            if len(t) >= 4 and t[-4] == 0xFF and not any(z[p:]):
                return tramos, ini
            ini.append(p)
        if p >= len(z):
            raise SystemExit("xgc_abre: los datos FM no terminan en el comando de lazo")


def xgc_cierra(tramos, base):
    """lo contrario de xgc_abre, para tramos seguidos que van desde base (sin copias de lo anterior: el lazo entra ahí)"""
    out, buf = bytearray(), b""

    def bloque(lit, m=0, d=0):
        queda = 256 - (base + len(out)) % 256
        if 1 + len(lit) + (m > 0) > queda:                # (el bloque no cruza la página)
            n = queda - 1
            out.extend(bytes([n << 5 | 1]) + lit[:n])
            lit = lit[n:]
        if m or lit:
            out.extend(bytes([len(lit) << 5 | m]) + lit + (bytes([-d & 255]) if m else b""))

    for t in tramos:
        n0, buf = len(buf), buf + t
        n = len(buf)
        costo, elige = [0] * (len(t) + 1), [None] * len(t)
        for i in range(n - 1, n0 - 1, -1):
            costo[i - n0] = costo[i - n0 + 1] + 1
            for d in range(1, min(256, i) + 1):
                k = 0
                while k < 31 and i + k < n and buf[i + k] == buf[i + k - d]:
                    k += 1
                if k > 1 and costo[i - n0 + k] + 2 <= costo[i - n0]:
                    costo[i - n0], elige[i - n0] = costo[i - n0 + k] + 2, (k, d)
        i, lit = 0, b""
        while i < len(t):
            if elige[i]:
                bloque(lit, *elige[i])
                i, lit = i + elige[i][0], b""
            else:
                if len(lit) == 7:
                    bloque(lit)
                    lit = b""
                i, lit = i + 1, lit + t[i:i + 1]
        if lit:
            bloque(lit)
        out.append(0)
    return bytes(out)


class Xgc:
    """una pista .xgc con las muestras aparte (docs/48, "El sonido B3 más chico"). El XGM2 suma la dirección de la pista a
    la tabla de muestras (16 bits, en pasos de 256 bytes: llega a cualquier lugar), así que las muestras pueden estar
    en cualquier parte de la página y las pistas de una página comparten las iguales. De paso arregla las muestras a
    6650 Hz: el Z80 saca el largo de una muestra de la entrada siguiente de la tabla y, a media velocidad, lo cuenta
    como si fuera a 13300 Hz: tocaba la primera mitad (docs/55, "Crateria antes de despertar"; para los efectos lo dobla
    el 68000). Cada muestra lleva en la tabla su dirección y la que da su largo (el doble si se toca a media velocidad),
    y los comandos de la pista, que van comprimidos, se abren, se cambian y se vuelven a comprimir"""

    def __init__(self, b):
        slen, flen = (int.from_bytes(b[i:i + 2], "little") << 8 for i in (2, 4))
        tab = [int.from_bytes(b[8 + 2 * i:10 + 2 * i], "little") for i in range(124)]
        fm = 0x100 + slen
        self.cab, self.psg = b[:8], b[fm + flen:]
        self.tramos, self.ini = xgc_abre(b[fm:fm + flen])
        d = self.d = bytearray(b"".join(self.tramos))
        p, cmds = 0, []
        while d[p] != 0xFF:                           # (los comandos FM: third_party/SGDK/bin/xgm2.txt)
            c, x = d[p] >> 4, d[p] & 15
            if c == 1 and d[p + 1]:
                cmds.append((p, d[p + 1] - 1, bool(x & 4)))
            p += {0: 2 if x == 15 else 1, 1: 2, 2: 31, 3: 3, 4: 1, 5: 1, 6: 1, 7: 1, 8: 3, 9: 2, 10: 2, 11: 2, 12: 2,
                  13: 2, 14: 1 + 2 * ((x & 7) + 1), 15: 2 if x in (8, 9) else 1}[c]
        if p != len(d) - 4:
            raise SystemExit("Xgc: los comandos FM no se entienden")
        self.fin = p
        self.muestras = []                            # lo que toca, una vez cada una
        self.cmds = []                                # (dónde, muestra, a media velocidad)
        for q, i, h in cmds:
            m = b[0x100 + (tab[i] << 8):0x100 + (tab[i + 1] << 8)]
            if m not in self.muestras:
                self.muestras.append(m)
            self.cmds.append((q, self.muestras.index(m), h))
        # (lo que ocupa sin las muestras, para repartir las páginas: los comandos nuevos pueden comprimir algo distinto)
        self.propio = 0x100 + flen + len(self.psg) + 512

    def arma(self, aqui, donde):
        """los bytes de la pista puesta en `aqui`, con cada muestra en donde[i] (direcciones de una misma cuenta, de a
        256). Las entradas se encadenan: el fin de una muestra sirve de principio a la que sigue. None si una entrada da
        0xFFFF (cierra la tabla): hay que correr la pista 256 bytes"""
        usos = sorted({(donde[m], len(self.muestras[m]) * (2 if h else 1)) for _, m, h in self.cmds})
        tabla, num = [], {}
        while usos:                                   # (cadenas: la que empieza donde termina la anterior)
            a, n = usos.pop(0)
            tabla.append(a)
            while True:
                num[(a, n)] = len(tabla) - 1
                a += n
                tabla.append(a)
                sig = next((u for u in usos if u[0] == a), None)
                if sig is None:
                    break
                usos.remove(sig)
                n = sig[1]
        if len(tabla) > 123:
            raise SystemExit(f"Xgc: {len(num)} muestras: no caben en la tabla del XGM2")
        d = bytearray(self.d)
        for q, m, h in self.cmds:
            d[q + 1] = num[(donde[m], len(self.muestras[m]) * (2 if h else 1))] + 1
        p = self.fin
        lazo = int.from_bytes(d[p + 1:p + 4], "little")
        k = self.ini.index(lazo) if lazo != 0xFFFFFF else 0
        corte = np.concatenate([[0], np.cumsum([len(t) for t in self.tramos])])

        def parte(a, z):
            return [bytes(d[corte[i]:corte[i + 1]]) for i in range(a, z)]

        z = xgc_cierra(parte(0, k), 0)
        if lazo != 0xFFFFFF:
            d[p + 1:p + 4] = len(z).to_bytes(3, "little")
        z += xgc_cierra(parte(k, len(self.tramos)), len(z))
        if b"".join(xgc_abre(z)[0]) != bytes(d):
            raise SystemExit("Xgc: la compresión no vuelve")
        z += bytes(-len(z) % 256)
        tabla = [((a - aqui - 0x100) >> 8) & 0xFFFF for a in tabla]
        if 0xFFFF in tabla:
            return None
        tabla += [0xFFFF] * (124 - len(tabla))
        out = self.cab[:2] + b"\0\0" + (len(z) >> 8).to_bytes(2, "little") + self.cab[6:8] + \
            b"".join(v.to_bytes(2, "little") for v in tabla) + z + self.psg
        if len(out) > self.propio:
            raise SystemExit(f"Xgc: la pista creció a {len(out)} bytes al volver a comprimirla")
        return out


class Deposito:
    """las muestras de las pistas de una página, una vez cada una, seguidas y alineadas a 256; una que está entera adentro
    de otra (la misma copia, más corta) no ocupa lugar"""

    def __init__(self, pistas):
        ms = []
        for x in pistas:
            ms += [m for m in x.muestras if m not in ms]
        self.bloques, self.donde, at = [], {}, 0
        for m in sorted(ms, key=lambda m: -len(m)):
            for a, y in self.bloques:
                k = y.find(m)
                while k >= 0 and k % 256:
                    k = y.find(m, k + 1)
                if k >= 0:
                    self.donde[m] = a + k
                    break
            else:
                self.bloques.append((at, m))
                self.donde[m] = at
                at += len(m)
        self.largo = at


def informe(page_sets, cosas, tracks, con_muestras, cont):
    """lo que ocupa cada conjunto y cada página, lo repetido entre páginas, lo libre y las pistas que se pasan del
    presupuesto (tools/snd/presupuesto.txt; docs/48, "El sonido B3 más chico")"""
    c = {st: cosas(st) for sts in page_sets for st in sts}
    nom = {st: f"{st:02X}" if st < 0x100 else f"{st & 255:02X}/{st >> 8}" for st in c}
    en = {}                                           # en cuántas páginas está cada cosa
    for sts in page_sets:
        for k in set().union(*(c[st] for st in sts)):
            en[k] = en.get(k, 0) + 1
    muestras = {m for x in con_muestras.values() for m in x.muestras}

    def kb(ks, d):
        return sum(d[k] for k in ks) / 1024

    def partes(d):
        mus = [k for k in d if isinstance(k, tuple)]
        pcm = [k for k in d if not isinstance(k, tuple) and k in muestras]
        return [kb(x, d) for x in (mus, pcm, [k for k in d if not isinstance(k, tuple) and k not in muestras])]
    L = ["KB en cada conjunto: notas, muestras de la música, efectos | solo de él, compartido en su página, repetido en otra"]
    for st in sorted(c, key=lambda st: (st & 255, st)):
        d = c[st]
        otros = set().union(*(c[x] for sts in page_sets if st in sts for x in sts if x != st), set())
        L.append("  %-5s %4.0f %4.0f %4.0f | %4.0f %4.0f %4.0f" % (
            nom[st], *partes(d), kb([k for k in d if k not in otros and en[k] == 1], d),
            kb([k for k in d if k in otros], d), kb([k for k in d if en[k] > 1], d)))
    todo, unico, usado = {}, 0, 0
    L.append("KB en cada página: notas, muestras, efectos | libre")
    for pg, sts in zip(PAGES, page_sets):
        d = {}
        for st in sts:
            d.update(c[st])
        todo.update(d)
        n = sum(d.values()) + PAGE_MARGEN
        usado += n
        L.append("  %2d %-24s %4.0f %4.0f %4.0f | %4.0f" % (pg, " ".join(nom[st] for st in sorted(sts)), *partes(d),
                                                           (PAGE_SIZE - n) / 1024))
    unico = sum(todo.values())
    ult = max(PAGES[:len(page_sets)])
    L.append(f"{len(page_sets)} páginas, {usado / 1024:.0f} KB: {unico / 1024:.0f} distintos y "
             f"{(usado - unico) / 1024 - 4 * len(page_sets):.0f} repetidos; la ROM llega por el sonido a la página {ult}: "
             f"{(ult + 1) / 2:.1f} MB; quedan {len(PAGES) - len(page_sets)} páginas hasta los 16 MB")
    # el presupuesto: KB de muestras de cada pista
    tope, base = {}, 40
    for ln in (HERE / "presupuesto.txt").read_text().splitlines():
        v = ln.split("#")[0].split()
        if v and v[0] == "pista":
            base = float(v[1])
        elif v:
            tope[(int(v[0], 16), int(v[1]))] = float(v[2])
    for k, x in sorted(con_muestras.items()):
        n, t = sum(map(len, x.muestras)) / 1024, tope.get(k, base)
        L.append(f"  muestras de {k[0]:02X}/{k[1]}: {len(x.muestras)}, {n:.0f} KB de {t:.0f}"
                 + ("   AVISO: se pasa del presupuesto" if n > t else ""))
    return L


def pista_aparte(sts, tracks, size_of, tracks_of):
    """los conjuntos que no caben en una página (docs/55, "Brinstar dormido, tercer intento: el coro"): su pista más
    grande va a una página propia, con los efectos que se piden mientras suena. Devuelve las pistas aparte"""
    out = []
    for s in sts:
        while size_of({s}, set()) > PAGE_SIZE and len(tracks_of(s)) > 1:
            k = max(tracks_of(s), key=lambda k: len(tracks[k][1]))
            out.append(k)
            tracks_of(s).remove(k)
    return out


def main():
    rom, gen = sys.argv[1], Path(sys.argv[2])
    work = Path(sys.argv[3] if len(sys.argv) > 3 else ROOT / "work" / "snd")
    analizar = "--analizar" in sys.argv
    spc = Spc(rom, work)
    snd = gen / "snd"
    snd.mkdir(parents=True, exist_ok=True)
    for f in snd.glob("*"):
        f.unlink()
    table = read_instr_table(HERE / "instrumentos.txt")
    style_rules, style_table, style_patches = {}, table, {}
    if ESTILO:                                         # (docs/55, "Estilos")
        style_rules = read_rules(ESTILO)
        st_tab, style_patches = read_style(ESTILO)
        style_table = dict(table)
        style_table.update(st_tab)
        style_table = apply_variant(style_table, ESTILO, VARIANTE)
        log(f"estilo {ESTILO}: {len(style_rules)} pistas con arreglos, {len(style_patches)} parches"
            + (f", variante {VARIANTE}" if VARIANTE and VARIANTE != "b" else ""))
    romb = open(rom, "rb").read()
    romb = romb[len(romb) & 0x7FFF:]

    # ---- música: cada pista convertida (las 1-4 son del motor: van en lo fijo y suenan con cualquier conjunto)
    tracks = {}                                        # (conjunto, pista) -> (tipo 1 XGM2 / 2 PCM, bytes)
    track_pcm = set()                                  # las pistas XGM2 con golpes en el canal PCM 1 (SndMusic.pcm:
                                                       # md_snd.c lleva ahí los efectos de la biblioteca 1 a otro canal)
    banco.ROM = rom
    brr.SEGUIR = bool(ESTILO)                          # (el lazo de la muestra sigue como en el DSP: brr.py)
    con_muestras = {}                                  # de esas, las de las páginas: Xgc, con las muestras aparte
    for song, track, tipo, frames in read_music(HERE / "musica.txt", ESTILO):
        a, st = run_track(spc, song, track, frames, work / f"ram{song:02X}.bin")
        loop = find_loop(st) if tipo == "xgm2" else None
        play = np.nonzero(st[:, 98])[0]
        end = loop[1] if loop else (int(play[-1]) + 2 if len(play) and play[-1] < len(st) - 2 else len(st))
        name = f"kSndMus{song:02X}_{track}"
        if tipo == "pcm":
            b = pcm_track(a[:end * 534], SFX_GAIN)
            b += bytes((-len(b)) % 64)
            tracks[(song, track)] = (2, b)
            log(f"música {song:#04x}/{track}: PCM {len(b)} bytes ({len(b) / RATE_OUT:.2f} s)")
            continue
        ram = (work / f"ram{song:02X}.bin").read_bytes()
        v = st[:end, :96].reshape(-1, 8, 12)
        used = sorted(set(v[:, :, 0][v[:, :, 9] > 0].tolist()))
        styled = (song, track) in style_rules
        tab, patches = (style_table, style_patches) if styled else (table, None)
        instrs = {s: make_instr(ram, song, s, tab, patches) for s in used}
        if styled:
            apply_track_level(instrs, track)
        if analizar:
            for s in used:
                ins = instrs[s]
                m = (v[:, :, 9] > 0) & (v[:, :, 0] == s)
                x, l = brr.decode(ram, s)
                h = brr.harmonics(x, l, ins.f0, 8) if ins.f0 else []
                print(f"# {song:#04x} {s:2d}: {ins.kind:5s} f0={ins.f0 and round(ins.f0, 1)} notas={int(m.sum())} "
                      f"voces={sorted(set(np.nonzero(m)[1].tolist()))} armónicas={np.round(h, 2).tolist()} "
                      f"pista={track}")
                write_sample(work / "muestras" / f"{song:02X}_{s}.wav", x, l)
        if styled:
            import bateria
            want = {m for ins in instrs.values() if ins.kind == "bateria" for _, m in ins.golpes} | \
                {ins.pcm for ins in instrs.values() if ins.kind == "bateria" and ins.pcm}
            if SOLO == "percusion":                  # (medir: solo los golpes, las muestras con perc= en el estilo)
                for ins in instrs.values():
                    if not ins.perc or ins.perc == "ambiente":
                        ins.kind = "no"
            drums = {k: b for k, b in bateria.kit(ESTILO).items() if k in want} or None
            lines = style_rules[(song, track)]
            if SOLO == "percusion":                  # (sin las voces de mentira: no son golpes)
                lines = [r for r in lines if r[0] in ("lfo", "estilo")] or [("estilo", {})]
            vg = convert_track(st, instrs, loop, end, MIX, rules=Rules(lines, patches), drums=drums)
            log(f"  estilo {ESTILO}: {len(style_rules[(song, track)])} reglas, batería "
                f"{sorted(drums) if drums else '-'} ({sum(len(b) for b, _ in (drums or {}).values())} bytes)")
        else:
            vg = convert_track(st, instrs, loop, end, MIX)
        vgm = snd / f"{name}.vgm"
        vgm.write_bytes(vg.bytes())
        xgc = snd / f"{name}.xgc"
        r = subprocess.run(["java", "-jar", str(GDK / "bin" / "xgm2tool.jar"), str(vgm), str(xgc)],
                           capture_output=True, text=True)
        if r.returncode or not xgc.exists():
            raise SystemExit(f"xgm2tool: {r.stdout}\n{r.stderr}")
        if "cannot have more than" in r.stdout + r.stderr:   # (más de 123 muestras: el XGM2 pierde golpes, docs/55 "El prólogo")
            raise SystemExit(f"xgm2tool, {name}: demasiadas muestras PCM en la pista")
        tracks[(song, track)] = (1, xgc.read_bytes())
        if vg.pcm_hits:
            track_pcm.add((song, track))
            con_muestras[(song, track)] = Xgc(xgc.read_bytes())   # (las muestras, al depósito de su página)
        log(f"música {song:#04x}/{track}: {end} cuadros, lazo {loop}, {len(used)} instrumentos, XGM2 "
            f"{len(tracks[(song, track)][1])} bytes")

    # ---- efectos: quién los pide (tools/snd/sndmap.py) y los que agrega efectos.txt
    import sndmap
    mp = sndmap.build(rom, justo=bool(con_muestras))   # (con estilo, sin lo que no se puede pedir: docs/48)
    glob = set(mp["global"])
    per_set = {k: set(v) for k, v in mp["per_set"].items()}
    for lib, i, song in read_list(HERE / "efectos.txt"):
        if song:
            per_set.setdefault(song, set()).add((lib, i))
        else:
            glob.add((lib, i))
    conf = sfx_conf()
    nmax = {lib: len(conf[lib]) for lib in conf}
    glob = {k for k in glob if k[1] <= nmax[k[0]]}
    for k in list(per_set):
        per_set[k] = {x for x in per_set[k] if x[1] <= nmax[x[0]]} - glob
    zeb = sfxlist.zebes_sfx(romb)
    music_sets = {s for s, _ in tracks}
    sets = sorted((set(per_set) | music_sets) - {0})
    jobs = [(lib, i, 0) for lib, i in sorted(glob)] + \
        [(lib, i, s) for s in sets for lib, i in sorted(per_set.get(s, ()))]
    rend = render_many(rom, work, jobs)

    def blob(r):
        return r[0] + b"|" + r[1]

    def item_size(b):
        n = len(b) - 1
        return n + (-n) % 256 + 512                    # (alineado a 256 y las dos alineaciones de 256 del lazo)

    # lo que va en cada "conjunto" de página: uno de verdad (sus pistas y sus efectos) o una pista con página propia,
    # 0x100 * pista + conjunto (pista_aparte; solo si el conjunto no cabe en una página)
    cont = {s: sorted(k for k in tracks if k[0] == s and k[1] >= 5) for s in sets}

    en_lo_fijo = {b for lib, i in glob for b in rend[(lib, i, 0)][:2]}   # (no se repiten en las páginas: pcm_file)

    def cosas(st):                                    # {lo que lleva en la página: bytes}; lo igual va una vez
        o = {}
        for k in cont[st]:
            x = con_muestras.get(k)
            o[k] = (x.propio if x else len(tracks[k][1])) + 256
            for m in x.muestras if x else ():
                o[m] = len(m)
        for lib, i in per_set.get(st, ()):
            r = rend[(lib, i, st)]
            if con_muestras:                          # (lo que ocupa de verdad: cada parte una vez, a 256)
                o.update({b: len(b) + (-len(b)) % 256 for b in r[:2] if b and b not in en_lo_fijo})
            elif r[0] or r[1]:
                o[blob(r)] = item_size(blob(r))
        return o

    def size_of(sts, _):
        o = {}
        for st in sts:
            o.update(cosas(st))
        return PAGE_MARGEN + sum(o.values())
    aparte = pista_aparte(sets, tracks, size_of, cont.get)
    page_sets = [] if con_muestras else pack_pages(sets, size_of)
    for s, t in aparte:                               # (al final: las demás páginas quedan como sin ella)
        v = 0x100 * t + s
        cont[v] = [(s, t)]
        per_set[v] = (per_set.get(s, set()) & mp["per_track"].get((s, t), per_set.get(s, set()))) | \
            {(lib, i) for lib, i, song in read_list(HERE / "efectos.txt") if song == s and (lib, i) not in glob}
        for lib, i in per_set[v]:
            rend[(lib, i, v)] = rend[(lib, i, s)]
        if size_of({v}, set()) > PAGE_SIZE:
            raise SystemExit(f"mksnd: la pista {s:#04x}/{t} no cabe en una página: {size_of({v}, set()) - PAGE_SIZE} "
                             f"bytes de más")
        if not con_muestras:
            page_sets.append({v})
    if con_muestras:                                  # (con estilo; sin él, el reparto de siempre)
        page_sets = empaca({s: cosas(s) for s in cont}, len(PAGES))
    page_of = {k: pg for pg, sts in zip(PAGES, page_sets) for v in sts for k in cont[v]}
    if len(page_sets) > len(PAGES):
        raise SystemExit(f"mksnd: hacen falta {len(page_sets)} páginas de sonido; hay {len(PAGES)}")

    # ---- archivos: muestras (una vez cada una), tablas en lo fijo y en cada página
    files = {}                                        # (dónde: 0 lo fijo o la página, muestra) -> nombre
    scope = [0]                                       # dónde se está armando: lo de una página solo ve lo fijo y lo suyo

    def pcm_file(b):
        for k in ((0, b), (scope[0], b)):
            if k in files:
                return files[k]
        name = files[(scope[0], b)] = f"kSndPcm{len(files)}"
        (snd / f"{name}.pcm").write_bytes(b)
        return name

    def sfx_rows(keys, set_of):
        rows = []
        for lib, i in sorted(keys):
            variants = {}
            for s in set_of(lib, i):
                r = rend[(lib, i, s)]
                variants.setdefault(blob(r), (r, []))[1].append(s)
            for b, (r, ss) in variants.items():
                flags = sfx_flags(lib, i, conf) | (8 if (lib, i) in zeb else 0) | (16 if r[3] else 0)
                for s in (ss if len(variants) > 1 else [ANY_SET]):
                    rows.append((lib, i, s if s == ANY_SET else s & 0xFF, r, flags))
            if con_muestras and len(variants) > 1:    # (con otro conjunto, el de efectos_fuera.txt: la primera grabación)
                r = next(iter(variants.values()))[0]
                rows.append((lib, i, ANY_SET, r, sfx_flags(lib, i, conf) | (8 if (lib, i) in zeb else 0) |
                             (16 if r[3] else 0)))
        return rows

    def emit_sfx_table(name, rows, out):
        out += ["    .balign 4", f"    .global {name}", f"{name}:"]
        for lib, i, s, r, flags in rows:
            a = pcm_file(r[0]) if r[0] else "0"
            l = pcm_file(r[1]) if r[1] else "0"
            out.append(f"    .long {a}, {len(r[0])}, {l}, {len(r[1])}\n    .short {r[2]}\n"
                       f"    .byte {lib}, {i}, {s}, {flags}, 0, 0")
        out.append("    .long 0, 0, 0, 0\n    .short 0\n    .byte 0, 0, 0, 0, 0, 0")

    def emit_music_table(name, keys, out, pg=0):
        out += ["    .balign 4", f"    .global {name}", f"{name}:"]
        for (s, t) in keys:
            k, b = tracks[(s, t)]
            if pg and page_of[(s, t)] != pg:          # (kind 3: está en otra página; md_snd.c, music_play)
                out.append(f"    .byte {s}, {t}, 3, {page_of[(s, t)]}\n    .long 0, 0")
                continue
            out.append(f"    .byte {s if t >= 5 else 0}, {t}, {k}, {int((s, t) in track_pcm)}\n"
                       f"    .long {pcm_file(b)}, {len(b)}")
        out.append("    .byte 0, 0, 0, 0\n    .long 0, 0")

    def emit_files(names, section, out):
        for b, name in names:
            out += [f"    .section {section}", "    .balign 256", f"    .global {name}", f"{name}:",
                    f'    .incbin "snd/{name}.pcm"']

    if con_muestras:
        for ln in informe(page_sets, cosas, tracks, con_muestras, cont):
            log(ln)

    # lo fijo: los efectos globales, las pistas del motor (1-4) y qué página tiene cada conjunto
    fixed_rows = sfx_rows(glob, lambda lib, i: [0])
    engine = sorted(k for k in tracks if k[1] < 5)
    asm = ["/* MegaMetroid — sonido del cartucho, generado por tools/snd/mksnd.py desde tu ROM (docs/55) */",
           "    .section .late_rodata"]
    emit_sfx_table("kSndSfx", fixed_rows, asm)
    emit_music_table("kSndMusic", engine, asm)
    set_page = [0] * 256
    for pg, sts in zip(PAGES, page_sets):
        for s in sts:
            if s < 0x100:
                set_page[s] = pg
    asm += ["    .global kSndSetPage", "kSndSetPage:", "    .byte " + ", ".join(map(str, set_page))]
    fixed_files = [(b, n) for (w, b), n in files.items() if w == 0]
    # cada página: su tabla al principio (0x300000) y sus muestras
    page_asm, page_report = [], []
    for pg, sts in zip(PAGES, page_sets):
        scope[0] = pg
        rows = sfx_rows(set().union(*(per_set.get(s, set()) for s in sts)),
                        lambda lib, i: [s for s in sorted(sts) if (lib, i) in per_set.get(s, ())])
        sec = f".snd_page{pg}"
        # el depósito de muestras de la música, y detrás las pistas que lo usan (direcciones desde el depósito)
        ks = sorted(k for st in sts for k in cont[st] if k in con_muestras)
        dep = Deposito([con_muestras[k] for k in ks])
        for at, m in dep.bloques:
            files[(pg, m)] = name = f"kSndPcm{len(files)}"
            (snd / f"{name}.pcm").write_bytes(m)
        at = dep.largo
        for k in ks:
            x = con_muestras[k]
            b = x.arma(at, [dep.donde[m] for m in x.muestras])
            while not b:                              # (un hueco de 256 bytes antes: Xgc.arma)
                files[(pg, f"hueco {at}".encode())] = name = f"kSndPcm{len(files)}"
                (snd / f"{name}.pcm").write_bytes(bytes(256))
                at += 256
                b = x.arma(at, [dep.donde[m] for m in x.muestras])
            files[(pg, b)] = name = f"kSndPcm{len(files)}"
            (snd / f"{name}.pcm").write_bytes(b)
            tracks[k] = (1, b)
            at += len(b) + (-len(b)) % 256
        out = [f"    .section {sec},\"a\"", "    .balign 4", f"    .global kSndPage{pg}", f"kSndPage{pg}:",
               f"    .long kSndPage{pg}Music, kSndPage{pg}Sfx"]
        emit_music_table(f"kSndPage{pg}Music", sorted(k for k in tracks if k[0] in {s & 0xFF for s in sts} and
                                                            k[1] >= 5), out, pg)
        emit_sfx_table(f"kSndPage{pg}Sfx", rows, out)
        new = [(b, n) for (w, b), n in files.items() if w == pg]
        emit_files(new, f"{sec},\"a\"", out)
        page_asm += out
        nbytes = sum(len(b) for b, _ in new)
        page_report.append(f"página {pg}: conjuntos {' '.join(f'{s:02X}' if s < 0x100 else f'{s & 255:02X}/{s >> 8}' for s in sorted(sts))}: "
                           f"{len(rows)} efectos, {nbytes // 1024} KB de muestras")
    # las muestras de lo fijo: primero en el lugar que tenían las voces de antes (.rodata, mismo tamaño, para no
    # correr las direcciones de lo que sigue: docs/40), lo demás al final de lo común (.late_rodata)
    holds = [[VOICE_RESERVE[k], []] for k in ("kVoiceCaptivity", "kVoicePeace")]
    late = []
    for b, name in sorted(fixed_files, key=lambda t: -len(t[0])):
        n = len(b) + (-len(b)) % 256
        for h in holds:
            if n <= h[0]:
                h[0] -= n
                h[1].append((name, b))
                break
        else:
            late.append((b, name))
    emit_files(late, ".late_rodata", asm)
    (gen / "md_snd_data.s").write_text("\n".join(asm + page_asm) + "\n")
    log(f"sonido: fijo {sum(len(b) for b, _ in fixed_files) // 1024} KB ({len(fixed_rows)} efectos globales, "
        f"{len(engine)} pistas del motor); {len(page_sets)} páginas")
    for r in page_report:
        log("  " + r)

    # el lugar de las voces de antes: el mismo tamaño y los mismos símbolos (docs/40), con muestras adentro
    out = ["/* MegaMetroid — el lugar que tenían las voces de la intro (docs/40), con el mismo tamaño para no correr las",
           "   direcciones de lo que sigue: ahora lleva muestras del sonido (tools/snd/mksnd.py, docs/55). */",
           "    .section .rodata", "    .balign 256"]
    for (name, size), h in zip(VOICE_RESERVE.items(), holds):
        out += ["    .balign 256", f"    .global {name}", f"{name}:"]
        used = 0
        for pname, b in h[1]:
            out += [f"    .global {pname}", f"{pname}:", f'    .incbin "snd/{pname}.pcm"']
            pad = (-len(b)) % 256
            if pad:
                out.append(f"    .space {pad}")
            used += len(b) + pad
        out += [f"    .space {size - used}", f"    .global {name}Len", "    .balign 2", f"{name}Len:", "    .long 0"]
    (gen / "md_voice.s").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
