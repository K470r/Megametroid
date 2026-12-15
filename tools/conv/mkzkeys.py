#!/usr/bin/env python3
"""MegaMetroid — spritemaps de los enemigos de cada sala de Zebes, sin jugar (docs/43).

Los registros de dibujo del motor (MM_DRAWLOG, mkzobj.py) solo tienen lo que se vio al jugar: un enemigo puede tener
cuadros de animación que no salieron. Aquí se recorren las listas de instrucciones de cada enemigo de la sala:
  * los puntos de entrada: el parámetro de la población de la sala (su primera lista), las listas con nombre que usa
    el código de su familia en el decomp (addr_kFamilia_Ilist_XXXX, kFamilia_Ilist_XXXX) y las tablas de listas que
    ese código lee (g_off_XXXXXX, off_XXXXXX);
  * cada lista: (tiempo, spritemap) o una instrucción (>= 0x8000). Las comunes ($A0, al principio de cada banco) se
    conocen; las del enemigo se leen de su traducción (port_gen.c): cuántas palabras salta, si salta a otra lista o
    si se detiene.
Salida (en el formato del registro de dibujo): "sala enemy banco spritemap paleta tiles", para cada enemigo de cada
estado de sala (su paleta y sus tiles como los da el motor) y la paleta 0 (el destello al recibir un disparo).

Uso: mkzkeys.py rom.smc decomp/src port_gen.c salida.log [salas|todas]
(make_data.sh lo corre con "todas" antes de mkzebes.py: res/gen/engine/zkeys.log; docs/42)
"""
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mkmd  # noqa: E402

rom = mkmd.Rom(sys.argv[1])
SRC = Path(sys.argv[2])
PORT = Path(sys.argv[3]).read_text()
OUT = sys.argv[4]

w = rom.w

# nombres del decomp: dirección -> nombre
fn = {}
for m in re.finditer(r'#define fn(\w+) 0x([0-9A-Fa-f]{6})', (SRC / 'funcs.h').read_text()):
    fn[int(m.group(2), 16)] = m.group(1)

# instrucciones traducidas: dirección -> (pasos, saltos_desde_argumento, se_detiene)
instr = {}
instr_body = {}                                           # dirección -> su traducción (lo que crea: instr_spawns)
for m in re.finditer(r'^(?:static )?(?:NT_BOSS )?uint16 (\w+)\(uint16 k, uint16 jp\) \{  // 0x([0-9A-F]{6})\n(.*?)^\}', PORT, re.M | re.S):
    a, body = int(m.group(2), 16), m.group(3)
    instr_body[a] = body
    steps, jumps, stop = set(), set(), False
    for r in re.findall(r'return ([^;]*);', body):
        r = r.strip()
        mm = re.fullmatch(r'\(uint16\)\(jp \+ (\d+)\)', r)
        if r == 'jp':
            steps.add(0)
        elif mm:
            steps.add(int(mm.group(1)))
        elif r == '0':
            stop = True
        elif re.fullmatch(r'\(uint16\)\(IW_\w+\(jp(?: \+ (\d+))?\)\)', r) or re.fullmatch(r'IW_\w+\(jp(?: \+ (\d+))?\)', r):
            o = re.search(r'jp \+ (\d+)', r)
            jumps.add(int(o.group(1)) if o else 0)
        elif re.fullmatch(r'\w+\(k, jp\)', r):           # otra instrucción (Goto...)
            jumps.add(0)
        else:
            stop = True                                   # no se sabe: no seguir por ahí
    instr[a & 0xFFFF | (a & 0xFF0000)] = (steps, jumps, stop)

# instrucciones comunes ($A0:8000-818x, copiadas en cada banco): (pasos, salto desde argumento, se detiene)
COMMON = {0x806B: ({2}, set(), False), 0x8074: ({0}, set(), False), 0x807C: (set(), set(), True),
          0x80ED: (set(), {0}, False), 0x8110: ({2}, {0}, False), 0x8108: ({2}, {0}, False),
          0x8123: ({2}, set(), False), 0x812C: ({2}, set(), False), 0x812F: ({0}, set(), False),
          0x813A: ({2}, set(), False), 0x814B: ({7}, set(), False), 0x8173: ({0}, set(), False),
          0x817D: ({0}, set(), False)}
REL = {0x80F2, 0x8118}                                    # saltos relativos (byte con signo)
# (Sleep $A0:812F deja la lista dormida en sí misma; el código la despierta con la palabra de después: Fune_Func_1
# $A8:9737 lee fune_var_A - 4, $A8:96D3 -> $939F, justo tras el Sleep de $9399. Se sigue como si continuara.)


UNKNOWN = set()
EINSTR_SEEN = set()


def walk(bank, start, out, seen):
    todo = [start]
    while todo:
        p = todo.pop()
        while True:
            if p < 0x8000 or (bank, p) in seen or len(seen) > 20000:
                break
            seen.add((bank, p))
            v = w((bank << 16) | p)
            if v & 0x8000:
                if v in REL:
                    d = rom.b((bank << 16) | (p + 2))
                    d = d - 256 if d & 0x80 else d
                    todo.append((p + 2 + d) & 0xFFFF)
                    if v == 0x8118:
                        p += 3
                        continue
                    break
                ent = COMMON.get(v) if v < 0x8190 else instr.get((bank << 16) | v)
                if ent is None:
                    UNKNOWN.add((bank << 16) | v)
                    break
                steps, jumps, stop = ent
                EINSTR_SEEN.add(v)
                for j in jumps:
                    todo.append(w((bank << 16) | (p + 2 + j)))
                if not steps:
                    break
                for s in sorted(steps)[1:]:
                    todo.append(p + 2 + s)
                p = p + 2 + min(steps)
                continue
            sm = w((bank << 16) | (p + 2))
            if sm >= 0x8000 and w((bank << 16) | sm) < 0x80:
                out.add(sm)
            p += 4


def family_of(name):
    return name.split('_')[0] if name else None


# código del decomp por banco: listas con nombre y tablas de listas, por familia
bank_src = {}


def fam_variants(fam):
    """la familia y sus nombres sin las primeras palabras: WalkingSpacePirates usa las listas y funciones
    kSpacePirates_* y SpacePirates_* del decomp (comunes a los piratas)"""
    words = re.findall(r'[A-Z][a-z0-9]*|[a-z0-9]+', fam)
    return [''.join(words[i:]) for i in range(len(words)) if len(''.join(words[i:])) >= 4]


def entries_for(bank, fam):
    # (con las variantes: NinjaSpacePirates_Init solo nombra sus dos primeras listas; el salto y la patada los ponen
    # SpacePirates_Func_*, comunes a los piratas: sin ellas no había claves y el pirata ninja no se veía al saltar)
    res = entries_for1(bank, fam)
    sh = SHARED_CODE.get(fam)
    if sh:                                        # (solo las funciones comunes desde la dirección de su Init)
        f2, a0 = sh
        full = bank_src[bank]
        part = ''.join(m.group(0) + '\n' for m in re.finditer(r'^\S[^\n]*\b%s_\w+\([^)]*\) \{  // 0x([0-9A-F]{6})\n.*?^\}' % f2, full, re.M | re.S)
                       if int(m.group(1), 16) & 0xFFFF >= a0)
        bank_src[bank] = part
        try:
            res |= entries_for1(bank, f2)
        finally:
            bank_src[bank] = full
    return res


# familias cuyo salto, patada, etc. pone código común con otro nombre: NinjaSpacePirates_Init ($B2:F5DE) solo nombra
# sus dos primeras listas; las demás las ponen SpacePirates_Func_* (después de su Init en la ROM). Sin ellas no había
# claves y el pirata ninja no se veía al saltar ni al patear. {familia: (nombre del código, primera dirección)}
SHARED_CODE = {'NinjaSpacePirates': ('SpacePirates', 0xF5DE)}


def entries_for1(bank, fam):
    if bank not in bank_src:
        f = SRC / ('sm_%02x.c' % bank)
        bank_src[bank] = f.read_text(errors='replace') if f.exists() else ''
    t = bank_src[bank]
    res = set()
    for m in re.finditer(r'\b(?:addr_)?k%s\w*_Ilist_([0-9A-F]{4})\b' % re.escape(fam), t):
        res.add(int(m.group(1), 16))
    # funciones de la familia: listas y tablas que usan
    for m in re.finditer(r'^\S[^\n]*\b%s_\w+\([^)]*\) \{.*?^\}' % re.escape(fam), t, re.M | re.S):
        body = m.group(0)
        for mm in re.finditer(r'\baddr_\w*?_?([0-9A-F]{4})\b', body):
            res.add(int(mm.group(1), 16))
        # listas calculadas: current_instruction = ((v & máscara) >> n) +- base (MorphBallEye_Func_3, $A8:9160: una
        # lista por ángulo, ((ángulo & 0xF0) >> 2) - 28756 = $8FAC + 4 * i): todos los valores posibles
        for mm in re.finditer(r'current_instruction = \(\(\w+ & 0x([0-9A-Fa-f]+)\) >> (\d+)\) ([-+]) (\d+);', body):
            mask, sh, base = int(mm.group(1), 16), int(mm.group(2)), int(mm.group(4))
            base = -base if mm.group(3) == '-' else base
            for v in range(mask + 1):
                if v & ~mask == 0:
                    res.add(((v >> sh) + base) & 0xFFFF)
        # (también addr_off_XXXXXX: Fune_Init $A8:96E3 guarda addr_off_A896D7 / A896DF en fune_var_A y Fune_Func_4 lee
        # de ahí current_instruction; la tabla acaba donde empieza la función siguiente)
        for mm in re.finditer(r'(current_instruction = )?(?:\baddr_|\b)(?:g_)?off_([0-9A-Fa-f]{2})([0-9A-Fa-f]{4})\b(;)?', body):
            if mm.group(1) and mm.group(4):                         # (YappingMaw_Func_3: addr_off_A8A025 es una lista, no una tabla)
                continue
            if int(mm.group(2), 16) != bank:
                continue
            a = int(mm.group(3), 16)
            for i in range(64):
                if i and ((bank << 16) | (a + 2 * i)) in fn:
                    break
                v = w((bank << 16) | (a + 2 * i))
                if v < 0x8000:
                    break
                res.add(v)
    return res


def direct_sms(bank, fam, ais):
    """spritemaps que el código pone a mano en spritemap_pointer, sin lista de instrucciones: al congelarse
    (Gripper_Func_4 $A2:E2A4 y JetPowerRipper_Shot $A2:E3A9: $E43F / $E44B; FastMovingSlowSinkingPlatform_Shot $A3:9F08:
    $A009 / $A015). Funciones de la familia y las de los punteros de IA de su definición."""
    entries_for1(bank, fam) if fam else None
    t = bank_src.get(bank, '')
    bodies = []
    if fam:
        bodies += [m.group(0) for m in re.finditer(r'^\S[^\n]*\b%s_\w+\([^)]*\) \{.*?^\}' % re.escape(fam), t, re.M | re.S)]
    for a in ais:
        bodies += [m.group(0) for m in re.finditer(r'^\S[^\n]*\w+\([^)]*\) \{  // 0x%06X\n.*?^\}' % a, t, re.M | re.S)]
    res = set()
    for body in bodies:
        for m in re.finditer(r'spritemap_pointer = (?:(addr_\w+?_([0-9A-F]{4}))|(-?\d+)|(v\d+));', body):
            if m.group(2):
                res.add(int(m.group(2), 16))
            elif m.group(3):
                res.add(int(m.group(3)) & 0xFFFF)
            else:                                     # una variable: los valores que se le asignan
                for mm in re.finditer(r'\b%s = (?:addr_\w+?_([0-9A-F]{4})|(-?\d+));' % m.group(4), body):
                    res.add(int(mm.group(1), 16) if mm.group(1) else int(mm.group(2)) & 0xFFFF)
    return {a for a in res if a >= 0x8000 and 1 <= w((bank << 16) | a) < 0x80}


def eproj_heads(bank, fam):
    res = set()
    for f in fam_variants(fam):
        res |= eproj_heads1(bank, f)
    return res


def eproj_heads1(bank, fam):
    """cabeceras de proyectiles que crea el código de la familia: (dirección, con los tiles de la sala)"""
    entries_for1(bank, fam)
    t = bank_src[bank]
    res = set()
    names = {}
    for m in re.finditer(r'(?:#define (addr_\w+) |\b(addr_\w+) = )0x([0-9a-fA-F]{4})', (SRC / 'funcs.h').read_text() + (SRC / 'ida_types.h').read_text() + t):
        names[m.group(1) or m.group(2)] = int(m.group(3), 16)
    for m in re.finditer(r'^\S[^\n]*\b%s_\w+\([^)]*\) \{.*?^\}' % re.escape(fam), t, re.M | re.S):
        # (y las cabeceras que el código guarda antes en una variable: FakeKraid_Instr $A6:9AD0, v6 = addr_kEproj_
        # MiniKraidSpikesLeft o Right, las púas del mini Kraid)
        for a in re.findall(r'= (addr_kEproj_\w+);', m.group(0)):
            if 'SpawnEprojWithGfx' in m.group(0) and names.get(a, 0) >= 0x8000:
                res.add((names[a], False))
        for mm in re.finditer(r'SpawnEproj(WithRoomGfx|WithGfx)\(([^;]*)\);', m.group(0)):
            for a in re.findall(r'\baddr_\w+', mm.group(2)):
                v = names.get(a)
                if v is None:                         # addr_loc_A8D02E: cabecera en $86:D02E con nombre de otro banco
                    m2 = re.search(r'_[0-9A-F]{2}([0-9A-F]{4})$', a)
                    v = int(m2.group(1), 16) if m2 else None
                if v is not None and 0x8000 <= v:
                    res.add((v, mm.group(1) == 'WithRoomGfx'))
    return res


# estados de las salas de Crateria (área 0)
SEL_LEN = {0xE5E6: 0, 0xE5FF: 2, 0xE612: 3, 0xE629: 3, 0xE652: 2, 0xE669: 2}   # como mkzebes.py


def room_states(ra):
    q, sts = 0x8F0000 | ra + 11, []
    for _ in range(16):
        k = w(q)
        n = SEL_LEN.get(k)
        if n is None:
            break
        if n == 0:
            sts.append((q + 2) & 0xFFFF)
            break
        sts.append(w(q + 2 + n - 2))
        q += 2 + n
    return sts


# proyectiles con los tiles comunes (gfx 0): explosiones de muerte de los enemigos (off_86EFD5) y lo que sueltan
# (off_86EF04): los mismos en todas las salas
einstr = {}
for m in re.finditer(r'^(?:static )?(?:NT_BOSS )?uint16 (\w+)\(uint16 k, uint16 (\w+)\) \{  // 0x(86[0-9A-F]{4})\n(.*?)^\}', PORT, re.M | re.S):
    P, a, body = m.group(2), int(m.group(3), 16), m.group(4)
    steps, jumps, stop = set(), set(), False
    for r in re.findall(r'return ([^;]*);', body):
        r = r.strip()
        mm = re.fullmatch(r'\(uint16\)\(%s \+ (\d+)\)' % P, r)
        if r == P:
            steps.add(0)
        elif mm:
            steps.add(int(mm.group(1)))
        elif re.fullmatch(r'\(uint16\)\(BW_86\(%s\)\)' % P, r):
            jumps.add(0)
        else:
            stop = True
    einstr[a & 0xFFFF] = (steps, jumps, stop)
# pre-instrucciones que una lista usa como instrucción (despacho de port_gen.c: "case 0x86XXXX: F(k); return jp;"),
# p. ej. $86:A05C tras EprojInstr_SetPreInstrAndRun en el láser de los piratas: siguen con la palabra de después
for m in re.finditer(r'case 0x86([0-9A-F]{4}): \w+\(k\); return jp;', PORT):
    einstr.setdefault(int(m.group(1), 16), ({0}, set(), False))


# funciones del banco $86 traducidas (port_gen.c): las listas que ponen en eproj_instr_list_ptr, las
# pre-instrucciones que ponen y las funciones que llaman (para seguir un proyectil por todo su código)
PFUN = {}
for m in re.finditer(r'^(?:static )?(?:NT_BOSS )?[\w ]+?\*?\b(\w+)\([^)]*\) \{  // 0x86([0-9A-F]{4})\n(.*?)^\}', PORT, re.M | re.S):
    PFUN[m.group(1)] = (int(m.group(2), 16), m.group(3))
PADDR = {a: n for n, (a, _) in PFUN.items()}
NAMES86 = {}
TABLES86 = {m.group(1): int(m.group(2), 16) for m in re.finditer(
    r'#define (k\w+) \(\(uint16\*\)RomFixedPtr\(0x86([0-9a-fA-F]{4})\)\)', (SRC / 'sm_86.c').read_text())}
for m in re.finditer(r'\b(addr_\w+) = 0x([0-9a-fA-F]{4})', (SRC / 'ida_types.h').read_text()):
    NAMES86[m.group(1)] = int(m.group(2), 16)


def code_lists(addrs):
    """listas de instrucciones que pone el código de estas funciones ($86) y de lo que ellas ponen o llaman"""
    todo, seen, lists = [PADDR[a] for a in addrs if a in PADDR], set(), set()
    while todo:
        n = todo.pop()
        if n in seen or n not in PFUN:
            continue
        seen.add(n)
        body = PFUN[n][1]
        for a in re.findall(r'eproj_instr_list_ptr\[[^\]]*\] = (\w+);', body):
            v = NAMES86.get(a)
            if v is None and re.fullmatch(r'0x[0-9A-Fa-f]{4}', a):
                v = int(a, 16)
            if v is not None:
                lists.add(v)
        # tabla de listas ($86:A7AB en EprojInit_BombTorizoStatueBreaking; traducido: BW_86(0xA7AB + 2 * i), en el
        # decomp kNombre[i] con #define kNombre ((uint16*)RomFixedPtr(0x86XXXX))): sus entradas, mientras sean
        # listas en orden
        tabs = [TABLES86.get(a) for a in re.findall(r'eproj_instr_list_ptr\[[^\]]*\] = (\w+)\[', body)]
        tabs += [int(a, 16) for a in re.findall(r'eproj_instr_list_ptr\[[^\]]*\] = \(\(uint16\)BW_86\(0x([0-9A-F]{4}) \+', body)]
        for t in tabs:
            prev = 0
            for i in range(16) if t else ():
                v = w(0x860000 | (t + 2 * i))
                if v < 0x8000 or v <= prev or v >= t:
                    break
                lists.add(v)
                prev = v
        # tablas de inicio (Eproj_InitXYVelRandom(j, addr_kEprojInit_X_init0, ...)): la lista es su primera palabra
        for a in [body] if 'Eproj_InitXYVelRandom(' in body else []:     # (la tabla va en una variable: v2 = c ? a : b)
            for nm in re.findall(r'\baddr_kEprojInit_\w+', a):
                t = NAMES86.get(nm)
                if t and w(0x860000 | t) >= 0x8000:
                    lists.add(w(0x860000 | t))
        for a in re.findall(r'eproj_pre_instr\[[^\]]*\] = 0x([0-9A-F]{4})', body):
            if int(a, 16) in PADDR:
                todo.append(PADDR[int(a, 16)])
        for c in re.findall(r'\b(\w+)\(', body):
            if c in PFUN:
                todo.append(c)
    return lists


def ewalk(start, out):
    todo, seen = [start], set()
    while todo:
        p = todo.pop()
        while p >= 0x8000 and p not in seen:
            seen.add(p)
            v = w(0x860000 | p)
            if v in (0xECE3, 0xED17):                # EprojInstr_ECE3/ED17: crean un objeto de sprite (CreateSpriteAtPos)
                out.add(('s', w(0x860000 | (p + 2))))
            if 'SetPreInstr' in PADDR.get(v, ''):  # EprojInstr_SetPreInstr_ ($86:8161): su pre-instrucción (argumento)
                EINSTR_SEEN.add(w(0x860000 | (p + 2)))
            if v & 0x8000:
                ent = einstr.get(v)
                if ent is None:
                    UNKNOWN.add(0x860000 | v)
                    break
                steps, jumps, stop = ent
                for j in jumps:
                    todo.append(w(0x860000 | (p + 2 + j)))
                if not steps:
                    break
                for st_ in sorted(steps)[1:]:
                    todo.append(p + 2 + st_)
                p = p + 2 + min(steps)
                continue
            out.add(w(0x860000 | (p + 2)))
            p += 4


def sprite_ilist(idx):
    """spritemaps ($B4) de la lista de un objeto de sprite (kCreateSprite_Ilists[idx], $B4:BDA8): (tiempo, spritemap)"""
    out = set()
    p = w(0xB4BDA8 + 2 * idx)
    for _ in range(64):
        t = w(0xB40000 | p)
        if t & 0x8000:
            break
        out.add(w(0xB40000 | (p + 2)))
        p += 4
    return out


def instr_spawns(bank, seen):
    """lo que crean las instrucciones de las listas recorridas (seen: (banco, lugar)): objetos de sprite
    (CreateSpriteAtPos con tipo y paleta fijos) y proyectiles con los tiles de la sala (SpawnEprojWithRoomGfx). Spore
    Spawn al morir (Draygon_Instr_26 $A5:E9B1, Draygon_Instr_28 $A5:E96E): sus explosiones no estaban en ningún registro
    (la grabación no lo vence) y no se dibujaban"""
    so, ep = set(), set()
    for b_, p_ in seen:
        v = w((b_ << 16) | p_)
        body = instr_body.get((b_ << 16) | v) if v >= 0x8190 else None
        if not body:
            continue
        for t_, pl_ in re.findall(r'CreateSpriteAtPos\([^;]*?, (\d+|0x[0-9A-Fa-f]+), (\d+|0x[0-9A-Fa-f]+)\);', body):
            so.add((int(t_, 0), int(pl_, 0)))
        for h_, pa_ in re.findall(r'SpawnEprojWithRoomGfx\(0x([0-9A-Fa-f]{4}), (\d+|0x[0-9A-Fa-f]+)\)', body):
            ep.add((int(h_, 16), int(pa_, 0)))
    return so, ep


def eproj_sms_param(hdr, param):
    """eproj_sms o, si su inicio elige la lista de una tabla con el parámetro (EprojInit_DustCloudOrExplosion $86:E468:
    BW_86(0xE42C + 2 * eproj_init_param_1) en port_gen.c), la de esa entrada (code_lists solo toma las primeras, mientras vayan en orden)"""
    ini = PADDR.get(w(0x860000 | hdr))
    body = PFUN[ini][1] if ini in PFUN else ''
    tab = re.findall(r'eproj_instr_list_ptr\[[^\]]*\] = \(\(uint16\)BW_86\(0x([0-9A-F]{4}) \+ 2 \* \((?:\(uint8\))?eproj_init_param_1\)\)\)', body)
    es = set() if tab else eproj_sms(hdr)       # (con la tabla, la lista de la cabecera no se usa)
    for a in re.findall(r'eproj_instr_list_ptr\[[^\]]*\] = \(\(uint16\)BW_86\(0x([0-9A-F]{4}) \+ 2 \* \((?:\(uint8\))?eproj_init_param_1\)\)\)', body):
        ewalk(w(0x860000 | (int(a, 16) + 2 * (param & 0xFF))), es)
    return es


def ep_list(tab, i):
    out = set()
    v = w(tab + 2 * i)
    if v >= 0x8000:
        ewalk(v, out)
    return out


DEATH = [ep_list(0x86EFD5, i) for i in range(5)]       # explosión de muerte por tipo (EnemyDeathAnimation)
PICKUP = [ep_list(0x86EF04, i) for i in range(6)]      # 1 energía, 2 energía grande, 3 power bombs, 4 misiles, 5 súper
# probabilidades de lo que suelta ($B4: energía, energía grande, misil, nada, súper, power bomb) -> PICKUP
DROP_TO_PICKUP = {0: 1, 1: 2, 2: 4, 4: 5, 5: 3}

def eproj_sms(hdr):
    """spritemaps de un proyectil enemigo (cabecera en $86): su lista y las listas que pone su código (inicio,
    pre-instrucciones y sus instrucciones), p. ej. los bichos del Kago ($86:D03C/D04A/D052)"""
    es = set()
    EINSTR_SEEN.clear()
    ewalk(w(0x860000 | (hdr + 4)), es)
    done_l = set()
    while True:
        ls = code_lists({w(0x860000 | hdr), w(0x860000 | (hdr + 2))} | EINSTR_SEEN) - done_l
        if not ls:
            break
        for l_ in ls:
            ewalk(l_, es)
        done_l |= ls
    return es


# instrucciones de PLM que crean un proyectil con los tiles de la sala (sm_84.c: PlmInstr_X ... SpawnEprojWithRoomGfx(0xYYYY:
# PlmInstr_SpawnTorizoStatueBreaking $84:D357 -> $86:A993, los trozos de la estatua del Bomb Torizo)
PLM_EPROJ = {}
# instrucciones de PLM ($84): (tamaños de sus argumentos, saltos desde un argumento, se detiene)
PLM_INSTR = {}
for m in re.finditer(r'^const uint8 \*PlmInstr_(\w+)\([^)]*\) \{  // 0x84([0-9A-F]{4})\n(.*?)^\}',
                     (SRC / 'sm_84.c').read_text(), re.M | re.S):
    a, body = int(m.group(2), 16), m.group(3)
    mm = re.search(r'SpawnEprojWithRoomGfx\((0x[0-9A-Fa-f]{4}|addr_\w+)', body)
    if mm:
        v = int(mm.group(1), 16) if mm.group(1).startswith('0x') else NAMES86.get(mm.group(1))
        if v:
            PLM_EPROJ[a] = v
    steps, jumps, stop = set(), set(), False
    for r in re.findall(r'return ([^;]*);', body):
        r = r.strip()
        mj = re.fullmatch(r'INSTRB_RETURN_ADDR\(GET_WORD\(plmp(?: \+ (\d+))?\)\)', r)
        ms = re.fullmatch(r'plmp(?: \+ (\d+))?', r)
        if ms:
            steps.add(int(ms.group(1) or 0))
        elif mj:
            jumps.add(int(mj.group(1) or 0))
        elif r == '0' and m.group(1) == 'Sleep':
            steps.add(0)                                  # (sigue al despertar)
        else:
            stop = True
    PLM_INSTR[a] = (steps, jumps, stop)


def plm_walk(il):
    """instrucciones de una lista de PLM ($84) por las que se puede pasar"""
    todo, seen, found = [il], set(), set()
    while todo and len(seen) < 400:
        p = todo.pop()
        while 0x8000 <= p and p not in seen:
            seen.add(p)
            v = w(0x840000 | p)
            if v < 0x8000:                                # (tiempo, instrucción de dibujo)
                p += 4
                continue
            ent = PLM_INSTR.get(v)
            if ent is None:
                break
            found.add(v)
            steps, jumps, _ = ent
            for j in jumps:
                todo.append(w(0x840000 | (p + 2 + j)))
            if not steps:
                break
            for st_ in sorted(steps)[1:]:
                todo.append(p + 2 + st_)
            p = p + 2 + min(steps)
    return found


def all_zebes_rooms():
    """las salas de Zebes (áreas 0-5) alcanzables por puertas desde el aterrizaje (91F8): todo el juego"""
    seen, todo = set(), [0x91F8]
    while todo:
        ra = todo.pop()
        if ra in seen:
            continue
        seen.add(ra)
        dl, i = 0x8F0000 | w(0x8F0000 | (ra + 9)), 0
        while w(dl + 2 * i) >= 0x8000:
            d = w(0x830000 | w(dl + 2 * i))
            if d >= 0x8000:
                todo.append(d)
            i += 1
    return sorted(x for x in seen if rom.b(0x8F0000 | (x + 1)) <= 5)


if len(sys.argv) > 5 and sys.argv[5] == 'todas':
    rooms = all_zebes_rooms()
else:
    rooms = sorted({int(x.split(':')[0], 16) for x in sys.argv[5].split(',')}) if len(sys.argv) > 5 else []
lines = set()
opt_lines = set()                                   # (explosión por contacto: opcionales, abajo)
for ra in rooms:
    for st in room_states(ra):
        pop = w(0x8F0000 | st + 8)
        # proyectiles que crean los PLMs de la sala (PLM_EPROJ): las instrucciones de su lista (plm_walk)
        plm = w(0x8F0000 | st + 20)
        q = 0x8F0000 | plm
        while plm and w(q):
            for v in plm_walk(w(0x840000 | (w(q) + 2))):
                if v in PLM_EPROJ:
                    for sm in eproj_sms(PLM_EPROJ[v]):
                        lines.add('%04X eproj %04X 0000' % (ra, sm))
            q += 6
        # Ridley de Norfair (E17F): lo que su código dibuja aparte (cola, alas: DrawA6Spritemap $A6:DC13) y sus bolas
        # de fuego, las mismas claves que Ceres (mkmd.ridley_keys) en el formato de Zebes
        q_ = 0xA10000 | w(0x8F0000 | st + 8)
        while w(q_) != 0xFFFF:
            if w(q_) == 0xE17F and ra != 0xE0B5:
                for k_ in mkmd.ridley_keys(rom):
                    if len(k_) > 2 and k_[0] in ('a6', 'enemy') and '0000' in k_[2:4]:
                        continue                  # (sin el destello: en la VRAM de objetos no entran dos juegos)
                    if k_[0] == 'a6':
                        lines.add('%04X enemy A6 %s %s 0000' % (ra, k_[1], k_[2]))
                    elif k_[0] == 'enemy':
                        lines.add('%04X enemy %s %s %s %s' % ((ra,) + tuple(k_[1:])))
                    elif k_[0] == 'eproj':
                        lines.add('%04X eproj %s %s' % (ra, k_[1], k_[2]))
            q_ += 16
        ets = w(0x8F0000 | st + 10)
        # tilesets: paleta y tiles de cada enemigo (LoadEnemyGfxIndexes, $A0:8BF3)
        gfx = {}
        f = 0
        e = 0xB40000 | ets
        while w(e) != 0xFFFF:
            ed, dst = w(e), w(e + 2)
            gfx.setdefault(ed, ((dst & 0xF) << 9, f))
            f += (w(0xA00000 | ed) & 0x7FFF) >> 5
            e += 4
        e = 0xA10000 | pop
        while w(e) != 0xFFFF:
            ed, ip = w(e), w(e + 6)
            d = 0xA00000 | ed
            bank = rom.b(d + 0x0C)
            init_ai = w(d + 0x12)
            name = fn.get((bank << 16) | init_ai) or ''
            fam = family_of(name)
            pal, tiles = gfx.get(ed, (2560, 0))
            sms = set()
            seen = set()
            starts = {ip} | (entries_for(bank, fam) if fam else set())
            for s in starts:
                walk(bank, s, sms, seen)
            isos, ieps = instr_spawns(bank, seen)
            sms |= direct_sms(bank, fam, [(bank << 16) | w(d + o_) for o_ in (0x18, 0x1A, 0x1C, 0x1E, 0x20, 0x28, 0x30, 0x32)])
            ext_code = bool(fam) and any('extra_properties |= 4' in mm.group(0) for mm in re.finditer(
                r'^\S[^\n]*\b%s_\w+\([^)]*\) \{.*?^\}' % re.escape(fam), bank_src.get(bank, ''), re.M | re.S))
            if w(e + 10) & 4 or ext_code:              # (Torizo_Init lo pone en su código)
                # spritemaps extendidos (extra_properties & 4, WriteEnemyOams $A0:944A): la lista apunta a una tabla
                # de partes (x, y, spritemap, caja); se dibuja cada parte (las de tilemap, 0xFFFE, no son sprites)
                ext = set()
                # las tablas de un enemigo van seguidas en la ROM: desde la primera que se encontró, todas las de la
                # tira (Torizo: $AA:A4F0-B096; sus listas se eligen en el código y el recorrido no las ve todas)
                def ext_ok(a):
                    n = w((bank << 16) | a)
                    return 1 <= n <= 32 and all(w((bank << 16) | (a + 2 + 8 * i + 4)) >= 0x8000 for i in range(n))
                valid = sorted(a for a in sms if ext_ok(a)) if ext_code else []
                for a in valid:
                    while a < 0xFFF0 and ext_ok(a):
                        sms = sms | {a}
                        a += 2 + 8 * w((bank << 16) | a)
                for sm in sms:
                    n = rom.b((bank << 16) | sm)
                    if not 1 <= n <= 32:
                        continue
                    for i in range(n):
                        sub = w((bank << 16) | (sm + 2 + 8 * i + 4))
                        if sub >= 0x8000 and 1 <= w((bank << 16) | sub) < 0x80:   # spritemap (no tilemap 0xFFFE)
                            ext.add(sub)
                sms = ext
            # paleta 0 puesta por el código de la familia (Torizo_Init: palette_index = 0; los sprites usan la de cada
            # pieza del spritemap)
            pal0 = bool(fam) and any(re.search(r'palette_index = 0;', mm.group(0)) for mm in re.finditer(
                r'^\S[^\n]*\b%s_\w+\([^)]*\) \{.*?^\}' % re.escape(fam), bank_src.get(bank, ''), re.M | re.S))
            init_src = re.search(r'^\S[^\n]*\b%s_Init\(void\) \{.*?^\}' % re.escape(fam), bank_src.get(bank, ''), re.M | re.S) if fam else None
            only0 = bool(init_src) and 'palette_index = 0;' in init_src.group(0)   # (Torizo: siempre la de las piezas)
            # paleta y tiles fijos puestos por su Init (Zebetites_Init: palette_index = 1024, vram_tiles_index = 128; la
            # población dice otros y las claves no coincidían: las zebetites no se veían)
            # (además de las de la población: si el Init las pone solo a veces, quedan las dos)
            gfx_v = [(pal, tiles)]
            if init_src:
                mp_ = re.search(r'palette_index = (\d+);', init_src.group(0))
                mt_ = re.search(r'vram_tiles_index = (\d+);', init_src.group(0))
                if mp_ and int(mp_.group(1)):
                    gfx_v.append((int(mp_.group(1)) if mp_ and int(mp_.group(1)) else pal, int(mt_.group(1)) if mt_ else tiles))
            for sm in sms:
                for pal_, tiles_ in gfx_v:
                    for p in ((0,) if only0 else (pal_, 0) if pal0 else (pal_,)):   # el destello (paleta 0): misma imagen, otra línea (md_engine.c)
                        lines.add('%04X enemy %02X %04X %04X %04X' % (ra, bank, sm, p, tiles_))
            # sus proyectiles (los que crea el código de su familia): la lista de la cabecera ($86)
            for hdr, room_gfx in eproj_heads(bank, fam) if fam else ():
                es = eproj_sms(hdr)
                for sm in es:   # (con la paleta 0 del código, como Torizo_Init, el proyectil también: eproj_gfx_idx)
                    lines.add('%04X eproj %04X %04X' % (ra, sm, 0 if room_gfx else ((0 if only0 else pal) | tiles)))
                    # (si el código pone palette_index = 0 en algún momento, también con ella: Crocomire_Func_71 la pone
                    # justo antes de crear los trozos de la pared, SpawnEprojWithGfx = vram_tiles_index | palette_index)
                    if pal0 and not room_gfx:
                        lines.add('%04X eproj %04X %04X' % (ra, sm, tiles))
            # al morir: su explosión (0 al dispararle; death_anim) y lo que puede soltar
            eps = DEATH[0] | (DEATH[w(d + 0x22)] if w(d + 0x22) < 5 else set())
            # explosiones que pide el código de la familia con su tipo (Kago_Shot: EnemyDeathAnimation(k, 4))
            touch1 = False
            if fam:
                for mm in re.finditer(r'^\S[^\n]*\b%s_\w+\([^)]*\) \{.*?^\}' % re.escape(fam), bank_src.get(bank, ''), re.M | re.S):
                    for t_ in re.findall(r'EnemyDeathAnimation\(\w+, (\d)\)', mm.group(0)):
                        if int(t_) < 5:
                            eps |= DEATH[int(t_)]
                    if re.search(r'\bEnemy_NormalTouchAI_\w+\(|\bNormalEnemyTouchAi\(', mm.group(0)):
                        touch1 = True
            # al tocarlo Samus con Speed Booster, Screw Attack o Shinespark: NormalEnemyTouchAi ($A0:A477) muere con la
            # explosión 1 (EnemyDeathAnimation(k, 1)); su IA de contacto es la normal de su banco ($xx:8023) o esa.
            # Opcionales (eprojopt): si con ellas los objetos de la sala no entran, mkzobj.py las deja afuera (sin la
            # explosión; antes de 2026-12 nunca se dibujó)
            # (solo si el contacto le hace daño: columnas 16/17/18/20 de su tabla de vulnerabilidad, $B4; los jefes
            # tienen 0 ahí y nunca mueren así: Kraid, Ridley, Crocomire, Botwoon)
            vp_ = w(d + 0x3C) or 0xEC1C
            hurt = any(rom.b(0xB40000 | (vp_ + i)) & 0x7F for i in (16, 17, 18, 20))
            if hurt and (touch1 or w(d + 0x30) == 0x8023 or ((bank << 16) | w(d + 0x30)) == 0xA0A477):
                for sm in DEATH[1]:
                    opt_lines.add('%04X eprojopt %04X 0000' % (ra, sm))
            dc = w(d + 0x3A)
            if dc:
                for i, pk in DROP_TO_PICKUP.items():
                    if rom.b(0xB40000 | (dc + i)):
                        eps |= PICKUP[pk]
            eps.add(('s', 55))                       # NormalEnemyShotAi: humo al recibir un disparo
            eps.add(('s', 6))                        # disparo que no hace daño (NormalEnemyShotAiSkipDeathAnim, CreateDudShot)
            for t_, pl_ in isos:                     # (DrawSpriteObjects: paleta & 0xE00, tiles & 0x1FF)
                for so in sprite_ilist(t_):
                    lines.add('%04X sprobj %04X %04X %04X' % (ra, so, pl_ & 0xE00, pl_ & 0x1FF))
            for h_, pa_ in ieps:
                for sm in eproj_sms_param(h_, pa_):
                    lines.add('%04X eproj %04X 0000' % (ra, sm))
            for sm in eps:
                if isinstance(sm, tuple):
                    for so in sprite_ilist(sm[1]):
                        lines.add('%04X sprobj %04X 0000 0000' % (ra, so))
                else:
                    lines.add('%04X eproj %04X 0000' % (ra, sm))
            print('%04X %04X %s: %d listas, %d spritemaps' % (st, ed, fam, len(starts), len(sms)), file=sys.stderr)
            e += 16
lines |= {l_ for l_ in opt_lines if l_.replace('eprojopt', 'eproj') not in lines}
Path(OUT).write_text('\n'.join(sorted(lines)) + '\n')
print('%d claves' % len(lines), file=sys.stderr)
print('instrucciones sin traducir:', ' '.join('%06X %s' % (a, fn.get(a, '?')) for a in sorted(UNKNOWN)), file=sys.stderr)
