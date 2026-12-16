#!/usr/bin/env python3
"""MegaMetroid — la Genesis contra el decomp (hl) con el TAS, cuadro a cuadro (tools/tas/NOTAS.md).

  gen_cmp.py build  h.ram r.in r.pk r.tr S work  arma la ROM de prueba: estado inicial = la RAM de hl después de su paso
                                               S (h.ram: HL_DUMPFROM=S da h<S>.ram), entrada r.in desde el índice S,
                                               pokes r.pk (cuadro - S); TEST=1 TEST_PAGE=25. Deja work/tas.bin y
                                               work/tas.sym; repone init_state.bin y test_input.s. Anclas
                                               (TEST_ANCHORS): el fin de cada puerta de hl (r.tr), la entrada sigue
                                               ahí aunque la puerta de la Genesis dure distinto (en hl depende del SPC).
  gen_cmp.py run    work N                     corre N cuadros del emulador con la traza (work/gen.tr)
  gen_cmp.py cmp    work r.tr S [desde hasta]  compara: por cada entrada k de la Genesis (el último cuadro del
                                               emulador antes de leer la siguiente) el estado contra la traza de hl en
                                               el índice S + k. Sin rango: los
                                               cambios de sala y el primer cuadro de cada tramo distinto.

  gen_cmp.py ram    work k h.ram [vars...]    detiene la Genesis después de la entrada k (md_test_halt_pos), vuelca su
                                               RAM y la compara variable por variable (vars_map.c) con la RAM de hl
                                               (h.ram: h<S+k+1>.ram, el estado después de la entrada S + k)

S: el primer estado 8 en Ceres. Con s11.bin, hl llega al estado 8 en el paso 7941 (h7941.ram).
"""
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
GEN = os.path.join(ROOT, 'res', 'gen', 'md')
RETRORUN = os.path.join(ROOT, 'tools', 'bin', 'retrorun')
CORE = os.path.join(ROOT, 'tools', 'bin', 'genesis_plus_gx_libretro.so')
# variable de la Genesis (símbolo) y su lugar en la traza de hl (998,79b,a1c,af6,afa,5e5,9c4,9c2)
VARS = [('game_state', 0), ('room_ptr', 1), ('samus_pose', 2), ('samus_x_pos', 3), ('samus_y_pos', 4),
        ('random_number', 5), ('samus_health', 7)]
SN = [0x8000, 0x4000, 0x2000, 0x1000, 0x800, 0x400, 0x200, 0x100, 0x80, 0x40, 0x20, 0x10]


def build(hram, rin, rpk, rtr, S, work):
    S = int(S)
    os.makedirs(work, exist_ok=True)
    fake = os.path.join(work, 'fake.bin')
    with open(fake, 'wb') as f:
        f.write(bytes(0x30000) + b'\0\0' + open(hram, 'rb').read())
    saved = {}
    for n in ('init_state.bin', 'init_state.c', 'test_input.s'):
        saved[n] = open(os.path.join(GEN, n), 'rb').read()
    try:
        subprocess.run([os.path.join(ROOT, 'host', 'mkinit'), fake, '0', GEN], check=True)
        d = open(rin, 'rb').read()
        # la entrada k de la Genesis es la del paso S + k de hl (la traza de hl en S + k: el estado después de ella);
        # los pokes de hl antes del paso f van antes de la entrada f - S
        ins = struct.unpack('<%dH' % (len(d) // 2), d)[S:]
        IS = S
        vals = [sum(SN[b] for b in range(12) if v & (1 << b)) for v in ins]
        with open(os.path.join(GEN, 'test_input.s'), 'w') as o:
            o.write('/* entrada de prueba: el TAS (hl desde el paso %d) */\n    .section .rodata\n    .align 2\n'
                    '    .global kTestInputLen\nkTestInputLen:\n    .word %d\n    .global kTestInput\nkTestInput:\n'
                    % (S, len(vals)))
            for i in range(0, len(vals), 16):
                o.write('    .word ' + ','.join('0x%04X' % v for v in vals[i:i + 16]) + '\n')
        pk = os.path.join(work, 'pokes.txt')
        with open(pk, 'w') as o:
            for l in open(rpk):
                f, a, v = l.split()
                if int(f) >= IS:
                    o.write('%d %s %s\n' % (int(f) - IS, a, v))
        d = open(rtr, 'rb').read()
        H = [struct.unpack_from('<8Hi', d, i) for i in range(0, len(d) - 19, 20)]
        an = os.path.join(work, 'anchors.txt')
        with open(an, 'w') as o:
            for f in range(S, len(H)):
                if H[f][0] == 8 and H[f - 1][0] == 11:
                    o.write('%d %d\n' % (f - S, H[f][5]))   # (la entrada del primer cuadro del estado 8 y el RNG ahí)
        r = subprocess.run('. work/inputs/env.sh; make TEST=1 TEST_PAGE=25 TEST_POKES=%s TEST_ANCHORS=%s rom' % (pk, an), shell=True,
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            sys.stderr.write(r.stdout[-3000:] + r.stderr[-3000:])
            sys.exit(1)
        shutil.copy(os.path.join(ROOT, 'out', 'rom.bin'), os.path.join(work, 'tas.bin'))
        sym = subprocess.run(['m68k-linux-gnu-nm', os.path.join(ROOT, 'out', 'rom.out')], capture_output=True,
                             text=True).stdout
        open(os.path.join(work, 'tas.sym'), 'w').write(sym)
    finally:
        for n, b in saved.items():
            open(os.path.join(GEN, n), 'wb').write(b)
        # (la próxima compilación normal rearma el blob: Makefile depende de init_state.bin)
        os.utime(os.path.join(GEN, 'init_state.bin'))


def syms(work):
    s = {}
    for l in open(os.path.join(work, 'tas.sym')):
        p = l.split()
        if len(p) == 3:
            s[p[2]] = int(p[0], 16) & 0xFFFF
    return s


def run(work, n):
    s = syms(work)
    # (md_test_snap: el estado copiado al terminar la lógica de cada cuadro, md_main.c; la foto del emulador cae a mitad
    # de la lógica del cuadro siguiente)
    addrs = '%X:%d,%X:4' % (s['md_test_snap'], 2 * len(VARS), s['md_test_done'])
    scr = os.path.join(work, 'run.txt')
    open(scr, 'w').write('trace %s %s\nhold %d -\nuntrace\n' % (os.path.join(work, 'gen.tr'), addrs, int(n)))
    subprocess.run([RETRORUN, CORE, os.path.join(work, 'tas.bin'), scr], cwd=work, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def load_gen(work):
    d = open(os.path.join(work, 'gen.tr'), 'rb').read()
    nv = len(VARS)
    rl = 2 * nv + 4
    out = {}
    for i in range(0, len(d) - rl + 1, rl):
        v = struct.unpack_from('<%dH' % (nv + 2), d, i)
        done = v[nv] << 16 | v[nv + 1]
        if done > 0:   # (si la entrada volvió atrás en una puerta, manda la última vez)
            out[done - 1] = v[:nv] + (0,)
    return out


def cmp(work, rtr, S, a=None, b=None):
    S = int(S)
    G = load_gen(work)
    d = open(rtr, 'rb').read()
    H = [struct.unpack_from('<8Hi', d, i) for i in range(0, len(d) - 19, 20)]
    names = [v for v, _ in VARS]
    prev_room, run_, ndif, nk = None, None, 0, 0
    for k in sorted(G):
        f = S + k
        if f >= len(H):
            break
        g = G[k]; h = H[f]
        hv = tuple(h[i] for _, i in VARS)
        gv = g[:len(VARS)]
        dif = [names[i] for i in range(len(VARS)) if hv[i] != gv[i]]
        # (solo en el juego: estado 8 en los dos; en las puertas la Genesis cambia de sala un cuadro antes)
        if dif and (hv[0] != 8 or gv[0] != 8):
            dif = []
        nk += 1
        if a is not None:
            if a <= k < b:
                print(k, f, 'mf %d' % g[-1], ' '.join('%s %X/%X' % (names[i][:6], gv[i], hv[i]) for i in range(len(VARS))),
                      '<<' if dif else '')
            continue
        if hv[1] != prev_room:
            print(k, f, 'sala %04X | genesis %04X' % (hv[1], gv[1])); prev_room = hv[1]
        if dif:
            ndif += 1
            if run_ is None or k > run_ + 600:
                print('  DIF', k, f, ' '.join('%s %X/%X' % (n, gv[names.index(n)], hv[names.index(n)]) for n in dif))
            run_ = k
    if a is None:
        print('entradas comparadas %d, distintas %d' % (nk, ndif))


def vars_map():
    import re
    out = []
    for l in open(os.path.join(ROOT, 'res', 'gen', 'engine', 'vars_map.c')):
        m = re.match(r'\s*\{ "(\w+)", [^,]+, 0x([0-9A-Fa-f]+), (\d+), (\d+) \}', l)
        if m:
            out.append((m.group(1), int(m.group(2), 16), int(m.group(3)), int(m.group(4))))
    return out


def ram(work, k, hram, *only):
    k = int(k)
    s = syms(work)
    a = s['md_test_halt_pos']
    scr = os.path.join(work, 'ram.txt')
    gram = os.path.join(work, 'g%d.ram' % k)
    # (la RAM del emulador: palabras del 68000 guardadas al revés; hold de sobra: la Genesis se detiene ahí)
    # (el poke después del arranque: el arranque borra la RAM)
    open(scr, 'w').write('hold 120 -\npoke %X %X 2\npoke %X %X 2\nhold %d -\ndumpram %s\n'
                         % (a, (k + 1) >> 16, a + 2, (k + 1) & 0xFFFF, int(k * 1.6) + 4000, gram))
    subprocess.run([RETRORUN, CORE, os.path.join(work, 'tas.bin'), scr], cwd=work, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)
    g = open(gram, 'rb').read()
    h = open(hram, 'rb').read()
    done = struct.unpack_from('<H', g, s['md_test_done'])[0] << 16 | struct.unpack_from('<H', g, s['md_test_done'] + 2)[0]
    print('genesis detenida en done=%d (pedido %d)' % (done, k + 1))
    if 'md_rng_log' in s and os.environ.get('RNGLOG'):   # quién llamó al RNG (las últimas 32 veces, la última abajo)
        full = {}
        for l in open(os.path.join(work, 'tas.sym')):
            p = l.split()
            if len(p) == 3 and p[1] in 'tTwW':
                full[int(p[0], 16)] = p[2]
        addrs = sorted(full)
        import bisect
        n = struct.unpack_from('<H', g, s['md_rng_n'])[0]
        for i in range(max(0, n - 32), n):
            o = s['md_rng_log'] + 4 * (i & 31)
            ra = struct.unpack_from('<H', g, o)[0] << 16 | struct.unpack_from('<H', g, o + 2)[0]
            j = bisect.bisect_right(addrs, ra) - 1
            print('  rng %5d  %06X %s+%X' % (i, ra, full[addrs[j]] if j >= 0 else '?', ra - addrs[j] if j >= 0 else 0))
    # (los arreglos grandes fuera de vars_map.c: palabras del SNES; en enemy_data el byte de banco y field_2F de la
    # palabra 0x2E quedan al revés en la Genesis)
    gap = (0x8AC0, 0x9000)
    for name, sa, nw in (('enemy_data', 0x0F78, 0x400), ('enemy_spawn_data', 0x7000, 0x400),
                         ('enemy_ram7800', 0x7800, (0x9800 - 0x7800 - (gap[1] - gap[0])) >> 1)):
        if name not in s or (only and not any(o in name for o in only)):
            continue
        for i in range(nw):
            a = sa + 2 * i
            if name == 'enemy_ram7800' and a >= gap[0]:
                a += gap[1] - gap[0]
            gv = struct.unpack_from('<H', g, s[name] + 2 * i)[0]
            hv = struct.unpack_from('<H', h, a)[0]
            if name == 'enemy_data' and (2 * i) % 64 == 0x2E:
                gv = (gv >> 8) | (gv & 0xFF) << 8
            if gv != hv:
                print('%-40s %04X  gen %04X  hl %04X  <<' % ('%s[%d].%02X' % (name, 2 * i // 64, 2 * i % 64), a, gv, hv))
    for name, sa, sz, cnt in vars_map():
        if only and not any(o in name for o in only):
            continue
        if name not in s:
            continue
        ga = s[name]
        for i in range(cnt):
            if sz == 2:
                gv = struct.unpack_from('<H', g, ga + 2 * i)[0]
                hv = struct.unpack_from('<H', h, sa + 2 * i)[0]
            else:
                gv = g[(ga + i) ^ 1]
                hv = h[sa + i]
            if gv != hv or only:
                print('%-40s %04X  gen %04X  hl %04X%s' % (name + ('[%d]' % i if cnt > 1 else ''), sa + sz * i, gv, hv,
                                                         '' if gv == hv else '  <<'))


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'build':
        build(*sys.argv[2:8])
    elif c == 'run':
        run(*sys.argv[2:4])
    elif c == 'cmp':
        cmp(sys.argv[2], sys.argv[3], sys.argv[4], *(int(x) for x in sys.argv[5:7]))
    elif c == 'ram':
        ram(*sys.argv[2:])
