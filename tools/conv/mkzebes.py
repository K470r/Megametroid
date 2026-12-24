#!/usr/bin/env python3
"""MegaMetroid — gráficos de las salas de Zebes para la Genesis (docs/37).

Para cada sala (y estado) de las áreas 0-5 prepara, desde la ROM del usuario:
  * los tiles de la Genesis que usa la sala (4bpp, sin repetir, con los flips aprovechados);
  * 2 o 3 paletas de 15 colores: para cada color, el índice de la paleta del SNES (palette_buffer) que le
    corresponde; la Genesis toma el color de ahí en cada cuadro (kCram555), así los fundidos y los efectos de
    paleta del motor se ven igual;
  * la tabla de bloques (metatiles): para cada bloque de 16x16 que puede aparecer en la sala, sus 4 celdas de
    la Genesis en las 4 combinaciones de flips del bloque.
Los bloques que pueden aparecer son los del nivel (capa 1 y, si la capa 2 es propia de la sala, la capa 2) y
los que dibujan los PLMs (puertas, scroll, bloques que se rompen...), que se sacan con un análisis estático de
sus listas de instrucciones (plmscan.py). El motor dibuja los planos de la Genesis por columnas y filas desde
el nivel (level_get) y esta tabla, como el SNES.

Uso: mkzebes.py sm.smc res/gen/engine
Salida: gen/zebes.c, gen/zebes.h (tablas en las páginas del SSF2 que siguen a las de los niveles)
"""
import os
import re
import struct
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
BOSS_PAGE = 21                                               # (port.py)
BOSS_RESERVE = int(os.environ.get("MM_BOSS_RESERVE", str(294 * 1024)))   # (la 21 tenía 24 KB sin usar con 312)
FRZ_CONTIG_MIN = 48        # objetos por cuadro con tantos tiles o más: sus tiles seguidos en el depósito (una copia propia)
POOL_CHUNK = 512           # tiles por trozo del depósito común (16 KB: llenan mejor los huecos de las páginas)
PAGE_MARGIN = int(os.environ.get("MM_PAGE_MARGIN", "1536"))   # bytes libres al final de cada página: la cuenta
# no incluye las alineaciones; medido en rom.map (docs/58), lo real queda hasta ~1 KB por encima de la cuenta. El
# enlace falla si una página pasa de 512 KB (md_ssf2.ld)
CINE_BLOBS = ("kM7Tiles", "kM7Maps", "kGetawayTiles", "kGetawayMaps",   # cinemáticas de Ceres en páginas (docs/48)
              "kRoomTiles_C001", "kRoomPlaneA_C001", "kRoomTiles_C002", "kRoomPlaneA_C002",   # y las salas de las
              "kRoomTiles_C0FF", "kRoomPlaneA_C0FF",                     # cinemáticas y del fin de juego (mkmd.py;
              "kRoomPlaneA_C0FE")                                        # C0FE: su plano A en español)
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "tools" / "genesis_convert"))
from convert_rooms import snes_to_genesis, gen_to_cram, gen_to_rgb, color_dist, genesis_tile_bytes, snes_tile, \
    pack_palettes  # noqa: E402
from plmscan import PlmScan  # noqa: E402


class IdxCol(tuple):
    """color de la Genesis de un índice del SNES que cambian los efectos de paleta (palfx_traj): solo comparte lugar con
    otro del mismo color que cambie igual (k: la trayectoria)"""
    def __new__(cls, g, k):
        o = tuple.__new__(cls, g)
        o.k = k
        return o

    def __eq__(self, o):
        return type(o) is IdxCol and o.k == self.k and tuple.__eq__(self, o)

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((tuple(self), self.k))


FINE_WPAR, FINE_WPERP = 0.3, 1.0
FINE_NEUTRAL, FINE_WC, FINE_KEEP, FINE_NCMAX = 0.03, 0.05, 0.5, 0.055
FINE_STRETCH, FINE_L0 = 1.6, 0.42


def cram_fine_table():
    """kCramFine (md_engine.c, fine_fix): para el cielo de la superficie, por cada color BGR555 del SNES, cuánto
    sube o baja cada canal (un nivel del DAC) respecto del más cercano (kCram555). Se elige el color de la Genesis con
    el brillo más parecido (OKLab L) sin salirse del matiz: el croma puede crecer o achicarse en su dirección (peso
    FINE_WPAR) pero no torcerse (FINE_WPERP). Los grises del cielo con lluvia, que en el SNES van de 8 en 8, caen casi
    todos en el mismo gris de la Genesis (un nivel cada ~30): así salen grises, azulados y verdosos distintos.
    Byte: (dr + 1) | (dg + 1) << 2 | (db + 1) << 4"""
    from convert_rooms import _oklab, DAC_LEVELS as DL
    lab = np.array([_oklab((DL[i], DL[j], DL[k])) for i in range(8) for j in range(8) for k in range(8)]).reshape(8, 8, 8, 3)
    c = np.arange(32768)
    r5, g5, b5 = c & 31, (c >> 5) & 31, (c >> 10) & 31
    to8 = lambda v: (v << 3) | (v >> 2)
    dl = np.array(DL)
    near = lambda v: np.abs(dl[None, :] - to8(v)[:, None]).argmin(1)
    pr, pg, pb_ = near(r5), near(g5), near(b5)
    # (las diferencias se suman al color de kCram555, que con los oscuros no es el más cercano canal por canal)
    from convert_rooms import snes_to_genesis
    base = np.array([snes_to_genesis(int(x), "dac") for x in c])
    nr, ng, nb = base[:, 0], base[:, 1], base[:, 2]
    # OKLab de los colores del SNES
    def lin(x):
        x = x / 255.0
        return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    R, G, B = lin(to8(r5)), lin(to8(g5)), lin(to8(b5))
    l_ = np.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B)
    m_ = np.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B)
    s_ = np.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B)
    oL = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    oa = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    ob = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    ca = np.hypot(oa, ob)
    ok = ca > 0.004
    ua = np.where(ok, oa / np.where(ok, ca, 1), 0)
    ub = np.where(ok, ob / np.where(ok, ca, 1), 0)
    # (casi neutros, croma < FINE_NEUTRAL: los colores de la Genesis a un nivel del gris (sin canales a más de un
    # nivel entre sí) con poco croma (FINE_NCMAX) y del matiz del SNES -o grises-, sobre todo por el brillo (FINE_WC
    # chico). Las franjas de nubes y las montañas van de a 8 en el SNES, menos de un nivel del DAC: así cada una toma
    # el vecino de brillo más parecido y no todas el mismo gris -azuladas y grises con lluvia, pardas y grises después
    # de las bombas de poder-. Antes: solo grises, azulados y olivas, y croma 0.04: las rocas verde azuladas oscuras,
    # (8, 41, 41), salían oliva. Probados: croma 0.09 en los oscuros ponía rojas las montañas; 0.08, lilas las franjas)
    neutral = ca < FINE_NEUTRAL
    # (los grises azulados -la bruma de la lluvia, G+1 B+2, md_engine.c- con más contraste: en el SNES los bordes
    # de las franjas de nubes mezclan 12, 11 y 10 de 5 bits; en la Genesis el 12 y el 11 caían en el mismo color, el
    # borde salía liso y no se veía moverse. Estirados FINE_STRETCH veces desde FINE_L0: 10, 11 y 12 dan tres colores)
    blu = neutral & (ob < -0.004)
    oLn = np.where(blu, FINE_L0 + FINE_STRETCH * (oL - FINE_L0), oL)
    best, bcost = np.zeros(32768, np.uint8), np.full(32768, np.inf)
    for dr in (-1, 0, 1):
        for dg in (-1, 0, 1):
            for db in (-1, 0, 1):
                tr, tg, tb = nr + dr, ng + dg, nb + db
                valid = (tr >= 0) & (tr < 8) & (tg >= 0) & (tg < 8) & (tb >= 0) & (tb < 8)
                e = lab[np.clip(tr, 0, 7), np.clip(tg, 0, 7), np.clip(tb, 0, 7)]
                da, db_ = e[:, 1] - oa, e[:, 2] - ob
                par = da * ua + db_ * ub
                cost = (e[:, 0] - oL) ** 2 + FINE_WPAR * par ** 2 + FINE_WPERP * (da ** 2 + db_ ** 2 - par ** 2)
                ec = np.hypot(e[:, 1], e[:, 2])
                spread = np.maximum(np.maximum(tr, tg), tb) - np.minimum(np.minimum(tr, tg), tb)
                fam = (spread <= 1) & (ec <= FINE_NCMAX) & \
                    ((ec <= 0.01) | (ca > 0.004) & (e[:, 1] * oa + e[:, 2] * ob >= 0.5 * ec * ca))
                cost_n = (e[:, 0] - oLn) ** 2 + FINE_WC * (da ** 2 + db_ ** 2)
                if (dr, dg, db) == (0, 0, 0):         # (el más cercano gana si la mejora no es clara)
                    cost = cost * FINE_KEEP
                cost = np.where(neutral, np.where(fam, cost_n, np.inf), cost)
                cost = np.where(valid, cost, np.inf)
                better = cost < bcost - 1e-12
                bcost = np.where(better, cost, bcost)
                best = np.where(better, (dr + 1) | (dg + 1) << 2 | (db + 1) << 4, best).astype(np.uint8)
    # (lo que en la Genesis da negro queda negro: el fondo de las rocas de la cueva de la huida, (0, 8, 8) en el SNES,
    # comparte lugar con el cielo y salía azul marino)
    best = np.where((pr == 0) & (pg == 0) & (pb_ == 0), 21, best).astype(np.uint8)
    return bytes(best)


_FINE = None


def fine_table():
    global _FINE
    if _FINE is None:
        _FINE = cram_fine_table()
    return _FINE


def tdist(a, b):
    """distancia entre dos colores de la Genesis: con efectos de paleta (IdxCol de palfx_traj), el promedio en los
    PALFX_FRAMES cuadros (un índice negro al cargar que el cielo de la lluvia pone gris casi siempre no se junta con
    el negro fijo; un destello corto pesa poco)"""
    if isinstance(a, SkyCol) and isinstance(b, SkyCol):   # (x SKY_AMP: en la consola cada franja sale un nivel
        # del DAC aparte, kCramFine; no se juntan antes que el resto. Con el efecto de paleta -los relámpagos de la
        # lluvia-, el promedio en los cuadros, como abajo)
        ev = sorted([(f, 0, x) for f, x in a.tr] + [(f, 1, x) for f, x in b.tr]) + [(PALFX_FRAMES, 2, None)]
        ca, cb, tot, f0 = a.s, b.s, 0.0, 0
        for f, w, x in ev:
            tot += (f - f0) * snes_dist(ca, cb)
            f0 = f
            if w == 0:
                ca = x
            elif w == 1:
                cb = x
        return SKY_AMP * tot / PALFX_FRAMES
    ta, tb = getattr(a, "k", None), getattr(b, "k", None)
    ta = ta if isinstance(ta, tuple) else ()
    tb = tb if isinstance(tb, tuple) else ()
    if not ta and not tb:
        return color_dist(a, b)
    ca, cb = tuple(a), tuple(b)
    ev = sorted([(f, 0, g) for f, g in ta] + [(f, 1, g) for f, g in tb]) + [(PALFX_FRAMES, 2, None)]
    tot, f0 = 0.0, 0
    for f, w, g in ev:
        tot += (f - f0) * color_dist(ca, cb)
        f0 = f
        if w == 0:
            ca = g
        elif w == 1:
            cb = g
    return tot / PALFX_FRAMES


class SkyCol(tuple):
    """color de la Genesis de un índice del cielo de la superficie (kCramFine): en la consola sale de su color del SNES
    (con la bruma de la lluvia o el tinte), no del de la carga; dos índices del cielo comparten lugar solo si son del
    mismo color del SNES (s), y su distancia es la del SNES (tdist): las franjas de nubes, a ~8 de distancia, se juntan
    solo si no hay lugar"""
    def __new__(cls, g, s, tr=()):
        o = tuple.__new__(cls, g)
        o.s, o.tr = s, tr                         # (tr: la trayectoria del efecto de paleta, en colores del SNES)
        return o

    def __eq__(self, o):
        return type(o) is SkyCol and o.s == self.s and o.tr == self.tr

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(('cielo', self.s, self.tr))


SKY_AMP = 8


def snes_dist(a, b):
    """color_dist con los colores del SNES (BGR555) sin redondear al DAC"""
    to8 = lambda v: (v << 3) | (v >> 2)
    ra = [to8((a >> (5 * i)) & 31) for i in range(3)]
    rb = [to8((b >> (5 * i)) & 31) for i in range(3)]
    rm = (ra[0] + rb[0]) / 2
    dr, dg, db = ra[0] - rb[0], ra[1] - rb[1], ra[2] - rb[2]
    return ((2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db) ** 0.5


class LiveCol(tuple):
    """color de la Genesis de una paleta que cambia en vivo (el cuerpo del jefe en el BG2: Phantoon se desvanece y
    se pone rojo): distinto de un color igual de la sala, así no comparten lugar en la CRAM"""
    def __eq__(self, o):
        return type(o) is LiveCol and tuple.__eq__(self, o)

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(('vivo',) + tuple(self))

rom = Path(sys.argv[1]).read_bytes()
out = Path(sys.argv[2])
HDR = len(rom) % 0x8000
COLOR_MODE = "dac"
MAX_PALS = int(__import__("os").environ.get("MM_MAX_PALS", "3"))
# Colores reservados de la línea 1 (MM_BEAM_SLOTS=1: los 9-13 para el rayo de Samus, paleta 6 del SNES, como en la
# sala base de Ceres). Apagado: con la reserva casi el doble de salas tienen que juntar colores (docs/37).
BEAM_SLOTS = range(9, 14) if __import__("os").environ.get("MM_BEAM_SLOTS") else range(16, 16)


def caps_for(npal):
    return [15 if b != 1 else 15 - len(BEAM_SLOTS) for b in range(npal)]


def slot(bi, i):
    """color i (0..) de la paleta bi -> índice en la línea de la CRAM (1..15)"""
    k = i + 1
    if bi == 1 and len(BEAM_SLOTS) and k >= BEAM_SLOTS[0]:
        k += len(BEAM_SLOTS)
    return k


def r(addr, n):
    o = HDR + ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)
    return rom[o:o + n]


def w16(addr):
    return struct.unpack('<H', r(addr, 2))[0]


PALFX_FRAMES = 1200


def fx_types(fx_ptr):
    """los tipos de FX de las entradas de FX de un estado ($83, FxDef: byte 9)"""
    ts = set()
    if fx_ptr and fx_ptr != 0xFFFF:
        q = 0x830000 | fx_ptr
        for _ in range(8):
            door = w16(q)
            ts.add(r(q + 9, 1)[0])
            if door in (0, 0xFFFF):
                break
            q += 16
    return ts


def palfx_traj(area, fx_ptr):
    """los índices del SNES que cambian los objetos de efectos de paleta de un estado (la alarma de Tourian en la
    huida, el cielo del aterrizaje, el calor...): {índice: ((cuadro, color), ...)}. Como en el SNES: los bits
    palette_fx_bitset de las entradas de efectos del estado ($83, FxDef: byte 13; LoadFXHeader $89:AB82) eligen
    objetos de la lista del área (kAreaPalFxListPointers $83:AC46); cada uno corre su lista de instrucciones de $8D
    (PalFx_ProcessOne $8D:C54A) y escribe colores seguidos desde su índice. Los preinstrucciones (que dependen del
    juego) no se siguen: alcanza con saber qué índices cambian y con qué colores"""
    bits = 0
    if fx_ptr and fx_ptr != 0xFFFF:
        q = 0x830000 | fx_ptr
        for _ in range(16):
            door = w16(q)
            if door == 0xFFFF:
                break
            bits |= r(q + 13, 1)[0]
            if door == 0:
                break
            q += 16
    if not bits:
        return {}
    lst = 0x830000 | w16(0x83AC46 + 2 * area)
    out = {}
    for b_ in range(8):
        if not bits >> b_ & 1:
            continue
        pid = w16(lst + 2 * b_)
        j = w16(0x8D0000 | pid + 2)               # (PalFxDef: func, instrs)
        timer, ci, ctr = 1, 0, 0
        for f in range(PALFX_FRAMES):
            timer = (timer - 1) & 0xFFFF
            if timer:
                continue
            dead = False
            for _ in range(64):                   # instrucciones antes del cuadro
                v = w16(0x8D0000 | j)
                if not v & 0x8000:
                    break
                a = j + 2
                if v == 0xC5CF or v == 0xC595:    # Delete / Wait (sin colores): se termina
                    dead = True
                    break
                elif v == 0xC5D4:                 # SetPreInstr
                    j = a + 2
                elif v == 0xC5DD:                 # ClearPreInstr
                    j = a
                elif v == 0xC61E:                 # Goto
                    j = w16(0x8D0000 | a)
                elif v == 0xC639:                 # DecTimerGoto
                    ctr = (ctr - 1) & 0xFF
                    j = a + 2 if ctr == 0 else w16(0x8D0000 | a)
                elif v == 0xC648:                 # SetTimer (byte)
                    ctr = r(0x8D0000 | a, 1)[0]
                    j = a + 1
                elif v == 0xC655:                 # SetColorIndex
                    ci = w16(0x8D0000 | a)
                    j = a + 2
                elif v in (0xC65E, 0xC66A, 0xC673, 0xC67C, 0xF1C6):   # música, sonidos, índice del calor
                    j = a + 1
                else:
                    dead = True
                    break
            else:
                dead = True
            if dead:
                break
            timer = v
            c = ci
            while True:                           # los colores del cuadro (con saltos de índice), hasta Wait
                x = w16(0x8D0000 | j + 2)
                if not x & 0x8000:
                    out.setdefault(c >> 1 & 0xFF, []).append((f, x & 0x7FFF))
                    c += 2
                    j += 2
                    continue
                step = {0xC599: 4, 0xC5A2: 6, 0xC5AB: 8, 0xC5B4: 16, 0xC5BD: 18, 0xC5C6: 30}.get(x)
                if step:
                    c += step
                    j += 2
                    continue
                if x == 0xC595:                   # Wait: el siguiente cuadro sigue después
                    j += 4
                else:                             # Delete u otra: se termina
                    timer = 0
                break
            if timer == 0:
                break
    return {k: tuple(v) for k, v in out.items()}


def decompress(ea):
    o = HDR + ((ea >> 16) & 0x7F) * 0x8000 + (ea & 0x7FFF)
    data, p, rv = rom, o, bytearray()
    while True:
        b = data[p]; p += 1
        if b == 0xff:
            return bytes(rv)
        if (b & 0xe0) == 0xe0:
            cmd = (8 * b) & 0xe0; size = ((b & 3) << 8 | data[p]) + 1; p += 1
        else:
            cmd = b & 0xe0; size = (b & 0x1f) + 1
        if cmd & 0x80:
            x = 0xff if cmd & 0x20 else 0
            if cmd >= 0xc0:
                s = len(rv) - data[p]; p += 1
            else:
                s = data[p] | data[p + 1] << 8; p += 2
            for i in range(size):
                rv.append(rv[s + i] ^ x)
        elif cmd == 0x20:
            rv += bytes([data[p]]) * size; p += 1
        elif cmd == 0x40:
            b1, b2 = data[p], data[p + 1]; p += 2
            for i in range(size):
                rv.append(b1 if i % 2 == 0 else b2)
        elif cmd == 0x60:
            b1 = data[p]; p += 1
            for i in range(size):
                rv.append((b1 + i) & 0xff)
        else:
            rv += data[p:p + size]; p += size


def ptr24(a):
    b = r(a, 3)
    return b[0] | b[1] << 8 | b[2] << 16


# ------------------------------------------------------------------ salas y estados (como mkdata.py)
SEL_LEN = {0xE5E6: 0, 0xE5FF: 2, 0xE612: 3, 0xE629: 3, 0xE652: 2, 0xE669: 2}


def all_rooms():
    seen, todo = set(), [0xDF45, 0x91F8]
    while todo:
        ra = todo.pop()
        if ra in seen:
            continue
        seen.add(ra)
        dl = 0x8F0000 | w16(0x8F0000 | ra + 9)
        i = 0
        while True:
            d = w16(dl + 2 * i)
            if d < 0x8000:
                break
            dest = w16(0x830000 | d)
            if dest >= 0x8000 and dest not in seen:
                todo.append(dest)
            i += 1
    return sorted(seen)


def room_states(ra):
    q, sts = 0x8F0000 | ra + 11, []
    while True:
        k = w16(q)
        n = SEL_LEN[k]
        if n == 0:
            sts.append((q + 2) & 0xFFFF)
            return sts
        sts.append(w16(q + 2 + n - 2))
        q += 2 + n


def room_doors_in(rooms):
    """puertas que llevan a cada sala (para las tapas que se cierran al entrar)"""
    res = {}
    for ra in rooms:
        dl = 0x8F0000 | w16(0x8F0000 | ra + 9)
        i = 0
        while True:
            d = w16(dl + 2 * i)
            if d < 0x8000:
                break
            res.setdefault(w16(0x830000 | d), []).append(d)
            i += 1
    return res


# ------------------------------------------------------------------ tilesets ($8F:E6A2, 9 bytes cada uno)
_ts_cache = {}


def tileset(gs):
    if gs in _ts_cache:
        return _ts_cache[gs]
    a = 0x8FE6A2 + 9 * gs
    table_p, tiles_p, pal_p = ptr24(a), ptr24(a + 3), ptr24(a + 6)
    vram = bytearray(0x10000)
    # como DoorTransitionFunction ($82): el CRE se descomprime primero (7E:7000) y el tileset después (7E:2000), encima:
    # un tileset de más de 0x5000 bytes (Kraid, 26) pisa el CRE y sus tiles 640-1023 son los suyos (el cuerpo de Kraid)
    cre = decompress(0xB98000)
    vram[0x5000:0x5000 + len(cre)] = cre
    t = decompress(tiles_p)
    vram[0:len(t)] = t
    table = bytearray(0x2000)
    ct = decompress(0xB9A09D)
    table[0:len(ct)] = ct
    tt = decompress(table_p)
    table[0x800:0x800 + len(tt)] = tt[:0x1800]
    pal = decompress(pal_p)
    palw = [pal[i] | pal[i + 1] << 8 for i in range(0, min(len(pal), 256), 2)]
    palw += [0] * (128 - len(palw))
    res = {"vram": bytes(vram), "table": bytes(table), "pal": palw}
    _ts_cache[gs] = res
    return res


# ------------------------------------------------------------------ tiles animados de la sala ($87)
ANIM_ARGS = {0x80B7: ('goto', 2), 0x80BC: ('rel', 1), 0x80D4: ('cgoto', 2), 0x80DC: ('crel', 1), 0x80E3: (None, 1),
             0x80F0: (None, 1), 0x80FC: (None, 1), 0x8108: (None, 1), 0x8114: (None, 1), 0x8120: ('bgoto1', 3),
             0x8133: (None, 1), 0x813F: ('bgoto2', 4), 0x8150: (None, 2), 0x81BA: (None, 0), 0x8303: ('bgoto2', 4),
             0x8320: (None, 2), 0x832F: (None, 2), 0x833E: ('bgoto0', 2), 0x8349: (None, 2), 0x8352: (None, 2),
             0x835B: (None, 2), 0x8372: (None, 2), 0x837F: (None, 2)}


def anim_frames(h):
    """objeto de tiles animados (cabecera $87:h) -> (bytes por trozo, palabra de VRAM, [orígenes de los trozos])"""
    lst, size, dst = w16(0x870000 | h), w16(0x870000 | h + 2), w16(0x870000 | h + 4)
    srcs, seen, todo = [], set(), [lst]
    while todo:
        p = todo.pop()
        while 0x8000 <= p and p not in seen:
            seen.add(p)
            f = w16(0x870000 | p)
            if f < 0x8000:
                srcs.append(w16(0x870000 | p + 2))
                p += 4
                continue
            if f == 0x80B2:                                   # Delete
                break
            kind, n = ANIM_ARGS.get(f, ('stop', 0))
            if kind == 'stop':
                break
            j = p + 2
            if kind == 'goto':
                p = w16(0x870000 | j)
                continue
            if kind in ('rel', 'crel'):
                t = j + ((w16(0x870000 | j) & 0xFF) ^ 0x80) - 0x80
                if kind == 'rel':
                    p = t & 0xFFFF
                    continue
                todo.append(t & 0xFFFF)
            elif kind == 'cgoto':
                todo.append(w16(0x870000 | j))
            elif kind == 'bgoto0':
                todo.append(w16(0x870000 | j))
            elif kind == 'bgoto1':
                todo.append(w16(0x870000 | j + 1))
            elif kind == 'bgoto2':
                todo.append(w16(0x870000 | j + 2))
            p = j + n
    return size, dst, sorted(set(srcs))


AREA_ANIM = [[w16(0x830000 | w16(0x83AC56 + 2 * a) + 2 * i) for i in range(8)] for a in range(8)]


def room_anims(ra, area):
    """objetos de tiles animados que puede tener la sala: los de sus FX (por puerta) y los que crean los códigos"""
    hs = set()
    for st in room_states(ra):
        b = r(0x8F0000 | st, 26)
        fx = struct.unpack_from('<H', b, 6)[0]
        setup = struct.unpack_from('<H', b, 24)[0]
        if setup == 0x91D7:
            hs |= {0x854C, 0x8552, 0x8558, 0x855E}
        if fx:
            q = 0x830000 | fx
            for _ in range(64):
                door = w16(q)
                if door == 0xFFFF:
                    break
                bits = r(q + 14, 1)[0]
                for i in range(8):
                    if bits >> i & 1 and AREA_ANIM[area][i]:
                        hs.add(AREA_ANIM[area][i])
                if door == 0:
                    break
                q += 16
    if area == 3:
        hs |= {0x8275, 0x827B}                                # cintas del Wrecked Ship (códigos de puerta)
    out = {}
    for h in hs:
        size, dst, srcs = anim_frames(h)
        if dst >= 0x4000 or not srcs or not size:              # BG3 (lluvia, esporas) y sprites: no
            continue
        t0 = dst >> 4
        for src in srcs:
            data = r(0x870000 | src, size)
            for k in range(size // 32):
                out.setdefault(t0 + k, {})[(src, dst)] = data[32 * k:32 * k + 32]
    return out


# ------------------------------------------------------------------ bloques que puede dibujar cada sala
scan = PlmScan(w16)
DOOR_SETUPS = {0xC794, 0xC7B1, 0xC7BB, 0xDA8C, 0xDAB9}
STATION_ACCESS = {0xB6D3: (0xB6D7, 0xB6DB), 0xB6DF: (0xB6E3, 0xB6E7), 0xB6EB: (0xB6EF, 0xB6F3)}
_plm_cache = {}


def plm_blocks(h):
    if h not in _plm_cache:
        bl = scan.blocks_of_plm(h) if (w16(0x840000 | h) & 0xFFFF) in DOOR_SETUPS else \
            set().union(*[scan.blocks_of_draw(d) for d in scan.draws_of_list(w16(0x840000 | h + 2), set())])
        if h in GATE_SHOOTBLOCKS:
            # los pestillos de las barreras (PlmSetup_C836/C73A $84:C6E0/C73A): la lista sale del argumento de la sala
            # (kDowardGatePlmListPtrs $84:C70A, la de arriba $84:C764: el color y el lado), no de la cabecera
            for i in range(8):
                for d in scan.draws_of_list(w16(0x840000 | GATE_SHOOTBLOCKS[h] + 2 * i), set()):
                    bl |= set(scan.blocks_of_draw(d))
        _plm_cache[h] = bl | scan.blocks_of_setup(h)
    return _plm_cache[h]


GATE_SHOOTBLOCKS = {0xC836: 0xC70A, 0xC73A: 0xC764}
# al juntar colores, en todas las salas pesan los píxeles que se ven (antes solo jefes, cielo y BG2 de jefe: en el resto
# se juntaba por distancia y el café de las rocas de Norfair, lo que más se ve, terminaba en el oliva de al lado)
MM_USAGE_ALL = os.environ.get("MM_USAGE_ALL", "1") == "1"
MM_BG2_WEIGHT = os.environ.get("MM_BG2_WEIGHT", "1") == "1"
DOOR_USE = int(os.environ.get("MM_DOOR_USE", "32"))   # veces que cuenta un bloque de tapa o pestillo al juntar colores


# funciones de inicio de PLM conocidas (el decomp): una "cabecera" cuyo inicio no es una de estas no es un PLM
_FUNCS = (HERE.parent.parent / "sm" / "src" / "funcs.h").read_text()
PLM_SETUPS = {int(m.group(1), 16) & 0xFFFF for m in re.finditer(r'#define fn\w+ 0x(84[0-9A-F]{4})', _FUNCS)
              if 'PlmSetup' in m.group(0) or 'sub_84' in m.group(0) or 'nullsub' in m.group(0)}
DOOR_CLOSING = [w16(0x8FE68A + 2 * i) for i in range(8)]   # kDoorClosingPlmIds (por dirección)
# PLMs de las reacciones de los bloques (romper, disparar, bombas, granadas...): tablas del banco $94
REACTION_PLMS = set()
for base, n in ((0x949139, 64), (0x94936B, 64), (0x949EA6, 32), (0x949DA4, 32), (0x94A012, 32)):
    for i in range(n):
        h = w16(base + 2 * i)
        if 0x8000 <= h and w16(0x840000 | h) in PLM_SETUPS and 0x8000 <= w16(0x840000 | h + 2):
            REACTION_PLMS.add(h)
for base in (0x949E44, 0x949FC6):          # por área: punteros a tablas por BTS
    for a in range(8):
        tp = w16(base + 2 * a)
        if tp < 0x8000:
            continue
        for i in range(32):
            h = w16(0x940000 | tp + 2 * i)
            if 0x8000 <= h and w16(0x840000 | h) in PLM_SETUPS and 0x8000 <= w16(0x840000 | h + 2):
                REACTION_PLMS.add(h)
_reaction_blocks = None


def reaction_blocks():
    global _reaction_blocks
    if _reaction_blocks is None:
        s = set()
        for h in REACTION_PLMS:
            try:
                s |= plm_blocks(h)
            except Exception:
                pass
        _reaction_blocks = s
    return _reaction_blocks


# ------------------------------------------------------------------ conversión de un estado
def room_items(plm_ptr):
    """objetos de la sala (PlmInstr_LoadItemPlmGfx $84:8764, la primera instrucción de su lista): por cada uno, en el
    orden en que se crean (y se procesan), (ranura, tiles en $89, 8 paletas). La ranura (plm_item_gfx_index) avanza
    con cada objeto aunque ya esté tomado: lo comprueba la instrucción siguiente."""
    items = []
    q = 0x8F0000 | plm_ptr
    while w16(q):
        h = w16(q)
        il = w16(0x840000 | h + 2)
        if 0x8000 <= il and w16(0x840000 | il) == 0x8764:
            items.append((len(items) & 3, w16(0x840000 | il + 2), list(r(0x840000 | il + 4, 8))))
        q += 6
    return items


def xray_blocks(l1, bts, width, area, xray_sp, has_items):
    """los bloques (número de la tabla) que los rayos X pueden mostrar en la sala (como hdmaobj.c: Xray_GetXrayedBlock
    con la tabla $91:D2D6, los bloques de extensión, los objetos escondidos y los casos especiales del estado)"""
    out = set()

    def entry(typ, bt):
        t = 0x91D2D6
        while w16(t) != 0xFFFF:
            if w16(t) == typ:
                p = 0x910000 | w16(t + 2)
                while w16(p) != 0xFFFF:
                    if w16(p) in (0xFF00, bt):
                        return 0x910000 | w16(p + 2)
                    p += 4
                return None
            t += 4
        return None
    n = len(l1)
    for i in range(n):
        e = entry(l1[i] & 0xF000, bts[i])
        if e is None:
            continue
        f = w16(e)
        if f in (0xCEBB, 0xCE79):                 # extensión: el bloque que extiende (Xray_CombinedMove)
            x, y = i % width, i // width
            step = bts[i] - 256 if bts[i] >= 128 else bts[i]
            r48 = l1[i] & 0xF000
            vert = f == 0xCEBB
            for _ in range(64):
                if not step:
                    break
                if vert:
                    y += step
                else:
                    x += step
                if x < 0 or y < 0 or y * width + x >= n:
                    out.add(0xFF)
                    break
                pos = y * width + x
                step = bts[pos] - 256 if bts[pos] >= 128 else bts[pos]
                r48 = l1[pos] & 0xF000
                if r48 == 0xD000:
                    vert = True
                    continue
                if r48 != 0x5000:
                    break
                if step < 0:
                    vert = False
            if r48 == w16(0x91D2D6 + 4):
                p = 0x910000 | w16(0x91D2D6 + 6)
                while w16(p) != 0xFFFF:
                    if w16(p) in (0xFF00, step & 0xFF):
                        out.add(w16((0x910000 | w16(p + 2)) + 2) & 0x3FF)
                        break
                    p += 4
        elif f in (0xCF36, 0xCF62) or (f == 0xCF3E and area == 1):
            out.add(w16(e + 2) & 0x3FF)
        elif f == 0xCF4E:
            out |= {w16(e + 2) & 0x3FF, w16(e + 4) & 0x3FF}
        elif f == 0xCF6F:
            out |= {w16(e + k) & 0x3FF for k in (2, 4, 6, 8)}
    if has_items:                                 # objetos escondidos (kXrayBlockDrawingInstrs $84:839D)
        for k in range(8):
            out.add(w16(0x840000 | (w16(0x84839D + 2 * k) + 2)) & 0x3FF)
    if xray_sp:                                   # casos especiales (xray_special_casing_ptr)
        q = 0x8F0000 | xray_sp
        while r(q, 1)[0] or r(q + 1, 1)[0]:
            out.add(w16(q + 2) & 0x3FF)
            q += 4
    return out


def put_items(table, vram, items):
    """como PlmInstr_LoadItemPlmGfx: los 256 bytes de tiles a la VRAM de la ranura y los 8 tiles (con su paleta) en
    los bloques del objeto de la tabla ($84:87CD VRAM, $84:87D5 desplazamiento en la tabla, $84:87DD primer tile)"""
    table, vram = bytearray(table), bytearray(vram)
    for sl, gfx, pals in items:
        va, to, t0 = w16(0x8487CD + 2 * sl), w16(0x8487D5 + 2 * sl), w16(0x8487DD + 2 * sl)
        vram[va * 2:va * 2 + 256] = r(0x890000 | gfx, 256)
        for i in range(8):
            struct.pack_into('<H', table, to + 2 * i, (t0 + i) | pals[i] << 10)
    return bytes(table), bytes(vram)


def convert(gs, blocks, bg2=None, vram=None, anim=None, items=None, max_pals=None, usage=None, pal_over=None, nbg2=None, vis=None,
            pref_lines=None, keep_cols=None, pref_idx=None, boss_pals=frozenset(),
            own=frozenset(), fx_traj=None, sky=False, l2only=frozenset()):
    """l2only: bloques que solo usa la capa 2 propia (no el nivel): sus lugares cuentan como del BG2 (bg2m, darkm).
    bg2: las 64x32 palabras del tilemap del BG2 del SNES (fondo de biblioteca) o None; vram: la VRAM con los
    tiles que haya cargado ese fondo; items: los objetos de la sala (room_items); max_pals: líneas de la Genesis
    para la sala (sin dar: MAX_PALS; 1 en las salas de jefes que usan la línea 1, mkzobj.BOSS_LINE); usage: veces que
    aparece cada bloque en el nivel (con max_pals 1: al juntar colores pesan los píxeles que se ven, así los colores
    de bloques que la sala casi no muestra, como los de reacción de todo el juego, ceden antes que los del fondo)"""
    max_pals = max_pals or MAX_PALS
    ts = tileset(gs)
    table, pal = ts["table"], ts["pal"]
    if pal_over:                                  # colores que el jefe pone después de cargar la sala (zbg2.log)
        pal = list(pal)
        for i_, c_ in pal_over.items():
            pal[i_] = c_
    vram = vram or ts["vram"]
    if items:
        table, vram = put_items(table, vram, items)
    anim = anim or {}
    blocks = sorted(blocks)
    ent = {}
    for mt in blocks:
        ent[mt] = [struct.unpack_from('<H', table, mt * 8 + 2 * i)[0] for i in range(4)]
    tcache, gcol = {}, {}

    def px(t):
        if t not in tcache:
            tcache[t] = snes_tile(vram, t)
        return tcache[t]

    # paletas del SNES del cuerpo del jefe en el BG2 que no usa la sala: cambian en vivo (LiveCol)
    live = set()
    if bg2 and nbg2 is not None and not own:
        live = {(e >> 10) & 7 for e in bg2[nbg2:] if e & 0x3FF} - {(e >> 10) & 7 for mt in blocks for e in ent[mt]}

    fxk = {}
    for i_, tr_ in (fx_traj or {}).items():           # (la trayectoria en colores de la Genesis, sin repetidos)
        q_ = []
        for f_, x_ in tr_:
            g_ = snes_to_genesis(x_, COLOR_MODE)
            if not q_ or q_[-1][1] != g_:
                q_.append((f_, g_))
        fxk[i_] = tuple(q_)

    # el cielo de la superficie: sus índices van con kCramFine (fine_fix, md_engine.c), así que su color es el de la
    # tabla y no el más cercano. Si no, los grises de las franjas, que redondean al mismo nivel del DAC, se juntaban en
    # un lugar y fine_fix ya no los podía separar (el cielo liso, sin las franjas que se mueven)
    sky_idx = set()
    if bg2 and sky:
        for e in bg2:
            t, p = e & 0x3FF, (e >> 10) & 7
            sky_idx |= {p * 16 + int(c) for c in np.unique(px(t)) if c}

    def gc(p, c):
        k = (p, c)
        if k not in gcol:
            g = snes_to_genesis(pal[p * 16 + c], COLOR_MODE)
            if p * 16 + c in sky_idx:
                d = fine_table()[pal[p * 16 + c] & 0x7FFF]
                g = (g[0] + (d & 3) - 1, g[1] + ((d >> 2) & 3) - 1, g[2] + ((d >> 4) & 3) - 1)
            i_ = p * 16 + c
            # (fx_traj, palfx_traj: los índices que cambian los efectos de paleta del estado van con su trayectoria:
            # comparten lugar solo con otro de igual color que cambie igual; en la huida de Tourian la alarma pone
            # rojos los de la paleta 3 y no los azules de la 0 que al cargar eran del mismo color)
            # (solo si en la Genesis cambia: un efecto que no sale del nivel del DAC del color de la carga no separa)
            gcol[k] = SkyCol(g, pal[i_] & 0x7FFF, tuple((f_, x_ & 0x7FFF) for f_, x_ in (fx_traj or {}).get(i_, ()))) \
                if i_ in sky_idx and p not in live else \
                IdxCol(g, fxk[i_]) if i_ in fxk and any(g_ != g for _, g_ in fxk[i_]) \
                else LiveCol(g) if p in live else g
        return gcol[k]
    combos = {}
    extra = list(bg2 or [])
    for e in [e for mt in blocks for e in ent[mt]] + extra:
        t, p = e & 0x3FF, (e >> 10) & 7
        if p in boss_pals:                                # (BOSS_BG_LINE: van en la línea del jefe)
            continue
        if (t, p) not in combos:
            combos[(t, p)] = {gc(p, int(c)) for c in np.unique(px(t)) if c}
            for fr in anim.get(t, {}).values():               # tiles animados: los colores de todos sus cuadros
                combos[(t, p)] |= {gc(p, int(c)) for c in np.unique(snes_tile(fr, 0)) if c}
    merges = {}
    level = "subpaleta"
    bins, npal = None, min(2, max_pals)
    by_pal = {}
    for (t, p), cs in combos.items():
        by_pal.setdefault(p, set()).update(cs)
    for npal in range(min(2, max_pals), max_pals + 1):
        level = "subpaleta"
        bins = pack_palettes(list(by_pal.items()), npal, caps_for(npal))
        if bins:
            break
        level = "tile"
        bins = pack_palettes([(k, cs) for k, cs in combos.items()], npal, caps_for(npal))
        if bins:
            break
    cw = None
    if usage is not None and bins is None:                # peso de cada color: píxeles en el nivel
        cw = {}
        for mt in blocks:
            u = usage.get(mt, 0) + 1 / 64
            for e in ent[mt]:
                t, p = e & 0x3FF, (e >> 10) & 7
                if p in boss_pals:
                    continue
                a = px(t)
                for c in np.unique(a):
                    if c:
                        g = gc(p, int(c))
                        cw[g] = cw.get(g, 0) + u * int((a == c).sum())
        if bg2 and (sky or MM_BG2_WEIGHT):               # el cielo de la superficie (se ve siempre: cada celda una vez;
            # sus franjas no se juntan antes que lo que casi no se ve). Con el peso de lo que se ve: detrás de cada
            # pantalla de la sala, ~la mitad de la imagen (los bloques cuentan por sus usos; el cielo se repite)
            sk_f = max(1.0, 2.0 * sum(usage.get(mt, 0) for mt in blocks) / max(1, len(bg2)))
            # (y cualquier otro fondo de biblioteca: las rocas de Norfair, media pantalla, pesaban 0 y su café era lo
            # primero que se juntaba; sin el cuerpo del jefe, que va abajo)
            for e in (bg2 if nbg2 is None else bg2[:nbg2]):
                t, p = e & 0x3FF, (e >> 10) & 7
                if p in boss_pals:
                    continue
                a = px(t)
                for c in np.unique(a):
                    if c:
                        g = gc(p, int(c))
                        cw[g] = cw.get(g, 0) + sk_f * int((a == c).sum())
        if bg2 and nbg2 is not None:                      # y los del cuerpo del jefe (cada tile, como un bloque visto)
            for e in bg2[nbg2:]:
                t, p = e & 0x3FF, (e >> 10) & 7
                if p in boss_pals:
                    continue
                a = px(t)
                for c in np.unique(a):
                    if c:
                        g = gc(p, int(c))
                        cw[g] = cw.get(g, 0) + 4 * int((a == c).sum())
    # Kraid (own): sus líneas 6 (la pared, se funde) y 7 (el cuerpo, cambia con su vida) cambian en vivo; un color
    # solo de ellas no se junta con uno solo de la sala (si no, uno de los dos sale del color del otro)
    side = {}
    if live:                                      # (los del cuerpo no se juntan con los de la sala)
        side = {c: 1 if isinstance(c, LiveCol) else 2 for cs in combos.values() for c in cs}
    if not side and fxk:                          # (los que cambian con los efectos de paleta, IdxCol, se juntan
        # primero entre ellos: juntado con uno fijo, el lugar sigue al que cambia; en la huida del aterrizaje el negro
        # de las rocas de la cueva salía morado, con el cielo)
        side = {c: 1 if isinstance(c, IdxCol) or getattr(c, "tr", ()) else 2 for cs in combos.values() for c in cs}
    keep_set = {c for c in set().union(*combos.values()) if gen_to_rgb(c) in keep_cols} if keep_cols else set()
    if vis is not None:                           # (VIS_ROOMS: las estatuas, líneas 6-7, no se juntan con la sala)
        st_ = set().union(*[cs for (t, p), cs in combos.items() if p >= 6] or [set()])
        rm_ = set().union(*[cs for (t, p), cs in combos.items() if p < 6] or [set()])
        side = {c: 1 for c in st_ - rm_}
        side.update({c: 2 for c in rm_ - st_})
    if own and os.environ.get("MM_KRAID_SIDES"):
        live = set().union(*[cs for (t, p), cs in combos.items() if p >= 6] or [set()])
        room = set().union(*[cs for (t, p), cs in combos.items() if p < 6] or [set()])
        side = {c: 1 for c in live - room}
        side.update({c: 2 for c in room - live})
    if os.environ.get("MM_COLDBG") and own and cw is not None:
        users0 = {}
        for (t, p), cs in combos.items():
            for c in cs:
                users0.setdefault(c, set()).add(p)
        for c in sorted(users0, key=lambda c: -cw.get(c, 0)):
            print(f"   color {gen_to_rgb(c)} líneas {sorted(users0[c])} peso {int(cw.get(c, 0))}", file=sys.stderr)
    gm = None                                     # (Kraid: fusiones por grupo de líneas)
    if own and bins is None and cw is not None:
        # Kraid: una línea para el cuerpo (7: cambia con su vida) y otra para la sala y la pared (0-6); cada una se
        # reduce a sus 15 colores juntando los más cercanos dentro del grupo (el error al cuadrado por la raíz de los
        # píxeles). Juntando en toda la sala, los azules de los bloques terminaban con los rosados de la puerta.
        level = "tile+fusión"
        gm = [{}, {}]
        bins = []
        caps = caps_for(2)
        for g in range(2):
            keys = [k for k in combos if (k[1] in KRAID_BODY_LINES) == (g == 0)]
            cols = set().union(*[combos[k] for k in keys]) if keys else set()
            if len(cols) > caps[g]:
                # los caps[g] colores que representan a los demás (k-medoides: cada color va al representante más
                # cercano; error = raíz de sus píxeles x distancia al cuadrado). Sin cadenas de fusiones: juntando de
                # a pares, un azul iba a un gris, el gris a otro y todo terminaba en el verde de la pared
                cl = sorted(cols)
                wt = {c: (cw.get(c, 0) + 1) ** 0.5 for c in cl}
                dist2 = {(a_, b_): color_dist(a_, b_) ** 2 for a_ in cl for b_ in cl}

                def cost(ms):
                    return sum(wt[c] * min(dist2[(c, m)] for m in ms) for c in cl)
                med = []
                for _ in range(caps[g]):                  # construcción: el que más baja el error
                    med.append(min((c for c in cl if c not in med), key=lambda c: cost(med + [c])))
                better = True
                while better:                             # cambios de a uno mientras mejore
                    better = False
                    cur = cost(med)
                    for i_ in range(len(med)):
                        for c in cl:
                            if c in med:
                                continue
                            t_ = med[:i_] + [c] + med[i_ + 1:]
                            ct = cost(t_)
                            if ct < cur - 1e-6:
                                med, cur, better = t_, ct, True
                grp = {}
                for c in cl:
                    grp.setdefault(min(med, key=lambda m_: dist2[(c, m_)]), []).append(c)
                cols = set()
                for ms in grp.values():                   # el grupo queda con su color de más peso
                    rep = max(ms, key=lambda c: (wt[c], c))
                    cols.add(rep)
                    for c in ms:
                        if c != rep:
                            gm[g][c] = rep
            bins.append((cols, keys))
        merges = {**gm[1], **gm[0]}               # (solo para la cuenta)
    mg = (lambda p_, g_: gm[0 if p_ in KRAID_BODY_LINES else 1].get(g_, g_)) if gm else (lambda p_, g_: merges.get(g_, g_))
    while bins is None:
        level = "tile+fusión"
        allc = sorted(set().union(*[{merges.get(c, c) for c in cs} for cs in combos.values()]))
        best = None
        for i in range(len(allc)):
            for j in range(i + 1, len(allc)):
                if side.get(allc[i], 0) | side.get(allc[j], 0) == 3:
                    continue
                if allc[i] in keep_set or allc[j] in keep_set:   # (KEEP_COLORS: no se juntan)
                    continue
                dd = tdist(allc[i], allc[j])
                if cw is not None:                # (+1: entre los que no se ven, el más parecido, no el primero)
                    dd *= min(cw.get(allc[i], 0), cw.get(allc[j], 0)) + 1
                if best is None or dd < best[0]:
                    best = (dd, allc[i], allc[j])
        if best is None:                          # (solo quedan pares de los dos lados o protegidos: se permiten)
            if side:
                side = {}
            else:
                keep_set = set()
            continue
        _, a, b = best
        if cw is not None and cw.get(b, 0) > cw.get(a, 0):   # se queda el que más se ve
            a, b = b, a
        if cw is not None:
            cw[a] = cw.get(a, 0) + cw.pop(b, 0)
        if side.get(a, 0) | side.get(b, 0):       # (el que queda lleva el lado de los dos)
            side[a] = side.get(a, 0) | side.get(b, 0)
        for k, v in list(merges.items()):
            if v == b:
                merges[k] = a
        merges[b] = a
        bins = pack_palettes([(k, {merges.get(c, c) for c in cs}) for k, cs in combos.items()], npal, caps_for(npal))
    if os.environ.get("MM_COLDBG") and (own or os.environ.get("MM_ONLY")):       # depuración (MM_ONLY): colores y fusiones de la sala
        users = {}
        for (t, p), cs in combos.items():
            for c in cs:
                users.setdefault(c, set()).add(p)
        allc0 = sorted(users)
        print(f"  colores distintos {len(allc0)}, fusiones {len(merges)}, nivel {level}", file=sys.stderr)
        for p_ in range(8):
            print(f"   línea {p_}: {len([c for c in allc0 if p_ in users[c]])}", file=sys.stderr)
        for b_, a_ in merges.items():
            print(f"   {gen_to_rgb(b_)} {sorted(users.get(b_, []))} w={int((cw or {}).get(b_, 0))} -> {gen_to_rgb(a_)} "
                  f"{sorted(users.get(a_, []))}", file=sys.stderr)
    assign = {}
    for bi, (cs, keys) in enumerate(bins):
        for k in keys:
            if level == "subpaleta":
                for (t, p) in combos:
                    if p == k:
                        assign[(t, p)] = bi
            else:
                assign[k] = bi
    palettes = [sorted(cs, key=lambda g: (sum(gen_to_rgb(g)), g)) for cs, _ in bins]
    # índice del SNES de cada color: el (p, c) más usado entre los que dan ese color
    # (por píxeles vistos: celdas del nivel que usan el tile por sus píxeles de ese color, si se sabe -vis-; contando
    # solo tiles, en la sala de las estatuas de Tourian el café de las estatuas le ganaba al negro del fondo, que se
    # le juntó, y todo el fondo salía rojo oscuro)
    ncell = None
    if vis is not None:
        ncell = {}
        for mt in blocks:
            u_ = vis.get(mt, 0)
            for e in ent[mt]:
                ncell[(e & 0x3FF, (e >> 10) & 7)] = ncell.get((e & 0x3FF, (e >> 10) & 7), 0) + u_
        for e in bg2 or []:
            ncell[(e & 0x3FF, (e >> 10) & 7)] = ncell.get((e & 0x3FF, (e >> 10) & 7), 0) + 1
    uses = {}
    for (t, p), bi in assign.items():
        # (también los colores de los cuadros de un tile animado: las gemas de las estatuas de Tourian solo existen
        # en sus cuadros y salían del índice 0, negras)
        cols = set(np.unique(px(t)).tolist())
        for fr in anim.get(t, {}).values():
            cols |= set(np.unique(snes_tile(fr, 0)).tolist())
        for c in sorted(cols):
            if c:
                g = mg(p, gc(p, int(c)))
                uses.setdefault((bi, g), {}).setdefault(p * 16 + int(c), 0)
                uses[(bi, g)][p * 16 + int(c)] += 1 if ncell is None else \
                    1 + ncell.get((t, p), 0) * int((px(t) == c).sum())
    # paletas del SNES del cuerpo del jefe en el BG2 que no usa la sala (cambian en vivo)
    body_pals = set()
    if bg2 and nbg2 is not None:
        body_pals = {(e >> 10) & 7 for e in bg2[nbg2:] if e & 0x3FF} - {(e >> 10) & 7 for mt in blocks for e in ent[mt]}
    src = []
    for bi, pl in enumerate(palettes):
        row = [0] * 16
        for i, g in enumerate(pl):
            u = uses.get((bi, g), {0: 1})
            # (Kraid: la línea 6 de la pared se funde y la 7 del cuerpo cambia con su vida; un color que comparten
            # con la sala, como el de sus púas, sigue al de la sala)
            if gm:
                # Kraid: un índice de la sala con ese color exacto; si solo la pared (6) o el cuerpo (7) lo tienen y la
                # sala también usa el lugar, el más usado (la paleta 6 está en negro en la primera fase: las sombras de
                # los bloques azules salían negras)
                ex = {k_: v_ for k_, v_ in u.items() if gc(k_ >> 4, k_ & 15) == g}
                exr = {k_: v_ for k_, v_ in ex.items() if k_ < 96}
                if exr:
                    u = exr
                elif ex and not any(k_ < 96 for k_ in u):
                    u = ex
            elif own and any(k_ < 96 for k_ in u):
                u = {k_: v_ for k_, v_ in u.items() if k_ < 96}
            elif body_pals and any((k_ >> 4) not in body_pals for k_ in u):
                # cuerpo del jefe en el BG2 (Phantoon, Draygon, Crocomire): sus paletas cambian en vivo (Phantoon se
                # pone rojo al enojarse, se desvanece); un color igual de la sala sale de un índice de la sala (si no,
                # todo el fondo negro de Phantoon se ponía rojo)
                u = {k_: v_ for k_, v_ in u.items() if (k_ >> 4) not in body_pals}
            if pref_idx and any(k_ in pref_idx for k_ in u):   # (PREF_INDEX: ese índice, si el lugar lo junta)
                u = {k_: v_ for k_, v_ in u.items() if k_ in pref_idx}
            elif pref_lines and gen_to_rgb(g) != (0, 0, 0):   # (PREF_LINES: del mismo color, el de esas líneas; el
                # negro no: casi todo el negro de la sala es de la línea 5, que sigue negra)
                up = {k_: v_ for k_, v_ in u.items() if (k_ >> 4) in pref_lines and gc(k_ >> 4, k_ & 15) == g}
                if up:
                    u = up
            elif not gm:
                # (un lugar que junta colores: de los índices con el color del lugar, el que lo muestra en vivo; si no,
                # el más usado por tiles podía ser otro color: en la sala de Draygon la puerta rosada salía del gris
                # azulado de la línea 0, verde azulada)
                ux = {k_: v_ for k_, v_ in u.items() if gc(k_ >> 4, k_ & 15) == g}
                if ux:
                    u = ux
            row[slot(bi, i)] = max(u.items(), key=lambda kv: (kv[1], -kv[0]))[0]
        src.append(row)
        if os.environ.get("MM_COLDBG") and (own or os.environ.get("MM_ONLY")):
            for i, g in enumerate(pl):
                k_ = row[slot(bi, i)]
                print(f"   línea {bi} lugar {slot(bi, i)}: {gen_to_rgb(g)} <- índice {k_} (línea {k_ >> 4}, "
                      f"{gen_to_rgb(gc(k_ >> 4, k_ & 15))}) usos {dict(sorted(uses.get((bi, g), {}).items()))}", file=sys.stderr)
    tile_list, tile_index = [], {}

    def own_tile(a):                                          # tile animado: propio (no se comparte)
        tile_list.append(genesis_tile_bytes(a))
        return len(tile_list) - 1, 0, 0

    def add_tile(a):
        for v, fh, fv in ((a, 0, 0), (a[:, ::-1], 1, 0), (a[::-1, :], 0, 1), (a[::-1, ::-1], 1, 1)):
            key = genesis_tile_bytes(v)
            if key in tile_index:
                return tile_index[key], fh, fv
        key = genesis_tile_bytes(a)
        tile_index[key] = len(tile_list)
        tile_list.append(key)
        return tile_index[key], 0, 0
    add_tile(np.zeros((8, 8), np.uint8))
    gtile = {}
    braw, bidx, bcount = [], {}, {}                       # (BOSS_BG_LINE: tiles con los índices del SNES, sin juntar)

    def boss_tile(t, p):
        a = px(t)
        for v, fh, fv in ((a, 0, 0), (a[:, ::-1], 1, 0), (a[::-1, :], 0, 1), (a[::-1, ::-1], 1, 1)):
            key = genesis_tile_bytes(v)
            if key in bidx:
                return bidx[key], fh, fv
        key = genesis_tile_bytes(a)
        bidx[key] = len(tile_list)
        braw.append(len(tile_list))
        tile_list.append(key)
        return bidx[key], 0, 0

    def cell(e):
        t, p = e & 0x3FF, (e >> 10) & 7
        pri, hf, vf = (e >> 13) & 1, (e >> 14) & 1, (e >> 15) & 1
        k = (t, p)
        if k not in gtile and p in boss_pals:
            gtile[k] = (boss_tile(t, p), boss_pals[p], None)
        if k not in gtile:
            bi = assign[k]
            lut = np.zeros(16, np.uint8)
            for c in range(1, 16):
                g = mg(p, gc(p, c))
                if g in palettes[bi]:
                    lut[c] = slot(bi, palettes[bi].index(g))
            gtile[k] = ((own_tile if t in anim or t in own else add_tile)(lut[px(t)]), bi, lut)
        (gi, fh, fv), bi, _ = gtile[k]
        return (pri << 15) | (bi << 13) | ((vf ^ fv) << 12) | ((hf ^ fh) << 11) | gi
    cells = []
    for mt in blocks:
        q = ent[mt]
        for flip in range(4):                     # bit 0: flip horizontal del bloque, bit 1: vertical
            grid = [[q[0], q[1]], [q[2], q[3]]]
            if flip & 1:
                grid = [[rw[1] ^ 0x4000, rw[0] ^ 0x4000] for rw in grid]
            if flip & 2:
                grid = [[c ^ 0x8000 for c in grid[1]], [c ^ 0x8000 for c in grid[0]]]
            # orden: arriba-izq, abajo-izq, arriba-der, abajo-der (columnas)
            cells += [cell(grid[0][0]), cell(grid[1][0]), cell(grid[0][1]), cell(grid[1][1])]
    bg2c = [cell(e) for e in bg2[:nbg2]] if bg2 else None
    bg2m = 0                                      # (lugares de la CRAM que usan las celdas del BG2: el cielo, fine_fix)
    for e in (bg2[:nbg2] if bg2 else []):
        g_ = gtile.get((e & 0x3FF, (e >> 10) & 7))
        if g_ and g_[2] is not None:
            for c in np.unique(px(e & 0x3FF)):
                if c and g_[2][int(c)]:
                    bg2m |= 1 << (g_[1] * 16 + int(g_[2][int(c)]))
    bg1m = 0                                      # (lugares que usan los bloques del nivel: darkm, luciérnagas)
    for mt in blocks:
        for e in ent[mt]:
            g_ = gtile.get((e & 0x3FF, (e >> 10) & 7))
            if g_ and g_[2] is not None:
                for c in np.unique(px(e & 0x3FF)):
                    if c and g_[2][int(c)]:
                        if mt in l2only:
                            bg2m |= 1 << (g_[1] * 16 + int(g_[2][int(c)]))
                        else:
                            bg1m |= 1 << (g_[1] * 16 + int(g_[2][int(c)]))
    n_before_extra = len(tile_list)               # (nbg2: lo que sigue son los tiles que solo usa el cuerpo del jefe)
    if bg2 and nbg2 is not None:
        bg2c += [cell(e) for e in bg2[nbg2:]]
        for e in bg2[nbg2:]:                      # (píxeles del cuerpo por índice, para juntar los colores del jefe)
            t, p = e & 0x3FF, (e >> 10) & 7
            if p in boss_pals and t:
                for c in np.unique(px(t)):
                    if c:
                        bcount[p * 16 + int(c)] = bcount.get(p * 16 + int(c), 0) + 4 * int((px(t) == c).sum())
    # tiles animados: para cada trozo (origen, VRAM) los tiles de la Genesis que cambia, ya convertidos
    anims = {}
    for (t, p), ((gi, _, _), bi, lut) in gtile.items():
        if lut is None:
            continue
        for key, fr in anim.get(t, {}).items():
            anims.setdefault(key, []).append((gi, genesis_tile_bytes(lut[snes_tile(fr, 0)])))
    # tiles propios (own: la pared de Kraid, que su código sube y borra): (tile de la Genesis, sus bytes)
    owns = sorted({gtile[k][0][0] for k in gtile if k[0] in own})
    return {"own": [(gi, tile_list[gi]) for gi in owns], "n_before_extra": n_before_extra, "anims": anims, "bg2": bg2c, "tiles": b"".join(tile_list), "ntiles": len(tile_list), "src": src, "npal": len(palettes),
            "ids": blocks, "cells": cells, "bg2m": bg2m, "bg1m": bg1m, "level": level, "merges": len(merges), "boss_raw": braw, "boss_count": bcount}


def kraid_mouth_split(res, cells_b, words, mouth_f):
    """Kraid: los tiles de la Genesis que solo usa un cuadro de la boca (las palabras de mouth_f[f] que no están en
    otro lado) salen de res["tiles"]: quedan en {índice de su celda en cells_b: lugar en el cuadro} y la lista de sus
    tiles por cuadro. Las celdas de los demás tiles se renumeran (los de la boca eran los últimos)"""
    users = {}
    for c in res["cells"]:
        users.setdefault(c & 0x7FF, set()).add(-1)
    sets_ = [set(m) for m in mouth_f]
    for i, (w, c) in enumerate(zip(words, cells_b)):
        fs = {f for f, m in enumerate(sets_) if (w & 0x1FFF) in m} if i >= 4096 else set()
        if i < 4096 or not fs or 0 in fs:
            fs = {-1}
        users.setdefault(c & 0x7FF, set()).update(fs)
    nt = res["ntiles"]
    excl = {g: next(iter(u)) for g, u in users.items() if len(u) == 1 and next(iter(u)) > 0}
    assert all(g >= res["n_before_extra"] for g in excl)
    keep = [g for g in range(nt) if g not in excl]
    newi = {g: i for i, g in enumerate(keep)}
    frames = [[g for g in range(nt) if excl.get(g) == f] for f in range(len(mouth_f))]
    slot_ = {g: r for fr in frames for r, g in enumerate(fr)}
    T = res["tiles"]
    pos = {}
    for i, c in enumerate(cells_b):
        g = c & 0x7FF
        if g in excl:
            pos[i] = slot_[g]
            cells_b[i] = c & ~0x7FF
        else:
            cells_b[i] = (c & ~0x7FF) | newi[g]
    res["tiles"] = b"".join(T[g * 32:g * 32 + 32] for g in keep)
    res["ntiles"] = len(keep)
    print(f"  Kraid: la boca, {[len(f) for f in frames]} tiles propios por cuadro (lugar de {max(len(f) for f in frames)})",
          file=sys.stderr)
    return pos, [b"".join(T[g * 32:g * 32 + 32] for g in fr) for fr in frames]


# ------------------------------------------------------------------ fondo de biblioteca (LoadLibraryBackground $82:E97C)
def bg_copies_2000(bg_ptr):
    """el fondo de biblioteca copia 7E:2000 (tilemap_stuff) al BG2: el de las salas de los jefes del BG2"""
    j = bg_ptr
    if not j & 0x8000:
        return False
    for _ in range(64):
        cmd = w16(0x8F0000 | j)
        j += 2
        if cmd == 0:
            return False
        if cmd in (2, 8):
            if ptr24(0x8F0000 | j) == 0x7E2000:
                return True
            j += 7
        elif cmd == 4:
            j += 5
        elif cmd == 0xE:
            j += 9
        elif cmd not in (6, 0xA, 0xC):
            return False
    return False


def library_bg(gs, bg_ptr, ram_2000=None, full64=False):
    """VRAM (con los tiles que cargue el fondo) y las 64x32 palabras del tilemap del BG2 (VRAM $4800, BG2SC 0x49).
    ram_2000: la palabra con que el inicio del jefe llenó 7E:2000 (tilemap_stuff) antes de que el fondo la copie
    (Phantoon, Draygon, Crocomire: 0x338, un tile vacío; sin ella la copia daba el tile 0)"""
    vram = bytearray(tileset(gs)["vram"])
    ram = {0x7E: bytearray(0x10000), 0x7F: bytearray(0x10000)}
    if ram_2000 is not None:
        ram[0x7E][0x2000:0x3000] = struct.pack('<H', ram_2000) * 0x800
    fill = r(0x80A29A, 1)[0]                         # ClearBG2Tilemap: los dos bytes de cada palabra
    for a in range(0x4800 * 2, 0x5000 * 2):
        vram[a] = fill
    def src_bytes(a, n):
        bank = a >> 16
        if bank in (0x7E, 0x7F):
            o = a & 0xFFFF
            return bytes(ram[bank][o:o + n])
        return r(a, n)
    j = bg_ptr
    if j & 0x8000:
        for _ in range(64):
            cmd = w16(0x8F0000 | j)
            j += 2
            if cmd == 0:
                break
            if cmd in (2, 8):
                a = ptr24(0x8F0000 | j)
                dst = w16(0x8F0000 | j + 3)
                n = w16(0x8F0000 | j + 5) or 0x10000
                data = src_bytes(a, n)
                vram[dst * 2:dst * 2 + len(data)] = data[:0x10000 - dst * 2]
                j += 7
            elif cmd == 4:
                a = ptr24(0x8F0000 | j)
                dst = w16(0x8F0000 | j + 3)
                data = decompress(a)
                ram[0x7E][dst:dst + len(data)] = data[:0x10000 - dst]
                if dst + len(data) > 0x10000:
                    rest = data[0x10000 - dst:]
                    ram[0x7F][0:len(rest)] = rest
                j += 5
            elif cmd == 0xE:                          # depende de la puerta de entrada: se toma la primera
                j += 9
            elif cmd in (6, 0xA, 0xC):
                if cmd != 6:
                    for a in range(0x4800 * 2, 0x5000 * 2):
                        vram[a] = fill
            else:
                break
    words = []
    if full64:                                    # Kraid (BG2SC 0x43: 64x64 en $4000): las cuatro pantallas
        for y in range(64):
            for x in range(64):
                wa = 0x4000 + (0x800 if y >= 32 else 0) + (0x400 if x >= 32 else 0) + (y & 31) * 32 + (x & 31)
                words.append(vram[wa * 2] | vram[wa * 2 + 1] << 8)
        return bytes(vram), words
    for y in range(32):
        for x in range(64):
            wa = 0x4800 + (0x400 if x >= 32 else 0) + y * 32 + (x & 31)
            words.append(vram[wa * 2] | vram[wa * 2 + 1] << 8)
    return bytes(vram), words


# ------------------------------------------------------------------ cuerpos de los jefes en el BG2 (docs/59)
BOSS_BG2_LOG = Path(__file__).resolve().parents[2] / "res" / "snes_ref" / "zbg2.log"


def boss_bg2_logs():
    """{sala: (palabras del BG2 sin flips ni prioridad, {índice de palette_buffer: color})} del registro del motor
    en el PC (host/pc_stubs.c, MM_DRAWLOG: lo que cada jefe sube de tilemap_stuff y el color más brillante de cada
    índice del BG mientras tanto)"""
    out = {}
    if not BOSS_BG2_LOG.exists():
        return out
    for l in BOSS_BG2_LOG.read_text().splitlines():
        f = l.split()
        if len(f) >= 3 and f[1] == "bg2":
            out.setdefault(int(f[0], 16), (set(), {}))[0].add(int(f[2], 16) & 0x1FFF)
        elif len(f) >= 4 and f[1] == "bg2pal":
            out.setdefault(int(f[0], 16), (set(), {}))[1][int(f[2])] = int(f[3], 16)
    return {ra: (sorted(ws), {i: c for i, c in pal.items() if (i >> 4) in {(w >> 10) & 7 for w in ws}})
            for ra, (ws, pal) in out.items() if ws and ra in BOSS_BG2_ROOMS}


ZT_BASE = 448                                    # primer tile de la sala en la Genesis (md_zebes.c)
BOSS_WIN_TILE, BOSS_WIN_N = 1802, 54             # filas 5-31 de la Window (no se ven: el HUD son 4 filas; md_cone.c, docs/59)
BOSS_HI_TILE, BOSS_HI_N = 1920, 123              # VRAM 0xF000: hasta el tile 2042 (2043-2047: el gancho, md_engine.c)
# 7E:2000 cuando el fondo de biblioteca lo copia al BG2, comprobado contra el SNES: Phantoon y Draygon ya lo llenaron
# con 0x338 (tile vacío). En la de Crocomire, no (con 0x338 se veía el color de fondo de la Genesis, rojo; sin
# llenar, el tile 0 de su tileset: negro como en el SNES)
BOSS_2000_FILL = {0xCD13: 0x338, 0xDA60: 0x338, 0xA98D: 0x338, 0xDD58: 0x338}
# salas con el cuerpo en una caché (md_zebes.c): sus tiles no entran todos en la VRAM; se suben los que usa el mapa
BOSS_BG2_CACHE = {0xA98D}                        # Crocomire: 312 tiles, ~155 a la vez
# Crocomire derritiéndose (docs/59): Crocomire_Func_60 ($A4:943D) copia a 7E:4000 filas de tiles del banco $A4 (listas
# de $A4:9BC5: cabecera de 4 palabras y pares (origen, destino) hasta 0xFFFF; después la lista de la cola de VRAM) y
# Crocomire_Func_67 las sube como tiles r * 16 + c (c < 11) del BG2. Esos tiles van en la caché del cuerpo con números
# que la sala no usa (MELT_FAKE): kCrocoMelt[fase][r * 11 + c] (md_zebes.c los usa en vez de los de la VRAM)
MELT_ROWS = 7
MELT_FAKE = None


def croco_melt_phases():
    """[[origen de la fila r en $A4, ...] por fase]"""
    phases, i = [], 0
    while len(phases) < 2:
        hdr = [w16(0xA49BC5 + i + 2 * k) for k in range(4)]
        assert hdr[3] == 0xA4, "Crocomire: lista de copia sin el banco $A4"
        i += 8
        rows = []
        while w16(0xA49BC5 + i) != 0xFFFF:
            rows.append(w16(0xA49BC5 + i))
            i += 4
        i += 2
        while w16(0xA49BC5 + i) != 0xFFFF:       # (la lista de la cola de VRAM)
            i += 8
        i += 2
        phases.append(rows)
    return phases


# Kraid (A59F, docs/59): su BG2 es de 64x64 en $4000 (Kraid_Init: reg_BG2SC = 0x43) con los tiles desde 0 como el BG1
# (BG12NBA = 0x00; su cuerpo está en el tileset de la sala), lo llena el fondo de biblioteca
# (copia de 7E:4000 a $4000 y $4800) y su código lo reescribe (sus dos mitades desde 7E:2000/2800, la boca y el ojo
# desde $A7:97C8-A0C8). Sus tiles se copian a números de tile que la sala no usa (como el derretido de Crocomire) y la
# tabla del cuerpo se arma con los números del SNES: el motor no cambia
BOSS_BG2_64 = {0xA59F: 0}
# salas con el cuerpo subido sobre el fondo de biblioteca sin que el fondo copie 7E:2000: Mother Brain (su cuerpo, de
# la fase 2, va con QueueEnemyBG2TilemapTransfers al BG2 que ya tiene el fondo de tubos)
BOSS_BG2_OVER = {0xDD58}
# salas en que el índice del SNES de cada color de la Genesis sale de los píxeles vistos (convert, vis): la de las
# estatuas de Tourian (el negro del fondo y el café de las estatuas van juntos)
VIS_ROOMS = {0xA66A}
# salas en que un color de la Genesis que junta índices de varias líneas del SNES lee el de estas líneas: Mother Brain
# (DD58): en la huida los efectos de paleta ponen rojas las líneas 3 y 5 (la 3 mucho: las tuberías) y la 4 en negro;
# en la pelea los grises de la 3 y de la 5 son iguales y el lugar leía la 5 (la alarma salía casi gris)
PREF_LINES = {0xDD58: (3,)}
# colores que no se juntan con otros (Genesis, RGB de gen_to_rgb): la tapa azul de la puerta de la izquierda de Mother
# Brain (en la pelea la sala va en una línea y los azules se juntaban con los grises: la tapa salía gris)
KEEP_COLORS = {0xDD58: {(0, 52, 144), (52, 116, 255), (144, 172, 255)},
               # AD5E (Norfair): los rojos oscuros de su capa 2 (las estalactitas del fondo) se juntaban todos con el
               # negro y el fondo no se veía (con el peso por píxeles el verde de las gotas terminaba morado)
               0xAD5E: {(52, 0, 0), (87, 0, 0), (116, 0, 0), (144, 0, 0)}}
# índices del SNES que lee el lugar que los junta: Mother Brain, el fondo azulado (la línea 3: (32,40,48) sale gris
# neutro en la Genesis, (24,32,32), el 58, verde azulado oscuro: así el fondo tira a azul como en el SNES)
PREF_INDEX = {0xDD58: (58,)}
# colores del cuerpo de un jefe en el BG2 para juntar los de la sala (en vez del registro zbg2.log, que guarda el más
# brillante de cada índice en toda la pelea: en Mother Brain salían oliva y morado de los destellos del rayo y del gris
# del final). Mother Brain: MotherBrain_WriteDefaultPalette ($A9:BCCE) pone kMotherBrainsBrain_Palette ($A9:9474) en
# 7E:C082 (65-79, el cuerpo) y en 7E:C122 (145-159, el cerebro): (dirección, primer índice, cuántos)
BOSS_BG2_PAL = {0xDD58: (0xA99474, 65, 15)}
# palabras del cuerpo que el registro (zbg2.log) no vio: Mother Brain abriéndose para el rayo arco iris (tiles 0x175,
# 0x176, 0x17D, 0x17E y 0x18A-0x1B6 de la línea 4). Sin ellas esas celdas salían vacías: el cuerpo quedaba a pedazos,
# con el fondo de tubos por los huecos, desde que dispara el rayo hasta que muere
BOSS_BG2_EXTRA = {0xDD58: tuple(0x1000 | t for t in (0x175, 0x176, 0x17D, 0x17E, *range(0x18A, 0x1B7)))}
# tiles del cuerpo en 0xF000 como mucho (BOSS_HI_N): Mother Brain deja el resto para el rayo arco iris (md_rbeam.c:
# RB_FULL = 1920 + 87); los demás van con los de la sala
BOSS_HI_CAP = {0xDD58: 87}
# cuerpos de jefes en el BG2 con los colores de la línea del jefe (mkzobj.BOSS_LINE), no los de la sala: {sala: {línea
# del BG del SNES: paleta de sprites del SNES con los mismos colores}}. Mother Brain: MotherBrain_WritePalette
# ($A9:BD1D) escribe siempre lo mismo en la línea 4 del BG (el cuerpo) y en la 1 de los sprites (el cerebro, el cuello,
# las patas). Con la sala en una línea, el cuerpo tenía ~6 colores (salía marrón oscuro); así comparte los 15 del
# cerebro y la sala queda con los suyos. Sus tiles se convierten con los índices del SNES y, cuando mkzobj reparte la
# línea del jefe (BG_EXTRA: sus píxeles pesan al juntar), se pasan a sus lugares
BOSS_BG_LINE = {0xDD58: {4: 1}}
# PLMs que pone el código de un jefe con SpawnHardcodedPlm (sus bloques no salen de la lista de PLMs de la sala):
# Mother Brain dibuja en la falsa muerte el fondo de tubos en el BG1 por filas ($84:B67B-B6A7: el BG2 queda para su
# cuerpo), borra los tubos y el techo ($84:B677, B6B3-B6C7, B763/B767) y sella la pared (B673, MotherBrain_SealWall)
BOSS_CODE_PLMS = {0xDD58: (0xB673, 0xB677, 0xB67B, 0xB67F, 0xB683, 0xB687, 0xB68B, 0xB68F, 0xB693, 0xB697, 0xB69B, 0xB69F,
                           0xB6A3, 0xB6A7, 0xB6B3, 0xB6B7, 0xB6BB, 0xB6BF, 0xB6C3, 0xB6C7, 0xB763, 0xB767),
                  # Phantoon: al terminar de soltar las bolas de fuego ($A7:D4EB) redibuja la puerta de la izquierda
                  # con los bloques 1C0/1C1/1E0/1E1 ($84:B781, dibujo $84:93EF): sin ellos la puerta desaparecía
                  0xCD13: (0xB781,)}
# (plmaudit.py ya encuentra los de Mother Brain y Phantoon; quedan a mano los que no ve: B763/B767 los crea el
# Shitroid que suelta Mother Brain en DD58, que no está en la población de la sala)
_code_plms = None


def code_plms():
    """{sala: {cabeceras}}: los PLMs que puede crear el código del juego en cada sala (plmaudit.py, docs/42)"""
    global _code_plms
    if _code_plms is None:
        import plmaudit
        from plmlib import all_rooms
        rooms_ = {ra_: plmaudit.room_states(w16, ra_) for ra_ in all_rooms(w16)}
        _code_plms = plmaudit.code_plms(w16, rooms_, plmaudit.family_rooms(w16, rooms_, lambda a: w16(a) & 0xFF))
    return _code_plms


# la pared de la cueva de Kraid: los tiles 1008-1023 del BG1 los sube su código (kKraidsRoomBg $A7:A716, al hacerse
# grande; ceros al morir): en la Genesis son tiles propios que el motor llena o borra (kZebesWall, md_zebes.c)
KRAID_WALL_ROOMS = {0xA59F}                        # sala: byte de la VRAM del tile 0 de su BG2
# Kraid (convert, own): líneas del SNES que van en la línea de la Genesis del cuerpo (la 7) y no en la de la sala: la
# puerta (1) entra con el cuerpo y deja lugar a los azules de los bloques
# piezas de un jefe con una paleta de sprites igual a la de su cuerpo en el fondo (mkzobj.ROOM_SPR_LINE): {sala:
# (banco, paleta de sprites, paleta del BG, colores de referencia en la ROM)}. Kraid: sprites 7 = BG 7
# (kKraid_BgPalette7 $A7:B3D3, el paso de la vida entera: + 256). Crocomire: sprites 7 = BG 7 (el brazo, la garra, la
# bola del pecho y la lengua, palette_index 0E00; $A4:B89D, la que Crocomire_Func_31 vuelve a poner tras el destello):
# en la línea de los objetos sus rojos se juntaban con el magenta de la paleta 5 y salían magenta (auditoría A03)
# Su cuerpo en el BG2 usa la paleta 6 del BG (los mismos tonos, no iguales): con 4 elementos, cada color va al lugar de
# color más parecido de la línea del cuerpo (los colores de la línea, del tileset de la sala)
ROOM_SPR_PAL = {0xA59F: (0xA7, 7, 7, 0xA7B3D3 + 256), 0xA98D: (0xA4, 7, 6, 0xA4B89D, "near")}
KRAID_BODY_LINES = {int(x) for x in os.environ.get("MM_KRAID_BODY_LINES", "7,1").split(",")}
KRAID_MOUTH = (0xA797C8, 0xA79AC8, 0xA79DC8, 0xA7A0C8)   # 352 palabras cada uno (filas de arriba del mapa)


def bg_loads_4000(bg_ptr):
    """el fondo de biblioteca copia al mapa de $4000 (el de 64x64 de Kraid vivo)"""
    j = bg_ptr
    if not j & 0x8000:
        return False
    for _ in range(64):
        cmd = w16(0x8F0000 | j)
        j += 2
        if cmd == 0:
            return False
        if cmd in (2, 8):
            if w16(0x8F0000 | j + 3) == 0x4000:
                return True
            j += 7
        elif cmd == 4:
            j += 5
        elif cmd == 0xE:
            j += 9
        elif cmd in (6, 0xA, 0xC):
            continue
        else:
            return False
    return False


# salas con el cuerpo dibujado
# (Kraid, A59F: sus sprites por cuadro, mkzobj.STREAM_ROOMS, para que entren con su cuerpo: docs/59)
BOSS_BG2_ROOMS = {int(x, 16) for x in os.environ.get("MM_BOSS_BG2_ROOMS", "CD13,DA60,A98D,A59F,DD58").split(",") if x}


# ------------------------------------------------------------------ todo
def main():
    global BOSS_BG2
    BOSS_BG2 = boss_bg2_logs()
    for ra_, ws_ in BOSS_BG2_EXTRA.items():
        if ra_ in BOSS_BG2:
            BOSS_BG2[ra_] = (sorted(set(BOSS_BG2[ra_][0]) | set(ws_)), BOSS_BG2[ra_][1])
    for ra_, (a_, i0_, n_) in BOSS_BG2_PAL.items():   # (los colores de la pelea, no los del registro)
        if ra_ in BOSS_BG2:
            BOSS_BG2[ra_] = (BOSS_BG2[ra_][0], {**BOSS_BG2[ra_][1], **{i0_ + c: w16(a_ + 2 * c) for c in range(n_)}})
    rooms = all_rooms()
    doors_in = room_doors_in(rooms)
    th = (out / "tables.h").read_text()
    page0 = 8 + int(re.search(r'#define NT_LEVEL_PAGES (\d+)', th).group(1))
    gfx_keys, entries = {}, []
    obj_states = []
    import mkmd
    import mkzobj
    mrom = mkmd.Rom(sys.argv[1])
    zlogs = [x for x in os.environ.get("MM_ZDRAW", str(HERE.parent.parent / "res" / "snes_ref" / "zdraw.log")).split(":") if x]
    # (las claves del recorrido estático del decomp en todas las salas, mkzkeys.py: lo que el registro de dibujo no
    # alcanzó a ver; make_data.sh lo genera antes)
    zk_ = Path(sys.argv[2]) / "zkeys.log"
    if zk_.exists() and not os.environ.get("MM_ZDRAW"):
        zlogs.append(str(zk_))
    zkeys = mkzobj.read_logs(zlogs)
    if os.environ.get("MM_ONLY"):                 # depuración: una sola sala, sin escribir nada
        rooms = [int(os.environ["MM_ONLY"], 16)]
    for ra in rooms:
        hb = r(0x8F0000 | ra, 11)
        area = hb[1]
        if area > 5:
            continue
        anim = room_anims(ra, area)
        for st in room_states(ra):
            b = r(0x8F0000 | st, 26)
            obj_states.append((st, ra, struct.unpack_from('<H', b, 10)[0]))
            lvl = b[0] | b[1] << 8 | b[2] << 16
            gs = b[3]
            l2x = b[12]
            plm_ptr = struct.unpack_from('<H', b, 20)[0]
            # salas con el ojo (MorphBallEye en la población de este estado, mkzobj.has_eye): su haz usa el modo
            # sombra/luz del VDP (md_cone.c), que oscurece lo que no tenga prioridad alta en ningún plano: aquí todas
            # las celdas van con prioridad alta (y los sprites también, md_cone.c)
            eye = mkzobj.has_eye(mrom, st)
            # estados con un jefe de colores propios (mkzobj.BOSS_PALETTES, docs/51): la sala en una sola línea, la
            # línea 1 es de los objetos
            boss = mkzobj.boss_line(mrom, st, zkeys.get(ra, set())) is not None
            bg_ptr_ = struct.unpack_from('<H', b, 22)[0]
            # (el fondo va en la clave: la sala de Draygon tiene el mismo nivel en la pelea, con el fondo copiado de
            # 7E:2000, y vencido, con una pared)
            fxt = palfx_traj(area, struct.unpack_from('<H', b, 6)[0])
            key = (lvl, gs, plm_ptr, ra, eye, boss, bg_ptr_ if (l2x & 1) else None, tuple(sorted(fxt.items())))
            if key not in gfx_keys:
                d = decompress(lvl)
                size = d[0] | d[1] << 8
                n = size // 2
                l1 = struct.unpack_from('<%dH' % n, d, 2)
                blocks = {w & 0x3FF for w in l1}
                l2, bg2, vram = None, None, None
                bg_ptr = struct.unpack_from('<H', b, 22)[0]
                if not (l2x & 1) and len(d) >= 2 + size + n + size:
                    l2 = struct.unpack_from('<%dH' % n, d, 2 + size + n)
                    blocks |= {w & 0x3FF for w in l2}
                elif l2x & 1:
                    full64 = ra in BOSS_BG2_64 and ra in BOSS_BG2_ROOMS and bg_loads_4000(bg_ptr)
                    vram, bg2 = library_bg(gs, bg_ptr, BOSS_2000_FILL.get(ra) if ra in BOSS_BG2 and bg_copies_2000(bg_ptr) else None,
                                           full64=full64)
                setup = struct.unpack_from('<H', b, 24)[0]
                sky_tab = {0x91C9: 0x88AD9C, 0x91BD: 0x88AD9C, 0x91CE: 0x88ADA6}.get(setup)
                if sky_tab:                       # cielo de la superficie: el BG2 sale de los mapas de $8A por filas
                    bg2 = []                      # (RoomMainAsm_ScrollingSky $88:AFA3): 5 trozos de 32x32 celdas
                    for k in range(5):
                        a = 0x8A0000 | w16(sky_tab + 2 * k)
                        bg2 += [w16(a + 2 * i) for i in range(1024)]
                door_bl = set()                   # (tapas de puertas y pestillos: pesan al juntar colores, abajo)
                if plm_ptr:
                    q = 0x8F0000 | plm_ptr
                    while w16(q):
                        bl_ = {x & 0x3FF for x in plm_blocks(w16(q))}
                        # las estaciones de mapa, energía y misiles: el brazo que se estira hacia Samus lo dibujan los
                        # PLMs de acceso, que crea el bloque al tocarlo (BTS 0x47/0x48..., no están en la lista de la
                        # sala): mapa $84:B6D7/B6DB (bloques 0x128/0x129), energía B6E3/B6E7 y misiles B6EF/B6F3 (0xC1/0xC3)
                        for h_ in STATION_ACCESS.get(w16(q), ()):
                            blocks |= {x & 0x3FF for x in plm_blocks(h_)}
                        blocks |= bl_
                        if (w16(0x840000 | w16(q)) in DOOR_SETUPS) or w16(q) in GATE_SHOOTBLOCKS:
                            door_bl |= bl_
                        q += 6
                # PLMs que pone el código (no están en la lista de la sala): los de la sala, las puertas, los jefes y
                # los enemigos de la población (plmaudit.py, desde el decomp), más los que plmaudit no ve (a mano)
                for h in set(BOSS_CODE_PLMS.get(ra, ())) | code_plms().get(ra, set()):
                    blocks |= {x & 0x3FF for x in plm_blocks(h)}
                for h in DOOR_CLOSING:
                    if h:
                        blocks |= {x & 0x3FF for x in plm_blocks(h)}
                blocks |= {x & 0x3FF for x in reaction_blocks()}
                items = room_items(plm_ptr) if plm_ptr else []
                # rayos X (hdmaobj.c, docs/62): los bloques que pueden mostrar dentro del cono
                bts_ = d[2 + size:2 + size + n]
                # aire especial (tipo 3) con BTS >= 0x80: al estar dentro, BlockInsideReact_SpecialAir ($94:9B60) crea
                # el PLM de la tabla del área ($94:9B06, BTS & 0x7F). En Brinstar, 0x80/0x81: las plantas del suelo y
                # del techo ($84:B6CB/B6CF), que dibujan la flor cerrada con colmillos (bloques 0x180-0x187 y
                # 0x1A0-0x1A7, que no están en el mapa de la sala: en la Genesis no salían)
                for b_ in {bts_[i] & 0x7F for i in range(n) if l1[i] >> 12 == 3 and bts_[i] & 0x80}:
                    h = w16(0x940000 | (w16(0x949B06 + 2 * area) + 2 * b_))
                    if 0x8000 <= h and w16(0x840000 | h) in PLM_SETUPS and 0x8000 <= w16(0x840000 | h + 2):
                        blocks |= {x & 0x3FF for x in plm_blocks(h)}
                blocks |= xray_blocks(l1, bts_, hb[4] * 16, area, struct.unpack_from('<H', b, 16)[0], bool(items))
                usage = {}
                for w_ in list(l1) + list(l2 or []):
                    usage[w_ & 0x3FF] = usage.get(w_ & 0x3FF, 0) + 1
                # las tapas de las puertas y los pestillos los dibuja un PLM (no están en el nivel): sin esto pesaban
                # casi 0 y sus colores se juntaban con los del fondo (en el océano la puerta verde del Wrecked Ship
                # salía gris, la rosada gris azulada; en el aterrizaje igual)
                for b_ in door_bl:
                    usage[b_] = max(usage.get(b_, 0), DOOR_USE)
                # y los objetos (put_items: los 2 bloques de cada ranura), que tampoco están en el nivel: con los pesos
                # en todas las salas, sus colores (tanques de misiles y de energía) eran los primeros en juntarse
                for sl_, _, _ in items:
                    b0_ = w16(0x8487D5 + 2 * sl_) // 8
                    for b_ in (b0_, b0_ + 1):
                        usage[b_] = max(usage.get(b_, 0), DOOR_USE)
                full64 = ra in BOSS_BG2_64 and ra in BOSS_BG2_ROOMS and (l2x & 1) and bg_loads_4000(bg_ptr)
                bb = BOSS_BG2.get(ra) if (l2x & 1) and (bg_copies_2000(bg_ptr) or full64 or ra in BOSS_BG2_OVER) else None
                bb_orig = None
                if bb and full64:                 # Kraid: los tiles de su BG2 a números libres (BOSS_BG2_64)
                    cb = BOSS_BG2_64[ra]
                    # la boca y el ojo: 4 cuadros de 352 palabras; los cuadros 2-4 tienen ~70 tiles cada uno que no usa
                    # nada más. Sus palabras van al final, por cuadro: sus tiles quedan últimos y comparten un lugar
                    # de la VRAM que el motor llena con el cuadro que Kraid sube (kraid_mouth_split, md_zebes.c)
                    mouth_f = [sorted({w16(a + 2 * i) & 0x1FFF for i in range(352)}) for a in KRAID_MOUTH]
                    words_k = sorted(set(w & 0x1FFF for w in bb[0]) | set(mouth_f[0]))
                    for mf_ in mouth_f[1:]:
                        words_k += [w for w in mf_ if w not in set(words_k)]
                    mouth = [w for mf_ in mouth_f for w in mf_]
                    ts_ = tileset(gs)["table"]
                    used = set()
                    for mt in blocks:
                        used |= {struct.unpack_from('<H', ts_, mt * 8 + 2 * k)[0] & 0x3FF for k in range(4)}
                    free = [t for t in range(1023, 0, -1) if t not in used]
                    tiles_k = sorted({w & 0x3FF for w in words_k} | {w & 0x3FF for w in bg2})
                    if cb == 0:                   # (BG12NBA 0: el BG2 ya lee los tiles del BG1; copiarlos a números
                        remap = {t: t for t in tiles_k}   # "libres" pisaba tiles del cuerpo aún sin copiar)
                    else:
                        assert len(free) >= len(tiles_k), "Kraid: no hay números de tile libres para su BG2"
                        remap = {t: free[i] for i, t in enumerate(tiles_k)}
                        src_ = bytes(vram)
                        vram = bytearray(vram)
                        for t, v in remap.items():
                            vram[v * 32:v * 32 + 32] = src_[cb + t * 32:cb + t * 32 + 32]
                        vram = bytes(vram)
                    rw = lambda w: (w & ~0x3FF) | remap[w & 0x3FF]
                    # el mapa inicial (el de la biblioteca: su cuerpo) también es del cuerpo: sus tiles van con los
                    # del cuerpo (BOSS_HI_N + la Window) y el plano B de 64x64 se rearma con sus celdas
                    bb_orig = list(bg2) + words_k
                    bb = ([rw(w) for w in bg2] + [rw(w) for w in words_k], bb[1])
                    bg2 = []
                nbg2 = len(bg2) if bg2 else 0
                if bb and ra == 0xA98D:           # los tiles del derretido (MELT_FAKE), con la paleta del cuerpo
                    global MELT_FAKE
                    phases = croco_melt_phases()
                    bpal = max({(w >> 10) & 7 for w in bb[0]}, key=lambda p_: sum(1 for w in bb[0] if (w >> 10) & 7 == p_))
                    used = {w & 0x3FF for w in bb[0]} | {w & 0x3FF for w in (bg2 or [])}
                    ts_ = tileset(gs)["table"]
                    for mt in blocks:
                        used |= {struct.unpack_from('<H', ts_, mt * 8 + 2 * k)[0] & 0x3FF for k in range(4)}
                    if MELT_FAKE is None:
                        free = [t for t in range(1023, 0, -1) if t not in used]
                        MELT_FAKE = [[free.pop(0) if r_ < len(ph) else None for r_ in range(MELT_ROWS) for c_ in range(11)]
                                     for ph in phases]
                    vram = bytearray(vram)
                    extra_w = []
                    for pi, ph in enumerate(phases):
                        for r_, src_ in enumerate(ph):
                            for c_ in range(11):
                                f_ = MELT_FAKE[pi][r_ * 11 + c_]
                                assert f_ not in used, "Crocomire: número de tile del derretido en uso"
                                vram[f_ * 32:f_ * 32 + 32] = r(0xA40000 | (src_ + 32 * c_), 32)
                                extra_w.append(bpal << 10 | f_)
                    vram = bytes(vram)
                    bb = (bb[0] + extra_w, bb[1])
                own = frozenset()
                if ra in KRAID_WALL_ROOMS:        # la pared de la cueva (BG1 1008-1023): con kKraidsRoomBg, tiles propios
                    own = frozenset(range(1008, 1024))
                    vram = bytearray(vram or tileset(gs)["vram"])
                    vram[1008 * 32:1024 * 32] = r(0xA7A716, 512)
                    vram = bytes(vram)
                    # y sus colores: la paleta 6 = kKraid_Palette2 ($A7:86C7, Kraid_DrawRoomBg); en la sala empieza en
                    # negro y se funde: en la Genesis esos lugares leen palette_buffer en vivo
                    wall_pal = {96 + c: w16(0xA786C7 + 2 * c) for c in range(16)}
                    bb = (bb[0], {**bb[1], **wall_pal}) if bb else None
                    if not bb:
                        wall_over = wall_pal
                l2only = frozenset({w & 0x3FF for w in l2} - {w & 0x3FF for w in l1}) if l2 else frozenset()
                res = convert(gs, blocks, (list(bg2 or []) + bb[0]) if bb else bg2, vram, anim, items, own=own, l2only=l2only,
                              max_pals=1 if boss else None, usage=usage if (boss or bb or sky_tab or MM_USAGE_ALL) else None,
                              sky=bool(sky_tab),
                              pal_over=bb[1] if bb else (wall_over if ra in KRAID_WALL_ROOMS else None),
                              nbg2=nbg2 if bb else None, vis=usage if ra in VIS_ROOMS else None,
                              pref_lines=PREF_LINES.get(ra), keep_cols=KEEP_COLORS.get(ra),
                              pref_idx=PREF_INDEX.get(ra), fx_traj=fxt,
                              boss_pals={p_: mkzobj.BOSS_LINE for p_ in BOSS_BG_LINE.get(ra, {})} if boss else {})
                res["boss"] = None
                res["boss_split"] = res["ntiles"]
                if res["boss_raw"]:
                    sp_ = BOSS_BG_LINE[ra]
                    mkzobj.BG_EXTRA[ra] = {128 + sp_[k_ >> 4] * 16 + (k_ & 15): v_ for k_, v_ in res["boss_count"].items()}
                if bb:                            # celdas del cuerpo: tabla por (línea del SNES, tile)
                    cells_b = res["bg2"][nbg2:]
                    # los tiles que solo usa el cuerpo (los últimos), hasta BOSS_HI_N, van a la VRAM de 0xF000
                    # (BOSS_HI_TILE: libre en estas salas, sin el ojo ni cajas de mensaje): no ocupan la de los objetos
                    nt_ = res["ntiles"]
                    cache = ra in BOSS_BG2_CACHE
                    mouth_x = kraid_mouth_split(res, cells_b, bb_orig, mouth_f) if full64 else None
                    nt_ = res["ntiles"]
                    hi_n = BOSS_HI_N + (BOSS_WIN_N if full64 else 0)   # (Kraid: también las filas libres de la Window)
                    hi_n = min(hi_n, BOSS_HI_CAP.get(ra, hi_n))
                    hi = nt_ - res["n_before_extra"] if cache else min(nt_ - res["n_before_extra"], hi_n)
                    keep = nt_ - hi
                    hi_tiles = res["tiles"][keep * 32:]
                    res["tiles"] = res["tiles"][:keep * 32]
                    res["boss_split"] = keep
                    res["ntiles"] = keep
                    if cache:                     # caché: bit 15 (sin uso: la prioridad viene de la palabra) + tile k
                        cells_b = [(c_ & 0x7800) | 0x8000 | ((c_ & 0x7FF) - keep) if (c_ & 0x7FF) >= keep else c_
                                   for c_ in cells_b]
                    else:
                        def hi_cell(i):           # 0xF000 (BOSS_HI_N) y después las filas de la Window (BOSS_WIN_TILE)
                            return BOSS_HI_TILE - ZT_BASE + i if i < BOSS_HI_N else BOSS_WIN_TILE - ZT_BASE + i - BOSS_HI_N
                        cells_b = [(c_ & ~0x7FF) | hi_cell((c_ & 0x7FF) - keep)
                                   if (c_ & 0x7FF) >= keep else c_ for c_ in cells_b]
                    if mouth_x:                   # la boca: su lugar, justo después de los tiles de la sala
                        pos_, frames_ = mouth_x
                        for i_, r_ in pos_.items():
                            cells_b[i_] = (cells_b[i_] & ~0x7FF) | (keep + r_)
                        mn_ = max(len(f_) for f_ in frames_) // 32
                        res["tiles"] += bytes(32 * mn_)   # (vacío al entrar: Kraid empieza con la boca cerrada)
                        res["ntiles"] = keep + mn_
                        res["mouth"] = (ZT_BASE + keep, frames_)
                    res["bg2"] = res["bg2"][:nbg2] or None
                    if full64:                    # Kraid: el plano B (64x64) con las celdas de su mapa inicial
                        res["bg2"] = cells_b[:4096]
                    pals = sorted({(w >> 10) & 7 for w in bb[0]})
                    assert len(pals) <= 2, "jefe con más de dos líneas en el BG2"
                    slot_of = [pals.index(p_) if p_ in pals else 0 for p_ in range(8)]
                    tab = [0] * 2048
                    for w_, c_ in zip(bb_orig or bb[0], cells_b):   # (Kraid: con los números de tile del SNES)
                        # (sin los volteos ni la prioridad de la palabra: el motor los pone de la palabra que llega;
                        # las palabras del registro ya vienen sin ellos, las del mapa inicial de Kraid no)
                        c_ = (c_ ^ ((w_ >> 3) & 0x1800)) & (0xFFFF if cache else 0x7FFF)
                        tab[slot_of[(w_ >> 10) & 7] << 10 | (w_ & 0x3FF)] = c_
                    if cache and r(0x8F0000 | (ra + 5), 1)[0] == 1:
                        cache = 3                 # sala de una pantalla de alto: también las filas 36-61 del plano A
                    res["boss"] = (slot_of, tab, hi_tiles, cache)
                    if full64:                    # Kraid: los 4 cuadros de la boca ya en celdas de la Genesis (como
                        cells_m = []              # kq_frame: tabla, ZT_BASE, volteos y prioridad de la palabra)
                        for a_ in KRAID_MOUTH:
                            for i_ in range(352):
                                w_ = w16(a_ + 2 * i_)
                                c_ = tab[slot_of[(w_ >> 10) & 7] << 10 | (w_ & 0x3FF)]
                                if c_ & 0x7FF:
                                    c_ += ZT_BASE
                                c_ = (c_ ^ ((w_ >> 3) & 0x1800) | ((w_ & 0x2000) << 2)) & 0xFFFF
                                cells_m.append(c_)
                        res["mouth_cells"] = cells_m
                    if cache:
                        assert len(hi_tiles) // 32 <= 400, "caché del cuerpo: %d tiles, más de 400 (md_zebes.c, BC_K)" % (len(hi_tiles) // 32)
                if eye:
                    res["cells"] = [c | 0x8000 for c in res["cells"]]
                    if res["bg2"]:
                        res["bg2"] = [c | 0x8000 for c in res["bg2"]]
                res["eye"] = 1 if eye else 0
                res["l2"] = list(l2) if l2 else None
                res["sky"] = 1 if sky_tab else 0
                res["skym"] = res["bg2m"] if sky_tab else 0
                # salas de luciérnagas (FX 0x24, FxTypeFunc_24 $88:B07C): el SNES resta COLDATA (oscuridad por cada
                # luciérnaga muerta y el parpadeo) solo al BG2 y al fondo (LayerBlendFunc_C: CGADSUB 0xA2); en la
                # Genesis, a los lugares de la CRAM que usa el BG2 y no el nivel (md_engine.c, ff_dark)
                res["darkm"] = (res["bg2m"] & ~res["bg1m"] & 0xFFFFFFFF) if 0x24 in fx_types(struct.unpack_from('<H', b, 6)[0]) else 0
                if 0x24 in fx_types(struct.unpack_from('<H', b, 6)[0]):
                    print(f"  luciérnagas: BG2 0x{res['bg2m']:08X} nivel 0x{res['bg1m']:08X} -> 0x{res['darkm']:08X}"
                          f" (capa 2 propia: {bool(l2)})", file=sys.stderr)
                gfx_keys[key] = len(entries)
                res["key"] = key
                entries.append(res)
                print(f"sala {ra:04X} estado {st:04X}: {res['ntiles']} tiles, {res['npal']} paletas, "
                      f"{len(res['ids'])} bloques, {res['level']}, fusiones {res['merges']}", file=sys.stderr)
            gfx_keys.setdefault(("st", st), gfx_keys[key])
    # bloques convertidos de cada estado (plmaudit.py y zmiss.py los comparan con los que pueden dibujar los PLMs)
    st_room = {st_: ra_ for st_, ra_, _ in obj_states}
    (Path(sys.argv[2]) / "zblocks.log").write_text("".join(
        "%04X %04X %s\n" % (st_room.get(k[1], 0), k[1], " ".join("%03X" % x for x in entries[v]["ids"]))
        for k, v in sorted(gfx_keys.items(), key=lambda kv: str(kv[0])) if k[0] == "st"))
    if os.environ.get("MM_BLOCKS_ONLY"):          # (plmaudit.py: solo los bloques de cada estado)
        sys.exit(0)
    # ---- objetos (enemigos) de cada estado: mkzobj.py
    logs = zlogs
    if os.environ.get("MM_BGX_DUMP"):             # (depuración: BG_EXTRA para probar mkzobj solo)
        Path(os.environ["MM_BGX_DUMP"]).write_text(repr(mkzobj.BG_EXTRA))
    if os.environ.get("MM_ONLY") and not os.environ.get("MM_ONLY_OBJ"):   # (MM_ONLY_OBJ: también sus objetos)
        sys.exit(0)
    st_tiles = {k[1]: entries[v]["ntiles"] for k, v in gfx_keys.items() if k[0] == "st"}
    frozen = {"index": {}, "list": []}       # juego común de los enemigos congelados (mkzobj.frozen_entry, docs/58)
    # (mkzobj.ROOM_SPR_LINE) piezas de un jefe con la paleta de su cuerpo en el fondo: la línea de la sala que la tiene
    for st, ra, ts in obj_states:
        if ra not in ROOM_SPR_PAL or ("st", st) not in gfx_keys:
            continue
        bank, spal, bgpal, ref = ROOM_SPR_PAL[ra][:4]
        near = len(ROOM_SPR_PAL[ra]) > 4
        rows = entries[gfx_keys[("st", st)]]["src"]
        want = {bgpal * 16 + c for c in range(1, 16)}
        line = max(range(len(rows)), key=lambda L: sum(1 for i in rows[L] if i in want))
        if not any(i in want for i in rows[line]):
            continue                                  # (los estados sin el cuerpo: abajo, el de otro estado)
        refc = {bgpal * 16 + c: snes_to_genesis(w16(ref + 2 * c), COLOR_MODE) for c in range(16)}
        lut = [0] * 16
        if near:                                      # (paleta parecida: el lugar de color más cercano de la línea)
            tpal = tileset(r(0x8F0000 | st, 26)[3])["pal"]
            linec = {s_: snes_to_genesis(tpal[rows[line][s_]], COLOR_MODE) for s_ in range(1, 16)
                     if rows[line][s_] < len(tpal)}
            for c in range(1, 16):
                lut[c] = min(linec, key=lambda s_: color_dist(linec[s_], refc[bgpal * 16 + c]))
            mkzobj.ROOM_SPR_LINE[st] = (bank, spal, line, lut)
            print(f"  {st:04X}: piezas de {bank:02X} (paleta {spal}) en la línea {line}: {lut}", file=sys.stderr)
            continue
        for c in range(1, 16):
            i = bgpal * 16 + c
            sl = [s_ for s_ in range(1, 16) if rows[line][s_] == i]
            if not sl:                                # (juntado con otro: el lugar del color más parecido de la línea)
                cand = [s_ for s_ in range(1, 16) if rows[line][s_] in refc]
                sl = [min(cand, key=lambda s_: color_dist(refc[rows[line][s_]], refc[i]))] if cand else [1]
            lut[c] = sl[0]
        mkzobj.ROOM_SPR_LINE[st] = (bank, spal, line, lut)
        print(f"  {st:04X}: piezas de {bank:02X} (paleta {spal}) en la línea {line}: {lut}", file=sys.stderr)
    # (los estados de la sala sin el cuerpo, como Kraid vencido: las claves son por sala y ahí las piezas no se dibujan;
    # con el mismo reparto que el estado con el cuerpo sus tiles son los mismos y se comparten en el depósito)
    for st, ra, ts in obj_states:
        if ra in ROOM_SPR_PAL and st not in mkzobj.ROOM_SPR_LINE:
            other = [mkzobj.ROOM_SPR_LINE[o] for o, r_, _ in obj_states if r_ == ra and o in mkzobj.ROOM_SPR_LINE]
            if other:
                mkzobj.ROOM_SPR_LINE[st] = other[0]
    # (los juegos de objetos por fase, mkzobj.PHASE_SETS: el mismo estado con otras claves)
    phase_states = [(ph, ra, ts) for st, ra, ts in obj_states if st in mkzobj.PHASE_SETS
                    for ph in (mkzobj.PHASE_SETS[st][0],)]
    objs = mkzobj.build(sys.argv[1], logs, [(st, ra, ts, st_tiles.get(st & 0xFFFF, 432))
                                            for st, ra, ts in obj_states + phase_states], frozen)
    if os.environ.get("MM_ONLY"):
        sys.exit(0)
    for ei, res in enumerate(entries):            # (BOSS_BG_LINE: los tiles del cuerpo a los lugares de la línea del jefe)
        if not res.get("boss_raw"):
            continue
        ra = res["key"][3]
        sp_ = BOSS_BG_LINE[ra]
        luts = set()
        for k_, v_ in gfx_keys.items():
            if k_[0] == "st" and v_ == ei and objs.get(k_[1]) and objs[k_[1]].get("boss_line"):
                l1 = objs[k_[1]]["line1_of"]
                luts.add(tuple(l1.get(128 + sp_[4] * 16 + c, 0) if c else 0 for c in range(16)))
        assert len(luts) == 1, "BOSS_BG_LINE: sala %04X con %d repartos de la línea del jefe" % (ra, len(luts))
        lut = luts.pop()
        need = {k_ & 15 for k_ in res["boss_count"]}
        assert all(lut[c] for c in need), "BOSS_BG_LINE: un color del cuerpo sin lugar en la línea del jefe"
        keep = res["boss_split"]
        tl, hl = bytearray(res["tiles"]), bytearray(res["boss"][2]) if res["boss"] else bytearray()

        def remap(buf, o):
            for j in range(32):
                b_ = buf[o + j]
                buf[o + j] = lut[b_ >> 4] << 4 | lut[b_ & 15]
        for gi in res["boss_raw"]:
            remap(tl, gi * 32) if gi < keep else remap(hl, (gi - keep) * 32)
        res["tiles"] = bytes(tl)
        if res["boss"]:
            res["boss"] = (res["boss"][0], res["boss"][1], bytes(hl), res["boss"][3])
    obj_list, obj_of = [], {}
    for st, d in objs.items():
        if id(d) not in obj_of:
            obj_of[id(d)] = len(obj_list)
            obj_list.append(d)
    # ---- salida
    H = ['/* Generado por tools/conv/mkzebes.py desde la ROM del SNES: no editar. */',
         '#ifndef GEN_ZEBES_H', '#define GEN_ZEBES_H', '#include "nt.h"',
         'typedef struct { const uint8 *tiles; uint8 page; } ZebesPool;   /* un trozo del depósito de tiles sin comprimir */',
         'typedef struct { const uint8 *data; uint8 page, ntiles; } ZebesSeg;   /* un trozo comprimido (formato MZ, mz.py) */',
         '/* ops (nops palabras): por trozo comprimido (trozo, n) y n veces (tile desde la base, primer tile << 8 | cuántos);',
         '   trozo 0x8000, tiles sin comprimir: (0x8000, n) y n veces (tile desde la base, cuántos, índice en kZebesPool) */',
         'typedef struct { uint8 page, npal; uint16 ntiles, nmeta, nops; const uint16 *ops; const uint16 *src;',
         '                 const uint16 *ids; const uint16 *cells; const uint16 *l2; const uint16 *bg2; uint8 sky, eye, bg2h;',
         '                 uint16 nanim; const uint16 *anim; const uint16 *anim_data; uint32 skym; const uint8 *bg2z; uint8 bg2p; const uint8 *l2i; } ZebesGfx;',
         'typedef struct { const ZebesGfx *gfx; uint32 mask; } ZebesDark;',
         '/* l2i: con la capa 2 propia, un byte por fila de 16 bloques de la sala: su fila en l2 (filas sin repetir); 0: l2 entera */',
         '/* bg2z: el fondo de biblioteca comprimido (en vez de bg2, salvo los cielos): trozos MZ de 16 filas de 64 celdas, cada',
         '   uno con su largo antes (2 bytes); bg2p: la prioridad de sus celdas (0 o 1: todas iguales; 2: mezcla, Kraid) */',
         '/* kZebesDark: en las salas de luciérnagas (FX 0x24), los lugares de la CRAM (bit = línea * 16 + color) que usa solo',
         '   el BG2: se les resta COLDATA (md_engine.c, ff_dark). gfx: su entrada de kZebesGfx */',
         '/* skym: lugares de la CRAM (bit = línea * 16 + color) del cielo de la superficie: van con kCramFine (md_engine.c) */',
         'extern const uint8 kCramFine[32768];   /* por color BGR555: ajuste de cada canal (cram_fine_table, mkzebes.py) */',
         '/* anim: tiles animados, nanim x (origen en $87, VRAM del SNES, desplazamiento en anim_data, cantidad) ordenados;',
         '   anim_data: por tile (tile de la sala, 16 palabras del tile de la Genesis) */',
         '/* src: npal * 16 índices de palette_buffer; l2: capa 2 propia de la sala (bloques, como el nivel) o NULL;',
         '   bg2: fondo de biblioteca ya convertido (64x32 celdas; con bg2h, 64x64: Kraid) o NULL; con sky, el cielo de la superficie: 160 filas',
         '   de 32 celdas (la fila R, píxel R * 8 de la sala) */',
         'typedef struct { uint16 state; uint16 gfx; uint16 obj; } ZebesState;   /* obj: 0xFFFF sin objetos */',
         'typedef struct { uint8 page; uint16 ntiles, nkeys, nops; const uint16 *ops; const uint16 *src; const uint16 *keys;',
         '                 const uint16 *recs; uint16 base; uint8 stream; const uint16 *vcp; const uint16 *corpse; } ZebesObj;   /* corpse: cadáveres que se pudren (mkzobj.CORPSE, md_zebes.c) o NULL: [n, nluts, nluts x 16 colores (lugar de la línea por color del SNES), n x (tile de la Genesis, dirección de la RAM del SNES, tabla de subida, lut)]; con 0x8000 en n (salas por cuadro): n x (entrada del juego común, tile en ella, RAM, tabla, lut); base: primer tile en la VRAM (ZOBJ_BASE o justo después de la sala); stream: objetos por cuadro desde base (mkzobj.STREAM_ROOMS); vcp: copias de tiles (EnemyInstr_CopyToVram, mkzobj.vram_copy_ops) o NULL: [n, por copia: origen bajo, banco, destino, ntiles, por tile: tile y sus 16 palabras] */',
         '/* objetos: tiles desde ZOBJ_BASE; src: 30 índices de palette_buffer, colores 1-15 de la línea 3 debajo del HUD (9-13 el rayo)',
         '   y 1-15 de la línea 1 (solo con un jefe de colores propios, la sala en una línea: mkzobj.BOSS_LINE), 0xFFFF sin uso;',
         '   con colores por fase (mkzobj.COLOR_PHASES), 15 más: los de la línea 3 en la fase 2 (md_zebes.c, zobj_phase);',
         '   keys: (spritemap, paleta, tiles, desplazamiento en recs) ordenadas; recs: como los de md_data */',
         '#define ZOBJ_BASE %d' % __import__('mkzobj').ZOBJ_BASE,
         '/* congelados (docs/58): las claves de objetos con desplazamiento 0x8000 | n son el congelado n del juego común:',
         '   kZebesFrz[n] = (primer tramo en kZebesFrzRuns, tramos, tiles, desplazamiento en kZebesFrzRecs); los tramos',
         '   (índice en el depósito, cantidad) dan sus tiles en orden; los registros llevan el tile desde 0. Todo en la',
         '   página ZEBES_FRZ_PAGE */']
    C = ['/* Generado por tools/conv/mkzebes.py desde la ROM del SNES: no editar. */', '#include "zebes.h"',
         '#include "tables.h"']
    # páginas de la intro (mkintro.py: INTRO_PAGE y las de la nave, secciones .bankN de md_intro_data.c): se saltan
    idat = HERE.parent.parent / "res" / "gen" / "md" / "md_intro_data.c"
    busy = {int(x) for x in re.findall(r'section\(\\?"\.bank(\d+)', idat.read_text())} if idat.exists() else set()
    busy = busy or {19, 20}
    # la pausa (mkpause.py, md_pause_data.c): sus tiles en una página propia
    pdat = HERE.parent.parent / "res" / "gen" / "md" / "md_pause_data.c"
    pause_pages = {}
    if pdat.exists():
        pt = pdat.read_text()
        pg = re.search(r'#define PZ_PAGE __attribute__\(\(section\("\.bank(\d+)"\)\)\)', pt)
        sz = re.search(r'kPzTiles\[(\d+)\]', pt)
        if pg and sz:
            pause_pages[int(pg.group(1))] = int(sz.group(1)) + 2
    # el final (mkending.py, md_ending_data.c): sus tiles en una página propia
    edat = HERE.parent.parent / "res" / "gen" / "md" / "md_ending_data.c"
    if edat.exists():
        et = edat.read_text()
        pg = re.search(r'#define ED_PAGE_ATTR __attribute__\(\(section\("\.bank(\d+)"\)\)\)', et)
        if pg:
            tsz_ = {'uint8': 1, 'uint16': 2}
            sz = sum(tsz_[t] * int(x) + 2 for t, x in re.findall(r'ED_PAGE_ATTR static const (\w+) \w+\[(\d+)\]', et))
            # (+ 16 KB: el código del final, md_ending.c, también va en esa página: ED_CODE)
            pause_pages[int(pg.group(1))] = pause_pages.get(int(pg.group(1)), 0) + sz + 16384
    # la muerte de Samus (mkdeath.py, md_death_data.c): sus tiles y registros
    ddat = HERE.parent.parent / "res" / "gen" / "md" / "md_death_data.c"
    if ddat.exists():
        dt = ddat.read_text()
        pg = re.search(r'#define DEATH_PAGE_ATTR __attribute__\(\(section\("\.bank(\d+)"\)\)\)', dt)
        if pg:
            tsz_ = {'uint8_t': 1, 'uint16_t': 2}
            sz = sum(tsz_[t] * int(x) + 2 for t, x in re.findall(r'DEATH_PAGE_ATTR const (\w+) \w+\[(\d+)\]', dt))
            pause_pages[int(pg.group(1))] = pause_pages.get(int(pg.group(1)), 0) + sz
    # el mapa de la partida (mkfilemap.py, md_fmap_data.c): el planeta, sus sprites y (16 KB) el código de filemap.c y
    # md_filemap.c (FM_CODE)
    fdat = HERE.parent.parent / "res" / "gen" / "md" / "md_fmap_data.c"
    if fdat.exists():
        ft = fdat.read_text()
        pg = re.search(r'#define FM_ATTR __attribute__\(\(section\("\.bank(\d+)"\)\)\)', ft)
        if pg:
            tsz_ = {'uint8_t': 1, 'uint16_t': 2, 'FmImage': 16}
            sz = sum(tsz_[t] * int(x) + 2 for t, x in re.findall(r'FM_ATTR const (\w+) \w+\[(\d+)\]', ft))
            # (+ 12 KB: el código del menú de partidas, src/front/menu.c, también va ahí: md_ssf2.ld)
            pause_pages[int(pg.group(1))] = pause_pages.get(int(pg.group(1)), 0) + sz + 4096 + 12288   # (margen 4 KB: con 16 la página 23 tenía 16 KB sin usar)
    # lo que ocupa la intro en sus páginas (de las declaraciones de md_intro_data.c, con margen): el resto de esas
    # páginas también sirve para Zebes
    tsz = {'uint8': 1, 'int8': 1, 'uint16': 2, 'int16': 2, 'uint32': 4}
    busy_used = {pg: 0 for pg in busy}
    if idat.exists():
        for m in re.finditer(r'section\(\\?"\.bank(\d+)\\?"\)\)\)\s+(?:static\s+)?const\s+(\w+)\s+\w+\[(\d+)\]',
                             idat.read_text()):
            busy_used[int(m.group(1))] = busy_used.get(int(m.group(1)), 0) + tsz.get(m.group(2), 8) * int(m.group(3)) + 2
    page, used = page0, 0

    def next_page(pg):
        pg += 1
        assert pg <= int(os.environ.get("MM_LAST_PAGE", "25")), "zebes: no entra en las páginas del SSF2 (en la 25 solo lo que dejan los jefes: BOSS_RESERVE)"
        return pg
    # primer hueco: cada bloque va a la primera página donde cabe (antes, una página tras otra: lo que sobraba al
    # final de cada página se perdía)
    fill = {page0: 0}
    for pg, u in busy_used.items():
        if pg > page0:
            fill[pg] = u + 4096                     # margen (16 KB dejaba 13-20 KB sin usar en las páginas 19 y 20)
    # la última página de los niveles (mkdata.py: NT_LEVEL_LAST_USED) también sirve, con lo que dejan los niveles y
    # los tiles de la bomba de poder (md_pbomb_data.c), si van ahí
    m_ = re.search(r'#define NT_LEVEL_LAST_USED (\d+)', th)
    if m_:
        lp = page0 - 1
        u = int(m_.group(1))
        pb = HERE.parent.parent / "res" / "gen" / "md" / "md_pbomb_data.c"
        fill[lp] = u + 4096 + (busy_used.get(lp, 0) if lp in busy_used else 0)
        if pb.exists():                           # (en la última página de los niveles o, si no entra, en la siguiente)
            for m in re.finditer(r'section\("\.bank(\d+)"\)\)\)\s+(?:static\s+)?const\s+(\w+)\s+\w+\[(\d+)\]', pb.read_text()):
                pg_ = int(m.group(1))
                fill[pg_] = fill.get(pg_, 0) + tsz.get(m.group(2).replace('_t', ''), 8) * int(m.group(3)) + 2
        # (y las de antes, también solo de niveles: lo que miden en tables.c; sus huecos sirven para lo chico)
        tc_ = (HERE.parent.parent / "res" / "gen" / "engine" / "tables.c").read_text()
        for pg_ in range(8, lp):
            u_ = sum(tsz.get(m.group(1), 2) * int(m.group(2)) + 2
                     for m in re.finditer(r'NT_BANK\(%d\) const (\w+) \w+\[(\d+)\]' % pg_, tc_))
            if u_ and pg_ not in fill:
                fill[pg_] = u_ + 2048 + busy_used.get(pg_, 0)
    for pg, u in pause_pages.items():
        fill[pg] = fill.get(pg, 0) + u + 4096
    # el título va al final de la página 22 (md_ssf2.ld, .rodata_title): lo que miden sus archivos si ya se generaron
    # (make_data.sh corre make_title_data.py después) y si no 420 KB; con los enemigos de todas las áreas Zebes llega
    # a esa página
    tdat = HERE.parent.parent / "res" / "gen" / "md" / "front" / "title_data.s"
    title_sz = 420 * 1024
    if tdat.exists():
        fs_ = re.findall(r'incbin "([^"]+)"', tdat.read_text())
        if fs_ and all((tdat.parent.parent / f_).exists() for f_ in fs_):
            # (+ 16 KB: make_data.sh rehace el título después; si sus colores cambian, crece: con 4 KB la página
            # 22 se pasó por 8 KB al cambiar los oscuros, DARK_MIN de convert_rooms.py)
            title_sz = sum((tdat.parent.parent / f_).stat().st_size for f_ in fs_) + 16384
    fill[22] = fill.get(22, 0) + title_sz
    # la página de los jefes (port.py, BOSS_PAGE: su código, los niveles de sus salas y sus bancos, ~240 KB) también
    # sirve para Zebes en lo que sobra: se le reservan BOSS_RESERVE bytes (el enlazador avisa si la página se pasa)
    fill[BOSS_PAGE] = BOSS_RESERVE + sum(4096 + len(e["boss"][2]) + sum(len(f) for f in (e.get("mouth") or (0, []))[1])
                                         + (2816 if e.get("mouth_cells") else 0)
                                         for e in entries if e.get("boss"))   # (y los cuerpos, y la boca de Kraid)

    page_arrs = {}                                # (arreglos ya puestos en cada página: los iguales van una vez, abajo)

    def need_on(pg, need, arrs):
        have = page_arrs.get(pg, set())
        return need - sum(arr_bytes(a) for a in arrs if a in have)

    def place(need, arrs=()):
        for pg in sorted(fill):
            n_ = need_on(pg, need, arrs)
            if fill[pg] + n_ <= 0x80000 - PAGE_MARGIN:   # margen: la cuenta no incluye alineaciones
                fill[pg] += n_
                page_arrs.setdefault(pg, set()).update(arrs)
                return pg
        pg = page0
        while pg in fill:
            pg = next_page(pg)
        fill[pg] = need
        page_arrs.setdefault(pg, set()).update(arrs)
        return pg
    # tiles en un depósito común (docs/48): cada tile distinto una sola vez, en trozos de POOL_CHUNK tiles repartidos
    # en las páginas; cada sala y cada juego de objetos guarda sus tramos (índice en el depósito, cantidad) y la
    # Genesis los copia a la VRAM en el mismo orden de siempre (md_zebes.c, zebes_dma_runs): la VRAM queda igual
    pool_idx, pool = {}, []

    def to_runs(tiles):
        runs = []
        for k in range(len(tiles) // 32):
            t = tiles[k * 32:k * 32 + 32]
            if t not in pool_idx:
                pool_idx[t] = len(pool)
                pool.append(t)
            j = pool_idx[t]
            if runs and runs[-1][0] + runs[-1][1] == j and runs[-1][1] < 0xFFFF:
                runs[-1][1] += 1
            else:
                runs.append([j, 1])
        return [v for r in runs for v in r]
    for e in entries:
        e["runs"] = to_runs(bytes(e["tiles"]))
    for d in obj_list:
        d["runs"] = to_runs(bytes(d["tiles"]))
    frz_idx, frz_runs, frz_recs = [], [], []
    for tb, rw in frozen["list"]:
        rr = to_runs(tb)
        frz_idx += [len(frz_runs) // 2, len(rr) // 2, len(tb) // 32, len(frz_recs)]
        frz_runs += rr
        frz_recs += rw
    assert len(frz_runs) < 0x10000 and len(frz_recs) < 0x10000, "zebes: el juego de los congelados pasa de 64 K palabras"
    for e in entries + obj_list:                   # comprobación: los tramos rehacen los tiles de siempre
        rr = e["runs"]
        assert b"".join(pool[j + k] for j, n in zip(rr[0::2], rr[1::2]) for k in range(n)) == bytes(e["tiles"])
    # (los índices de este depósito no llegan a la ROM: lo que se emite son los trozos comprimidos y el depósito de los
    # congelados, sin comprimir, que se comprueba más abajo)
    if os.environ.get("MM_DUMP_POOL"):              # (depuración: el depósito y los tramos, para medir la compresión)
        import pickle
        pickle.dump({"pool": pool, "rooms": [(e.get("key"), e["runs"]) for e in entries], "objs": [d["runs"] for d in obj_list],
                     "frz": frz_runs}, open(os.environ["MM_DUMP_POOL"], "wb"))
    # ---- compresión de los tiles (docs/48, formato MZ: mz.py, mzpack.c). Se descomprimen al cargar la sala (en la
    # transición de la puerta y al volver de la pausa: md_zebes.c, zebes_load_ops), en trozos de hasta 64 tiles (2 KB:
    # el búfer es md_scratch). Los tiles de los congelados (Kraid, Draygon...) los lee el juego mientras corre: quedan
    # sin comprimir en el depósito (kZebesPool). De los demás, los que usa una sola sala (todos sus estados) o un solo
    # juego de objetos van en los trozos propios de esa sala (64 tiles); los que usan varias, ordenados por quiénes
    # los usan, en trozos de 16 (decodificar uno entero para pocos tiles cuesta menos). Cada carga es una lista de
    # operaciones (trozo, primer tile, cuántos, tile de la VRAM desde la base), ordenadas por trozo: cada trozo se
    # descomprime una vez. Trozo 0x8000: tiles sin comprimir del depósito (primer tile = índice en kZebesPool).
    import mz

    def tile_list(r):
        return [j + k for j, n in zip(r[0::2], r[1::2]) for k in range(n)]
    hot_l, hot_new = [], {}
    for t in tile_list(frz_runs):
        if t not in hot_new:
            hot_new[t] = len(hot_l)
            hot_l.append(t)
    frz_runs2 = []
    for q in range(0, len(frz_idx), 4):                       # los tramos de cada congelado, con los índices nuevos
        r0, nr = frz_idx[q], frz_idx[q + 1]
        rr = []
        tl = tile_list(frz_runs[2 * r0:2 * (r0 + nr)])
        if len(tl) >= FRZ_CONTIG_MIN and nr > 4:
            # los grandes, seguidos (una copia propia, sin compartir): se suben en el vblank con uno o dos DMA. Repartidos
            # en tramos (la bebé de Mother Brain: 103 tiles en 20) no entraban en el vblank y se veían a medio subir
            j0 = len(hot_l)
            hot_l.extend(tl)
            frz_idx[q], frz_idx[q + 1] = len(frz_runs2) // 2, 1
            frz_runs2 += [j0, len(tl)]
            continue
        for t in tl:
            j = hot_new[t]
            if rr and rr[-2] + rr[-1] == j and rr[-1] < 0xFFFF:
                rr[-1] += 1
            else:
                rr += [j, 1]
        frz_idx[q], frz_idx[q + 1] = len(frz_runs2) // 2, len(rr) // 2
        frz_runs2 += rr
    frz_runs = frz_runs2
    loads = [(("r", e["key"][3]), tile_list(e["runs"])) for e in entries] + \
            [(("o", i), tile_list(d["runs"])) for i, d in enumerate(obj_list)]
    users = {}
    for g, tl_ in loads:
        for t in tl_:
            if t not in hot_new:
                users.setdefault(t, set()).add(g)
    own, shared = {}, []
    for g, tl_ in loads:
        for t in tl_:
            if t in users and len(users[t]) == 1 and t not in own.setdefault(g, {}):
                own[g][t] = len(own[g])
    shared = sorted((t for t in users if len(users[t]) > 1), key=lambda t: (sorted(users[t]), t))
    segs = []
    for g in own:
        ol = list(own[g])
        segs += [ol[i:i + 64] for i in range(0, len(ol), 64)]
    segs += [shared[i:i + 16] for i in range(0, len(shared), 16)]
    assert len(segs) < 0x8000, "zebes: demasiados trozos comprimidos"
    seg_of = {t: (si, k) for si, sg in enumerate(segs) for k, t in enumerate(sg)}

    def load_ops(tl_):
        ops = []
        for dst, t in enumerate(tl_):
            sk = (0x8000, hot_new[t]) if t in hot_new else seg_of[t]
            if ops and ops[-1][0] == sk[0] and ops[-1][1] + ops[-1][2] == sk[1] and ops[-1][3] + ops[-1][2] == dst:
                ops[-1][2] += 1
            else:
                ops.append([sk[0], sk[1], 1, dst])
        ops.sort(key=lambda o: (o[0], o[1]))
        # por trozo: (trozo, n) y n operaciones (tile desde la base, primer tile << 8 | cuántos); sin comprimir
        # (0x8000): (tile desde la base, cuántos, índice en el depósito)
        out, q = [], 0
        while q < len(ops):
            r = q
            while r < len(ops) and ops[r][0] == ops[q][0]:
                r += 1
            out += [ops[q][0], r - q]
            for o in ops[q:r]:
                out += [o[3], o[2], o[1]] if o[0] == 0x8000 else [o[3], o[1] << 8 | o[2]]
            q = r
        return out
    for e in entries:
        e["ops"] = load_ops(tile_list(e["runs"]))
    for d in obj_list:
        d["ops"] = load_ops(tile_list(d["runs"]))
    seg_raw = [b"".join(pool[t] for t in sg) for sg in segs]
    seg_mz = mz.pack_many(seg_raw)
    for e in entries + obj_list:                   # comprobación: las operaciones rehacen los tiles de siempre
        got = [None] * (len(e["tiles"]) // 32)
        o, q = e["ops"], 0
        while q < len(o):
            sg, n = o[q], o[q + 1]
            q += 2
            for _ in range(n):
                if sg == 0x8000:
                    dst, cnt, fr = o[q], o[q + 1], o[q + 2]
                    q += 3
                    for k in range(cnt):
                        got[dst + k] = pool[hot_l[fr + k]]
                else:
                    dst, fr, cnt = o[q], o[q + 1] >> 8, o[q + 1] & 0xFF
                    q += 2
                    for k in range(cnt):
                        got[dst + k] = seg_raw[sg][32 * (fr + k):32 * (fr + k + 1)]
        assert b"".join(got) == bytes(e["tiles"]), "zebes: las operaciones de carga no rehacen los tiles"
    print(f"zebes: comprimidos {len(segs)} trozos, {sum(map(len, seg_raw)) // 1024} KB -> {sum(map(len, seg_mz)) // 1024} KB "
          f"(propios {sum(len(v) for v in own.values())} tiles, compartidos {len(shared)}); sin comprimir {len(hot_l)} tiles",
          file=sys.stderr)
    pool = [pool[t] for t in hot_l]
    assert len(pool) <= 0xFFFF, "zebes: el depósito sin comprimir pasa de 65535 tiles"
    nchunks = (len(pool) + POOL_CHUNK - 1) // POOL_CHUNK
    print(f"zebes: tiles {sum(len(e['tiles']) for e in entries + obj_list) // 32} -> depósito sin comprimir {len(pool)} "
          f"({nchunks} trozos), operaciones {sum(len(e['ops']) for e in entries + obj_list) * 2 // 1024} KB", file=sys.stderr)
    # mapas del fondo de biblioteca (BG2) comprimidos (docs/48): se suben enteros a la VRAM al cargar la sala (trozos MZ
    # de 16 filas, 2 KB, en md_scratch); los rayos X releen el plano B, con la prioridad de todo el mapa (bg2p). Los
    # cielos se leen al jugar (por fila): quedan sin comprimir
    zb = [(i, e) for i, e in enumerate(entries) if e["bg2"] and not e["sky"]]
    zb_raw = [struct.pack('>1024H', *e["bg2"][q * 1024:(q + 1) * 1024]) for _, e in zb for q in range(len(e["bg2"]) // 1024)]
    zb_mz = mz.pack_many(zb_raw)
    k = 0
    for i, e in zb:
        nq = len(e["bg2"]) // 1024
        assert len(e["bg2"]) % 1024 == 0
        e["bg2z"] = b"".join(struct.pack('>H', len(c)) + c for c in zb_mz[k:k + nq])
        k += nq
        hi = sum(1 for x in e["bg2"] if x & 0x8000)
        e["bg2p"] = 1 if hi == len(e["bg2"]) else 0 if hi == 0 else 2   # (2: mezcla, solo Kraid: sin rayos X en el BG2)
        e["bg2h"] = 1 if len(e["bg2"]) == 4096 else 0
    print(f"zebes: fondos de biblioteca {len(zb)}: {sum(len(c) for c in zb_raw) // 1024} KB -> "
          f"{sum(len(e['bg2z']) for _, e in zb) // 1024} KB", file=sys.stderr)
    for _, e in zb:
        e["bg2"] = None
    # capa 2 propia (docs/48): por sala, cada fila de 16 bloques una sola vez (l2) y un byte por fila de la sala (l2i)
    l2_a = l2_b = 0
    for e in entries:
        if not e["l2"]:
            continue
        w = e["l2"]
        assert len(w) % 16 == 0
        rows, ix = {}, []
        for q in range(0, len(w), 16):
            ix.append(rows.setdefault(tuple(w[q:q + 16]), len(rows)))
        l2_a += 2 * len(w)
        if len(rows) <= 256:
            e["l2"] = [x for r in sorted(rows, key=rows.get) for x in r]
            e["l2i"] = bytes(ix)
            assert all(e["l2"][16 * ix[q // 16] + (q & 15)] == w[q] for q in range(len(w)))
        l2_b += 2 * len(e["l2"]) + len(e.get("l2i") or b"")
    print(f"zebes: capa 2 propia {l2_a // 1024} KB -> {l2_b // 1024} KB (filas de 16 bloques sin repetir)", file=sys.stderr)
    # celdas (docs/48): de cada bloque solo la variante sin volteo; las otras tres son la misma con las columnas o las
    # filas cambiadas y los bits de volteo de la Genesis (md_zebes.c, cell_of): un cuarto del espacio
    for e in entries:
        c_ = e["cells"]
        base_ = []
        for b_ in range(0, len(c_), 16):
            q = c_[b_:b_ + 4]
            h_ = [q[2] ^ 0x800, q[3] ^ 0x800, q[0] ^ 0x800, q[1] ^ 0x800]
            v_ = lambda r: [r[1] ^ 0x1000, r[0] ^ 0x1000, r[3] ^ 0x1000, r[2] ^ 0x1000]
            assert c_[b_:b_ + 16] == q + h_ + v_(q) + v_(h_), "zebes: una variante de bloque no es un volteo"
            base_ += q
        e["cells"] = base_
    # los más grandes primero (primer hueco decreciente): las páginas quedan más llenas
    g_need = [2 * len(e["ops"]) + 32 * e["npal"] + 2 * len(e["ids"]) + 2 * len(e["cells"]) + 64 +
              sum(8 + 34 * len(v) for v in e["anims"].values()) +
              2 * len(e["l2"] or []) + len(e.get("l2i") or b"") + 2 * len(e["bg2"] or []) + len(e.get("bg2z") or b"") for e in entries]
    def vcp_words(d):
        if not d.get("patches"):
            return []
        w = [len(d["patches"])]
        for src, dst, tl in d["patches"]:
            w += [src & 0xFFFF, src >> 16, dst, len(tl)]
            for t, b in tl:
                w += [t] + [b[j] << 8 | b[j + 1] for j in range(0, 32, 2)]
        return w
    # registros de los objetos (docs/48): muchos juegos repiten los mismos (el mismo enemigo con los mismos tiles). Los
    # juegos, en orden, se juntan en grupos con un depósito común (kZR, hasta REC_POOL_MAX palabras: la clave guarda
    # el desplazamiento con 15 bits, 0x8000 es FROZEN_REF) donde cada registro va una vez; el grupo va en una página
    # con sus juegos (zo->recs apunta al depósito). Los registros sin clave (salas por cuadro) no se guardan
    REC_POOL_MAX = 0x7F00
    rgroups, gcur = [], None
    rec_a = sum(len(d["recs"]) for d in obj_list)
    for oi, d in enumerate(obj_list):
        r_ = d["recs"]
        offs = sorted({k[3] for k in d["keys"] if k[3] < 0x8000})
        blocks = {o: tuple(r_[o:o + 5 + 4 * r_[o]]) for o in offs}
        # (el depósito que más registros ya tiene de este juego y donde entra; si ninguno, uno nuevo)
        ub = set(blocks.values())
        gcur, best = None, None
        for g in rgroups:
            nw = sum(len(b) for b in ub if b not in g["idx"])
            if len(g["pool"]) + nw <= REC_POOL_MAX and (best is None or nw < best):
                gcur, best = g, nw
        if gcur is None:
            gcur = {"pool": [], "idx": {}, "sets": []}
            rgroups.append(gcur)
        for o, b in blocks.items():
            if b not in gcur["idx"]:
                gcur["idx"][b] = len(gcur["pool"])
                gcur["pool"] += list(b)
        d["keys"] = [tuple(k[:3]) + ((gcur["idx"][blocks[k[3]]],) if k[3] < 0x8000 else (k[3],)) for k in d["keys"]]
        d["rgroup"] = rgroups.index(gcur)
        gcur["sets"].append(oi)
    assert all(len(g["pool"]) < 0x8000 for g in rgroups)
    print(f"zebes: registros de los objetos {2 * rec_a // 1024} KB -> {sum(2 * len(g['pool']) for g in rgroups) // 1024} KB "
          f"({len(rgroups)} depósitos compartidos)", file=sys.stderr)
    o_need = [2 * len(d["ops"]) + 2 * len(d["src"]) + 8 * len(d["keys"]) + 2 * len(vcp_words(d)) for d in obj_list]
    # (cada grupo, una sola pieza: su depósito y sus juegos en la misma página)
    def o_arrays(d):                              # (exactos: lo que se emite, abajo)
        a = [("H", tuple(d["ops"])), ("H", tuple(d["src"])), ("H", tuple(v for k in d["keys"] for v in k))]
        if vcp_words(d):
            a.append(("H", tuple(vcp_words(d))))
        return a

    def arr_bytes(a):
        return (2 * len(a[1]) if a[0] == "H" else (len(a[1]) + 1) & ~1) + 2   # (+2: alineación)
    o_need_g = []
    for g in rgroups:                             # (lo repetido entre los juegos del grupo va una vez: ver abajo)
        u_ = {("H", tuple(g["pool"]))} | {a_ for oi in g["sets"] for a_ in o_arrays(obj_list[oi])}
        o_need_g.append(sum(arr_bytes(a_) for a_ in u_))
    p_need = [32 * len(pool[c * POOL_CHUNK:(c + 1) * POOL_CHUNK]) for c in range(nchunks)]
    f_need = [2 * (len(frz_idx) + len(frz_runs) + len(frz_recs)) + 6 * len(segs) + 64]
    # cinemáticas de Ceres (mkm7.py, mkgetaway.py: corren antes): se usan una vez por partida, van en páginas y no en
    # la parte fija (docs/48). La Genesis pone la página de cada bloque antes de leerlo (md_cine.h)
    cine_dir = HERE.parent.parent / "res" / "gen" / "md"
    cine = [s_ for s_ in CINE_BLOBS if (cine_dir / "bins" / f"{s_}.bin").exists()]
    assert len(cine) == len(CINE_BLOBS), "zebes: faltan los bloques de las cinemáticas (correr mkm7.py y mkgetaway.py antes)"
    c_need = [(cine_dir / "bins" / f"{s_}.bin").stat().st_size + 16 for s_ in cine]
    s_need = [len(c_) + 2 for c_ in seg_mz]
    pages, obj_pages, pool_pages, cine_pages, frz_pages = [0] * len(entries), [0] * len(obj_list), [0] * nchunks, [0] * len(cine), [0]
    seg_pages = [0] * len(segs)
    rg_pages = [0] * len(rgroups)
    # (los gráficos de sala con las mismas celdas, en la misma página: lo repetido se guarda una vez, ver abajo)
    cl_of, clusters = {}, []
    for i, e in enumerate(entries):
        k_ = tuple(e["cells"])
        if k_ not in cl_of:
            cl_of[k_] = len(clusters)
            clusters.append([])
        clusters[cl_of[k_]].append(i)

    def g_arrays(e):                              # (exactos: lo que se emite, abajo)
        a = [("H", tuple(e["ops"])), ("H", tuple(x for row in e["src"] for x in row)), ("H", tuple(e["ids"])),
             ("H", tuple(e["cells"]))]
        if e["l2"]:
            a.append(("H", tuple(e["l2"])))
        if e.get("l2i"):
            a.append(("B", tuple(e["l2i"])))
        if e["anims"]:
            idx, data = [], []
            for key in sorted(e["anims"]):
                lst = e["anims"][key]
                idx += [key[0], key[1], len(data), len(lst)]
                for gi, tb in lst:
                    data.append(gi)
                    data += list(struct.unpack('>16H', tb))
            a += [("H", tuple(idx)), ("H", tuple(data))]
        if e["bg2"]:
            a.append(("H", tuple(e["bg2"])))
        if e.get("bg2z"):
            a.append(("B", tuple(e["bg2z"])))
        return a
    cl_need = [sum(arr_bytes(a_) for a_ in {a_ for i in mem for a_ in g_arrays(entries[i])}) for mem in clusters]
    cl_pages = [0] * len(clusters)
    placed = []
    cl_arrs = [set(a_ for i in mem for a_ in g_arrays(entries[i])) for mem in clusters]
    rg_arrs = [set(a_ for oi in g["sets"] for a_ in o_arrays(obj_list[oi]) if a_[1]) for g in rgroups]
    for n_, kind, i in sorted([(n, 0, i) for i, n in enumerate(cl_need)] + [(n, 1, i) for i, n in enumerate(o_need_g)] +
                              [(n, 2, i) for i, n in enumerate(p_need)] + [(n, 3, i) for i, n in enumerate(c_need)] +
                              [(f_need[0], 4, 0)] + [(n, 5, i) for i, n in enumerate(s_need)], reverse=True):
        a_ = cl_arrs[i] if kind == 0 else rg_arrs[i] if kind == 1 else ()
        (cl_pages, rg_pages, pool_pages, cine_pages, frz_pages, seg_pages)[kind][i] = place(n_, a_)
        placed.append([kind, i, n_, a_])
    # (una página menos si se puede: las piezas de la página de Zebes menos llena a los huecos de las demás, la más
    # justa primero; si entran todas, queda vacía y el sonido la usa: la ROM termina antes, docs/48)
    arrs_ = (cl_pages, rg_pages, pool_pages, cine_pages, frz_pages, seg_pages)
    fixed_pg = set(busy_used) | set(range(7, page0)) | {22, BOSS_PAGE} | set(pause_pages)
    while True:
        own = {}
        for kind, i, n_, a_ in placed:
            own.setdefault(arrs_[kind][i], []).append((kind, i, n_, a_))
        cand = sorted((sum(x[2] for x in v), pg) for pg, v in own.items() if pg not in fixed_pg)
        if not cand:
            break
        _, pv = cand[0]
        trial, moves = dict(fill), []
        del trial[pv]
        for kind, i, n_, a_ in sorted(own[pv], key=lambda x: -x[2]):
            fits = [(0x80000 - PAGE_MARGIN - trial[pg] - need_on(pg, n_, a_), pg) for pg in trial
                    if trial[pg] + need_on(pg, n_, a_) <= 0x80000 - PAGE_MARGIN]
            if not fits:
                moves = None
                break
            _, pg = min(fits)
            trial[pg] += need_on(pg, n_, a_)
            page_arrs.setdefault(pg, set()).update(a_)
            moves.append((kind, i, pg))
        if moves is None:
            print(f"zebes: la página {pv} ({sum(x[2] for x in own[pv]) // 1024} KB en {len(own[pv])} piezas) no se puede "
                  f"vaciar: {kind}/{i} de {n_ // 1024} KB no entra; huecos "
                  f"{sorted(((0x80000 - PAGE_MARGIN - v) // 1024 for v in trial.values()), reverse=True)[:8]}", file=sys.stderr)
            break
        for kind, i, pg in moves:
            arrs_[kind][i] = pg
        fill = trial
        print(f"zebes: página {pv} vaciada (sus piezas a los huecos de las demás)", file=sys.stderr)
    for ci, mem in enumerate(clusters):
        for i in mem:
            pages[i] = cl_pages[ci]
    for gi, g in enumerate(rgroups):
        for oi in g["sets"]:
            obj_pages[oi] = rg_pages[gi]
    frz_page = frz_pages[0]
    cs = ["/* Generado por tools/conv/mkzebes.py: bloques de las cinemáticas de Ceres en páginas del SSF2 (md_cine.h) */"]
    ch = ["/* Generado por tools/conv/mkzebes.py: página del SSF2 de cada bloque de las cinemáticas */",
          "#ifndef MD_CINE_H", "#define MD_CINE_H"]
    for s_, pg in zip(cine, cine_pages):
        cs += [f'    .section .bank{pg},"a"', "    .align 2", f"    .global {s_}", f"{s_}:", f'    .incbin "bins/{s_}.bin"']
        ch.append(f"#define CINE_PAGE_{s_} {pg}")
    (cine_dir / "md_cine.s").write_text("\n".join(cs) + "\n")
    (cine_dir / "md_cine.h").write_text("\n".join(ch + ["#endif"]) + "\n")
    for c in range(nchunks):
        tb = b"".join(pool[c * POOL_CHUNK:(c + 1) * POOL_CHUNK])
        C.append(f'NT_BANK({pool_pages[c]}) static const uint8 kZP{c}[{len(tb)}] __attribute__((aligned(2))) = {{' +
                 ','.join(str(x) for x in tb) + '};')
    # letras del texto de la huida en la sala de Mother Brain (TIME BOMB SET! ESCAPE IMMEDIATELY): la máquina de escribir
    # ($A6:C2A7, palabra 0x2610 + letra - 'A') las escribe en el BG2, tiles 0x210-0x22A de 4bpp ("!" = 0x22A), que
    # están en $B7:DA00; aquí convertidos (mismos índices de color: la línea 1, md_zebes.c)
    fb = r(0xB7DA00, 26 * 32)
    tl = [snes_tile(fb, t) for t in range(26)]
    # ("!", 0x22A: en el SNES no viene de ahí; es la "I" (0x218) cerrada en la fila 5 con su punto abajo: filas 0-4,
    # 7, 1, 7 de la "I", lo mismo que muestra el SNES)
    tl.append(tl[8][[0, 1, 2, 3, 4, 7, 1, 7]])
    font = b"".join(genesis_tile_bytes(t) for t in tl)
    H.append('#define ZEBES_ESC_FONT_N 27')
    H.append('extern const uint8 kZebesEscFont[27 * 32];')
    C.append('const uint8 kZebesEscFont[27 * 32] __attribute__((aligned(2))) = {' + ','.join(str(x) for x in font) + '};')
    H.append(f'#define ZEBES_POOL_CHUNK {POOL_CHUNK}')
    H.append(f'#define ZEBES_FRZ_PAGE {frz_page}')
    H.append(f'#define ZEBES_FRZ_N {len(frozen["list"])}')
    H.append(f'extern const uint16 kZebesFrz[{max(4, len(frz_idx))}], kZebesFrzRuns[{max(2, len(frz_runs))}], '
             f'kZebesFrzRecs[{max(1, len(frz_recs))}];')
    for nm, v in (("kZebesFrz", frz_idx or [0] * 4), ("kZebesFrzRuns", frz_runs or [0, 0]), ("kZebesFrzRecs", frz_recs or [0])):
        C.append(f'NT_BANK({frz_page}) const uint16 {nm}[{len(v)}] = {{' + ','.join('0x%X' % x for x in v) + '};')
    print(f"zebes: congelados {len(frozen['list'])}, {len(frz_runs) // 2} tramos, página {frz_page}", file=sys.stderr)
    for i, c_ in enumerate(seg_mz):
        C.append(f'NT_BANK({seg_pages[i]}) static const uint8 kZS{i}[{len(c_)}] __attribute__((aligned(2))) = {{' +
                 ','.join(str(x) for x in c_) + '};')
    H.append(f'extern const ZebesSeg kZebesSeg[{len(segs)}];   /* en la página ZEBES_FRZ_PAGE */')
    C.append(f'NT_BANK({frz_page}) const ZebesSeg kZebesSeg[{len(segs)}] = {{' +
             ','.join(f'{{kZS{i},{seg_pages[i]},{len(sg)}}}' for i, sg in enumerate(segs)) + '};')
    H.append(f'extern const ZebesPool kZebesPool[{nchunks}];')
    C.append(f'const ZebesPool kZebesPool[{nchunks}] = {{')
    C += [f'  {{ kZP{c}, {pool_pages[c]} }},' for c in range(nchunks)]
    C.append('};')
    for i, e in enumerate(entries):
        page = pages[i]
        C.append(f'NT_BANK({page}) static const uint16 kZG{i}_ops[{len(e["ops"])}] = {{' +
                 ','.join(str(x) for x in e["ops"]) + '};')
        C.append(f'NT_BANK({page}) static const uint16 kZG{i}_src[{16 * e["npal"]}] = {{' +
                 ','.join(str(x) for row in e["src"] for x in row) + '};')
        C.append(f'NT_BANK({page}) static const uint16 kZG{i}_ids[{len(e["ids"])}] = {{' +
                 ','.join(str(x) for x in e["ids"]) + '};')
        C.append(f'NT_BANK({page}) static const uint16 kZG{i}_cells[{len(e["cells"])}] = {{' +
                 ','.join('0x%X' % x for x in e["cells"]) + '};')
        if e["l2"]:
            C.append(f'NT_BANK({page}) static const uint16 kZG{i}_l2[{len(e["l2"])}] = {{' +
                     ','.join('0x%X' % x for x in e["l2"]) + '};')
        if e.get("l2i"):
            C.append(f'NT_BANK({page}) static const uint8 kZG{i}_l2i[{len(e["l2i"])}] = {{' +
                     ','.join(str(x) for x in e["l2i"]) + '};')
        if e["anims"]:
            idx, data = [], []
            for key in sorted(e["anims"]):
                lst = e["anims"][key]
                idx += [key[0], key[1], len(data), len(lst)]
                for gi, tb in lst:
                    data.append(gi)
                    data += list(struct.unpack('>16H', tb))
            C.append(f'NT_BANK({page}) static const uint16 kZG{i}_anim[{len(idx)}] = {{' + ','.join('0x%X' % x for x in idx) + '};')
            C.append(f'NT_BANK({page}) static const uint16 kZG{i}_animd[{len(data)}] = {{' + ','.join('0x%X' % x for x in data) + '};')
        if e["bg2"]:
            C.append(f'NT_BANK({page}) static const uint16 kZG{i}_bg2[{len(e["bg2"])}] = {{' +
                     ','.join('0x%X' % x for x in e["bg2"]) + '};')
        if e.get("bg2z"):
            C.append(f'NT_BANK({page}) static const uint8 kZG{i}_bg2z[{len(e["bg2z"])}] = {{' +
                     ','.join(str(x) for x in e["bg2z"]) + '};')
    # cuerpos de los jefes en el BG2 (docs/59): tablas en la página de los jefes (la ventana 7 la muestra en sus salas)
    bosses = [(i, e["boss"]) for i, e in enumerate(entries) if e.get("boss")]
    for i, (slot_of, tab, ht, cache) in bosses:
        C.append(f'NT_BANK({BOSS_PAGE}) static const uint16 kZG{i}_boss[2048] = {{' + ','.join('0x%X' % x for x in tab) + '};')
        C.append(f'NT_BANK({BOSS_PAGE}) static const uint16 kZG{i}_bosst[{max(1, len(ht) // 2)}] = {{' +
                 (','.join('0x%X' % x for x in struct.unpack('>%dH' % (len(ht) // 2), ht)) if ht else '0') + '};')
    H.append('/* cuerpo de un jefe en el BG2: celda de la Genesis por (línea del SNES -> slot[línea], tile del SNES): tab[slot<<10|tile];')
    H.append('   tiles: los que solo usa el cuerpo, a la VRAM desde ZEBES_BOSS_HI_TILE (0xF000); cache: van a la VRAM según los')
    H.append('   use el mapa (en la tabla: bit 15 + número de tile); cache 3: la sala es de una pantalla de alto (más lugares) */')
    H.append(f'#define ZEBES_BOSS_HI_TILE {BOSS_HI_TILE}')
    H.append('typedef struct { uint16 gfx; uint8 slot[8]; const uint16 *tab; const uint16 *tiles; uint16 ntiles, cache; } ZebesBossBg2;')
    H.append(f'#define NT_ZEBES_NBOSSBG2 {len(bosses)}')
    H.append(f'#define ZEBES_BOSS_PAGE {BOSS_PAGE}')
    H.append(f'extern const ZebesBossBg2 kZebesBossBg2[{max(1, len(bosses))}];')
    H.append(f'#define CROCO_MELT_ROWS {MELT_ROWS}')
    H.append('extern const uint16 kCrocoMelt[2][CROCO_MELT_ROWS * 11];   /* tiles del derretido de Crocomire (0xFFFF: sin) */')
    C.append('const uint16 kCrocoMelt[2][CROCO_MELT_ROWS * 11] = {')
    for ph_ in (MELT_FAKE or [[None] * (MELT_ROWS * 11)] * 2):
        C.append('  { ' + ', '.join('0x%04X' % (0xFFFF if f_ is None else f_) for f_ in ph_) + ' },')
    C.append('};')
    C.append(f'const ZebesBossBg2 kZebesBossBg2[{max(1, len(bosses))}] = {{')
    for i, (slot_of, tab, ht, cache) in bosses:
        C.append(f'  {{ {i}, {{ {", ".join(str(x) for x in slot_of)} }}, kZG{i}_boss, kZG{i}_bosst, {len(ht) // 32}, {int(cache)} }},')
    if not bosses:
        C.append('  { 0xFFFF },')
    C.append('};')
    for i, d in enumerate(obj_list):
        page = obj_pages[i]
        C.append(f'NT_BANK({page}) static const uint16 kZO{i}_ops[{len(d["ops"])}] = {{' +
                 ','.join(str(x) for x in d["ops"]) + '};')
        C.append(f'NT_BANK({page}) static const uint16 kZO{i}_src[{len(d["src"])}] = {{' + ','.join(str(x) for x in d["src"]) + '};')
        C.append(f'NT_BANK({page}) static const uint16 kZO{i}_keys[{4 * len(d["keys"])}] = {{' +
                 ','.join('0x%X' % v for k in d["keys"] for v in k) + '};')
        if rgroups[d["rgroup"]]["sets"][0] == i:   # (el depósito, con el primer juego del grupo)
            g = rgroups[d["rgroup"]]
            C.append(f'NT_BANK({page}) static const uint16 kZR{d["rgroup"]}[{max(1, len(g["pool"]))}] = {{' +
                     (','.join('0x%X' % v for v in g["pool"]) or '0') + '};')
        if vcp_words(d):
            C.append(f'NT_BANK({page}) static const uint16 kZO{i}_vcp[{len(vcp_words(d))}] = {{' +
                     ','.join('0x%X' % v for v in vcp_words(d)) + '};')
        if d.get("corpse"):
            cm, cl, kind = d["corpse"]
            if kind == "stream":                     # (por cuadro: entrada, tile en ella, RAM, tabla, lut; 0x8000 en n)
                cw = [0x8000 | len(cm), len(cl)] + [v for lut in cl for v in lut] + [v for e in cm for v in e[:5]]
            else:
                cw = [len(cm), len(cl)] + [v for lut in cl for v in lut] + [v for e in cm for v in e[:4]]
            C.append(f'static const uint16 kZO{i}_corpse[{len(cw)}] = {{' + ','.join('0x%X' % v for v in cw) + '};')
    H.append(f'extern const ZebesObj kZebesObj[{max(1, len(obj_list))}];')
    C.append(f'const ZebesObj kZebesObj[{max(1, len(obj_list))}] = {{')
    for i, d in enumerate(obj_list):
        C.append(f'  {{ {obj_pages[i]}, {len(d["tiles"]) // 32}, {len(d["keys"])}, {len(d["ops"])}, kZO{i}_ops, kZO{i}_src, kZO{i}_keys, kZR{d["rgroup"]}, {d["base"]}, {d.get("stream", 0)}, {f"kZO{i}_vcp" if vcp_words(d) else "0"}, {f"kZO{i}_corpse" if d.get("corpse") else "0"} }},')
    if not obj_list:
        C.append('  { 0 },')
    C.append('};')
    H.append(f'#define NT_ZEBES_PAGE0 {page0}')
    H.append(f'#define NT_ZEBES_PAGES {max(fill) - page0 + 1}')
    walls = [(i, e["own"]) for i, e in enumerate(entries) if e.get("own")]
    H.append('/* tiles propios (idx: de la Genesis); mouth: los tiles de cada cuadro de la boca de Kraid que solo usa ese cuadro')
    H.append('   (mouth_cnt[f] desde mouth + 32 * mouth_off[f], en la página de los jefes), a la VRAM desde mouth_t */')
    H.append('typedef struct { uint16 gfx, n; const uint16 *idx; const uint8 *tiles; uint16 mouth_t; const uint8 *mouth;')
    H.append('                 uint16 mouth_off[4], mouth_cnt[4]; const uint16 *mouth_cells; } ZebesWall;   /* mouth_cells: 4 x 352 celdas */')
    H.append(f'#define NT_ZEBES_NWALL {len(walls)}')
    H.append(f'extern const ZebesWall kZebesWall[{max(1, len(walls))}];')
    for i, ow in walls:
        C.append(f'static const uint16 kZW{i}_idx[{len(ow)}] = {{' + ','.join(str(ZT_BASE + gi) for gi, _ in ow) + '};')
        tb = b''.join(t for _, t in ow)
        C.append(f'static const uint8 kZW{i}_tiles[{len(tb)}] __attribute__((aligned(2))) = {{' + ','.join(str(b) for b in tb) + '};')
        if entries[i].get("mouth"):
            mb = b''.join(entries[i]["mouth"][1])
            C.append(f'NT_BANK({BOSS_PAGE}) static const uint8 kZW{i}_mouth[{len(mb)}] __attribute__((aligned(2))) = {{' +
                     ','.join(str(b) for b in mb) + '};')
            C.append(f'NT_BANK({BOSS_PAGE}) static const uint16 kZW{i}_mcells[1408] = {{' +
                     ','.join('0x%X' % x for x in entries[i]["mouth_cells"]) + '};')

    def wall_c(i, ow):
        m = entries[i].get("mouth")
        if not m:
            return f'{{ {i}, {len(ow)}, kZW{i}_idx, kZW{i}_tiles, 0, 0, {{ 0 }}, {{ 0 }}, 0 }}'
        cnt = [len(f) // 32 for f in m[1]]
        off = [sum(cnt[:k]) for k in range(len(cnt))]
        return (f'{{ {i}, {len(ow)}, kZW{i}_idx, kZW{i}_tiles, {m[0]}, kZW{i}_mouth, {{ {", ".join(map(str, off))} }}, '
                f'{{ {", ".join(map(str, cnt))} }}, kZW{i}_mcells }}')
    C.append(f'const ZebesWall kZebesWall[{max(1, len(walls))}] = {{' +
             (', '.join(wall_c(i, ow) for i, ow in walls) or '{ 0xFFFF, 0, 0, 0 }') + '};')
    fine = fine_table()
    C.append('NT_BANK(7) const uint8 kCramFine[32768] = {' + ','.join(str(x) for x in fine) + '};')
    H.append(f'extern const ZebesGfx kZebesGfx[{len(entries)}];')
    C.append(f'const ZebesGfx kZebesGfx[{len(entries)}] = {{')
    for i, e in enumerate(entries):
        C.append(f'  {{ {pages[i]}, {e["npal"]}, {e["ntiles"]}, {len(e["ids"])}, {len(e["ops"])}, kZG{i}_ops, kZG{i}_src, '
                 f'kZG{i}_ids, kZG{i}_cells, {"kZG%d_l2" % i if e["l2"] else "0"}, '
                 f'{"kZG%d_bg2" % i if e["bg2"] else "0"}, {e["sky"]}, {e["eye"]}, {e.get("bg2h", 1 if e["bg2"] and len(e["bg2"]) == 4096 else 0)}, {len(e["anims"])}, '
                 f'{"kZG%d_anim" % i if e["anims"] else "0"}, {"kZG%d_animd" % i if e["anims"] else "0"}, 0x{e.get("skym", 0):X}u, '
                 f'{"kZG%d_bg2z" % i if e.get("bg2z") else "0"}, {e.get("bg2p", 0)}, {"kZG%d_l2i" % i if e.get("l2i") else "0"} }},  /* sala {e["key"][3]:04X} */')
    C.append('};')
    dk = [(i, e["darkm"]) for i, e in enumerate(entries) if e.get("darkm")]
    H.append(f'#define ZEBES_DARK_N {len(dk)}')
    H.append(f'extern const ZebesDark kZebesDark[{max(1, len(dk))}];')
    C.append(f'const ZebesDark kZebesDark[{max(1, len(dk))}] = {{' + (','.join('{&kZebesGfx[%d], 0x%Xu}' % d for d in dk) or '{0, 0}') + '};')
    sts = sorted((k[1], v, obj_of[id(objs[k[1]])] if k[1] in objs else 0xFFFF) for k, v in gfx_keys.items() if k[0] == "st")
    H.append(f'extern const ZebesState kZebesStates[{len(sts)}];  /* ordenados por estado (búsqueda binaria) */')
    C.append(f'const ZebesState kZebesStates[{len(sts)}] = {{ ' + ', '.join('{0x%X, %d, 0x%X}' % s for s in sts) + ' };')
    # juegos de objetos por fase (mkzobj.PHASE_SETS, md_zebes.c zebes_phase): estado, origen de la copia de la cola de
    # VRAM que la empieza (banco y dirección) y su juego
    phs = [(st, (src >> 16) & 0xFF, src & 0xFFFF, obj_of[id(objs[ph])]) for st, (ph, src) in sorted(mkzobj.PHASE_SETS.items())
           if ph in objs]
    H.append('typedef struct { uint16 state; uint8 bank; uint16 src, obj; } ZebesPhase;   /* (mkzobj.PHASE_SETS) */')
    H.append(f'#define NT_ZEBES_NPHASE {len(phs)}')
    H.append(f'extern const ZebesPhase kZebesPhase[{max(1, len(phs))}];')
    C.append(f'const ZebesPhase kZebesPhase[{max(1, len(phs))}] = {{ ' +
             (', '.join('{0x%X, 0x%X, 0x%X, %d}' % x for x in phs) if phs else '{0, 0, 0, 0}') + ' };')
    H.append('#endif')
    (out / "zebes.h").write_text('\n'.join(H) + '\n')
    # arreglos iguales en la misma página (celdas de los estados de una sala, claves de los juegos de un depósito...):
    # uno solo; las referencias van al primero
    seen_arr, alias, C2 = {}, {}, []
    arr_re = re.compile(r'^NT_BANK\((\d+)\) static const (\w+) (kZ[GOR]\w+)\[(\d+)\] (?:__attribute__\(\(aligned\(2\)\)\) )?= \{(.*)\};$')
    saved = 0
    for line in C:
        m_ = arr_re.match(line)
        if m_:
            key_ = (m_.group(1), m_.group(2), m_.group(5))
            if key_ in seen_arr:
                alias[m_.group(3)] = seen_arr[key_]
                saved += len(line)
                continue
            seen_arr[key_] = m_.group(3)
        C2.append(line)
    if alias:
        sym_re = re.compile(r'\bkZ[GOR]\w+\b')
        C2 = [sym_re.sub(lambda m: alias.get(m.group(0), m.group(0)), l) if not arr_re.match(l) else l for l in C2]
    print(f"zebes: {len(alias)} arreglos repetidos en la misma página, guardados una vez", file=sys.stderr)
    C = C2
    (out / "zebes.c").write_text('\n'.join(C) + '\n')
    if os.environ.get("MM_PAGES"):
        print("zebes: páginas " + " ".join(f"{pg}:{v // 1024}" for pg, v in sorted(fill.items())), file=sys.stderr)
    last_pg = int(os.environ.get("MM_LAST_PAGE", "25"))
    empty = [pg for pg in range(page0, last_pg + 1) if pg not in fill]
    print(f"zebes: {len(entries)} gráficos de sala, páginas {page0}-{max(fill)}, libre {sum(0x80000 - v for v in fill.values()) // 1024} KB"
          f" en las usadas y {len(empty)} páginas vacías {empty}", file=sys.stderr)
    # (las vacías: mksnd.py pone ahí el sonido antes que en la 26: la ROM termina antes, docs/48)
    (HERE.parent.parent / "res" / "gen" / "md" / "pages_free.txt").write_text(" ".join(map(str, empty)) + "\n")


if __name__ == "__main__":
    main()
