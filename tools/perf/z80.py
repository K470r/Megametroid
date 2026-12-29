#!/usr/bin/env python3
"""z80.py prefijo [desde-hasta ...]: lo que graba tools/perf/z80.sh, por tramos de cuadros del motor (docs/55).

Por cuadro de la consola: las paradas del Z80 (todas, las del mando y las de md_snd_protect), los cuadros del motor
que leen el mando del vblank anterior (md_pad, porque el vblank todavía no tomó el cuadro de antes), las muestras PCM
que tocó el XGM2 en su último cuadro (PLAYED_SAMPLES, RAM del Z80 0x159; FRAME_COUNT en 0x15A; solo los cuadros del Z80
de un vblank), los vblanks en que el Z80 no empezó su cuadro (se perdió la interrupción) y los cuadros perdidos
(cuadros de la consola que repiten el cuadro del motor que se ve, como docs/54)."""
import sys, collections
pre = sys.argv[1]
h = open(pre + '.halts', 'rb').read()
z = open(pre + '.z80', 'rb').read()
R = 10                                                  # (bytes por cuadro: 4 contadores y el cuadro)
n = min(len(h) // R, len(z) // 0x2000)
def w(b, o): return b[o ^ 1] << 8 | b[(o + 1) ^ 1]          # (GPGX: la RAM del 68000 en palabras)
H = [[w(h[i * R:i * R + R], 2 * k) for k in range(4)] for i in range(n)]
F = [w(h[i * R:i * R + R], 8) for i in range(n)]
ps = [z[i * 0x2000 + 0x159] for i in range(n)]
fc = [z[i * 0x2000 + 0x15A] | z[i * 0x2000 + 0x15B] << 8 for i in range(n)]
rng = [tuple(map(int, a.split('-'))) for a in sys.argv[2:]] or [(0, 99999)]
for a, b in rng:
    idx = [i for i in range(1, n) if a <= F[i] < b and F[i] >= 2]
    if not idx:
        continue
    # (reset_game_vars pone los contadores a cero al empezar la partida)
    d = [[H[i][k] - H[i - 1][k] if H[i][k] >= H[i - 1][k] else H[i][k] for k in range(4)] for i in idx]
    tot = [sum(x[k] for x in d) / len(idx) for k in range(4)]
    # (PLAYED_SAMPLES es de 8 bits: si el Z80 se pierde la interrupción de un vblank, su cuadro dura dos y cuenta
    # 444 - 256 = 188; se corrige con los cuadros que pasaron desde el anterior)
    smp, miss = [], 0
    for i in idx:
        if fc[i] == fc[i - 1]:
            miss += 1                                       # (este vblank el Z80 no empezó su cuadro)
        elif (fc[i] - fc[i - 1]) & 0xFFFF == 1 and i >= 2 and fc[i - 1] != fc[i - 2]:
            smp.append(ps[i])
    hist = collections.Counter(smp)
    lag = sum(1 for i in idx if F[i] == F[i - 1])
    print(f"{a}-{b}: {len(idx)} cuadros; paradas del Z80 por cuadro {tot[0]:.2f} (mando {tot[1]:.2f}, "
          f"protect {tot[2]:.2f}); mando del vblank anterior {sum(x[3] for x in d)}; "
          f"muestras PCM por cuadro {sum(smp) / len(smp):.3f} "
          f"({sum(smp) / len(smp) * 59.92:.0f} Hz; 220-224: {[hist[k] for k in range(220, 225)]}, "
          f"menos de 215: {sum(v for k, v in hist.items() if k < 215)}); vblanks sin cuadro del Z80 {miss}; "
          f"cuadros perdidos {lag}")
