#!/usr/bin/env python3
"""MegaMetroid — sprites de los enemigos de Zebes para la Genesis (docs/37).

Para cada estado de sala de Zebes con enemigos dibujados (registros de dibujo del motor en el PC, MM_DRAWLOG):
  * arma la VRAM de sprites del SNES como la deja el juego al cargar la sala (ProcessEnemyTilesets $A0:8D64:
    los tiles de cada enemigo de la lista de la sala, en orden, desde el tile 0x100; la paleta de cada uno en
    la línea que dice la lista);
  * convierte cada spritemap dibujado (clave enemigo: banco, spritemap, paleta, índice de tiles) a sprites de la
    Genesis pieza por pieza (16x16 -> sprite de 2x2, 8x8 -> 1x1, los flips en el atributo), con los tiles
    repetidos compartidos;
  * arma la paleta de objetos: en la Genesis la línea 3 de la CRAM es del HUD arriba y, debajo del HUD (la
    interrupción horizontal la cambia), de los objetos: los colores 1-12 son de los enemigos de la sala (13-15
    quedan como en la sala base: el rayo). Para cada color, el índice de palette_buffer del SNES que le
    corresponde (así los fundidos y los efectos de paleta se ven igual). Si los enemigos usan más de 12 colores,
    se juntan los más parecidos.

Uso (desde mkzebes.py): build(rom_path, draw_logs) -> {estado: datos}
"""
import os
import struct
import sys
import re
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "tools" / "genesis_convert"))
import mkmd  # noqa: E402
from convert_rooms import color_dist, genesis_tile_bytes  # noqa: E402

ZOBJ_BASE = 880        # primer tile de los objetos de la sala en la VRAM de la Genesis (la sala: 448 + hasta 409)
ZOBJ_MAX = 1280 - ZOBJ_BASE
OBJ_LINE = 3
# Línea 3 debajo del HUD (la interrupción horizontal la cambia): colores 1-8 y 14-15 de los enemigos de la sala,
# 9-13 del rayo de Samus (paleta 6 del SNES, E1-E5, como en la sala base de Ceres: los sprites de los disparos los
# usan en esos índices; md_engine.c los pasa a la línea 3 en Zebes).
OBJ_SLOT_LIST = [1, 2, 3, 4, 5, 6, 7, 8, 14, 15]
OBJ_SLOTS = len(OBJ_SLOT_LIST)
BEAM_SRC = {9 + k: 0xE1 + k for k in range(5)}
BEAM_IDX = set(BEAM_SRC.values())
# estados de sala con el ojo (MorphBallEye, init $A8:9058) en su población: su haz de luz (md_cone.c) usa el color 15
# de la línea 3 (has_eye: se lee de la población de enemigos de cada estado en la ROM: hoy 9A90, 9E9F y 9F64)
EYE_INIT = (0xA8, 0x9058)


# paletas que escribe el inicio de un enemigo (p. ej. TourianEntranceStatue_Init, $AA:D7C8: las líneas 2 y 7 de los
# sprites con las estatuas de Ridley y la base): se leen del decomp (target_palettes[i + N] = g_word_XXXXXX[i] en un
# bucle de 16) y valen para los objetos de ese estado de sala
DECOMP = Path(__file__).resolve().parents[2] / "sm" / "src"
_init_pal_cache = {}


def init_palettes(rom, st):
    out = {}
    fnames = {}
    for m in re.finditer(r'#define fn(\w+) 0x([0-9A-Fa-f]{6})', (DECOMP / "funcs.h").read_text()):
        fnames[int(m.group(2), 16)] = m.group(1)
    p = 0xA10000 | rom.w(0x8F0000 | (st + 8))
    while rom.w(p) != 0xFFFF:
        e = 0xA00000 | rom.w(p)
        bank, init = rom.d[rom.off(e + 0x0C)], rom.w(e + 0x12)
        name = fnames.get((bank << 16) | init)
        if name:
            if name not in _init_pal_cache:
                res = {}
                f = DECOMP / ("sm_%02x.c" % bank)
                t = f.read_text(errors="replace") if f.exists() else ""
                m = re.search(r"^void %s\(void\) \{.*?^\}" % re.escape(name), t, re.M | re.S)
                if m:
                    # el arreglo: g_word_XXXXXX o un nombre del archivo (#define kX ((uint16*)RomFixedPtr(0xXXXXXX)),
                    # p. ej. kSporeSpawn_Palette en SporeSpawn_Init $A5:EA2A); el índice: i + N o (i >> 1) + N
                    defs = {d.group(1): int(d.group(2), 16) for d in
                            re.finditer(r"#define (\w+) \(\(uint16\*\)RomFixedPtr\(0x([0-9a-fA-F]{6})\)\)", t)}
                    for mm in re.finditer(r"target_palettes\[(?:\w+|\(\w+ >> 1\)) \+ (\d+)\] = (\w+)\[", m.group(0)):
                        base, arr = int(mm.group(1)), mm.group(2)
                        g = re.fullmatch(r"g_word_([0-9A-F]{6})", arr)
                        src = int(g.group(1), 16) if g else defs.get(arr)
                        if src is None:
                            continue
                        # cuántos: el bucle que la encierra (for (int i = 48; i >= 0; i -= 2): 25, Draygon_Init; o
                        # do { ... } while ((int16)(v14 - 32) < 0): 16, Kraid_Init); si no, 16. Solo el bucle de justo
                        # antes: en Kraid_Init se tomaba el de otro (2046: 1024 colores que pisaban las paletas 4-7 de
                        # los sprites con bytes del código; los misiles y el polvo salían rosados, grises y verdes)
                        body = m.group(0)
                        lp = re.findall(r"for \(\w* ?\w+ = (\d+); [^;]*>= 0; \w+ -= 2\)", body[max(0, mm.start() - 120):mm.start()])
                        dw = re.search(r"\} while \(\(int16\)\(\w+ - (\d+)\) < 0\)", body[mm.end():mm.end() + 160])
                        n = int(lp[-1]) // 2 + 1 if lp else int(dw.group(1)) // 2 if dw else 16
                        for c in range(n):
                            res[base + c] = rom.w(src + 2 * c)
                _init_pal_cache[name] = res
            out.update(_init_pal_cache[name])
        p += 16
    return out


def pop_banks(rom, st):
    """bancos de los enemigos de la población del estado"""
    p = 0xA10000 | rom.w(0x8F0000 | (st + 8))
    out = set()
    while rom.w(p) != 0xFFFF:
        out.add(rom.d[rom.off((0xA00000 | rom.w(p)) + 0x0C)])
        p += 16
    return out


def vram_copy_ops(rom, bank):
    """copias a la VRAM de los sprites que hacen las listas de instrucciones del banco de un jefe (EnemyInstr_CopyToVram,
    $xx:814B: tamaño, origen de 24 bits, destino en palabras): [(origen, tamaño, destino)]. El ojo del Torizo es una
    animación de 4 cuadros que sube a los tiles 472-473 ($AA:B279-B339 -> 7D80). Se buscan en el banco las palabras 814B
    seguidas de una copia que cae en la VRAM de los sprites (0xC000-0xFFFF en bytes) desde la ROM."""
    out = set()
    base = 0x8000
    blob = rom.bytes((bank << 16) | base, 0x8000)
    for o in range(0, 0x8000 - 9):
        if blob[o] | blob[o + 1] << 8 != 0x814B:
            continue
        size = blob[o + 2] | blob[o + 3] << 8
        src = blob[o + 4] | blob[o + 5] << 8 | blob[o + 6] << 16
        dst = blob[o + 7] | blob[o + 8] << 8
        if 0 < size <= 0x800 and size % 32 == 0 and 0x80 <= src >> 16 < 0xE0 and src & 0xFFFF >= 0x8000 and \
                0xC000 <= 2 * dst and 2 * dst + size <= 0x10000:
            out.add((src, size, dst))
    return sorted(out)


# copias a la VRAM de los sprites que hace un jefe por la cola de VRAM al empezar y que quedan (origen, tamaño,
# destino en bytes): Draygon_Func_1 ($A5:871B) sube los tiles de sus crías ($B1:9400, 0x600 bytes a 0xDA00)
BOSS_VRAM_COPIES = {0xDA60: [(0xB19400, 0x600, 0xDA00)]}

# copias de tiles por jefe (banco): el Torizo ($AA, ojos y boca); docs/59
VRAM_COPY_BANKS = {0xAA}
# tiles animados de una sala que van a la VRAM de los sprites (sus cuadros, como las copias del Torizo: parches de los
# tiles convertidos, md_zebes.c vcp; game.c los manda con nt_enemy_vram_copy): las gemas de las estatuas de Tourian
# (RoomSetup_RunStatueUnlockAnims $8F:91D7): Phantoon ($87:83AC, 0x80 bytes a 7800) y Ridley ($87:8414, 0x40 a 7220)
# (la nave en la huida: GunshipTop_17 $A2:ABC7 sube 5 KB de $94:C800 a 7600-7FFF, la parte de abajo encendida; solo
# en el estado de la bomba (9261: la clave es el estado; en los otros, las piezas de la nave quedaban sueltas y encima)
# y sin copia al cargar: ROOM_VRAM_OPS_NOLOAD)
ROOM_VRAM_OPS_NOLOAD = {0x9261}
ROOM_VRAM_OPS = {0x9261: [(0x94C800 + 0x400 * i, 0x400, 0x7600 + 0x200 * i) for i in range(5)],
                 0xA66A: [(0x879364, 0x80, 0x7800), (0x8793E4, 0x80, 0x7800), (0x879464, 0x80, 0x7800),
                          (0x8794E4, 0x40, 0x7220), (0x879524, 0x40, 0x7220), (0x879564, 0x40, 0x7220)]}


def plm_sprite_copies(rom, st):
    """copias a la VRAM de sprites que hacen los PLMs del estado (PlmInstr_CopyFromRamToVram $84:87E5 en los primeros
    bytes de su lista: tamaño, origen de 24 bits, destino): p. ej. el PLM D6EA de la sala del Bomb Torizo copia los
    trozos de la estatua ($AD:B200) a los tiles 0xE0-0xFF antes de romperla. -> [(byte en la VRAM, bytes)]"""
    out = []
    q = 0x8F0000 | rom.w(0x8F0000 | (st + 20))
    while q & 0xFFFF and rom.w(q):
        il = 0x840000 | rom.w(0x840000 | (rom.w(q) + 2))
        for a in range(il, min(il + 0x100, 0x850000 - 9)):
            if rom.w(a) != 0x87E5:
                continue
            size, src, bank, dst = rom.w(a + 2), rom.w(a + 4), rom.b(a + 6), rom.w(a + 7)
            if 0x6000 <= dst < 0x8000 and bank >= 0x80 and 0 < size <= 0x2000 and src >= 0x8000:
                out.append((dst * 2, rom.bytes((bank << 16) | src, size)))
        q += 6
    return out


# Enemigos congelados (docs/58). WriteEnemyOams ($A0:944A) dibuja al enemigo congelado con palette_index = 0x0C00 (la
# paleta 6 del SNES, la del rayo: con el hielo equipado, la de hielo) en vez de la suya: mientras frozen_timer >= 0x5A
# y, después, un cuadro sí y otro no (frozen_timer & 2). Se congela si la vulnerabilidad al rayo con hielo
# (EnemyDef.vulnerability_ptr, +0x3C; sin ella $B4:EC1C) es 0xFF o si el rayo lo mata y (power & 0xF0) != 0x80
# (EnemyShot_* $A0:A6DE..A79A). Cada clave de un enemigo que se puede congelar lleva su par con la paleta 0x0C00: los
# mismos tiles del SNES con los colores de la paleta de hielo (kBeamPalettePtrs[2], $90:C3C9; es la misma en las
# combinaciones con hielo). Los colores 1-5 van a los lugares fijos 9-13 del rayo (siguen a palette_buffer[225-229]
# como en el SNES) y los 6-15 al más parecido de los 1-5 (en la línea 3 no queda ningún lugar libre: docs/58).
# No van en los tiles de la sala sino en un juego común (frozen_entry): cada congelado distinto una vez, con sus
# tiles en el depósito de mkzebes.py; la clave de la sala guarda su número (0x8000 | número). La Genesis sube sus
# tiles a la VRAM cuando se dibuja (md_zebes.c, frz_*).
FROZEN_PAL = "0C00"
FROZEN_REF = 0x8000
ICE_COMBOS = (2, 3, 6, 7)            # wave/ice/spazer/plasma: índices de Vulnerability con hielo (sin plasma)


# Estelas del rayo de onda (docs/58): SpawnProjectileTrail ($90:B657) toma la lista de $90:B5BB/B609 por
# projectile_type & 0x3F; las de la onda sola (1) y la onda cargada (17) son los tiles 0x3C-0x3F con la paleta 5
# (0x2A3C...): usan sus colores 5-7 (7C1D, 5814, 300A), los mismos que los 2-4 de la paleta de la onda (7C1F, 5816,
# 300C, kBeamPalettePtrs[1]), que es la del rayo equipado cuando salen. Como los tiles del rayo (mkmd.beam_common),
# cada color va al lugar fijo 8 + c del más parecido de los 1-5 de esa paleta (los 9-13 de la línea 3, que siguen a
# palette_buffer[225-229]); antes iban con los colores de la sala (el magenta quedaba como el más parecido: en 9D19,
# morado oscuro).
WAVE_TRAIL_TILES = range(0x3C, 0x40)
WAVE_TRAIL_PAL = 5


def wave_trail_slots(rom):
    """color c (1-15) de la paleta 5 del SNES -> lugar fijo 9-13 (el más parecido de los 1-5 de la paleta de onda)"""
    a = 0x900000 | rom.w(0x90C3C9 + 2 * 1)
    wave = [rom.w(a + 2 * c) for c in range(16)]
    p5 = [rom.w(0x9A8000 + 2 * (208 + c)) for c in range(16)]
    return {c: 8 + min(range(1, 6), key=lambda k: color_dist(mkmd.bgr_to_gen(p5[c]), mkmd.bgr_to_gen(wave[k])))
            for c in range(1, 16)}


def frozen_banks(rom, st):
    """bancos de los enemigos de la población del estado que el rayo de hielo puede congelar"""
    p = 0xA10000 | rom.w(0x8F0000 | (st + 8))
    out = set()
    while rom.w(p) != 0xFFFF:
        e = 0xA00000 | rom.w(p)
        vp = rom.w(e + 0x3C) or 0xEC1C
        for c in ICE_COMBOS:
            v = rom.b(0xB40000 | (vp + c))
            if v == 0xFF or (v & 0xF0) != 0x80 and v & 0x7F:
                out.add(rom.d[rom.off(e + 0x0C)])
                break
        p += 16
    return out


def ice_palette(rom):
    """colores 0-15 de la paleta de hielo (kBeamPalettePtrs[2], $90:C3C9)"""
    a = 0x900000 | rom.w(0x90C3C9 + 2 * 2)
    return [rom.w(a + 2 * c) for c in range(16)]


SEL_LEN = {0xE5E6: 0, 0xE5FF: 2, 0xE612: 3, 0xE629: 3, 0xE652: 2, 0xE669: 2}   # RoomDefStateSelect (mkzebes.py)


def room_states(rom, room):
    q, sts = 0x8F0000 | (room + 11), []
    while True:
        n = SEL_LEN[rom.w(q)]
        if n == 0:
            sts.append((q + 2) & 0xFFFF)
            return sts
        sts.append(rom.w(q + n))
        q += 2 + n


# el contador de la huida (DrawTimer $80:9F6C: "TIME" $80:A060 y los dígitos $80:9FE8 + 12 * d, con 0x0A00): en la sala
# de Mother Brain (ahí empieza) y en los estados de la huida (los que elige el evento 0x0E, la bomba puesta)
TIMER_KEYS = {("v", "%04X" % (0x9FE8 + 12 * d), "0A00") for d in range(10)} | {("v", "A060", "0A00")}
# sus tiles: los sube Mother Brain al morir (MotherBrain_Phase3_Death_15_LoadEscapeTimerTiles $A9:B258, la lista
# $A6:C4CB de ProcessSpriteTilesTransfers): $B0:C000 -> VRAM $7E00 y $B0:C200 -> $7F00 (los tiles 0x1E0-0x1F8)
# las salas de Tourian de la huida (de Mother Brain al pozo: $DE4D, $DE7A, $DEA7, $DEDE) tienen un solo estado, sin el
# evento 0x0E: el contador corre en todas (el recorrido del TAS)
ESCAPE_TIMER_ROOMS = {0xDD58, 0xDE4D, 0xDE7A, 0xDEA7, 0xDEDE}
TIMER_COPIES = ((0xB0C000, 0x200, 0x7E00), (0xB0C200, 0x120, 0x7F00))


# explosiones al azar de la huida (RoomCode_GenRandomExplodes $8F:C1A9: CreateSpriteAtPos con las listas 3, 9, 12, 18 y
# 21 de $B4:BDA8, paleta 0): en los estados cuyo código principal las genera (Tourian de la huida y los
# estados de la bomba de Crateria) sus spritemaps, aunque el registro de dibujo no los tenga (nadie jugó la huida en
# el PC)
EXPLODE_CODES = {0xC120, 0xC124, 0xC131, 0xC183, 0xE57C, 0xE5A0, 0xE5A4}
EXPLODE_LISTS = (3, 9, 12, 18, 21)


def explode_keys(rom, st):
    """las claves de las explosiones si el código principal del estado st las genera"""
    if rom.w(0x8F0000 | (st + 18)) not in EXPLODE_CODES:
        return set()
    out = set()
    for il in EXPLODE_LISTS:
        p = rom.w(0xB4BDA8 + 2 * il)
        while rom.w(0xB40000 | p) < 0x8000:
            out.add(("s", "%04X" % rom.w(0xB40000 | (p + 2)), "0000", "0000"))
            p += 4
    return out


# barreras que se abren al disparar a su pestillo (PlmSetup_C82A/C832 $84:C6BE/C6CB: SpawnEprojWithRoomGfx E659/E675;
# los pestillos C836/C73A la crean al abrirse: E64B/E667): un proyectil con los tiles de la sala (gráficos 0) que el
# registro de dibujo del SNES no siempre vio. Sus spritemaps ($8D) salen de las listas de las 4 cabeceras ($86:E64B-E675)
GATE_PLMS = (0xC826, 0xC82A, 0xC82E, 0xC832, 0xC836, 0xC73A)
GATE_EPROJS = (0xE64B, 0xE659, 0xE667, 0xE675)


def gate_keys(rom, st):
    """las claves de las barreras si la lista de PLMs del estado st tiene una"""
    q = rom.w(0x8F0000 | (st + 20))
    if q < 0x8000:
        return set()
    q |= 0x8F0000
    while rom.w(q) and rom.w(q) not in GATE_PLMS:
        q += 6
    if not rom.w(q):
        return set()
    out = set()
    for h in GATE_EPROJS:
        p = 0x860000 | rom.w(0x860000 | (h + 4))
        for _ in range(64):
            f = rom.w(p)
            if f == 0x8154:                               # (borrar)
                break
            if f >= 0x8000:                               # instrucción: E533 (velocidad) y 8161 (preinstrucción) con un
                p += 4 if f in (0xE533, 0x8161) else 2    # argumento; 8159 (dormir) y 816A sin
                continue
            out.add(("p", "%04X" % rom.w(p + 2), "0000"))
            p += 4
    return out


# puertas con ojo (PlmSetup_EyeDoorEye/EyeDoor $84:DA8C/DAB9: Kraid, Phantoon, Draygon, Ridley): sus proyectiles con los
# tiles de la sala ($84:D77A EyeDoorProjectile $86:B743, $84:D790 EyeDoorSweat $86:B751, $84:D7B6 EyeDoorSmoke $86:E517):
# el registro del SNES vio el disparo pero no el sudor ni el humo (salen al darle al ojo). Spritemaps de sus listas
EYE_SETUPS = (0xDA8C, 0xDAB9)
EYE_SMS = (0x900B, 0x9021, 0x9037, 0x904D,                      # $86:B5D9 (disparo)
           0x9063, 0x906A, 0x9071, 0x9078,                      # $86:B615 (sudor)
           0xB023, 0xB02A, 0xB040, 0xB056, 0xB06C, 0xB082,      # $86:E138 (humo)
           0xB098, 0xB0AE, 0xB0C4, 0xB0DA, 0xB0F0)


def eye_keys(rom, st):
    q = rom.w(0x8F0000 | (st + 20))
    if q < 0x8000:
        return set()
    q |= 0x8F0000
    while rom.w(q):
        if rom.w(0x840000 | rom.w(q)) in EYE_SETUPS:
            return {("p", "%04X" % sm, "0000") for sm in EYE_SMS}
        q += 6
    return set()


def timer_states(rom, room):
    q, out = 0x8F0000 | (room + 11), set()
    while True:
        c = rom.w(q)
        n = SEL_LEN[c]
        if n == 0:
            break
        if c == 0xE612 and rom.bytes(q + 2, 1)[0] == 0x0E:
            out.add(rom.w(q + n))
        q += 2 + n
    if room in ESCAPE_TIMER_ROOMS:
        out |= set(room_states(rom, room))
    return out


# lluvia (FX 0x0A, la sala de aterrizaje): md_engine.c (rain_post) pinta las motas en un lugar libre de la línea 3
# (15, 14, 8, 7 o 6) y sin ninguno usa el color más parecido (marrón). Con las anclas de lo que sueltan los enemigos
# (COMMON_ANCHORS) la sala de aterrizaje los llenaba todos: el 8 queda libre en los estados con lluvia (el 8 del HUD,
# 0x668, es casi el gris de las motas: la primera línea de la sala tiene todavía los colores del HUD)
RAIN_SLOT = 8


def has_rain(rom, st):
    """el estado tiene la lluvia en alguna de sus entradas de FX ($83, FxDef: el tipo en el byte 9)"""
    fx = rom.w(0x8F0000 | (st + 6))
    if not fx or fx == 0xFFFF:
        return False
    q = 0x830000 | fx
    for _ in range(8):
        if rom.d[rom.off(q + 9)] == 0x0A:
            return True
        if rom.w(q) in (0, 0xFFFF):
            break
        q += 16
    return False


def tileset_pals(rom, st):
    """palette_index de los enemigos de la lista de tiles del estado (LoadEnemyGfxIndexes $A0:8BF3)"""
    out, e = set(), 0xB40000 | rom.w(0x8F0000 | (st + 10))
    while rom.w(e) != 0xFFFF:
        out.add((rom.w(e + 2) & 0xF) << 9)
        e += 4
    return out


def has_eye(rom, st):
    p = 0xA10000 | rom.w(0x8F0000 | (st + 8))
    while rom.w(p) != 0xFFFF:
        e = 0xA00000 | rom.w(p)
        if (rom.d[rom.off(e + 0x0C)], rom.w(e + 0x12)) == EYE_INIT:
            return True
        p += 16
    return False


# Jefes con colores propios (docs/51). En la Genesis los objetos de la sala tienen 10 colores (línea 3 debajo del HUD);
# un jefe grande del SNES usa varias paletas de sprites (el Torizo: la 1, la 2 y la 7, ~40 colores). En los estados de
# sala con uno de estos jefes el fondo va en una sola línea (mkzebes.py) y la línea 1 queda para los objetos: 15 colores
# más. Las paletas del jefe las pone su código (no la lista de la sala): por jefe, (banco, init) -> por área (None: las
# demás), los momentos de la pelea; cada momento es una lista de funciones del decomp que escriben target_palettes /
# palette_buffer y se suma a lo del anterior. Los colores se juntan mirando todos los momentos (la Genesis toma cada
# color de palette_buffer en cada cuadro: los cambios del SNES se ven igual mientras la agrupación valga para todos).
BOSS_PALETTES = {
    (0xAA, 0xC87F): {                                        # Torizo_Init
        0: [["Torizo_Init", "Torizo_C250"], ["Torizo_C268"]],     # Bomb Torizo: estatua, despierto (Torizo_Instr_5)
        None: [["Torizo_Init", "Torizo_C280"], ["Torizo_C298"]],  # Golden Torizo: Torizo_Init y Torizo_Instr_41
    },
    # Ridley de Norfair (CeresRidley_Init $A6:A0F5, área 2): su línea 7 de sprites es la paleta de su cabecera ($A6:E14F,
    # colores 1-14) y al perder vida Ridley_D495 ($A6:D495) escribe 14 colores de $A6:E46A + 28 * n (n = 0..2) en
    # 7E:C1E2. (dirección en la ROM, primer índice de palette_buffer, cuántos) en vez del nombre de una función.
    (0xA6, 0xA0F5): {
        None: [[(0xA6E150, 241, 14)], [(0xA6E46A, 241, 14)], [(0xA6E486, 241, 14)], [(0xA6E4A2, 241, 14)]],
    },
    # Botwoon (Botwoon_Init $B3:9583): su línea 7 de sprites; al perder vida Botwoon_HealthBasedPalHandling ($B3:982B)
    # escribe en 7E:C1E0 (240-255) la paleta n de $B3:971B (32 bytes cada una, 8). En la línea de los objetos sus
    # naranjas y verdes se juntaban con el blanco y el magenta: el cuerpo blanco (auditoría A04)
    (0xB3, 0x9583): {
        None: [[(0xB3971B + 32 * n + 2, 241, 15)] for n in range(8)],
    },
    # Mother Brain (MotherBrainsBody_Init $A9:8687): con los demás objetos de la sala eran 90 colores en una línea (el
    # cerebro salía amarillo); en la línea del jefe sus paletas del SNES. El inicio escribe 15 colores de
    # kMotherBrainPalette_4 ($A9:9514) en 7E:C162 (177) y de kMotherBrainPalette_3 ($A9:94F4) en 7E:C1E2 (241).
    # Después, la bebé (ShitroidInCutscene_Init: su paleta $A9:94D4 en 7E:C1E2, 241: la línea 7, que al empezar es gris
    # como la 1 de Mother Brain). Sin ese momento los índices de las patas y la cara (152...) se juntaban con los de la
    # bebé (247...), iguales al empezar, y salían rojos. La fase 2 y el gris de cuando la bebé lo deja sin energía
    # (FadeToGray_Drained, 145-159) no van como momentos (el cerebro salía crema): 145-159 van en BOSS_KEEP.
    (0xA9, 0x8687): {
        None: [[(0xA99514, 177, 15), (0xA994F4, 241, 15)], [(0xA99494, 177, 15), (0xA994B4, 161, 15)],
               [(0xA994D4, 241, 15)]],
    },
}
BOSS_LINE = 1
# colores por fase (md_zebes.c, zebes_mb_ph2): en la sala de Mother Brain la fase 1 (Rinkas, zebetites, torretas, el
# vidrio) y la fase 2 (la pierna de atrás, la bebé, los ataques de Mother Brain) no se dibujan juntas; en la línea de
# los objetos un color de una fase y uno de la otra comparten lugar y el lugar toma su color de palette_buffer según la
# fase (src: 15 índices más al final, los de la fase 2). Con un solo reparto eran 167 colores para 24 lugares: la
# pierna de atrás (kMotherBrain_HealthBasedPalettes_BackLeg, cuatro grises) salía de un gris y la bebé, en la línea
# del jefe, iba con los colores de Mother Brain (gris o morada con ella).
# p1/p2: claves de una sola fase (enemigos por banco o por spritemap; proyectiles por spritemap: los del TAS, cada
# fase con el indicador de Mother Brain); obj: claves del banco del jefe que van en la línea de los objetos (la bebé,
# ShitroidInCutscene: spritemaps F9A8/FA40/FAD8 con los tiles desde A0); m1: momentos de BOSS_PALETTES de la fase 1;
# none: claves sin fase (A9:F821: un dibujo del registro con un puntero de basura, 64 "piezas" de otros spritemaps con
# todas las paletas); own: índices con un lugar propio: los 1-3 de la paleta 2 de sprites son claros en la fase 1 (los
# caños de las torretas, C17E) y celestes en la 2 (los anillos, CB4B): el lugar sigue a palette_buffer y sirve en las
# dos; juntos con el verde fijo (216), los anillos salían verdes; follow2: en la fase 2 el grupo toma el color de estos
# índices aunque tenga un fijo: la paleta 3 (177-191) es la pierna de atrás, que MotherBrain_HealthBasedPaletteHandling
# ($AD:E3D5) cambia según la vida (se pone roja al final); con el gris fijo (221) de representante no cambiaba. Sin
# 181 y 190 (sus brillos): el lugar que les queda es el de colores de la bebé, que no deben cambiar con la pierna;
# sep2: la bebé (paleta 7) no va en un grupo con los de follow2 (con su verde junto al brillo, el caparazón salía
# amarillo); w2: el peso de la fase 2 (dura mucho más que la 1; con 1 la bebé perdía el rojo y el verde);
# s1: las paletas de la línea del jefe (las de antes: el reparto por costo no ve las fases y sin la bebé dejaba la 4 y
# la 7 en la de los objetos)
def _sms(*rs):
    return frozenset("%04X" % x for a, b, st in rs for x in range(a, b + 1, st))


COLOR_PHASES = {0xDD58: dict(
    p1=lambda k: (k[0] == "e" and k[1] in ("A2", "A6")) or (k[0] == "p" and k[1] in _P1_EPROJ),
    p2=lambda k: (k[0] == "e" and k[1] == "A9" and (k[2] in ("A8A6", "A93F", "A95E", "A974") or k[4] in ("00A0", "10A0")))
    or (k[0] == "p" and k[1] in _P2_EPROJ),
    obj=lambda k: k[0] == "e" and k[1] == "A9" and k[4] in ("00A0", "10A0"),
    none=lambda k: k[0] == "e" and k[1] == "A9" and k[2] == "F821",
    m1=1, s1=frozenset({0, 1, 4, 6, 7}), w2=3.0, own=(frozenset({161, 162, 163}),),
    follow2=frozenset(range(177, 192)) - {181, 190}, sep2=frozenset(range(240, 256)))}
# (torretas C17E y sus balas C18C, el vidrio CEFC/CF0A, los caños CC5B-CC85)
_P1_EPROJ = frozenset({"9372", "9379", "9380", "9387", "93AA", "93B1", "93BF",
                       "838E", "83A4", "83BA", "83DF", "9909", "9910", "9917", "991E"}) | _sms((0x9781, 0x97B2, 7),
                                                                                             (0x9861, 0x9892, 7),
                                                                                             (0x98D1, 0x9902, 7))
# (anillos CB4B, rayo de la muerte CB67/CB75, aliento CB2F/CB3D, bombas CB83, arco iris CB91/CB9F, CBAD; y los restos
# de la puerta que explota en la huida, CB21: la Genesis sigue con los colores de la fase 2 hasta salir de la sala)
_P2_EPROJ = frozenset({"8276", "827D", "8284", "829A", "82B0", "82C6", "835D", "8364", "836B", "8372", "8379", "8380",
                       "8387", "93DB", "9414", "9439", "945E", "9483", "94B7", "94FF", "9506", "950D", "9514", "951B",
                       "9522", "9529", "9530", "9537", "9543", "954F", "955B", "9571", "9596", "95C0", "95E5", "9605",
                       "961B", "9627", "962E", "963A", "9650", "9666", "9677", "9688", "9694", "B098", "B0AE", "B0C4",
                       "B0DA", "B0F0", "969B", "96A2", "96A9", "96B0", "96B7"})
_phase_cols = None                                       # (build: el de la sala que se convierte, o None)
_room = None                                             # (build: la sala que se convierte)
# lugares de la línea de los objetos que no siguen a palette_buffer de unos índices si tienen colores de otros: {sala:
# (los que cambian, los que no)}. En la Genesis cada lugar toma su color del índice que lo representa: si los dos
# tienen el mismo color al cargar, van juntos y el lugar cambia con el que cambie.
# La sala de la bebé (2026-12-24): el sidehopper que se seca (DeadMonsters_Func_5 $A9:DA08 escribe palette_buffer
# 145-159 con los 7 pasos de $A9:EBCC) compartía un lugar con los brillos de la bebé (161, 170, 174: su verde claro y
# su blanco; el 153 del sidehopper era el representante) y la bebé se secaba con él; en el SNES no cambia (su paleta
# es la 2, 161-175). El reparto queda igual (la bebé se ve como antes de chupar); ese lugar sale del 161
SRC_KEEP = {0xDCB1: (frozenset(range(145, 160)), frozenset(range(161, 176)))}
# proyectiles de un jefe con la paleta de sus sprites (van en la línea del jefe, como él): {banco del jefe: paletas}.
# Botwoon: su cuerpo son proyectiles (EprojInit_BotwoonsBody $86:EA31) con eproj_gfx_idx | 0E00, la paleta 7
# Mother Brain: los caños que caen en la falsa muerte (EprojInit_MotherBrainTubeFalling $86:CBC9, 838E/83A4/83BA/83DF)
# usan la paleta 7, que en la fase 1 es la gris de kMotherBrainPalette_3 ($A9:94F4); en la línea de los objetos esos
# índices iban con los colores de la bebé (BOSS_LATE) y los caños salían rojos y blancos
BOSS_EPROJ_PAL = {0xB3: frozenset({7}), 0xA9: frozenset({7})}
# índices de un jefe que nada dibuja antes de un momento de BOSS_PALETTES: al juntar colores cuentan con el color de
# ese momento también en los de antes. Mother Brain: la línea 7 de sprites (241-255) es gris como su línea 1 hasta
# que llega la bebé (el momento 2), y sólo la usa la bebé: si no, sus verdes y rojos se juntaban por esos grises
BOSS_LATE = {0xA9: (frozenset(range(241, 256)), 2)}
# píxeles del cuerpo de un jefe en el BG2 que van con la línea del jefe (mkzebes.BOSS_BG_LINE): {sala: {índice de
# palette_buffer de los sprites con el mismo color: píxeles}}. Lo llena mkzebes.py antes de build
BG_EXTRA = {}
# piezas de un jefe con una paleta de sprites igual a una de su cuerpo en el fondo: van con la línea de la sala que
# tiene esos colores (no en la de los objetos). Kraid: su paleta 7 de sprites (240-255) es siempre igual a la 7 del BG
# (112-127: kKraid_BgPalette7 y kKraid_SprPalette7_KraidDeath, juntas en Kraid_HealthBasedPaletteHandling y el
# destello); en la línea de los objetos sus 15 colores se juntaban con las rocas, el polvo y los misiles (rosados y
# grises). {estado: (banco del jefe, paleta de sprites, línea de la CRAM, [lugar de cada color 0-15])}; lo llena
# mkzebes.py (ROOM_SPR_PAL) antes de build
ROOM_SPR_LINE = {}
BG_EXTRA_W = float(os.environ.get("MM_BGX_W", "16"))
# índices de palette_buffer de un jefe que no se juntan con otros hasta el final (merge_colors, solo): pocos píxeles que
# cambian mucho entre momentos. El Torizo (banco $AA): los ojos, 156-158 (rosados de estatua; naranjas al despertar el
# Bomb Torizo, cian el Golden): se juntaban con un marrón y en la Genesis nunca se encendían (docs/59)
# Mother Brain (banco $A9): el cerebro magenta (213, 214: la paleta 5 de los sprites) se juntaba con el rojo de la bebé
# (247) y salía rojo oscuro
BOSS_SOLO = {0xAA: frozenset({156, 157, 158}), 0xA9: frozenset({213, 214})}
# índices de un jefe que cambian en la pelea y que, al juntarse con otros, quedan como el color del lugar
# (merge_colors, keep): Mother Brain, su paleta 1 de sprites (145-159: patas, cuello y cerebro), que la bebé pone gris
# (MotherBrain_FadeToGray_Drained). Si quedaba otro (247, rojo que no cambia), las patas y la cara seguían rojas
# Ridley de Norfair (banco $A6): su paleta 7 (241-255) empieza en negro y se enciende al empezar la pelea; en la línea
# del jefe se juntaba con la 1 (145-159: los pedazos de su explosión al morir, EC5B..., que no cambia) y antes de la
# pelea Ridley se veía a medias con esos colores
BOSS_KEEP = {0xA9: frozenset(range(145, 160)), 0xA6: frozenset(range(241, 256))}
# salas de jefes cuyos objetos no entran en la VRAM con las copias del destello (el jefe dibujado con la paleta 0000,
# la línea 0 de sprites, blanca, cuando recibe daño): sin ellas, el destello no se ve (Crocomire: 796 tiles -> 592)
FLASH_DROP = {0xA98D}
_fn_bodies = {}


def _decomp_fn(bank, name):
    """cuerpo de una función del decomp (sm_XX.c) y el texto del archivo"""
    if (bank, name) not in _fn_bodies:
        f = DECOMP / ("sm_%02x.c" % bank)
        t = f.read_text(errors="replace") if f.exists() else ""
        m = re.search(r"^\S[^\n]*\b%s\([^)]*\) \{.*?^\}" % re.escape(name), t, re.M | re.S)
        _fn_bodies[(bank, name)] = (m.group(0) if m else "", t)
    return _fn_bodies[(bank, name)]


def fn_palettes(rom, bank, name):
    """{índice de palette_buffer: color} que escribe la función en un bucle de 16 (target_palettes[i + N] = arr[i] o
    palette_buffer[...]); arr: g_word_XXXXXX (de la ROM) o un arreglo static const del mismo archivo"""
    body, t = _decomp_fn(bank, name)
    out = {}
    for m in re.finditer(r"(?:target_palettes|palette_buffer)\[\w+ \+ (\d+)\] = (\w+)\[", body):
        base, arr = int(m.group(1)), m.group(2)
        mm = re.fullmatch(r"g_word_([0-9A-F]{6})", arr)
        if mm:
            vals = [rom.w(int(mm.group(1), 16) + 2 * c) for c in range(16)]
        else:
            ma = re.search(r"static const u?int16 %s\[16\] = \{([^}]*)\}" % re.escape(arr), t)
            if not ma:
                continue
            vals = [int(x, 0) & 0xFFFF for x in ma.group(1).replace("\n", " ").split(",") if x.strip()]
        for c in range(16):
            out[base + c] = vals[c]
    return out


# colores que un enemigo cicla en su línea de palette_buffer desde su gancho de dibujo (enemy_gfx_drawn_hook): por init
# (banco, dirección), (función del gancho, primer color de la línea, cuántos, tabla en la ROM, pasos). Valen como momentos
# (boss_moments): sin ellos los índices del ciclo se juntaban con otros de igual color en la paleta de la sala y la
# Genesis no los mostraba (las caras de 9F11 no brillaban en rojo con la bola).
HOOK_PALETTES = {
    (0xA8, 0xE82E): ("BlueBrinstarFaceBlock_Func_1", 9, 4, 0xA8E7CC, 8),   # $A8:E86E: palette_buffer[línea + 9..12]
}


def hook_moments(rom, st, tilesets_ptr):
    """[{índice de palette_buffer: color}] de cada paso de los ciclos de HOOK_PALETTES de los enemigos del estado (la
    línea: la del enemigo en la lista de tiles, como LoadEnemyGfxIndexes $A0:8BF3)"""
    lines = {}
    e = 0xB40000 | tilesets_ptr
    while rom.w(e) != 0xFFFF:
        lines.setdefault(rom.w(e), rom.w(e + 2) & 0xF)
        e += 4
    out = []
    p = 0xA10000 | rom.w(0x8F0000 | (st + 8))
    seen = set()
    while rom.w(p) != 0xFFFF:
        ed = rom.w(p)
        a = 0xA00000 | ed
        hk = HOOK_PALETTES.get((rom.d[rom.off(a + 0x0C)], rom.w(a + 0x12)))
        if hk and ed in lines and ed not in seen:
            seen.add(ed)
            _, first, n, tab, steps = hk
            base = 128 + 16 * lines[ed] + first
            for s in range(steps):
                m = {base + c: rom.w(tab + 2 * (n * s + c)) for c in range(n)}
                if s < len(out):
                    out[s].update(m)
                else:
                    out.append(m)
        p += 16
    return out


def boss_of(rom, st):
    """(clave de BOSS_PALETTES, momentos [{índice: color}]) si la población del estado tiene un jefe con colores
    propios; si no, None"""
    p = 0xA10000 | rom.w(0x8F0000 | (st + 8))
    while rom.w(p) != 0xFFFF:
        e = 0xA00000 | rom.w(p)
        k = (rom.d[rom.off(e + 0x0C)], rom.w(e + 0x12))
        if k in BOSS_PALETTES:
            return k
        p += 16
    return None


def boss_line(rom, st, room_keys):
    """el jefe del estado (boss_of) si se dibuja en la sala (tiene claves de su banco en room_keys, read_logs): su
    estado usa la línea BOSS_LINE para los objetos y la sala va en una línea"""
    bk = boss_of(rom, st)
    return bk if bk and any(k[0] == "e" and int(k[1], 16) == bk[0] for k in room_keys) else None


def boss_moments(rom, boss, area):
    tab = BOSS_PALETTES[boss]
    cur, moments = {}, []
    for group in tab.get(area, tab[None]):
        for name in group:
            if isinstance(name, tuple):
                a, first, n = name
                cur.update({first + c: rom.w(a + 2 * c) for c in range(n)})
            else:
                cur.update(fn_palettes(rom, boss[0], name))
        moments.append(dict(cur))
    return moments


def sat(g):
    """saturación de un color de la Genesis (niveles 0-7): el canal más alto menos el más bajo, en niveles del DAC"""
    c = [mkmd.DAC_LEVELS[v] if hasattr(mkmd, 'DAC_LEVELS') else v * 36 for v in g]
    return max(c) - min(c)


def opponent(g):
    """un color de la Genesis (niveles 0-7) en el plano de tono (niveles del DAC): (R - G, (R + G) / 2 - B)"""
    c = [mkmd.DAC_LEVELS[v] if hasattr(mkmd, 'DAC_LEVELS') else v * 36 for v in g]
    return c[0] - c[1], (c[0] + c[1]) / 2 - c[2]


# tono distinto al juntar colores de objetos (merge_colors): dos colores con croma (al menos HUE_MIN) suman HUE_W x el
# croma menor x (1 - coseno del ángulo entre sus tonos). Con los niveles del DAC un rosado claro queda cerca en RGB de
# un verde claro o de un blanco azulado y se juntaban: los piratas de pared de 975C (paleta 9 de sprites, rosados
# 153-155) salían verdes
HUE_W = float(os.environ.get("MM_HUE_W", "2"))
HUE_MIN = 16
HUE_SAT = 64
HUE_C = float(os.environ.get("MM_HUE_C", "1"))


def hue_cost(a, b):
    (xa, ya), (xb, yb) = opponent(a), opponent(b)
    ca, cb = (xa * xa + ya * ya) ** 0.5, (xb * xb + yb * yb) ** 0.5
    lost = HUE_C * max(0.0, max(ca, cb) - HUE_SAT) if min(ca, cb) < HUE_MIN else 0.0   # (un color muy saturado a un
    if min(ca, cb) < HUE_MIN:                                                          # gris: el magenta de las recargas)
        return lost
    cos = (xa * xb + ya * yb) / (ca * cb)
    return min(ca, cb) * -cos if cos < 0 else 0.0   # (solo tonos opuestos: rosado y verde)


def merge_colors(counts, vec, cap, sqrt_w=False, keep=frozenset(), solo=frozenset(), chroma=False, pinned=frozenset()):
    """agrupa los índices de counts (índice -> píxeles) en a lo sumo cap colores: los de igual color (en todos los
    momentos, vec) se comparten; si sobran, se juntan los dos más parecidos (pesando por píxeles). Al juntar, queda
    el de keep si hay uno (los colores que cicla un enemigo: así el lugar sigue cambiando como en el SNES). Los de
    pinned (COMMON_ANCHORS) no se juntan entre ellos y, si se juntan con otro, quedan ellos. Devuelve
    (representante de cada índice, píxeles por representante, fusiones, costo)"""
    rep, groups = {}, {}
    for i in sorted(counts, key=lambda i: (i not in pinned, -counts[i])):
        v = vec(i)
        if v in groups:
            rep[i] = groups[v]
        else:
            groups[v] = i
            rep[i] = i
    alive = {i: counts[i] for i in groups.values()}
    for i, r in rep.items():
        if r != i:
            alive[r] += counts[i]
    merged, cost = 0, 0.0
    cnt0 = dict(alive)                                    # (píxeles de cada color de partida)
    members = {i: [i] for i in alive}                     # (los colores de partida que ya van en cada uno)
    dcache = {}

    def dist(i, j):
        if (i, j) not in dcache:
            vi, vj = vec(i), vec(j)
            d = sum(color_dist(x, y) for x, y in zip(vi, vj))
            if chroma:                                    # (la saturación: un gris no va con un verde si hay otro gris;
                # el polvo de la sala de Kraid salía verde oscuro)
                d += 2 * sum(abs(sat(x) - sat(y)) for x, y in zip(vi, vj))
            d += HUE_W * sum(hue_cost(x, y) for x, y in zip(vi, vj))
            dcache[(i, j)] = dcache[(j, i)] = d
        return dcache[(i, j)]
    while len(alive) > cap:
        best = None
        al = sorted(alive)
        for a_ in range(len(al)):
            for b_ in range(a_ + 1, len(al)):
                ia, ib = al[a_], al[b_]
                if ia in pinned and ib in pinned:
                    continue
                kp, drop = (ia, ib) if alive[ia] >= alive[ib] else (ib, ia)
                if drop in keep and kp not in keep:
                    kp, drop = drop, kp
                if drop in pinned:
                    kp, drop = drop, kp
                # pesa lo que cambia de color: cada color de partida del que se va, con sus píxeles, hasta el que queda.
                # (con la distancia entre los dos que quedaban y el más chico, se armaban cadenas: el azul de las
                # llamas de Dragon Rock iba a un azul grisáceo, después al gris de las rocas; y con un ancla, que casi
                # no pesa, los rosados del Geruta de A788 iban al magenta de lo que se suelta)
                w = sum(dist(m, kp) * (cnt0[m] ** 0.5 if sqrt_w else cnt0[m]) for m in members[drop])
                if ia in solo or ib in solo:              # (BOSS_SOLO: al final)
                    w = w * 1e6 + 1e6
                if best is None or w < best[0]:
                    best = (w, kp, drop)
        w, kp, drop = best
        if os.environ.get("MM_MDBG"):
            print("   junta", drop, "->", kp, [vec(drop), vec(kp)], "w %.0f" % w, file=sys.stderr)
        alive[kp] += alive.pop(drop)
        members[kp] += members.pop(drop)
        for i in rep:
            if rep[i] == drop:
                rep[i] = kp
        merged += 1
        cost += w
    # cada grupo queda con el color que menos cambia el total (el de más píxeles no siempre: en Dragon Rock el gris
    # azulado de las rocas se quedaba con los azules de las llamas y salían grises); las anclas y los que ciclan, ellos
    for kp in list(alive):
        ms = members[kp]
        if len(ms) < 2 or kp in pinned or kp in keep or any(m in pinned or m in keep for m in ms):
            continue
        nk = min(ms, key=lambda c: (sum(dist(m, c) * (cnt0[m] ** 0.5 if sqrt_w else cnt0[m]) for m in ms), c != kp))
        if nk != kp:
            alive[nk] = alive.pop(kp)
            members[nk] = members.pop(kp)
            for i in rep:
                if rep[i] == kp:
                    rep[i] = nk
    return rep, alive, merged, cost


def merge_colors_ph(counts, pmask, vec, cap, moms, sqrt_w=False, keep=frozenset(), solo=frozenset(), pinned=frozenset(),
                    phw=(1.0, 1.0), own=(), follow2=frozenset(), sep2=frozenset()):
    """merge_colors con dos fases (COLOR_PHASES): cada grupo tiene un color por fase, el de sus índices que se dibujan
    en ella (pmask: bit 1 la fase 1, bit 2 la 2); dos índices de fases distintas juntos no cuestan nada. moms: los
    momentos (de vec) de cada fase; phw: el peso de cada una; own: juegos de índices que van juntos en un grupo propio
    (sin los fijos de pinned); follow2: índices que, si están en un grupo, le dan su color en la fase 2 (antes que los
    fijos: colores que el juego cambia en esa fase); sep2: índices de la fase 2 que no van con los de follow2 (no deben
    cambiar con ellos). Devuelve (grupo de cada índice, píxeles por grupo, fusiones, costo,
    {grupo: (índice de la fase 1, índice de la fase 2)}, 0xFFFF si no se dibuja en ella)"""
    w = (lambda i: counts[i] ** 0.5) if sqrt_w else (lambda i: counts[i])
    dc = {}

    def dist(i, j, ph):
        if i == j:
            return 0.0
        k = (i, j, ph) if i < j else (j, i, ph)
        if k not in dc:
            vi, vj = vec(i), vec(j)
            dc[k] = phw[ph] * sum(color_dist(vi[t], vj[t]) + HUE_W * hue_cost(vi[t], vj[t]) for t in moms[ph])
        return dc[k]

    def info(ms):                                         # (costo, representante por fase)
        tot, reps = 0.0, [None, None]
        for ph in (0, 1):
            act = [m for m in ms if pmask[m] >> ph & 1]
            if not act:
                continue
            pref = (sorted((m for m in act if m in follow2), key=lambda m: -counts[m]) if ph else []) or \
                [m for m in act if m in pinned] or [m for m in act if m in keep]
            r = pref[0] if pref else min(act, key=lambda c: (sum(dist(m, c, ph) * w(m) for m in act), -counts[c], c))
            reps[ph] = r
            tot += sum(dist(m, r, ph) * w(m) for m in act)
        return tot, reps
    groups = {}                                           # (los de igual color en todos los momentos, juntos)
    byv = {}
    ownof = {i: min(o_) for o_ in own for i in o_ if i in counts}
    for i in sorted(counts, key=lambda i: (i not in pinned, -counts[i])):
        g = ownof[i] if i in ownof else byv.setdefault(vec(i), i)
        groups.setdefault(g, []).append(i)
    owng = set(ownof.values())

    def bad(ms):                                          # (un grupo propio con un fijo; los de sep2 con los de follow2)
        return any(m in ownof for m in ms) and any(m in pinned for m in ms) or \
            any(m in follow2 and pmask[m] & 2 for m in ms) and any(m in sep2 and pmask[m] & 2 for m in ms)
    ginfo = {g: info(ms) for g, ms in groups.items()}
    pc = {}
    merged, cost = 0, 0.0
    while len(groups) > cap:
        best = None
        gl = sorted(groups)
        for a_ in range(len(gl)):
            for b_ in range(a_ + 1, len(gl)):
                ga, gb = gl[a_], gl[b_]
                if (ga, gb) not in pc:
                    ma, mb = groups[ga], groups[gb]
                    if any(m in pinned for m in ma) and any(m in pinned for m in mb) or bad(ma + mb):
                        pc[(ga, gb)] = None
                    else:
                        d = info(ma + mb)[0] - ginfo[ga][0] - ginfo[gb][0]
                        if any(m in solo for m in ma + mb):
                            d = d * 1e6 + 1e6
                        pc[(ga, gb)] = d
                d = pc[(ga, gb)]
                if d is not None and (best is None or d < best[0]):
                    best = (d, ga, gb)
        d, ga, gb = best
        groups[ga] += groups.pop(gb)
        ginfo[ga] = info(groups[ga])
        del ginfo[gb]
        pc = {k: v for k, v in pc.items() if ga not in k and gb not in k}
        merged += 1
        cost += d
    # (después, de a uno: cada índice al grupo, o a un lugar libre, que baje el costo; la fusión de a pares deja grupos
    # con el mismo color en una fase, dos blancos, y la bebé y la pierna juntas)
    gl = [list(ms) for ms in groups.values()]
    gc = [info(ms)[0] for ms in gl]
    for _ in range(int(os.environ.get("MM_PH_ITERS", "20"))):
        moved = False
        for a_ in range(len(gl)):
            for m in list(gl[a_]):
                if m in pinned or m in ownof or m not in gl[a_] or len(gl[a_]) == 1:
                    continue
                rest = [x for x in gl[a_] if x != m]
                ca = info(rest)[0]
                best = (0.0, None, None)
                for b_ in range(len(gl) + (len(gl) < cap)):
                    if b_ == a_:
                        continue
                    nb = (gl[b_] if b_ < len(gl) else []) + [m]
                    if bad(nb):
                        continue
                    if any(x in solo for x in nb) and len(nb) > 1 and m not in solo and b_ < len(gl):
                        continue
                    cb = info(nb)[0]
                    d = ca + cb - gc[a_] - (gc[b_] if b_ < len(gl) else 0.0)
                    if d < best[0] - 1e-9:
                        best = (d, b_, (ca, cb))
                if best[1] is not None:
                    b_ = best[1]
                    if b_ == len(gl):
                        gl.append([])
                        gc.append(0.0)
                    gl[a_] = rest
                    gl[b_] = gl[b_] + [m]
                    gc[a_], gc[b_] = best[2]
                    cost += best[0]
                    moved = True
        if not moved:
            break
    groups = {min(ms): ms for ms in gl if ms}
    ginfo = {g: info(ms) for g, ms in groups.items()}
    if os.environ.get("MM_PH_DBG"):
        for g, ms in groups.items():
            print("  grupo", ginfo[g][1], [(m, pmask[m], round(counts[m], 1)) for m in sorted(ms)], file=sys.stderr)
    rep, alive, srcs = {}, {}, {}
    for g, ms in groups.items():
        r = ginfo[g][1]
        gid = r[0] if r[0] is not None else r[1]
        srcs[gid] = tuple(0xFFFF if x is None else x for x in r)
        alive[gid] = sum(counts[m] for m in ms)
        for m in ms:
            rep[m] = gid
    return rep, alive, merged, cost, srcs


# el rayo arco iris de Mother Brain (md_rbeam.c): sus sprites van con el color 14 de la línea 3, que en su sala no
# usa ningún enemigo (cada cuadro lleva el COLDATA del SNES)
RAINBOW_ROOMS = {0xDD58}
RAINBOW_SLOT = 14
CONE_SLOTS = (14, 15)  # modo sombra/luz (md_cone.c): en los sprites, el 14 de la línea 3 aclara y el 15 oscurece
# proyectiles de Samus (misiles, bombas, explosiones, estelas: mkmd.zebes_proj_keys) en cada sala, con los colores de
# la sala (su paleta 5 del SNES, la común, no tiene lugar fijo). Pesan poco al juntar colores: si no alcanzan los 10
# lugares, ceden ellos y no los enemigos.
SAMUS_PROJ_WEIGHT = 1 / 64
# proyectiles de los enemigos: pocos cuadros (pocas claves) y chicos, pero son los ataques que hay que ver; con su
# peso de píxeles, las llamas azules de las caras de Dragon Rock cedían su lugar y salían del gris de las rocas
EPROJ_WEIGHT = 12
# lo que sueltan los enemigos (EprojInit_F337, $86:EF29: eproj_gfx_idx = 0, la paleta 5 del SNES, la común) y los
# proyectiles de Samus con esos colores: antes se juntaban con los de los enemigos de cada sala y el mismo misil salía
# de otro color en cada una. Los colores de la paleta 5 que usan (blanco 1, magentas 5-7, verdes 8-10, grises 11-14)
# van a 5 anclas fijas, iguales en todas las salas: no se juntan entre ellas ni ceden su lugar (un enemigo de color
# parecido puede compartir el ancla). La paleta 5 no cambia en el juego (salvo el 15, que no usan).
COMMON_ANCHORS = {
    209: (209,),                                  # 7F5A blanco
    213: (213, 214),                              # 7C1D, 5814 magentas
    216: (216, 217, 218),                         # 3BE0, 2680, 1580 verdes
    219: (219, 220),                              # 5294, 39CE grises
    221: (221, 222, 215),                         # 2108, 2484 grises oscuros y 300A magenta oscuro
}
COMMON_PIN = {i: a for a, g in COMMON_ANCHORS.items() for i in g}


# claves opcionales por sala (zkeys.log: eprojopt, la explosión de muerte por contacto de mkzkeys.py): si con ellas los
# objetos de la sala no entran juntando piezas, van afuera (build); así no pasan la sala a los tiles del SNES
OPT_KEYS = {}


def read_logs(paths):
    """registros de dibujo -> {sala: set((banco, sm, pal, tiles))} (solo enemigos con spritemap normal)"""
    keys = {}
    for p in paths:
        for l in Path(p).read_text().splitlines():
            f = l.split()
            if len(f) == 6 and f[1] == "enemy":
                k = ("e", f[2], f[3], f[4], f[5])                 # banco, spritemap, paleta, tiles
            elif len(f) == 5 and f[1] == "sprobj":
                k = ("s", f[2], f[3], f[4])                       # objeto de sprite ($B4): spritemap, paleta, tiles
            elif len(f) == 4 and f[1] in ("eproj", "eprojopt"):
                k = ("p", f[2], f[3])                             # proyectil enemigo: spritemap ($8D), tiles y paleta
                if f[1] == "eprojopt":                            # (opcional: OPT_KEYS)
                    OPT_KEYS.setdefault(int(f[0], 16), set()).add(k)
            elif len(f) == 6 and f[1] == "enemyext" and f[4] not in ("0000", FROZEN_PAL):
                k = ("x", f[2], f[3], f[4], f[5])                 # spritemap extendido entero (convert_state: EXT_KEYS)
            else:
                continue
            room = int(f[0], 16)
            if room >= 0xDF45 and room <= 0xE0B5 or room >= 0xC000 and room < 0xC100:
                continue                                          # Ceres y cinemáticas: mkmd.py
            keys.setdefault(room, set()).add(k)
    return keys


def read_state_logs(path=Path(__file__).resolve().parents[2] / "res" / "snes_ref" / "zdraw_estados.log"):
    """claves de un estado de sala (zdraw_estados.log: como zdraw.log con el estado en vez de la sala) -> {estado: set}.
    Van solo en ese estado: en los demás de la sala cambiarían la fusión de colores y las piezas (la nave al llegar)"""
    if not Path(path).exists():
        return {}
    tmp = Path(path).read_text().splitlines()
    out = {}
    for l in tmp:
        if l.startswith("#"):
            continue
        f = l.split()
        k = None
        if len(f) == 6 and f[1] == "enemy":
            k = ("e", f[2], f[3], f[4], f[5])
        elif len(f) == 5 and f[1] == "sprobj":
            k = ("s", f[2], f[3], f[4])
        elif len(f) == 4 and f[1] == "eproj":
            k = ("p", f[2], f[3])
        if k:
            out.setdefault(int(f[0], 16), set()).add(k)
    return out


# tiles que un jefe copia por la cola de VRAM en distintos momentos de la pelea en los mismos lugares (Mother Brain: las
# patas, la bebé, el cadáver): res/snes_ref/zvram.log tiene, por clave de enemigo, las copias hechas la última vez que
# se dibujó (registradas en el PC con MM_DRAWLOG, líneas vwq); cada clave se convierte con esa VRAM
# tiles que el código de un enemigo copia a la VRAM de sprites por la cola antes de dibujar ciertas claves (no los
# carga la sala): {sala: (banco, paleta de las claves, tabla de destinos, tabla de orígenes, banco de origen, tamaño)}.
# Crocomire (A98D): al hundirse, Crocomire_Func_71 ($A4:990A) sube el esqueleto de a 512 bytes por cuadro desde $AD
# (g_word_A499D9) a la base de sprites (OBSEL 3: 0x6000) + g_word_A499CB hasta 0xFFFF, y lo dibuja con la paleta 0
# (palette_index = 0). La sala vencida no copia nada (Crocomire_Init): la pose final usa solo tiles que ya coinciden
CODE_VRAM_KEYS = {0xA98D: ("A4", "0000", 0xA499CB, 0xA499D9, 0xAD, 0x200)}
# las listas de instrucciones que pone ese código (Crocomire_Func_71/72/88: el esqueleto corriendo, cayendo y quieto;
# Crocomire_Init en la sala vencida): solo las piezas de sus tablas usan esos tiles (code_vram_parts)
CODE_VRAM_LISTS = {0xA98D: (0xA4E14A, 0xA4E158, 0xA4E1CC)}
# juegos de objetos por fase (md_zebes.c, zebes_phase): {estado: (estado de la fase, origen en la cola de VRAM que la
# empieza)}. En la Genesis no entran juntos el cuerpo vivo de Crocomire y su esqueleto; el SNES tampoco los tiene
# juntos: Crocomire_Func_71 pisa los tiles del vivo. La Genesis cambia de juego con la primera copia ($AD:A600)
PHASE_SETS = {0xA99F: (0x1A99F, 0xADA600)}


# proyectiles que usan tiles que el código del jefe sube por la cola de VRAM (ProcessSpriteTilesTransfers $A9:C5BE: tablas
# de (tamaño, origen largo, destino en palabras) terminadas en 0). Mother Brain: al empezar la huida
# (MotherBrain_Phase3_Death_16_StartEscape) sube $AB:F400 a los tiles 0x100-0x11F, los de los restos de la puerta que
# explota ($8D:969B-96CC); sin la copia salían con los tiles del cuerpo de la carga (anillos grandes)
# La segunda tabla ($A9:8F8F) son los tiles de las piernas (MotherBrainBody_FakeDeath_Ascent_10_LoadLegTiles $A9:8DB4):
# los sube al terminar la falsa muerte; los proyectiles de la fase 1 que tocan esos tiles (los caños que caen, las
# torretas y sus balas: COLOR_PHASES p1) se dibujan antes, con los de la sala. Con la copia, los caños salían como
# bloques oscuros con motas. {sala: ((tabla, solo para las claves que no son de la fase 1), ...)}
EPROJ_VRAM_COPIES = {0xDD58: ((0xA9902F, False), (0xA98F8F, True))}


def eproj_vram_copies(rom, room, keys):
    tabs = []
    phc = COLOR_PHASES.get(room)
    for a, late in EPROJ_VRAM_COPIES[room]:
        cps = []
        while rom.w(a):
            cps.append((rom.w(a + 2) | rom.d[rom.off(a + 4)] << 16, rom.w(a), rom.w(a + 5)))
            a += 7
        cps = tuple(cps)
        tabs.append((cps, {(dst - SNES_OBJ_BASE) // 16 + j for (_, size, dst) in cps for j in range(size // 32)}, late))
    out = {}
    for k_ in keys:
        if k_[0] != "p":
            continue
        sm = 0x8D0000 | int(k_[1], 16)
        n = rom.w(sm)
        if not 1 <= n <= 64:
            continue
        ts = set()
        for i in range(n):
            b = rom.bytes(sm + 2 + 5 * i, 5)
            t = b[3] | (b[4] & 1) << 8
            ts |= {t, t + 1, t + 16, t + 17} if b[1] & 0x80 else {t}
        for cps, hit, late in tabs:           # (la primera tabla que toca sus tiles)
            if late and phc and phc["p1"](k_):
                continue
            if ts & hit:
                out[k_] = cps
                print(f"  sala {room:04X}: proyectil {k_} con la copia de {cps[0][0]:06X}", file=sys.stderr)
                break
    return out


def code_vram_parts(rom, room):
    """spritemaps de las piezas de las tablas (spritemaps extendidos: n, y n x (x, y, spritemap, caja)) que muestran
    las listas de CODE_VRAM_LISTS; la lista se recorre de a (tiempo, tabla) y las instrucciones (>= 0x8000) se saltan
    hasta la primera que no es del enemigo"""
    out = set()
    for L in CODE_VRAM_LISTS.get(room, ()):
        bank = L & 0xFF0000
        p = L
        for _ in range(64):
            t = rom.w(p)
            if t >= 0x8000:
                p += 2
                continue
            tab = bank | rom.w(p + 2)
            n = rom.w(tab)
            if not 1 <= n <= 32:
                break
            for i in range(n):
                sm = rom.w(tab + 2 + 8 * i + 4)
                if sm >= 0x8000 and 1 <= rom.w(bank | sm) < 0x80:
                    out.add("%04X" % sm)
            p += 4
    return out


def code_vram_copies(rom, room, keys):
    bank, pal, tdst, tsrc, sbank, size = CODE_VRAM_KEYS[room]
    cps, i = [], 0
    while rom.w(tdst + 2 * i) != 0xFFFF and i < 64:
        cps.append(((sbank << 16) | rom.w(tsrc + 2 * i), size, 0x6000 + rom.w(tdst + 2 * i)))
        i += 1
    cps = tuple(cps)
    parts = code_vram_parts(rom, room)
    return {k_: cps for k_ in keys if k_[0] == "e" and k_[1] == bank and k_[3] == pal and k_[2] in parts}


def read_key_vram(path=Path(__file__).resolve().parents[2] / "res" / "snes_ref" / "zvram.log"):
    """{sala: {("e", banco, sm, paleta, tiles): ((origen, tamaño, destino en palabras), ...)}}"""
    out = {}
    if not Path(path).exists():
        return out
    for l in Path(path).read_text().splitlines():
        f = l.split()
        if len(f) == 7 and f[1] == "kvram":
            cps = tuple((int(a, 16), int(b, 16), int(c, 16)) for a, b, c in (x.split(":") for x in f[6].split(",")))
            out.setdefault(int(f[0], 16), {})[("e", f[2], f[3], f[4], f[5])] = cps
    return out


# colores de los sprites con la sala en marcha (res/snes_ref/zpal.log): las líneas que la sala carga después de entrar
# con efectos de paleta (las estatuas de Tourian y sus gemas); se usan en vez de las de la carga. El registro solo dice
# de dónde salen en la ROM (línea de la CGRAM, dirección de sus 16 colores), medido contra la CGRAM del SNES
def read_room_pal(rom, path=Path(__file__).resolve().parents[2] / "res" / "snes_ref" / "zpal.log"):
    out = {}
    if Path(path).exists():
        for l in Path(path).read_text().splitlines():
            f = l.split()
            if len(f) == 4 and f[1] == "spal":
                ln, src = int(f[2]), int(f[3], 16)
                for c in range(16):
                    out.setdefault(int(f[0], 16), {})[ln * 16 + c] = rom.w(src + 2 * c)
    return out


def enemy_vram(rom, tilesets_ptr):
    """VRAM de los sprites (bytes 0xC000-0xFFFF del SNES) y paletas de la sala (índice 128..255 -> BGR555)"""
    vram = bytearray(0x10000)
    pal = {}
    # sprites comunes (LoadStdBG3andSpriteTilesClearTilemaps $82:82E2: $9A:D200 -> VRAM $6000) y sus colores
    # (línea 0: $9A:FC00; línea 5: la paleta inicial $9A:8000): explosiones, humo, gotas...
    vram[0xC000:0xC000 + 0x2E00] = rom.bytes(0x9AD200, 0x2E00)
    for c in range(16):
        pal[128 + c] = rom.w(0x9AFC00 + 2 * c)
        pal[208 + c] = rom.w(0x9A8000 + 2 * (208 + c))
    # el rayo (UpdateBeamTilesAndPalette $90:AC8D): sus colores, la línea 6 (kBeamPalettePtrs $90:C3C9; los del rayo
    # normal: el destello de la carga usa el color 6). Sus 8 tiles ($6300, tiles 0x30-0x37) no los usa ninguna clave
    # de sala: los rayos van en el juego común (mkmd.beam_common, docs/57)
    for c in range(16):
        pal[224 + c] = rom.w(0x900000 | (rom.w(0x90C3C9) + 2 * c))
    off = 2048
    e = 0xB40000 | tilesets_ptr
    while True:
        ed, dst = rom.w(e), rom.w(e + 2)
        if ed == 0xFFFF:
            break
        b = 0xA00000 | ed
        size = rom.w(b)
        pptr = rom.w(b + 2)
        bank = rom.d[rom.off(b + 0x0C)]
        tp = rom.w(b + 0x36) | rom.d[rom.off(b + 0x38)] << 16
        line = ((dst & 0xFF) + 8) * 16
        for c in range(16):
            pal[line + c] = rom.w((bank << 16) | (pptr + 2 * c))
        o = ((dst & 0x3000) >> 3) if size & 0x8000 else off
        n = size & 0x7FFF
        data = rom.bytes(tp, n)
        a = 0xD800 + o                     # 7E:7000 -> VRAM 0x6C00 (palabras) = 0xD800 (bytes)
        vram[a:a + n] = data[:max(0, min(n, 0x10000 - a))]
        if not size & 0x8000:
            off += size
        e += 4
    return bytes(vram), pal


COMPOSE_MIN = 6        # spritemaps de 6 piezas o más: se arman con sprites de hasta 32x32 (ver compose)
# (en el juego de una fase que no entra con todo junto: los proyectiles que se juntan además de las piezas del
# enemigo. Crocomire: los trozos de la pared de picos, $86:90C1 -> $8D:8110, y el polvo que levanta, $8D:AC9B-AD08)
PHASE_EPROJ = {0xA98D: {0x8110, 0xAC9B, 0xACA2, 0xACAE, 0xACBF, 0xACD5, 0xACEB, 0xACFC, 0xAD08}}
# (los colores que el código pone antes de la fase: los juegos de colores miran palette_buffer al empezar la sala, y en
# la fase esos índices tienen otros. Crocomire: Crocomire_Func_70 ($A4:9859) escribe $A4:B91D en 176-191 al terminar de
# derretirse y Crocomire_Func_71 ($A4:990A) $A4:B8FD en 144-159, el esqueleto; con los de la sala sus 10 colores se
# juntaban en uno con el polvo y los trozos). (origen, primer índice, cuántos)
PHASE_PAL = {0xA98D: ((0xA4B91D, 176, 16), (0xA4B8FD, 144, 16))}
PHASE_COMPOSE_MIN = int(os.environ.get("MM_PHASE_COMPOSE_MIN", "2"))   # (los juegos por fase, PHASE_SETS)


def cover_bands(img, band=32, alpha=0.1):
    """como mkintro.cover, pero ninguna caja cruza el borde de una franja de "band" líneas: así en cada línea de la
    pantalla los sprites de la imagen no se encimen (la Genesis dibuja hasta 256 puntos de sprites por línea en H32;
    lo que pasa de ahí no se ve: el hueco gris de la nave)"""
    M = 32
    Hh, Ww = img.shape
    pad = np.zeros((Hh + 2 * M, Ww + 2 * M), img.dtype)
    pad[M:M + Hh, M:M + Ww] = img
    todo = pad > 0
    out = []
    while todo.any():
        ys, xs = np.nonzero(todo)
        y, x = ys[0], xs[0]
        y = M + ((y - M) // 8) * 8               # cajas en la cuadrícula de 8 líneas
        end = ((y - M) // band + 1) * band + M
        best = None
        for w in range(1, 5):
            for h in range(1, 5):
                if y + h * 8 > end:
                    break
                for left in range(x - w * 8 + 1, x + 1):
                    n = int(todo[y:y + h * 8, left:left + w * 8].sum())
                    key = (n - alpha * w * h * 64, -w * h)
                    if best is None or key > best[0]:
                        best = (key, left, w, h)
        if best is None:                       # menos de 8 líneas hasta el borde: una caja de 1 tile de alto
            best = (None, x, 1, 1)
        _, left, w, h = best
        todo[y:y + h * 8, left:left + w * 8] = False
        out.append((left - M, y - M, w, h))
    return out, pad, M


def line_dots(recs):
    """puntos de sprites por línea de un spritemap (y, tamaño, atributos, x)"""
    dots = Counter()
    for (y, size, attr, x) in recs:
        w, h = ((size >> 10) & 3) + 1, ((size >> 8) & 3) + 1
        for yy in range(y, y + 8 * h):
            dots[yy] += 8 * w
    return max(dots.values()) if dots else 0


def tbits(tile):
    """el número de tile en el atributo: 11 bits; por cuadro (base 0, STREAM_ROOMS) el estado entero puede pasar de
    2047 tiles (cada clave se renumera desde 0 en stream_entries): lo de más arriba va en los bits 16 en adelante"""
    return (tile & 0x7FF) | ((tile >> 11) << 16)


def tnum(attr):
    """(stream_entries) el número de tile de un atributo con tbits"""
    return (attr & 0x7FF) | ((attr >> 16) << 11)


def compose(bank, pieces, maps, lines):
    """Un spritemap grande con menos sprites: la Genesis muestra 64 sprites (el SNES, 128) y 16 por línea (el SNES,
    32). Las piezas se dibujan en una imagen por prioridad (las primeras del spritemap encima, como en el SNES) y la
    imagen se cubre con sprites de 1-4 x 1-4 tiles (cover). Si la imagen es simétrica (la nave), se cubre la mitad
    izquierda y la derecha es la misma con el giro horizontal: los mismos tiles.
    lines: la línea de la CRAM de cada pieza (BOSS_LINE o OBJ_LINE). Hay una imagen por (prioridad, línea); cada
    punto va solo en la de la pieza que queda encima (la primera del spritemap que lo pinta), como el SNES y la
    Genesis resuelven sprites encimados por su orden."""
    from mkintro import cover
    xs, ys = [], []
    for (x, y, at, p, big, pxs) in pieces:
        dx = x & 0x1FF
        dx = dx - 0x200 if dx >= 0x100 else dx
        n = 16 if big else 8
        xs += [dx, dx + n]
        ys += [y, y + n]
    ox, oy = min(xs), min(ys)
    W, H = max(xs) - ox, max(ys) - oy
    img = np.zeros((H, W), np.int32)                 # colores de la pieza de encima
    lay = np.full((H, W), -1, np.int32)               # capa (prioridad * 4 + línea) de la pieza de encima
    for (x, y, at, p, big, pxs), mp, ln in reversed(list(zip(pieces, maps, lines))):
        dx = x & 0x1FF
        dx = dx - 0x200 if dx >= 0x100 else dx
        n = 2 if big else 1
        blk = np.zeros((8 * n, 8 * n), np.int32)
        for i, m in enumerate(mp):
            cx, cy = i // n, i % n
            blk[cy * 8:cy * 8 + 8, cx * 8:cx * 8 + 8] = m
        if (at >> 14) & 1:
            blk = blk[:, ::-1]
        if (at >> 15) & 1:
            blk = blk[::-1, :]
        prio = 1 if ((at >> 12) & 3) == 3 or os.environ.get("MM_ZOBJ_ALLHI") else 0
        sub = (slice(y - oy, y - oy + 8 * n), slice(dx - ox, dx - ox + 8 * n))
        np.copyto(img[sub], blk, where=blk > 0)
        np.copyto(lay[sub], prio * 4 + ln, where=blk > 0)
    recs = []
    for key in sorted({int(v) for v in np.unique(lay) if v >= 0}, reverse=True):
        prio, ln = key >> 2, key & 3
        limg = np.where(lay == key, img, 0)
        cols = np.nonzero(limg.any(axis=0))[0]
        x0, x1 = int(cols[0]), int(cols[-1]) + 1
        limg = limg[:, x0:x1]
        w = x1 - x0
        sym = w % 2 == 0 and np.array_equal(limg, limg[:, ::-1])
        half = limg[:, :w // 2] if sym else limg
        boxes, pad, M = cover_bands(half)
        if os.environ.get('MM_COMPOSE_DBG'):
            print('    capa', prio, ln, 'img', limg.shape, 'sym', sym, 'cajas', boxes, 'oy', oy, file=sys.stderr)
        for bx, by, bw, bh in boxes:
            run = [pad[by + M + cy * 8:by + M + cy * 8 + 8, bx + M + cx * 8:bx + M + cx * 8 + 8]
                   for cx in range(bw) for cy in range(bh)]
            mir = [pad[by + M + cy * 8:by + M + cy * 8 + 8, bx + M + cx * 8:bx + M + cx * 8 + 8][:, ::-1]
                   for cx in reversed(range(bw)) for cy in range(bh)]
            jm = b"".join(genesis_tile_bytes(t) for t in mir)
            if jm in bank.index:
                tile, hf = bank.index[jm], 1
            else:
                tile, hf = bank.add_exact(run), 0
            size = ((bw - 1) << 2 | (bh - 1)) << 8
            base = (prio << 15) | (ln << 13) | tbits(tile)
            recs.append((by + oy, size, base | hf << 11, bx + ox + x0))
            if sym:                                            # la mitad derecha: la misma caja girada
                mx = w - (bx + bw * 8)
                recs.append((by + oy, size, base | (hf ^ 1) << 11, mx + ox + x0))
    return recs


def zkey(k):
    """clave de la Genesis (md_zebes.c, zebes_obj_find): enemigo (spritemap, paleta, tiles); proyectil
    (spritemap, tiles y paleta, 0x8000)"""
    if k[0] == "e":
        return (int(k[2], 16), int(k[3], 16), int(k[4], 16))
    if k[0] == "s":                                       # objetos de sprite: tiles | 0x4000
        return (int(k[1], 16), int(k[2], 16), int(k[3], 16) | 0x4000)
    if k[0] == "j":                                       # proyectil de Samus: (spritemap $93, 0, 0xC000)
        return (int(k[1], 16), 0, 0xC000)
    if k[0] == "t":                                       # estela del misil: (tile y atributo, 0, 0xC001)
        return (int(k[1], 16), 0, 0xC001)
    if k[0] == "v":                                       # contador de la huida: (spritemap $80, 0x0A00, 0xC002)
        return (int(k[1], 16), int(k[2], 16), 0xC002)
    return (int(k[1], 16), int(k[2], 16), 0x8000)


# cadáveres que se pudren (docs/59): el SNES cambia sus tiles en la RAM (bosses.c) y los sube por la cola de VRAM con
# tablas de (tamaño, origen, destino). Sus claves van pieza por pieza con tiles propios (cada tile de la Genesis es un
# tile del SNES) y la tabla "corpse" dice, por tile de la Genesis, de qué dirección de la RAM del SNES sale, con qué
# tabla de subida y con qué colores: md_zebes.c los rehace. Por sala: (claves que se suman a las del registro, tablas,
# peso de sus píxeles al juntar los colores de la línea de los objetos: el Torizo muerto es lo que más se ve en su sala;
# con peso 1 sus 15 grises quedaban en 4 lugares; otros spritemaps (banco, spritemap) con el mismo peso)
CORPSE = {
    0xDC65: ({("e", "A9", "D6E2", "0200", "0000"), ("e", "A9", "D761", "0000", "0000")},   # el Torizo muerto y su arena
             (0xA9D549, 0xA9D583), 16, ()),                                               # (DeadTorizo_Func_1)
    # la sala de la bebé: sidehoppers, zoomers, rippers y skrees muertos (ProcessCorpseRottingVramTransfers con la tabla
    # de cada uno, dms_var_53: la palabra 1 de sus estructuras $A9:DD68-DDF8). Las paletas, las de sus Init (0200 el
    # sidehopper que vive, 0E00 los demás: DeadSidehopper_Init_1, DeadZoomer_Init...); con las de 0A00 del registro
    # también, los objetos de la sala no entraban en la VRAM (esas quedan como siempre)
    0xDCB1: ({("e", "A9", sm, pal, "0000") for sm, pals in (
                 ("ED25", ("0200", "0E00")), ("ED4F", ("0200", "0E00")), ("EE86", ("0200",)),
                 ("ED79", ("0E00",)), ("ED85", ("0E00",)), ("ED91", ("0E00",)), ("ED9D", ("0E00",)),
                 ("EDA9", ("0E00",)), ("EDB5", ("0E00",)), ("EDCB", ("0E00",)), ("EDE1", ("0E00",))) for pal in pals},
             tuple(0xA90000 | t for t in (0xE0E0, 0xE10A, 0xE134, 0xE146, 0xE158, 0xE16A, 0xE17C, 0xE18E, 0xE1B0, 0xE1D2)), 8,
             (("A9", "F9A8"), ("A9", "FA40"), ("A9", "FAD8"))),            # (la bebé pesa como ellos: si no, su rojo se perdía)
    # Mother Brain: el cerebro muerto (MotherBrain_Phase3_Death_13: la tabla $A9:E1F4, sus tiles en 7E:9000). Su sala va
    # por cuadro (STREAM_ROOMS): la tabla va por entrada del juego común y tile dentro de ella (stream_entries)
    # Sus tiles iniciales salen de lo que copia MotherBrain_CorpseRottingInitFunc ($A9:E08B: $B7:CE00 -> 7E:9000; en la
    # VRAM de la conversión había otra cosa y el cerebro salía como un bloque blanco): (destino, origen, bytes)
    0xDD58: ({("e", "A9", "AD6D", "0E00", "0000")}, (0xA9E1F4,), 1, (),
             tuple((0x9000 + d, 0xB7CE00 + s_, n) for d, s_, n in ((0, 192, 0xC0), (0xE0, 704, 0xC0), (0x1C0, 1216, 0xC0),
                                                                  (0x2A0, 1728, 0xC0), (0x380, 2240, 0xE0), (0x460, 2752, 0xE0)))),
}
SNES_OBJ_BASE = 0x6000     # palabra de la VRAM del tile 0 de los sprites en las salas de Zebes (OBSEL)


def corpse_ram(rom, tables):
    """tile del SNES (0-0x1FF) -> (dirección de la RAM del SNES de sus 32 bytes, tabla de subida)"""
    out = {}
    for t in tables:
        a = t
        while rom.w(a):
            size, src, dst = rom.w(a), rom.w(a + 4), rom.w(a + 6)
            for o in range(0, size, 32):
                out[(dst - SNES_OBJ_BASE + o // 2) // 16] = (src + o, t & 0xFFFF)
            a += 8
    return out


def convert_state(rom, keys, tilesets_ptr, beam_slots, compose_min=None, slots=OBJ_SLOT_LIST, extra_pal=None, base=ZOBJ_BASE,
                  boss=None, vcopies=(), anim=(), vops=(), key_copies=None, bg_extra=None, corpse=None, room_line=None,
                  compose_only=None):
    """boss: (banco del jefe, momentos [{índice: color}]) en los estados con un jefe de BOSS_PALETTES: sus piezas de
    algunas paletas del SNES van en la línea BOSS_LINE (15 colores; se elige el reparto que menos junta).
    anim: los pasos de los ciclos de color de los enemigos (hook_moments), momentos sobre el último del jefe"""
    compose_min = compose_min or COMPOSE_MIN
    xkeys = sorted(k for k in keys if k[0] == "x")        # (los spritemaps extendidos: al final, con sus piezas)
    keys = [k for k in keys if k[0] != "x"]
    vram, pal = enemy_vram(rom, tilesets_ptr)
    if vcopies:                                           # copias de los PLMs (plm_sprite_copies)
        vram = bytearray(vram)
        for a, data in vcopies:
            vram[a:a + len(data)] = data[:0x10000 - a]
        vram = bytes(vram)
    if extra_pal:
        pal.update(extra_pal)
    if corpse and len(corpse) > 4 and corpse[4]:          # (cadáver con su imagen inicial en la RAM: la primera subida)
        ram = {}
        for (dst, src, n) in corpse[4]:
            for o, b in enumerate(rom.bytes(src, n)):
                ram[dst + o] = b
        cpatch = []
        for t in corpse[1]:
            a = t
            while rom.w(a):
                size, src, dst = rom.w(a), rom.w(a + 4), rom.w(a + 6)
                cpatch.append((2 * dst, bytes(ram.get(src + o, 0) for o in range(size))))
                a += 8
        vram = bytearray(vram)
        for a_, b_ in cpatch:
            vram[a_:a_ + len(b_)] = b_
        vram = bytes(vram)
    else:
        cpatch = []
    moments = boss[1] if boss else [{}]
    moments = moments + [{**moments[-1], **a} for a in anim]
    akeep = frozenset(i for a in anim for i in a)
    solo = BOSS_SOLO.get(boss[0], frozenset()) if boss else frozenset()
    bkeep = BOSS_KEEP.get(boss[0], frozenset()) if boss else frozenset()
    bank = mkmd.TileBank(base)
    # piezas de cada clave y colores que usan (por paleta del SNES de las piezas del jefe, para repartir las líneas)
    pieces = {}
    counts = Counter()
    phc = _phase_cols if boss else None                   # (COLOR_PHASES)
    pmask = Counter()                                     # índice -> fases en que se dibuja (1, 2: bits)
    bpmask = {}                                           # (las piezas del jefe, por paleta: según vayan a la línea)
    bcounts = {}                                          # paleta del SNES del jefe -> Counter de sus píxeles
    # copias de tiles en juego (vops): tile del SNES -> [(origen, desplazamiento en bytes)]; la VRAM de cada copia
    aff = {}
    vram_op = []
    for (src, size, dst) in vops:
        v2 = bytearray(vram)
        v2[2 * dst:2 * dst + size] = rom.bytes(src, size)
        vram_op.append(bytes(v2))
        for j in range(size // 32):
            aff.setdefault((2 * dst - 0xC000) // 32 + j, []).append(len(vram_op) - 1)

    def subtiles(T, n):                                  # tiles del SNES de una pieza, en el orden de pxs
        return [(T & 0x100) | ((T + dy * 16) & 0xF0) | ((T + dx) & 0x0F) for dx in range(n) for dy in range(n)]
    kvcache = {}
    for k in sorted(keys):
        vram_k = vram
        if key_copies and k in key_copies:            # la VRAM de cuando se dibujó (read_key_vram)
            cps = key_copies[k]
            if cps not in kvcache:
                v2 = bytearray(vram)
                for (src, size, dst) in cps:
                    v2[2 * dst:2 * dst + size] = rom.bytes(src, size)
                kvcache[cps] = bytes(v2)
            vram_k = kvcache[cps]
            if cpatch and corpse and k in corpse[0]:      # (el cadáver: su imagen inicial encima de las copias)
                v2 = bytearray(vram_k)
                for a_, b_ in cpatch:
                    v2[a_:a_ + len(b_)] = b_
                vram_k = bytes(v2)
        key = {"e": ("enemy",), "s": ("enemy", "B4"), "p": ("eproj",), "j": ("proj",), "t": ("trail",),
               "v": ("spr80",)}[k[0]] + k[1:]
        kp = mkmd.key_pieces(rom, key)
        wgt = SAMUS_PROJ_WEIGHT if k[0] in "jt" else EPROJ_WEIGHT if k[0] == "p" else corpse[2] if corpse and (k in corpse[0] or
                                                                          tuple(k[1:3]) in corpse[3]) else 1
        is_boss_k = boss is not None and k[0] == "e" and int(k[1], 16) == boss[0] and not (phc and phc["obj"](k))
        kph = (0 if phc["none"](k) else 1 if phc["p1"](k) else 2 if phc["p2"](k) else 3) if phc else 3
        in_room = room_line is not None and k[0] == "e" and int(k[1], 16) == room_line[0]   # (ROOM_SPR_LINE)
        wtrail = k[0] == "t" and (int(k[1], 16) & 0x1FF) in WAVE_TRAIL_TILES and (int(k[1], 16) >> 9) & 7 == WAVE_TRAIL_PAL
        out = []
        for (x, y, at) in kp:
            T, p, big = at & 0x1FF, (at >> 9) & 7, bool(x & 0x8000)
            n = 2 if big else 1
            is_boss = is_boss_k or (boss is not None and k[0] == "p" and p in BOSS_EPROJ_PAL.get(boss[0], ()))
            if in_room and p == room_line[1]:             # (con la línea de la sala: no cuenta en la de los objetos)
                pxs = [mkmd.obj_tile_px(vram_k, T, dx, dy) for dx in range(n) for dy in range(n)]
                out.append((x, y, at, p, big, pxs, 2, False))
                continue
            for t_ in subtiles(T, n):                     # los colores que traen las copias (peso chico, como los suyos)
                for oi in aff.get(t_, ()):
                    px = mkmd.snes_tile4(vram_op[oi][0xC000 + 32 * t_:0xC000 + 32 * t_ + 32])
                    for c in np.unique(px):
                        if c and 128 + p * 16 + int(c) not in BEAM_IDX and not wtrail:
                            (bpmask.setdefault(p, Counter()) if is_boss else pmask)[128 + p * 16 + int(c)] |= kph
                            if is_boss:
                                bcounts.setdefault(p, Counter())[128 + p * 16 + int(c)] += 1
                            else:
                                counts[128 + p * 16 + int(c)] += 1
            pxs = []
            for dx in range(n):
                for dy in range(n):
                    px = mkmd.obj_tile_px(vram_k, T, dx, dy)
                    pxs.append(px)
                    for c in np.unique(px):
                        if c and 128 + p * 16 + int(c) not in BEAM_IDX and not wtrail:   # el rayo: lugares fijos 9-13
                            nn = int((px == c).sum()) * wgt
                            (bpmask.setdefault(p, Counter()) if is_boss else pmask)[128 + p * 16 + int(c)] |= kph
                            if is_boss:
                                bcounts.setdefault(p, Counter())[128 + p * 16 + int(c)] += nn
                            else:
                                counts[128 + p * 16 + int(c)] += nn
            out.append((x, y, at, p, big, pxs, is_boss, wtrail))
        pieces[k] = out
    if bg_extra and boss:                                 # (BOSS_BG_LINE: el cuerpo del BG2 con los colores de la línea)
        for i, n in bg_extra.items():
            bcounts.setdefault((i - 128) >> 4, Counter())[i] += n
        for p in {(i - 128) >> 4 for i in bg_extra}:      # (esa paleta pesa más: cuerpo y cerebro)
            for i in bcounts[p]:
                bcounts[p][i] *= BG_EXTRA_W
    if not counts and not bcounts:
        return None
    # (COMMON_ANCHORS: los colores de lo que sueltan los enemigos, a sus anclas antes de repartir)
    pin_fold = {i: COMMON_PIN[i] for i in counts if i in COMMON_PIN}
    counts_pin = Counter(counts)
    for i, a in pin_fold.items():
        n = counts_pin.pop(i)
        counts_pin[a] += n
    pinned = frozenset(pin_fold.values())
    # colores: en cada momento de la pelea (moments); los iguales se comparten, si no alcanzan los lugares se juntan
    # los más parecidos (pesando por píxeles)
    gen = lambda i: mkmd.bgr_to_gen(pal.get(i, 0))
    vec0 = lambda i: tuple(mkmd.bgr_to_gen(m.get(i, pal.get(i, 0))) for m in moments)
    late = BOSS_LATE.get(boss[0]) if boss else None
    if late:                                              # (BOSS_LATE: antes de ese momento nadie usa esos índices)
        def vec(i):
            v = vec0(i)
            return tuple(v[max(j, late[1])] for j in range(len(v))) if i in late[0] else v
    else:
        vec = vec0
    # reparto: las paletas del SNES del jefe en la línea BOSS_LINE (S1) o en la línea de los objetos; el de menor costo
    best = None
    bp = sorted(bcounts)
    for mask in range(1 << len(bp)) if boss else [0]:
        s1 = {p for i, p in enumerate(bp) if mask >> i & 1}
        c1, c3 = Counter(), Counter(counts)
        for p, c in bcounts.items():
            (c1 if p in s1 else c3).update(c)
        if bp and not s1:
            continue
        if phc and s1 != phc["s1"] & set(bp):           # (COLOR_PHASES)
            continue
        if boss and bg_extra and not {(i - 128) >> 4 for i in bg_extra} <= s1:   # (BG_EXTRA: esas paletas en la línea)
            continue
        # (con jefe o ciclos de color, la fusión pesa con la raíz de los píxeles: un color chico y llamativo, como el
        # ojo del Torizo o el brillo de las caras de 9F11, no se pierde contra las superficies grandes)
        r3 = merge_colors(c3, vec, len(slots), sqrt_w=bool(boss or anim or room_line), keep=akeep, solo=solo,
                          chroma=bool(room_line))
        if os.environ.get("MM_ZOBJ_STATS"):
            c3e = Counter({i: n for i, n in c3.items() if n >= 1})       # sin los proyectiles de Samus (peso 1/64)
            print("  colores de enemigos distintos:", len(merge_colors(c3e, vec, 99)[1]), "de", len(slots), file=sys.stderr)
        r1 = merge_colors(c1, vec, 15, sqrt_w=True, solo=solo, keep=bkeep) if c1 else ({}, {}, 0, 0.0)
        cost = r3[3] + r1[3]
        if os.environ.get("MM_ZOBJ_REP"):                 # depuración: a qué índice va cada uno de una lista
            for i in (int(x) for x in os.environ["MM_ZOBJ_REP"].split(",")):
                print("  mask", mask, "índice", i, "-> r3", r3[0].get(i), "r1", r1[0].get(i), "costo %.0f" % cost,
                      "color", vec(i), "peso %.1f" % c3.get(i, 0), file=sys.stderr)
        if best is None or cost < best[0]:
            best = (cost, s1, r3, r1)
    _, s1, (rep, alive, merged, _), (rep1, alive1, merged1, _) = best
    if os.environ.get("MM_ZOBJ_FINAL"):                   # depuración: el reparto elegido de una lista de índices
        for i in (int(x) for x in os.environ["MM_ZOBJ_FINAL"].split(",")):
            print("  final", i, "pal", (i - 128) >> 4, "-> l1", rep1.get(i), "l3", rep.get(i), "color", vec(i), file=sys.stderr)
    if pinned:                                            # (COMMON_ANCHORS: el reparto de las líneas se elige sin
        c3 = Counter(counts_pin)                          #  ellas, como antes; los colores, con ellas)
        for p, c in bcounts.items():
            if p not in s1:
                c3.update(c)
        rep, alive, merged, _ = merge_colors(c3, vec, len(slots), sqrt_w=bool(boss or anim or room_line), keep=akeep,
                                             solo=solo, chroma=bool(room_line), pinned=pinned)
    gsrc = None
    if phc:                                               # (COLOR_PHASES: la línea de los objetos con dos fases)
        c3 = Counter(counts_pin)
        for p_, c in bcounts.items():
            if p_ not in s1:
                c3.update(c)
        pm = Counter(pmask)
        for p_, c in bpmask.items():
            if p_ not in s1:
                for i, v in c.items():
                    pm[i] |= v
        for i, a in pin_fold.items():
            pm[a] |= pmask[i]
        moms = (tuple(range(phc["m1"])), tuple(range(phc["m1"], len(moments))))
        rep, alive, merged, _, gsrc = merge_colors_ph(c3, pm, vec, len(slots), moms, sqrt_w=True, keep=akeep,
                                                      solo=solo, pinned=pinned, phw=(1.0, float(os.environ.get("MM_PHW", phc["w2"]))),
                                                      own=phc.get("own", ()), follow2=phc.get("follow2", frozenset()),
                                                      sep2=phc.get("sep2", frozenset()))
    for i, a in pin_fold.items():                         # (COMMON_ANCHORS: cada índice, con su ancla)
        if a in rep:
            rep[i] = rep[a]
    order = sorted(alive, key=lambda i: -alive[i])
    slot = {i: slots[s] for s, i in enumerate(order)}
    for sl, i in BEAM_SRC.items():                        # colores del rayo (explosión del rayo): 9-13
        slot[i] = sl
        rep[i] = i
    sk = SRC_KEEP.get(_room)
    if sk:                                                # (SRC_KEEP: el lugar con colores de los dos no sigue al
        for kp in list(slot):                             #  que cambia; queda con el de más píxeles del otro)
            grp = [i for i in rep if rep[i] == kp]
            if kp in sk[0] and any(i in sk[1] for i in grp):
                nk = max((i for i in grp if i in sk[1]), key=lambda i: counts_pin.get(i, 0))
                slot[nk] = slot.pop(kp)
                for i in grp:
                    rep[i] = nk
    src = [0xFFFF] * 30                                   # índice de palette_buffer de los colores 1-15 de la línea
    src2 = [0xFFFF] * 15 if gsrc else None                # (COLOR_PHASES: los de la fase 2, al final)
    for i, sl in slot.items():                            # de los objetos y, en los estados con jefe, de BOSS_LINE
        src[sl - 1] = gsrc[i][0] if gsrc and i in gsrc else i
        if src2 is not None:
            src2[sl - 1] = gsrc[i][1] if i in gsrc else i
    for sl, i in BEAM_SRC.items():
        src[sl - 1] = i
        if src2 is not None:
            src2[sl - 1] = i
    slot1 = {i: s + 1 for s, i in enumerate(sorted(alive1, key=lambda i: -alive1[i]))}
    for i, sl in slot1.items():
        src[15 + sl - 1] = i
    if src2 is not None:
        src += src2
    if os.environ.get("MM_ZOBJ_SRC"):                     # depuración: de dónde sale cada lugar y qué índices van
        for sl_ in range(1, 16):
            print("  lugar", sl_, "<-", src[sl_ - 1], "con", sorted(i for i in rep if slot.get(rep[i]) == sl_),
                  file=sys.stderr)

    def near1(i):
        return slot1[min(slot1, key=lambda j: color_dist(vec(i)[0], vec(j)[0]))]

    def piece_line(pc):
        if pc[6] == 2:                                    # (ROOM_SPR_LINE)
            return room_line[2]
        return BOSS_LINE if pc[6] and pc[3] in s1 else OBJ_LINE

    wslot = wave_trail_slots(rom)

    def piece_map(pc, pxs=None):
        x, y, at, p, big, pxs0, ib, wt = pc
        pxs = pxs0 if pxs is None else pxs
        if wt:                                            # estela de la onda: lugares fijos del rayo
            f = lambda c: wslot[c] if c else 0
        elif ib == 2:                                     # (ROOM_SPR_LINE: los lugares de la línea de la sala)
            f = lambda c: room_line[3][c] if c else 0
        elif piece_line(pc) == BOSS_LINE:
            # (los colores del rayo, 225-229, no se cuentan: en la línea de los objetos van a los lugares fijos 9-13; en
            # la del jefe, al más parecido: los proyectiles de Mother Brain con la paleta 6)
            f = lambda c: (slot1[rep1[128 + p * 16 + c]] if 128 + p * 16 + c in rep1 else near1(128 + p * 16 + c)) if c else 0
        else:
            f = lambda c: slot[rep[128 + p * 16 + c]] if c else 0
        return [np.vectorize(f)(px).astype(np.int32) for px in pxs]
    # registros
    recs_all = []
    index = []
    nspr = [0, 0]
    patches = [{} for _ in vops]                          # por copia: tile de la Genesis -> sus 32 bytes con la copia
    def single(pc, mp):
        """el registro de una pieza sola (sin juntar); None si no dibuja nada"""
        x, y, at, p, big, pxs, ib, wt = pc
        sts = subtiles(at & 0x1FF, 2 if big else 1)
        if any(t_ in aff for t_ in sts):
            # tiles que cambia una copia (EnemyInstr_CopyToVram): propios de los tiles del SNES y de la línea (no se
            # comparten por contenido con otra pieza), y por cada copia sus tiles reconvertidos
            kk = ("vcp", tuple(sts), piece_line(pc), p, wt)
            if kk not in bank.index:
                bank.index[kk] = bank.base + len(bank.tiles)
                bank.tiles += [genesis_tile_bytes(m) for m in mp]
            tile = bank.index[kk]
            for j, t_ in enumerate(sts):
                for oi in aff.get(t_, ()):
                    px = [mkmd.obj_tile_px(vram_op[oi], at & 0x1FF, dx, dy) for dx in range(2 if big else 1)
                          for dy in range(2 if big else 1)]
                    patches[oi][tile + j] = genesis_tile_bytes(piece_map(pc, px)[j])
        elif not any(m.any() for m in mp):
            return None
        else:
            tile = bank.add_exact(mp)
        prio = 1 if ((at >> 12) & 3) == 3 or os.environ.get("MM_ZOBJ_ALLHI") else 0
        attr = (prio << 15) | (piece_line(pc) << 13) | (((at >> 15) & 1) << 12) | (((at >> 14) & 1) << 11) | tbits(tile)
        dx = x & 0x1FF
        if dx >= 0x100:
            dx -= 0x200
        return (y, 0x0500 if big else 0, attr, dx)

    def touched(pc):
        return any(t_ in aff for t_ in subtiles(pc[2] & 0x1FF, 2 if pc[4] else 1))
    cmap, cluts = [], []                                  # (cadáveres) tile de la Genesis -> RAM del SNES; colores
    cram = corpse_ram(rom, corpse[1]) if corpse else {}

    def corpse_single(k, j, pc, mp):
        """una pieza de un cadáver: tiles propios y su entrada en cmap"""
        x, y, at, p, big, pxs, ib, wt = pc
        kk = ("corpse",) + tuple(k) + (j,)
        if len(corpse) > 4 and corpse[4]:                 # (con imagen inicial: los tiles que no sube su tabla, vacíos:
            sts_ = subtiles(at & 0x1FF, 2 if big else 1)   #  en el SNES están en cero cuando se dibuja)
            mp = [m if t_ in cram else m * 0 for t_, m in zip(sts_, mp)]
        if kk not in bank.index:
            bank.index[kk] = bank.base + len(bank.tiles)
            bank.tiles += [genesis_tile_bytes(m) for m in mp]
        tile = bank.index[kk]
        rp, sl = (rep1, slot1) if piece_line(pc) == BOSS_LINE else (rep, slot)

        def lslot(i):                                     # (un color que no sale en los tiles de la conversión: el
            if i in rp:                                   #  lugar del más parecido que sí tiene)
                return sl[rp[i]]
            ci = gen(i)
            j = min(rp, key=lambda q: color_dist(gen(q), ci))
            return sl[rp[j]]
        lut = [0] + [lslot(128 + p * 16 + c) for c in range(1, 16)]
        if lut not in cluts:
            cluts.append(lut)
        for i, t_ in enumerate(subtiles(at & 0x1FF, 2 if big else 1)):
            if t_ in cram:
                cmap.append((tile + i, cram[t_][0], cram[t_][1], cluts.index(lut), k))
        prio = 1 if ((at >> 12) & 3) == 3 else 0
        attr = (prio << 15) | (piece_line(pc) << 13) | (((at >> 15) & 1) << 12) | (((at >> 14) & 1) << 11) | tbits(tile)
        dx = x & 0x1FF
        if dx >= 0x100:
            dx -= 0x200
        return (y, 0x0500 if big else 0, attr, dx)
    recs_of = {}
    for k in sorted(pieces):
        recs = []
        maps = [piece_map(pc) for pc in pieces[k]]
        nspr[0] += len(pieces[k])
        if corpse and k in corpse[0]:
            recs = [corpse_single(k, j, pc, mp) for j, (pc, mp) in enumerate(zip(pieces[k], maps))]
            nspr[1] += len(recs)
        elif len(pieces[k]) >= compose_min and (compose_only is None or compose_only(k, len(pieces[k]))):
            # las piezas con tiles que cambian las copias van sueltas, primero (encima: en el jefe son los ojos y la
            # boca, sobre el cuerpo); las demás se juntan
            sel = [i for i, pc in enumerate(pieces[k]) if touched(pc)]
            rest = [i for i in range(len(pieces[k])) if i not in sel]
            recs = [r for r in (single(pieces[k][i], maps[i]) for i in sel) if r]
            if rest:
                # (juntar no siempre sirve: con huecos o piezas de 16x16 encimadas salen más sprites que piezas. Entonces
                # van sueltas: nunca más sprites que el SNES)
                nt_, ix_ = len(bank.tiles), set(bank.index)
                comp = compose(bank, [pieces[k][i][:6] for i in rest], [maps[i] for i in rest],
                               [piece_line(pieces[k][i]) for i in rest])
                if len(comp) >= len(rest) and compose_min < COMPOSE_MIN:   # (solo en los juegos por fase; sin ganar
                    # un sprite tampoco: los tiles juntos no comparten los del SNES)
                    del bank.tiles[nt_:]
                    for kk_ in set(bank.index) - ix_:
                        del bank.index[kk_]
                    comp = [r for r in (single(pieces[k][i], maps[i]) for i in rest) if r]
                recs += comp
            print('  %s: %d piezas -> %d sprites, hasta %d puntos por línea (sueltas %d, tiles %d)' % (k[1:], len(pieces[k]), len(recs), line_dots(recs), len(sel), len(bank.tiles)), file=sys.stderr)
            nspr[1] += len(recs)
        else:
            nspr[1] += len(pieces[k])
            recs = [r for r in (single(pc, mp) for pc, mp in zip(pieces[k], maps)) if r]
        off = len(recs_all)
        recs_all += list(struct.unpack(">5h", mkmd.rec_header(recs)))
        for r in recs:
            recs_all += list(r)
        index.append(zkey(k) + (off,))
        recs_of[k] = recs
    # spritemaps extendidos enteros (docs/44, punto B): WriteEnemyOams ($A0:944A) dibuja cada spritemap de la lista
    # (desplazamiento x, y; los trozos de tilemap 0xFFFE no son sprites) en orden; aquí sus registros juntos, con los
    # mismos tiles: la Genesis los dibuja de una vez (DrawEnemyExtSpritemap). Sin todas sus piezas convertidas, no va
    # (se dibuja pieza por pieza). No en las salas por cuadro (base 0: sus entradas se arman aparte)
    have_k = {tuple(e[:3]) for e in index}
    nx = 0
    for xk in xkeys if base else ():
        bk_, ext_ = int(xk[1], 16), int(xk[2], 16)
        recs, ok = [], True
        for i in range(rom.w((bk_ << 16) | ext_) & 0xFF):
            e = (bk_ << 16) | (ext_ + 2 + 8 * i)
            ox, oy, sm = rom.w(e), rom.w(e + 2), rom.w(e + 4)
            if rom.w((bk_ << 16) | sm) == 0xFFFE:
                continue
            sub = recs_of.get(("e", xk[1], "%04X" % sm, xk[3], xk[4]))
            if sub is None:
                ok = False
                break
            ox = ox - 0x10000 if ox & 0x8000 else ox
            oy = oy - 0x10000 if oy & 0x8000 else oy
            recs += [(y + oy, sz, at, x + ox) for (y, sz, at, x) in sub]
        # (tiles | 0x2000: la lista extendida puede tener también una clave de spritemap normal con la misma
        # dirección, paleta y tiles (Spore Spawn A5:EE6F; zdraw.log las trae de las dos clases): sin la marca, el
        # entero chocaba con ella, no se armaba y DrawEnemyExtSpritemap dibujaba la normal (la vaina no se veía))
        zk = zkey(("e",) + xk[1:])
        zk = zk[:2] + (zk[2] | 0x2000,)
        if not ok or not recs or zk in have_k:
            continue
        off = len(recs_all)
        recs_all += list(struct.unpack(">5h", mkmd.rec_header(recs)))
        for r in recs:
            recs_all += list(r)
        index.append(zk + (off,))
        have_k.add(zk)
        nx += 1
    if nx:
        print(f"  spritemaps extendidos enteros: {nx} de {len(xkeys)}", file=sys.stderr)
    tiles = bank.data()
    # (base 0: objetos por cuadro, STREAM_ROOMS: no van juntos en la VRAM; cada entrada se renumera desde 0 y aquí solo
    # cuenta el número de tile de 11 bits de los registros)
    lim = 0x7FFF if base == 0 else 1280 - base
    if len(tiles) // 32 > lim:
        print(f"  objetos {tilesets_ptr:04X}: {len(tiles) // 32} tiles, más de {lim}: no entran", file=sys.stderr)
        return None
    if vops:
        print(f"  copias de tiles: {len(vops)}, parches {sum(len(pt) for pt in patches)} tiles", file=sys.stderr)
    if boss:
        print(f"  jefe: paletas del SNES {sorted(s1)} en la línea {BOSS_LINE} ({len(alive1)} colores, {merged1} fusiones), "
              f"las demás en la {OBJ_LINE} ({len(alive)} colores, {merged} fusiones)", file=sys.stderr)
    # (stream 2: tiene spritemaps extendidos enteros; md_zebes.c zebes_ext_draw solo los busca así)
    # (obj_color: índice de palette_buffer de los sprites -> lugar de la línea de los objetos, el que tiene o el más
    # parecido: las entradas del juego común con los colores de la sala, common_entry)
    obj_color = {}
    for i in range(128, 256):
        if i in rep and rep[i] in slot:
            obj_color[i] = slot[rep[i]]
        elif slot:
            obj_color[i] = slot[min(slot, key=lambda j: color_dist(vec(i)[0], vec(j)[0]))]
    return dict(base=base, tiles=tiles, src=src, keys=sorted(index), obj_color=obj_color, recs=[v if v > 0xFFFF else v & 0xFFFF for v in recs_all], stream=2 if nx else 0,
                merged=merged + merged1, ncolors=len(counts) + sum(len(c) for c in bcounts.values()), nspr=nspr,
                boss_line=bool(boss), line1_of={i: slot1[r] for i, r in rep1.items()}, corpse=(sorted(cmap, key=lambda e: (e[2], e[1], e[0])), cluts, corpse[0]) if cmap else None,
                patches=[(src, dst, sorted(pt.items())) for (src, size, dst), pt in zip(vops, patches) if pt])


def state_vram(rom, tilesets_ptr, vcopies=()):
    """VRAM de los sprites del SNES de un estado de sala (enemy_vram con las copias de sus PLMs)"""
    vram, pal = enemy_vram(rom, tilesets_ptr)
    if vcopies:
        vram = bytearray(vram)
        for a, data in vcopies:
            vram[a:a + len(data)] = data[:0x10000 - a]
        vram = bytes(vram)
    return vram


def ice_slots(rom):
    """color c (1-15) de la paleta de hielo -> lugar de la línea 3: 1-5 a los fijos 9-13 del rayo, 6-15 al más
    parecido de los 1-5"""
    ice = ice_palette(rom)
    g = [mkmd.bgr_to_gen(c) for c in ice]
    return {c: 8 + (c if c <= 5 else min(range(1, 6), key=lambda k: color_dist(g[c], g[k]))) for c in range(1, 16)}


def frozen_entry(rom, vram, k, islot, common):
    """el congelado de la clave de enemigo k = ("e", banco, sm, paleta, tiles) en el juego común (common: {"index":
    {contenido: número}, "list": [(tiles, registros)]}) -> su número, o None si no dibuja nada. Pieza por pieza
    (como mkzobj sin juntar): los tiles del SNES con los colores de hielo (islot), los repetidos (con o sin giro) una
    vez; los registros llevan el tile desde 0 (la Genesis le suma dónde los subió)"""
    tiles, tidx, recs = [], {}, []
    for (x, y, at) in mkmd.key_pieces(rom, ("enemy", k[1], k[2], FROZEN_PAL, k[4])):
        T, big = at & 0x1FF, bool(x & 0x8000)
        n = 2 if big else 1
        blk = []
        for dx in range(n):                               # orden de la Genesis: columna por columna
            for dy in range(n):
                px = mkmd.obj_tile_px(vram, T, dx, dy)
                blk.append(genesis_tile_bytes(np.vectorize(lambda c: islot[c] if c else 0)(px).astype(np.int32)))
        if all(not any(b) for b in blk):
            continue
        blk = tuple(blk)
        if blk not in tidx:
            tidx[blk] = len(tiles)
            tiles += blk
        prio = 1 if ((at >> 12) & 3) == 3 else 0
        attr = (prio << 15) | (OBJ_LINE << 13) | (((at >> 15) & 1) << 12) | (((at >> 14) & 1) << 11) | tidx[blk]
        dx = x & 0x1FF
        if dx >= 0x100:
            dx -= 0x200
        recs.append((y, 0x0500 if big else 0, attr, dx))
    if not recs:
        return None
    words = list(struct.unpack(">5h", mkmd.rec_header(recs))) + [v for r in recs for v in r]
    content = (b"".join(tiles), tuple(words))
    if content not in common["index"]:
        common["index"][content] = len(common["list"])
        common["list"].append((content[0], [v & 0xFFFF for v in words]))
    return common["index"][content]


def common_entry(rom, vram, pieces, color, common):
    """una clave dibujada desde el juego común (como un congelado, frozen_entry) con los colores de la sala: pieces son
    (x, y, atributo del SNES) de mkmd.key_pieces; color, índice de palette_buffer -> lugar de la línea de los objetos
    (convert_state, obj_color). -> su número, o None si no dibuja nada"""
    tiles, tidx, recs = [], {}, []
    for (x, y, at) in pieces:
        T, big, p = at & 0x1FF, bool(x & 0x8000), (at >> 9) & 7
        n = 2 if big else 1
        blk = []
        for dx in range(n):
            for dy in range(n):
                px = mkmd.obj_tile_px(vram, T, dx, dy)
                blk.append(genesis_tile_bytes(np.vectorize(lambda c: color.get(128 + p * 16 + c, 0) if c else 0)(px)
                                              .astype(np.int32)))
        if all(not any(b) for b in blk):
            continue
        blk = tuple(blk)
        if blk not in tidx:
            tidx[blk] = len(tiles)
            tiles += blk
        prio = 1 if ((at >> 12) & 3) == 3 else 0
        attr = (prio << 15) | (OBJ_LINE << 13) | (((at >> 15) & 1) << 12) | (((at >> 14) & 1) << 11) | tidx[blk]
        dx = x & 0x1FF
        if dx >= 0x100:
            dx -= 0x200
        recs.append((y, 0x0500 if big else 0, attr, dx))
    if not recs:
        return None
    assert len(tiles) <= FRZ_SLOT_TILES, "juego común: la entrada no entra en un lugar del depósito"
    words = list(struct.unpack(">5h", mkmd.rec_header(recs))) + [v for r in recs for v in r]
    content = (b"".join(tiles), tuple(words))
    if content not in common["index"]:
        common["index"][content] = len(common["list"])
        common["list"].append((content[0], [v & 0xFFFF for v in words]))
    return common["index"][content]


FRZ_SLOT_TILES = 54        # el depósito fuera de las salas por cuadro: 3 lugares de 18 tiles (md_zebes.c, FRZ_SLOT)


# salas con los objetos "por cuadro" (docs/59): sus claves no tienen tiles fijos en la VRAM; cada una es una entrada
# del juego común (como los congelados: tiles desde 0 y registros) que la Genesis sube cuando se dibuja, a un depósito
# de lugares en la zona de los objetos (md_zebes.c, frz_*). Kraid: su cuerpo y sus sprites no entran juntos.
STREAM_ROOMS = {0xA59F, 0xDA60, 0xDCB1, 0xDD58}
# salas con los spritemaps extendidos enteros (docs/44, punto B; ciclos de dibujo de enemigos con perfil.sh y en la
# pelea): Spore Spawn -22 %, Crocomire -9 %, Ridley -27 % (en la pelea -11 %). Sin ellos: Phantoon (CD13) y D913 igual
# o peor; B62B (piratas: cuadros que el registro no vio, siempre se buscan sin estar) y DE7A/DEA7/DEDE peor; A521 no
# los arma (faltan piezas de sus piratas)
WHOLE_ROOMS = {0x9DC7, 0xA98D, 0xB32E}
STREAM_EPROJ = os.environ.get("MM_STREAM_EPROJ", "1") == "1"   # los proyectiles enemigos también por cuadro (md_zebes.c, zebes_obj_ep_recs)


def stream_entries(d, common, vbase):
    """los objetos del estado d (convert_state, armado con base 0) por cuadro: cada clave con sus tiles (los que usan
    sus registros, en el orden de la Genesis: columna por columna en un sprite grande) en el juego común. Quedan fijos
    (desde vbase, la zona de los objetos) los proyectiles enemigos (clave con 0x8000: md_engine.c los dibuja con sus
    registros, ep_lookup); el depósito de la Genesis empieza después de ellos"""
    base, tiles = 0, d["tiles"]
    recs = list(d["recs"])
    keys, res_tiles, res_idx = [], [], {}
    cent = {}                                             # (cadáver) clave -> (entrada del juego común, tile -> índice)
    czk = {tuple(zkey(k)) for k in d["corpse"][2]} if d.get("corpse") else set()
    for key in d["keys"]:
        off = key[-1]
        if off >= FROZEN_REF:
            keys.append(key)
            continue
        if key[2] == 0x8000 and not STREAM_EPROJ:  # proyectil enemigo: fijo
            for i in range(recs[off]):
                sl, attr = recs[off + 6 + 4 * i], recs[off + 7 + 4 * i]
                w, h = ((sl >> 10) & 3) + 1, ((sl >> 8) & 3) + 1
                t0 = tnum(attr) - base
                blk = tuple(tiles[(t0 + j) * 32:(t0 + j + 1) * 32] for j in range(w * h))
                if blk not in res_idx:
                    res_idx[blk] = len(res_tiles)
                    res_tiles += blk
                recs[off + 7 + 4 * i] = (attr & 0xF800) | (vbase + res_idx[blk])
            keys.append(key)
            continue
        n = recs[off]
        out, tidx, ent_tiles = [], {}, []
        dyn = bool(d.get("corpse")) and tuple(key[:-1]) in czk      # (un cadáver: sus bloques sin compartir)
        rel = {}
        for i in range(n):
            y, sl, attr, x = recs[off + 5 + 4 * i: off + 9 + 4 * i]
            w, h = ((sl >> 10) & 3) + 1, ((sl >> 8) & 3) + 1
            t0 = tnum(attr) - base
            blk = tuple(tiles[(t0 + j) * 32:(t0 + j + 1) * 32] for j in range(w * h))
            if dyn:
                blk = (i,) + blk
            if blk not in tidx:
                tidx[blk] = len(ent_tiles) if not dyn else len(ent_tiles)
                for j in range(w * h):
                    rel[t0 + j] = len(ent_tiles) + j
                ent_tiles += blk[1:] if dyn else blk
            out.append((y, sl, (attr & 0xF800) | tidx[blk], x))
        words = recs[off:off + 5] + [v for r in out for v in r]
        content = (b"".join(ent_tiles), tuple(words))
        if content not in common["index"]:
            common["index"][content] = len(common["list"])
            common["list"].append((content[0], list(words)))
        keys.append(tuple(key[:-1]) + (FROZEN_REF | common["index"][content],))
        if dyn:
            cent[tuple(key[:-1])] = (common["index"][content], rel)
    d = dict(d)
    if d.get("corpse"):                                   # (por cuadro: (entrada, tile en ella, RAM, tabla, lut))
        cm, cl, _k = d["corpse"]
        out_c = []
        for (t, ram, tab, lut, kk) in cm:
            for ck_, (nn, rl) in cent.items():
                if t in rl:
                    out_c.append((nn, rl[t], ram, tab, lut))
        d["corpse"] = (sorted(out_c, key=lambda e: (e[2], e[0], e[1])), cl, "stream")
    d["keys"] = sorted(keys)
    d["recs"] = recs
    d["tiles"] = b"".join(res_tiles)
    d["base"] = vbase
    d["stream"] = 1
    return d


def build(rom_path, log_paths, states, frozen=None):
    """states: [(estado, sala, tilesets_ptr)] -> {estado: datos o None}. frozen: {"index": {}, "list": []} que se
    llena con el juego común de los congelados (frozen_entry)"""
    rom = mkmd.Rom(rom_path)
    keys = read_logs(log_paths)
    # (las claves que solo da el recorrido estático, zkeys.log de mkzkeys.py: si con ellas los objetos de una sala no
    # entran, se convierte sin ellas y queda anotado como pendiente: el recorrido completo no deja una sala sin objetos)
    rec_keys = read_logs([p_ for p_ in log_paths if not str(p_).endswith("zkeys.log")])
    static_only = {r_: v_ - rec_keys.get(r_, set()) for r_, v_ in keys.items()}
    skeys = read_state_logs()
    kvram = read_key_vram()
    room_pal = read_room_pal(rom)
    psms, ptrail = mkmd.zebes_proj_keys(rom)
    pkeys = {("j", "%04X" % sm) for sm in psms} | {("t", "%04X" % t) for t in ptrail}
    out, cache = {}, {}
    islot = ice_slots(rom)
    frozen = frozen if frozen is not None else {"index": {}, "list": []}
    tstates = {}
    for st, room, ts, room_tiles in states:
        st_out, phase = st, st >> 16              # (fase: un juego de objetos del mismo estado, PHASE_SETS)
        global _phase_cols
        _phase_cols = COLOR_PHASES.get(room)      # (colores por fase de la línea de los objetos)
        global _room
        _room = room
        st &= 0xFFFF
        if room not in tstates:
            tstates[room] = timer_states(rom, room)
        k = keys.get(room, set()) | pkeys | (TIMER_KEYS if st in tstates[room] else set()) | explode_keys(rom, st) | gate_keys(rom, st) | eye_keys(rom, st) | skeys.get(st, set())
        cp = CORPSE.get(room)
        if cp:
            k = k | cp[0]
        if phase:
            # (el juego de la fase: lo que el código dibuja desde que pisa la VRAM; de los enemigos, solo las piezas de
            # sus listas, code_vram_parts; lo demás (proyectiles, objetos de sprite, los de Samus) igual)
            parts = code_vram_parts(rom, room)
            # con la paleta 0 nada más: el código la pone al terminar de copiar (Crocomire_Func_71: palette_index = 0;
            # Func_73 la pasa a la lengua) y lo que se dibuja con el esqueleto va con ella. Así entran juntas
            k = {x for x in k if x[0] != "e" or (x[2] in parts and x[3] == "0000")}
        elif room in FLASH_DROP:                  # jefes: sin las copias del destello (paleta 0000) de lo que tiene otra
            other = {(x[1], x[2], x[4]) for x in k if x[0] == "e" and x[3] != "0000"}
            # (las piezas del esqueleto de Crocomire con la paleta 0 no son el destello: van en el juego de su fase,
            # PHASE_SETS)
            k = {x for x in k if not (x[0] == "e" and x[3] == "0000" and (x[1], x[2], x[4]) in other)}
        # las claves son por sala: las de enemigos de otro estado (otro banco: p. ej. 9804 después del Torizo) no van
        bks = pop_banks(rom, st)
        k = {x for x in k if x[0] != "e" or int(x[1], 16) in bks}
        # spritemaps extendidos enteros solo donde se midió que ganan (WHOLE_ROOMS, docs/44 punto B)
        if room not in WHOLE_ROOMS:
            k = {x for x in k if x[0] != "x"}
        # ni las de otro estado con un banco que está en los dos (9F11: Zoomer y caras de 9F3D en el banco de los Roach
        # y las caras de 9F23): su paleta es una línea de la lista de tiles de otro estado que este no usa
        mine = tileset_pals(rom, st)
        other = set().union(*(tileset_pals(rom, o) for o in room_states(rom, room) if o != st)) - mine
        k = {x for x in k if x[0] != "e" or int(x[3], 16) not in other}
        eye = has_eye(rom, st)
        ipal = {**init_palettes(rom, st), **room_pal.get(room, {})}
        if phase:
            for src_, i0_, n_ in PHASE_PAL.get(room, ()):
                ipal.update({i0_ + c_: rom.w(src_ + 2 * c_) for c_ in range(n_)})
        low = min(ZOBJ_BASE, 448 + ((room_tiles + 7) & ~7))   # justo después de los tiles de la sala (md_zebes.c)
        bk = boss_line(rom, st, k)
        boss = (bk[0], boss_moments(rom, bk, rom.d[rom.off(0x8F0000 | (room + 1))])) if bk else None
        vc = plm_sprite_copies(rom, st) + [(dst, rom.bytes(src, size)) for (src, size, dst) in BOSS_VRAM_COPIES.get(room, ())]
        fb = frozen_banks(rom, st) - ({boss_of(rom, st)[0]} if boss_of(rom, st) else set())
        an = hook_moments(rom, st, ts)
        vo = vram_copy_ops(rom, boss[0]) if boss and boss[0] in VRAM_COPY_BANKS and room not in STREAM_ROOMS else ()
        rk = st if st in ROOM_VRAM_OPS else room  # (la clave: el estado o la sala)
        if rk in ROOM_VRAM_OPS:                   # (y en la VRAM de la carga, el primer cuadro de cada una)
            vo = tuple(ROOM_VRAM_OPS[rk])
            firsts = {}
            for (src, size, dst) in vo:
                firsts.setdefault(dst, (src, size))
            if rk in ROOM_VRAM_OPS_NOLOAD:
                firsts = {}
            vc = vc + [(2 * dst, rom.bytes(src, size)) for dst, (src, size) in firsts.items()]
        kc = kvram.get(room)
        if room in CODE_VRAM_KEYS:                # (copias que hace el código del enemigo: el decomp, CODE_VRAM_KEYS)
            kc = dict(kc or {})
            kc.update(code_vram_copies(rom, room, k))
        if room in EPROJ_VRAM_COPIES:             # (proyectiles con tiles que el jefe sube a mitad de la pelea)
            kc = dict(kc or {})
            kc.update(eproj_vram_copies(rom, room, k))
        if k & TIMER_KEYS:                        # (el contador, con sus tiles)
            kc = dict(kc or {})
            kc.update({tk: TIMER_COPIES for tk in TIMER_KEYS})
        opt = k & OPT_KEYS.get(room, set())
        opt_common = set()
        if opt and (phase or room in STREAM_ROOMS):
            # (salas de jefes por cuadro y fases: afuera; en el depósito común correrían los números de las entradas de
            # las salas siguientes y con ellos el caché frz_hc de md_zebes.c: Ridley +0,6 %, Golden Torizo +0,3 %)
            k = k - opt
        elif opt:
            sl_ = [x for x in OBJ_SLOT_LIST if x not in CONE_SLOTS] if eye else \
                [x for x in OBJ_SLOT_LIST if x != RAINBOW_SLOT] if room in RAINBOW_ROOMS else OBJ_SLOT_LIST
            if has_rain(rom, st):                 # (la lluvia: RAIN_SLOT libre para el color de sus motas)
                sl_ = [x for x in sl_ if x != RAIN_SLOT]
            fits = any(convert_state(rom, k, ts, None, slots=sl_, extra_pal=ipal, **({"base": b_} if b_ is not None else {}),
                                     boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room),
                                     corpse=cp, room_line=ROOM_SPR_LINE.get(st)) is not None
                       for b_ in ((None, low) if low < ZOBJ_BASE else (None,)))
            if not fits:
                print(f"  sala {room:04X} estado {st:04X}: la explosión por contacto ({len(opt)} claves) no entra: "
                      f"al juego común", file=sys.stderr)
                k = k - opt
                opt_common = opt
        ck = (frozenset(k), frozenset(opt_common), ts, eye, has_rain(rom, st), tuple(sorted(ipal.items())), low, repr(boss), tuple(vc), frozenset(fb), repr(an), tuple(vo),
              room if kc else None, room in RAINBOW_ROOMS, repr(sorted(BG_EXTRA.get(room, {}).items())), repr(cp),
              repr(ROOM_SPR_LINE.get(st)))
        if ck not in cache:                       # (lo mismo: se comparte)
            sl = [x for x in OBJ_SLOT_LIST if x not in CONE_SLOTS] if eye else \
                [x for x in OBJ_SLOT_LIST if x != RAINBOW_SLOT] if room in RAINBOW_ROOMS else OBJ_SLOT_LIST
            if has_rain(rom, st):                 # (la lluvia: RAIN_SLOT libre para el color de sus motas)
                sl = [x for x in sl if x != RAIN_SLOT]
            if room in STREAM_ROOMS:              # por cuadro: los tiles no tienen que entrar juntos (base 0)
                cache[ck] = convert_state(rom, k, ts, None, slots=sl, extra_pal=ipal, base=0, boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room), corpse=cp, room_line=ROOM_SPR_LINE.get(st))
            else:
                # (el juego de una fase, PHASE_SETS: el esqueleto de Crocomire con el polvo y los trozos de la pared
                # llena los 64 sprites de la Genesis; ahí se juntan las piezas desde 2, PHASE_COMPOSE_MIN)
                cache[ck] = convert_state(rom, k, ts, None, PHASE_COMPOSE_MIN if phase else None, slots=sl, extra_pal=ipal, boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room), corpse=cp, room_line=ROOM_SPR_LINE.get(st))
            if cache[ck] is None and phase:       # (no entra todo junto: se juntan solo las del dibujo de la fase,
                # las piezas de code_vram_parts y los proyectiles (polvo y trozos de la pared); lo demás con los tiles
                # del SNES)
                pj = PHASE_EPROJ.get(room, ())
                cache[ck] = convert_state(rom, k, ts, None, PHASE_COMPOSE_MIN, slots=sl, extra_pal=ipal, base=low, boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room), corpse=cp, room_line=ROOM_SPR_LINE.get(st),
                                          compose_only=lambda x_, n_: (x_[0] == "e" and n_ >= COMPOSE_MIN) or (x_[0] == "p" and int(x_[1], 16) in pj))
            if cache[ck] is None and low < ZOBJ_BASE:   # más lugar: desde el final de los tiles de la sala
                cache[ck] = convert_state(rom, k, ts, None, slots=sl, extra_pal=ipal, base=low, boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room), corpse=cp, room_line=ROOM_SPR_LINE.get(st))
            if cache[ck] is None:                 # no entran los tiles: sin juntar piezas (comparten los tiles del SNES)
                cache[ck] = convert_state(rom, k, ts, None, 1 << 30, slots=sl, extra_pal=ipal, base=low, boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room), corpse=cp, room_line=ROOM_SPR_LINE.get(st))
            so = k & static_only.get(room, set())
            if cache[ck] is None and so:
                print(f"  PENDIENTE sala {room:04X} estado {st:04X}: sin {len(so)} claves del recorrido estático "
                      f"(no entran con lo demás): {sorted(so)[:6]}; los proyectiles, al juego común", file=sys.stderr)
                k = k - so
                opt_common = set(opt_common) | {x for x in so if x[0] == "p"}
                for base_ in (ZOBJ_BASE, low):
                    cache[ck] = convert_state(rom, k, ts, None, slots=sl, extra_pal=ipal, base=base_, boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room), corpse=cp, room_line=ROOM_SPR_LINE.get(st)) \
                        if base_ == ZOBJ_BASE or low < ZOBJ_BASE else None
                    if cache[ck] is not None:
                        break
                if cache[ck] is None:
                    cache[ck] = convert_state(rom, k, ts, None, 1 << 30, slots=sl, extra_pal=ipal, base=low, boss=boss, vcopies=vc, anim=an, vops=vo, key_copies=kc, bg_extra=BG_EXTRA.get(room), corpse=cp, room_line=ROOM_SPR_LINE.get(st))
                if cache[ck] is None:
                    print(f"  ¡sala {room:04X} (tiles {ts:04X}): sus objetos no entran ni sin juntar piezas!", file=sys.stderr)
            d = cache[ck]
            if d:
                # congelados (FROZEN_PAL): la misma clave con la paleta 0x0C00 y el número del juego común
                have = {(x[0], x[1], x[2]) for x in d["keys"]}
                vram, nf = None, 0
                for x in sorted(k):
                    if x[0] != "e" or int(x[1], 16) not in fb or x[3] == FROZEN_PAL:
                        continue
                    fk = (int(x[2], 16), int(FROZEN_PAL, 16), int(x[4], 16))
                    if fk in have:
                        continue
                    vram = vram or state_vram(rom, ts, vc)
                    j = frozen_entry(rom, vram, x, islot, frozen)
                    if j is not None:
                        assert j < 0x8000
                        d["keys"].append(fk + (FROZEN_REF | j,))
                        have.add(fk)
                        nf += 1
                # la explosión por contacto que no entró (OPT_KEYS): del juego común, con los colores de la sala
                # (zebes_obj_draw la sube al depósito como un congelado)
                # (en los estados cuyas copias de tiles no se hacen al cargar, ROOM_VRAM_OPS_NOLOAD, lo que va al juego
                # común se dibuja después de las copias: con la VRAM ya copiada. El polvo del despegue, stru_86A379
                # $86:A379, usa tiles de 0x160-0x1FF, que GunshipTop_17 $A2:ABC7 sube de $94:C800 antes de que
                # GunshipTop_18 $A2:AC1B lo largue; con la VRAM de la carga salían trozos de la nave con otros colores)
                vram_ep = None
                if rk in ROOM_VRAM_OPS_NOLOAD:
                    vram_ep = state_vram(rom, ts, tuple(vc) + tuple((2 * dst_, rom.bytes(src_, size_))
                                                                    for (src_, size_, dst_) in ROOM_VRAM_OPS[rk]))
                for x in sorted(opt_common):
                    pk = zkey(x)
                    if pk in have:
                        continue
                    vram = vram or state_vram(rom, ts, vc)
                    j = common_entry(rom, vram_ep or vram, mkmd.key_pieces(rom, ("eproj", x[1], x[2])), d["obj_color"], frozen)
                    if j is not None:
                        assert j < 0x8000
                        d["keys"].append(pk + (FROZEN_REF | j,))
                    else:                         # (no dibuja nada con los tiles del estado: como en convert_state,
                        off_ = len(d["recs"])      #  la clave sin sprites; p. ej. el polvo del despegue en 91F8)
                        d["recs"] = list(d["recs"]) + [v & 0xFFFF for v in struct.unpack(">5h", mkmd.rec_header([]))]
                        d["keys"].append(pk + (off_,))
                    have.add(pk)
                d["keys"].sort()
                assert len(d["recs"]) < FROZEN_REF, "objetos: los registros pasan de 0x8000 palabras"
                if room in STREAM_ROOMS:          # por cuadro: sin tiles fijos (stream_entries)
                    d = cache[ck] = stream_entries(d, frozen, 448 + ((room_tiles + 7) & ~7))
                print(f"objetos sala {room:04X}: {len(d['keys'])} spritemaps ({nf} congelados), {len(d['tiles']) // 32} tiles, "
                      f"sprites {d['nspr'][0]} -> {d['nspr'][1]}, "
                      f"{d['ncolors']} colores ({d['merged']} fusiones)", file=sys.stderr)
        if cache[ck]:
            out[st_out] = cache[ck]
    print(f"congelados: {len(frozen['list'])} distintos, {sum(len(t) for t, r in frozen['list']) // 32} tiles, "
          f"{sum(len(r) for t, r in frozen['list'])} palabras de registros", file=sys.stderr)
    return out
