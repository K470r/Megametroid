#!/usr/bin/env python3
"""MegaMetroid — la batería de los estilos de música (docs/55, "Estilos"): muestras sintetizadas aquí, en Python.

No sale nada del SNES ni de otros juegos: cada golpe se arma con senos, barridos de altura y ruido con una semilla fija
(así sale igual en cada máquina) y se guarda como PCM de 8 bits con signo, a 13 300 Hz o a 6 650 Hz (las dos
velocidades del XGM2). mksnd.py las pone en la pista (un bloque de datos y un flujo al DAC del VGM) y xgm2tool las pasa
a muestras del XGM2: suenan en el canal PCM 1 con la prioridad de la música, así un efecto de la biblioteca 1 (que
va con prioridad 15) siempre puede más que un golpe (docs/55, "La percusión de los estilos").

Estilo A ("Bloodlines", con ideas de The Adventures of Batman & Robin): golpes secos y saturados.
  bombo_a    bombo con barrido 155 -> 45 Hz, chasquido y saturación
  caja_a     caja con cuerpo (185/280 Hz) y ruido de banda media, saturada
  metal_a    golpe metálico industrial: parciales inarmónicos con modulación en anillo y ruido
  impacto_a  golpe grande: sub-bombo, ruido grave y metal (la explosión del vuelo a Ceres)
Estilo B ("Gauntlet IV"): colores de orquesta.
  bombo_b    bombo de concierto: grave, largo, sin chasquido
  caja_b     caja de orquesta: más aire y bordonera, menos cuerpo
  gong_b     tam-tam: parciales graves que baten despacio
  golpe_b    golpe de orquesta: bombo de concierto + platillo
  plato_b    plato suspendido grande tocado con maza (el plato del título, a la altura de cada golpe)
  plato_roce el roce de ese plato (0,4 s), con el cuerpo FM b_plato
  timbal_b   timbal de orquesta (los timbales del prólogo, a la altura de cada golpe): los modos del parche, el golpe
             del macillo y una caída de altura corta

Uso: bateria.py [carpeta]   escribe cada muestra como WAV (para escucharlas)"""
import sys
from pathlib import Path

import numpy as np

FULL, HALF = 13300, 6650


def _t(sec, rate):
    return np.arange(int(sec * rate)) / rate


def _noise(n, seed):
    return np.random.default_rng(seed).standard_normal(n)


def _lp(x, fc, rate, order=1):
    """pasabajos de `order` polos (cada uno -6 dB por octava)"""
    a = np.exp(-2 * np.pi * fc / rate)
    y = np.asarray(x, dtype=np.float64)
    for _ in range(order):
        z = np.empty_like(y)
        acc = 0.0
        for i, v in enumerate(y):
            acc = (1 - a) * v + a * acc
            z[i] = acc
        y = z
    return y


def _hp(x, fc, rate):
    return x - _lp(x, fc, rate)


def _sweep(f, rate):
    """seno con la frecuencia f(t) (un arreglo)"""
    return np.sin(2 * np.pi * np.cumsum(f) / rate)


def _drive(x, k):
    return np.tanh(k * x) / np.tanh(k)


def _norm(x, peak):
    """a 8 bits con signo, con el pico en `peak` (de 127) y sin chasquido al final"""
    x = x / (np.abs(x).max() + 1e-12)
    fade = min(len(x), 64)
    x[-fade:] *= np.linspace(1, 0, fade)
    return np.clip(np.round(x * peak), -127, 127).astype(np.int8).tobytes()


def bombo_a():
    r = FULL
    t = _t(0.30, r)
    f = 45 + 110 * np.exp(-t / 0.035)
    body = _sweep(f, r) * np.exp(-t / 0.11)
    click = _hp(_noise(len(t), 1), 1500, r) * np.exp(-t / 0.004) * 0.6
    return _norm(_drive(body + click, 2.2), 72), r


def caja_a():
    r = FULL
    t = _t(0.24, r)
    tone = (np.sin(2 * np.pi * 185 * t) + 0.6 * np.sin(2 * np.pi * 280 * t)) * np.exp(-t / 0.045)
    nz = _noise(len(t), 2)
    band = _hp(_lp(nz, 5000, r, 2), 900, r) * np.exp(-t / 0.075)
    return _norm(_drive(0.8 * tone + 1.6 * band, 1.8), 58), r


def metal_a():
    r = FULL
    t = _t(0.55, r)
    parts = [(220, 0.30), (341, 0.22), (563, 0.18), (811, 0.12), (1179, 0.09), (1612, 0.06)]
    x = sum(np.sin(2 * np.pi * f * t + i) * np.exp(-t / d) / (1 + 0.3 * i) for i, (f, d) in enumerate(parts))
    x *= 1 + 0.5 * np.sin(2 * np.pi * 97 * t)                     # anillo: el "clang" industrial
    x += _hp(_noise(len(t), 3), 2000, r) * np.exp(-t / 0.02) * 0.8
    return _norm(_drive(x, 1.5), 66), r


def impacto_a():
    r = HALF
    t = _t(0.85, r)
    sub = _sweep(35 + 60 * np.exp(-t / 0.08), r) * np.exp(-t / 0.35)
    rum = _lp(_noise(len(t), 4), 500, r, 3) * np.exp(-t / 0.25) * 6.0
    met = sum(np.sin(2 * np.pi * f * t) * np.exp(-t / 0.3) for f in (147, 233, 389)) * 0.25
    return _norm(_drive(sub + rum + met, 1.4), 64), r


def bombo_b():
    r = FULL                                                          # (a 13 kHz: sin el siseo de las imágenes)
    t = _t(0.65, r)
    f = 50 + 35 * np.exp(-t / 0.06)
    body = _sweep(f, r) * np.exp(-t / 0.24)
    skin = _lp(_noise(len(t), 5), 300, r, 3) * np.exp(-t / 0.05) * 4.0
    return _norm(body + skin, 76), r


def caja_b():
    r = FULL
    t = _t(0.26, r)
    tone = np.sin(2 * np.pi * 230 * t) * np.exp(-t / 0.03)
    nz = _noise(len(t), 6)
    wires = _hp(_lp(nz, 5500, r, 2), 1800, r) * np.exp(-t / 0.10)
    return _norm(0.5 * tone + 1.8 * wires, 52), r


def gong_b():
    r = HALF
    t = _t(1.10, r)
    parts = [(98, 0.9), (151, 0.7), (203, 0.55), (262, 0.45), (329, 0.35), (431, 0.25)]
    x = sum(np.sin(2 * np.pi * f * t + 0.7 * i) * (1 + 0.3 * np.sin(2 * np.pi * (1.3 + i * 0.7) * t))
            * np.exp(-t / d) for i, (f, d) in enumerate(parts))
    x *= np.minimum(1, t / 0.04)                                     # (el tam-tam crece un poco al golpe)
    x += _lp(_noise(len(t), 7), 1200, r, 2) * np.exp(-t / 0.15) * 1.2
    return _norm(x, 64), r


def golpe_b():
    """el golpe grande de Ceres (2026-12-25, segunda vuelta): como el del SNES, un estruendo de ruido grave y medio
    (120-900 Hz) que dura casi 2 s, con un golpe de bombo al principio; nada agudo"""
    r = FULL
    t = _t(1.80, r)
    body = _sweep(46 + 30 * np.exp(-t / 0.05), r) * np.exp(-t / 0.22)
    rum = _hp(_lp(_noise(len(t), 8), 900, r, 3), 120, r) * np.exp(-t / 0.65) * 5.0
    rum *= np.minimum(1, t / 0.02)
    return _norm(_drive(0.8 * body + rum, 2.0), 116), r              # (saturado: más cuerpo a 8 bits)


def _forma_plato(n, rate, seed):
    """ruido con el espectro de un plato grande tocado con maza, hecho para la altura $1EE del DSP (la del plato del
    título): parejo y 7 dB más bajo entre 80 y 560 Hz, el cuerpo entre 560 y 1400 Hz y nada arriba de 2,1 kHz"""
    X = np.fft.rfft(_noise(n, seed))
    f = np.fft.rfftfreq(n, 1 / rate)
    db = np.where(f < 560, -7.0, 0.0)
    db = np.where(f > 1400, -12.0 * np.clip((f - 1400) / 300, 0, 1), db)
    db = np.where(f > 1700, -12.0 - 28.0 * np.clip((f - 1700) / 400, 0, 1), db)
    db = np.where(f < 80, -30.0, db)
    return np.fft.irfft(X * 10 ** (db / 20), n)


def _env_plato(t):
    """sin golpe de palillo: entra en 12 ms, crece hasta los 0,3 s, se sostiene hasta 1 s y se apaga (20 dB a 1,9 s)"""
    e = (1 - np.exp(-t / 0.012)) * (0.6 + 0.4 * np.minimum(1, t / 0.3))
    return e * np.where(t < 1.0, 1.0, np.exp(-(t - 1.0) / 0.42))


def _parciales_plato(t, seed, n=36, lo=560.0, hi=1500.0):
    """el brillo metálico: senos inarmónicos (al azar, con semilla) que baten despacio, cada uno con su caída"""
    g = np.random.default_rng(seed)
    x = np.zeros(len(t))
    for i in range(n):
        f = lo * (hi / lo) ** g.random()
        bat = 1 + 0.35 * np.sin(2 * np.pi * (0.4 + 2.6 * g.random()) * t + 6.3 * g.random())
        x += np.sin(2 * np.pi * f * t + 6.3 * g.random()) * bat * np.exp(-t / (0.8 + 1.6 * g.random()))
    return x / np.sqrt(n)


def plato_b():
    """el plato grande del título (2026-12-30): un plato suspendido tocado con maza, para tocarlo a la altura de cada
    golpe del SNES (mksnd.py pcm_altura=0x1EE). Ruido con la forma del plato y parciales metálicos que baten; dura
    2 s, como la nota del SNES (el DSP la corta al final de la muestra)"""
    r = FULL
    t = _t(2.0, r)
    x = _forma_plato(len(t), r, 9) + 0.55 * _parciales_plato(t, 10)
    return _norm(x * _env_plato(t), 120), r


def plato_roce():
    """el roce del plato (2026-12-30): solo el ruido con la forma del plato, los primeros 0,4 s; con el cuerpo FM
    (b_plato) hace el plato mixto"""
    r = FULL
    t = _t(0.4, r)
    e = (1 - np.exp(-t / 0.012)) * np.exp(-t / 0.16)
    return _norm(_forma_plato(len(t), r, 11) * e, 120), r


# el timbal: (la frecuencia contra la principal, la amplitud, el tiempo (s) en que cae a 1/e) de cada modo; tau: por
# cuánto se multiplican esos tiempos; el macillo (golpe: ruido grave de 12 ms, fc), la caída de altura al golpear y
# fin: (desde, ancho) el final que se apaga más rápido, en segundos de la muestra.
# Segundo repaso (2026-12-31, docs/55): los modos medidos en el golpe del SNES (14,40 s, $3E1: la principal en 156 Hz;
# picos de la FFT de los primeros 0,12 s y lo que caen en 0,2 s); los tiempos son de ese golpe y tau=1,29 los pasa a
# la muestra (que suena 0x3E1/0x300 = 1,29 veces más rápida). Antes (2026-12-30): 7 modos de libro (0,5, 1, 1,5, 1,98,
# 2,44, 2,9, 3,4) con la quinta 11 dB más fuerte que el SNES, sin los de 3-4,6 y una caída tres veces más lenta: la
# nota se oía de más y no se apagaba
TIMBAL = dict(modos=((0.84, 0.038, 0.08), (1.0, 1.0, 0.195), (1.51, 0.164, 0.14), (1.69, 0.06, 0.09),
                     (1.83, 0.03, 0.07), (2.16, 0.02, 0.3), (3.05, 0.305, 0.11), (3.38, 0.076, 0.5),
                     (3.51, 0.084, 0.21), (3.97, 0.084, 0.14), (4.31, 0.035, 0.2), (4.52, 0.073, 0.14),
                     (4.62, 0.098, 0.10), (5.28, 0.03, 0.08), (7.15, 0.045, 0.4)),
              tau=1.29, golpe=0.8, fc=1440.0, caida=0.02, ataque=0.0008, fin=(0.48, 0.11))


def timbal_b(p=None):
    """el timbal de orquesta del prólogo (2026-12-30; segundo repaso 2026-12-31), para tocarlo a la altura de cada
    golpe del SNES (mksnd.py pcm_altura=0x300: la nota principal en 120,75 Hz). Los modos de TIMBAL, cada uno con su
    caída, el macillo (ruido grave de 12 ms), la altura un poco más aguda al golpear (baja en 40 ms) y el final que se
    apaga más rápido (como la muestra del SNES)"""
    p = dict(TIMBAL, **(p or {}))
    r = FULL
    t = _t(1.2, r)
    f0 = 120.75
    glide = 1.0 + p["caida"] * np.exp(-t / 0.04)
    x = np.zeros(len(t))
    for k, a, tau in p["modos"]:
        x += a * _sweep(f0 * k * glide, r) * np.exp(-t / (tau * p["tau"]))
    golpe = _lp(_noise(len(t), 32), p["fc"], r, 2) * np.exp(-t / 0.012) * p["golpe"]
    ataque = 1 - np.exp(-t / p["ataque"])
    y = (x + golpe) * ataque
    if p.get("fin"):
        t0, w = p["fin"]
        y *= np.where(t > t0, np.exp(-((t - t0) / w) ** 2), 1.0)
    return _norm(y, 120), r


KITS = {
    "a": {"bombo_a": bombo_a, "caja_a": caja_a, "metal_a": metal_a, "impacto_a": impacto_a},
    "b": {"bombo_b": bombo_b, "caja_b": caja_b, "gong_b": gong_b, "golpe_b": golpe_b, "plato_b": plato_b,
          "plato_roce": plato_roce, "timbal_b": timbal_b},
}
_cache = {}


def kit(estilo):
    """{nombre: (bytes s8, Hz)} de un estilo"""
    if estilo not in _cache:
        _cache[estilo] = {k: f() for k, f in KITS.get(estilo, {}).items()}
    return _cache[estilo]


def main():
    import wave
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for st in KITS:
        for name, (b, rate) in kit(st).items():
            with wave.open(str(out / f"{name}.wav"), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(1)
                w.setframerate(rate)
                w.writeframes(bytes((x + 128) & 0xFF for x in b))
            print(f"{name}: {len(b)} bytes a {rate} Hz")


if __name__ == "__main__":
    main()
