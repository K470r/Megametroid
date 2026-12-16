# cmp.py q.tr s10.bin nfull5.bin [desde hasta]: hl (traza de hltas) contra la foto NMI del SNES, cuadro a cuadro.
#   q.tr: por cuadro de hl 998,79b,a1c,af6,afa,5e5,9c4,9c2 (u16) + p (i32, siguiente registro de s10)
#   s10.bin: registros de 12 palabras de mksync10.py (campo 5 = cuadro del SNES & 0xFFFF)
#   nfull5.bin: traza de s9x143 con 998,79b,1f51,5e5,5b5:1,5b6,5b8,af6,afa,1c1f,e44,a1c,9c2 + lag (u32) + mando (u16)
# Sin rango: cambios de sala y los tramos con diferencias (estado 8: pose, x, y, rng; sin los cuadros de las cajas).
# Con rango: cuadro a cuadro.
import struct, sys
d = open(sys.argv[1], 'rb').read(); H = [struct.unpack_from('<8Hi', d, i) for i in range(0, len(d) - 19, 20)]
d = open(sys.argv[2], 'rb').read(); S = [struct.unpack_from('<12H', d, i) for i in range(0, len(d) - 23, 24)]
d = open(sys.argv[3], 'rb').read(); RL = 31
def N(k):
    v = struct.unpack_from('<3HHB6HHHIH', d, k * RL)
    return dict(st=v[0], rm=v[1], rng=v[3], x=v[7], y=v[8], pose=v[11], e=v[12], lag=v[13], jp=v[14])
nN = len(d) // RL
def snes_of(p):
    kk = S[p - 1][5]
    while kk < p - 1: kk += 65536
    return kk
a, b = (int(sys.argv[4]), int(sys.argv[5])) if len(sys.argv) > 5 else (None, None)
def same_next(f):   # el cuadro siguiente coincide del todo: la diferencia es de la foto de un cuadro con lag
    if f + 1 >= len(H): return False
    h = H[f + 1]; p = h[8]
    if p - 1 >= len(S) or p < 1: return False
    k = snes_of(p)
    if k >= nN: return False
    r = N(k)
    return (h[2], h[3], h[4], h[5]) == (r['pose'], r['x'], r['y'], r['rng'])
pr = None; ndif = 0; run = None
for f in range(len(H)):
    h = H[f]; p = h[8]
    if p - 1 >= len(S) or p < 1: break
    k = snes_of(p)
    if k >= nN: break
    r = N(k)
    hv = (h[2], h[3], h[4], h[5]); rv = (r['pose'], r['x'], r['y'], r['rng'])
    box = S[p - 1][4] == 0xB0C5   # registros sintetizados de una caja de mensaje: la foto del SNES no avanza
    dif = h[0] == 8 and r['st'] == 8 and hv != rv and not box and not (hv[3] == rv[3] and same_next(f))
    if a is not None:
        if a <= f < b:
            print(f, k, 'st %X/%X' % (h[0], r['st']), 'sala %04X/%04X' % (h[1], r['rm']), 'hl %d %d,%d %04X E%d' % (hv + (h[7],)),
                  '| snes %d %d,%d %04X E%d' % (rv + (r['e'],)), '<<' if dif else '')
        continue
    if h[1] != pr and h[0] == 8:
        print(f, 'hl sala %04X | snes %d sala %04X' % (h[1], k, r['rm'])); pr = h[1]
    if dif:
        ndif += 1
        if run is None or f > run + 600:
            print('  DIF', f, 'hl', hv, 'snes', k, rv); run = f
if a is None: print('cuadros distintos:', ndif, 'de', len(H))
