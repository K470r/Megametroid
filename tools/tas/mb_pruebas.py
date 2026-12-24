#!/usr/bin/env python3
"""Pruebas de la pelea con Mother Brain sobre una ROM TAS (docs/59, "Pruebas de Mother Brain").

No guarda nada del juego: rehace los estados con la ROM que se le da (un estado solo sirve para la ROM con que se
hizo) y escribe los guiones de retrorun. Las direcciones salen de tas.sym (cambian en cada build).

  python3 tools/tas/mb_pruebas.py estados DIR
      DIR tiene tas.bin y tas.sym (tools/tas/gen_cmp.py build ... DIR). Corre el TAS, busca en la RAM el comienzo
      de la fase 2 (el cuerpo de Mother Brain se levanta) y el momento en que la bebé se posa sobre la cabeza; desde
      ahí toma el pad (test_pos, test_poke_ip) y no toca nada hasta que hyper_beam_flag pasa a 1 (el TAS mata a
      Mother Brain con trucos desde que llega la bebé: tomando el pad se ven la bebé, su muerte y el hiperrayo como
      en el juego). Deja DIR/fase2.state y DIR/hiperrayo.state.
  python3 tools/tas/mb_pruebas.py fase2 DIR [vueltas]
      Pelea larga en la fase 2 desde DIR/fase2.state, con el pad: cargados (recto y en diagonal), misiles y súper
      misiles a la cabeza, pasos adelante y atrás y saltos; la vida de Samus, sus misiles y la de Mother Brain se
      reponen (poke) para que dure. Deja DIR/fase2.txt (guion) y, al correrlo, DIR/fase2.tr: cada cuadro, 514 bytes
      desde 0xFFF5FE y md_test_done. Ahí escribe su registro de respaldos una ROM de depuración (docs/59, "Pruebas
      de Mother Brain": el registro no queda en el código; con una ROM normal esos bytes son de la pila y no dicen
      nada).
      Los estados quedan en DIR; DIR/bebe.state es el momento en que se toma el pad (para probar a mano).
  python3 tools/tas/mb_pruebas.py disparos DIR [forma ráfaga]
      Desde DIR/hiperrayo.state dispara el hiperrayo: formas h (recto), du / dd (diagonal arriba / abajo), u
      (vertical arriba), d (vertical abajo, saltando); ráfaga = cuadros entre disparos (12: dos en el aire; 40: uno).
      Sin forma, todas con 12 y 40. Cuenta en la tabla de sprites de cada cuadro (vtrace) las piezas de 8x8 del rayo
      dibujadas y las que el SNES dibujaría (los spritemaps de $93 de los disparos, en pantalla, desde la ROM del
      SNES en sm/sm.smc), y si la lista llegó a 64 o una línea pasó de 16 sprites / 256 píxeles.
"""
import os, struct, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RR = os.path.join(ROOT, 'tools', 'bin', 'retrorun')
CORE = os.path.join(ROOT, 'tools', 'bin', 'genesis_plus_gx_libretro.so')
SMC = os.path.join(ROOT, 'sm', 'sm.smc')
HUD = 32                             # líneas del HUD: los sprites no se ven ahí (SNES y Genesis)
ENEMY = 0x0178                       # gEnemyData(0): 64 bytes por enemigo (x +2, y +6, vida +20); de tas.sym si está


def syms(d):
    s = {}
    for l in open(os.path.join(d, 'tas.sym')):
        p = l.split()
        if len(p) == 3:
            s[p[2]] = int(p[0], 16) & 0xFFFF
    return s


def run(d, lines):
    g = os.path.join(d, 'guion_tmp.txt')
    open(g, 'w').write('\n'.join(lines) + '\n')
    subprocess.run([RR, CORE, os.path.join(d, 'tas.bin'), g], cwd=d, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True)


def words(b, off, n):                # (las trazas traen los bytes de cada palabra cambiados: '<H' da la palabra)
    return struct.unpack_from('<%dH' % n, b, off)


def take_pad(s):
    """el pad del TAS pasa a los hold del guion (md_main.c: test_pos al final, sin los pokes del TAS)"""
    return ['poke %04X FFFF00FF 4' % s['test_pos'], 'poke %04X FFFF 2' % s['test_poke_ip']]


def estados(d, desde=240000, largo=19000):
    s = syms(d)
    st0 = os.path.join(d, 'mb_%d.state' % desde)
    if not os.path.exists(st0):
        run(d, ['hold %d -' % desde, 'save ' + st0])
    tr = os.path.join(d, 'mb_e.tr')
    run(d, ['load ' + st0, 'trace %s %04X:256,%04X:2' % (tr, s.get('enemy_data', ENEMY), s['room_ptr']), 'hold %d -' % largo, 'untrace'])
    b = open(tr, 'rb').read(); R = 258
    f2 = fb = None; on = 0; low = 0
    for k in range(len(b) // R):
        w = words(b, k * R, 129)
        if w[128] != 0xDD58:
            continue
        e0, e1, e3 = w[0:32], w[32:64], w[96:128]
        # (fase 2: el cuerpo aparece debajo del piso, y > 200, y sube hasta quedar de pie, y = 150)
        low = low or (e0[0] == 0xEC7F and e0[3] > 200)
        if f2 is None and low and e0[0] == 0xEC7F and e0[3] <= 150:
            f2 = k
        hit = e3[0] and abs(e3[1] - e1[1]) <= 2 and 0 < e1[3] - e3[3] < 40
        on = on + 1 if hit else 0
        if on == 30:
            fb = k - 29
            break
    if f2 is None or fb is None:
        sys.exit('no encontré la fase 2 (%s) o la bebé en la cabeza (%s)' % (f2, fb))
    print('fase 2 desde el cuadro %d; la bebé en la cabeza desde el %d' % (desde + f2, desde + fb))
    run(d, ['load ' + st0, 'hold %d -' % f2, 'save ' + os.path.join(d, 'fase2.state')])
    hb = os.path.join(d, 'mb_hb.tr')
    run(d, ['load ' + st0, 'hold %d -' % fb, 'save ' + os.path.join(d, 'bebe.state')] + take_pad(s) +
        ['trace %s %04X:2' % (hb, s['hyper_beam_flag']), 'hold 9000 -', 'untrace'])
    h = open(hb, 'rb').read()
    k = next((i for i in range(len(h) // 2) if words(h, 2 * i, 1)[0]), None)
    if k is None:
        sys.exit('el hiperrayo no llegó en 9000 cuadros')
    # (después de hyper_beam_flag la escena sigue un poco: 75 cuadros y Samus ya se mueve)
    run(d, ['load ' + os.path.join(d, 'bebe.state')] + take_pad(s) + ['hold %d -' % (k + 75),
        'save ' + os.path.join(d, 'hiperrayo.state')])
    print('hiperrayo %d cuadros después de la bebé: %s' % (k, os.path.join(d, 'hiperrayo.state')))


def fase2(d, vueltas=15):
    s = syms(d)
    o = ['load ' + os.path.join(d, 'fase2.state')] + take_pad(s)
    o.append('trace %s F5FE:514,%04X:4' % (os.path.join(d, 'fase2.tr'), s['md_test_done']))

    def keep():                       # (vida y misiles de Samus, vida del cuerpo: 18000)
        o.extend(['poke %04X 02BB 2' % s['samus_health'], 'poke %04X 0032 2' % s['samus_missiles'],
                  'poke %04X 000A 2' % s['samus_super_missiles'], 'poke %04X 4650 2' % (s.get('enemy_data', ENEMY) + 20)])

    def h(n, b):
        while n > 0:
            k = min(n, 20); keep(); o.append('hold %d %s' % (k, b)); n -= k
    # (botones de retrorun en Genesis Plus GX con 6 botones: X dispara, B salta, r apunta arriba (Z), s elige ítem
    # (MODE), l lo cancela (X de la Genesis))
    h(90, 'R')
    for r in range(vueltas):
        h(70, 'LrX'); h(3, 'Lr'); h(30, '-')                    # cargado en diagonal, a la cabeza
        h(70, 'LX'); h(3, 'L'); h(30, '-')                      # cargado recto
        h(2, 's'); h(6, '-')
        for i in range(3):
            h(3, 'LrX'); h(20, 'Lr')                            # misiles
        h(2, 's'); h(6, '-')
        for i in range(2):
            h(3, 'LrX'); h(25, 'Lr')                            # súper misiles
        h(2, 'l'); h(6, '-')
        h(30 + 10 * (r % 4), 'L'); h(20, '-'); h(60 + 10 * (r % 3), 'R')   # adelante y atrás
        h(15, 'B'); h(40, '-'); h(10, 'LB'); h(50, '-'); h(6, 'L')
    o.append('untrace')
    g = os.path.join(d, 'fase2.txt')
    open(g, 'w').write('\n'.join(o) + '\n')
    subprocess.run([RR, CORE, os.path.join(d, 'tas.bin'), g], cwd=d, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True)
    print('guion %s; traza %s' % (g, os.path.join(d, 'fase2.tr')))


AIM = {'h': 'L', 'du': 'Lr', 'dd': 'LA', 'u': 'U', 'd': 'D'}


def disparos_guion(s, d, forma, gap, out, n=96):
    aim = AIM[forma]
    o = ['load ' + os.path.join(d, 'hiperrayo.state')] + take_pad(s)
    keep = 'poke %04X 02BB 2' % s['samus_health']
    o += [keep, 'hold 10 L', 'hold 10 %s' % aim]
    if forma == 'd':                  # (hacia abajo solo en el aire)
        o += ['hold 12 B', 'hold 4 BD']; aim = 'BD'
    o.append('vtrace %s' % os.path.join(out, 'v.bin'))
    o.append('trace %s %04X:20,%04X:10,%04X:10,%04X:10,%04X:2,%04X:2' % (
        os.path.join(out, 'p.tr'), s['projectile_spritemap_pointers'], s['projectile_type'], s['projectile_x_pos'],
        s['projectile_y_pos'], s['layer1_x_pos'], s['layer1_y_pos']))
    k = 0
    while k < n:
        o += [keep, 'hold 3 %sX' % aim, 'hold %d %s' % (gap - 3, aim)]; k += gap
    o += ['untrace', 'unvtrace']
    return o


def snes_vis(rom, sm, px, py):
    """piezas de 8x8 del spritemap de $93 que el SNES dibuja en pantalla (DrawBeamGrappleSpritemap)"""
    if sm < 0x8000:
        return 0
    px = (px ^ 0x8000) - 0x8000; py = (py ^ 0x8000) - 0x8000
    o = 0x13 * 0x8000 + (sm - 0x8000); n = rom[o] | rom[o + 1] << 8; c = 0
    for i in range(n):
        e = o + 2 + 5 * i
        ex = rom[e] | (rom[e + 1] & 1) << 8; ex = ex - 512 if ex & 256 else ex
        ey = rom[e + 2]; ey = ey - 256 if ey & 128 else ey
        big = rom[e + 1] & 0x80; sz = 16 if big else 8
        if -sz < px + ex < 256 and HUD - sz < py + ey < 224:
            c += 4 if big else 1
    return c


def medir(out, tiles):
    """(cuadros, piezas dibujadas, piezas del SNES, sprites del rayo, cuadros con la lista llena, cuadros con una línea
    del rayo pasada de 16 sprites o 256 píxeles, sprites perdidos por línea)"""
    rom = open(SMC, 'rb').read()
    V = open(os.path.join(out, 'v.bin'), 'rb').read(); P = open(os.path.join(out, 'p.tr'), 'rb').read()
    nf = min(len(V) // 65536, len(P) // 54)
    t = [0] * 7
    per = []
    for f in range(nf):
        v = V[f * 65536:(f + 1) * 65536]
        def w(a): return v[a ^ 1] << 8 | v[(a + 1) ^ 1]
        sp = []; i = 0
        while len(sp) < 64:            # (la tabla de sprites: 0xE800, por los enlaces)
            a = 0xE800 + 8 * i
            sz = w(a + 2)
            sp.append(((w(a) & 0x3FF) - 128, (sz >> 10) & 3, (sz >> 8) & 3, w(a + 4), (w(a + 6) & 0x1FF) - 128))
            i = sz & 0x7F
            if not i:
                break
        beam = [k for k, q in enumerate(sp) if (q[3] & 0x7FF) in tiles and -32 < q[4] < 256 and -32 < q[0] < 224]
        cells = 0                      # (piezas de 8x8 con algo: las celdas vacías de los bloques del hiperrayo no)
        for k in beam:
            q = sp[k]; t0 = q[3] & 0x7FF
            for c in range((q[1] + 1) * (q[2] + 1)):
                cy = q[0] + 8 * (c % (q[2] + 1))   # (por columnas: c / alto es la columna, c % alto la fila)
                cells += HUD - 8 < cy < 224 and any(v[32 * (t0 + c):32 * (t0 + c + 1)])
        bad = 0
        for line in range(224):
            n = px = 0
            for k, q in enumerate(sp):
                if q[0] <= line < q[0] + 8 * (q[2] + 1):
                    n += 1; px += 8 * (q[1] + 1)
                    if (n > 16 or px > 256):
                        bad = 1
                        if k in beam:
                            t[6] += 1
        p = words(P, f * 54, 27)
        snes = sum(snes_vis(rom, p[k], p[15 + k] - p[25], p[20 + k] - p[26]) for k in range(5) if p[10 + k])
        per.append((cells, snes))
        t[0] += 1; t[1] += cells; t[2] += snes; t[3] += len(beam); t[4] += len(sp) >= 63
        t[5] += bad and len(beam) > 0
    # (la tabla de sprites que se ve es de un cuadro de lógica anterior a la RAM de la traza: lo que el SNES dibujaría
    # es el del retraso, 0-3 cuadros, con que mejor coinciden las dos series)
    lag = min(range(4), key=lambda L: sum(abs(per[f][0] - per[f - L][1]) for f in range(4, nf)))
    t[2] = sum(per[f - lag][1] for f in range(lag, nf)) + sum(per[f][1] for f in range(lag))
    t.append(sum(per[f][0] < per[f - lag][1] for f in range(lag, nf)))   # cuadros con piezas de menos
    return t


def disparos(d, formas, gaps):
    s = syms(d)
    sys.path.insert(0, os.path.join(ROOT, 'res', 'gen', 'md'))
    hdr = open(os.path.join(ROOT, 'res', 'gen', 'md', 'md_data.h')).read()
    def define(n, dflt=None):
        import re
        m = re.search(r'#define %s (\d+)' % n, hdr)
        return int(m.group(1)) if m else dflt
    tiles = set(range(define('BEAM_TILE'), define('BEAM_TILE') + 8))
    if define('HYPER_TILE'):
        tiles |= set(range(define('HYPER_TILE'), define('HYPER_TILE') + define('HYPER_TILES')))
    print('forma ráfaga  cuadros dibujadas snes  sprites  lista_llena  línea_pasada  perdidas_por_línea  cuadros_con_menos')
    for f in formas:
        for g in gaps:
            out = os.path.join(d, 'hb_%s%d' % (f, g)); os.makedirs(out, exist_ok=True)
            run(d, disparos_guion(s, d, f, g, out))
            t = medir(out, tiles)
            print('%-5s %-6d %7d %10d %5d %8d %12d %13d %18d %18d' % ((f, g) + tuple(t)))
            os.remove(os.path.join(out, 'v.bin'))


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == 'estados':
        estados(a[1])
    elif a[0] == 'fase2':
        fase2(a[1], int(a[2]) if len(a) > 2 else 15)
    elif a[0] == 'disparos':
        disparos(a[1], [a[2]] if len(a) > 2 else list(AIM), [int(a[3])] if len(a) > 3 else [12, 40])
    else:
        sys.exit(__doc__)
