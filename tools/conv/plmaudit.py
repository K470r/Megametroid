#!/usr/bin/env python3
"""MegaMetroid — los PLMs que crea el código del juego y los bloques que dibujan, sala por sala (docs/37, docs/42).

mkzebes.py convierte para cada sala los bloques de su mapa y los de los PLMs que sabe que pueden salir: la lista de
la sala, las puertas, las reacciones de los bloques ($94) y el aire especial ($94:9B06). Pero el código también crea
PLMs: el de las salas ($8F: inicio y código de la sala, puertas), los jefes y algunos enemigos. Un PLM que dibuja
un bloque que la sala no tiene, en la Genesis no se ve (la planta de Brinstar, A2F7).

Aquí, desde el decomp:
  * cada llamada que crea un PLM (SpawnHardcodedPlm, SpawnPLM con una constante, o las cabeceras que nombra la
    función que lo crea);
  * en qué salas puede correr esa función: el grafo de llamadas del decomp, hacia arriba, hasta una raíz conocida:
    el código de inicio / de la sala / de la puerta de un estado ($8F), o el código de un enemigo de la población;
  * los bloques que dibuja cada PLM (plmscan.py).

code_plms(rom_w16) -> {sala: {cabecera}}: lo usa mkzebes.py. Solo, compara con zblocks.log (de mkzebes.py) y lista
los bloques que faltan; con un registro de zcover (MM_DRAWLOG, líneas plmblock), también lo que pasó en ejecución:
    plmaudit.py rom.smc res/gen/engine/zblocks.log [draw.log]
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent.parent / "sm" / "src"
sys.path.insert(0, str(HERE))

# funciones que no son una raíz ni un camino útil: el motor de los PLMs y las rutinas comunes que llaman a todo
SKIP_FUNCS = {"SpawnPLM", "SpawnHardcodedPlm", "SpawnRoomPLM", "SpawnEnemyPLM"}
# (SEL_LEN: RoomDefStateSelect, como mkzebes.py)
SEL_LEN = {0xE5E6: 0, 0xE5FF: 2, 0xE612: 3, 0xE629: 3, 0xE652: 2, 0xE669: 2}


def _functions():
    """nombre -> (dirección, banco, cuerpo) de todas las funciones del decomp con su dirección"""
    out = {}
    for f in sorted(SRC.glob("sm_*.c")):
        t = f.read_text(errors="replace")
        # (también las que no tienen dirección: los despachos CallXxx(uint32 ea) { switch... } del decomp)
        for m in re.finditer(r'^[A-Za-z][^\n;=]*?\b(\w+)\(([^)]*)\) \{(?:  // 0x([0-9A-F]{6}))?\n(.*?)^\}', t, re.M | re.S):
            out.setdefault(m.group(1), (int(m.group(3), 16) if m.group(3) else 0, f.name, m.group(4)))
    return out


def _consts():
    """addr_kPlmHeader_... y similares -> valor (ida_types.h / funcs.h)"""
    c = {}
    for f in ("ida_types.h", "funcs.h", "variables.h"):
        p = SRC / f
        if p.exists():
            for m in re.finditer(r'\b(addr_\w+) = 0x([0-9A-Fa-f]{4,6})', p.read_text()):
                c[m.group(1)] = int(m.group(2), 16) & 0xFFFF
            for m in re.finditer(r'#define (addr_\w+) 0x([0-9A-Fa-f]{4,6})', p.read_text()):
                c[m.group(1)] = int(m.group(2), 16) & 0xFFFF
    return c


def spawn_sites(funcs, consts, w16, plm_setups):
    """función -> {cabeceras de PLM que crea} (y las llamadas que no se resolvieron, para revisarlas a mano)"""
    sites, unresolved = {}, []
    for name, (addr, fname, body) in funcs.items():
        if fname == "sm_84.c" or name in SKIP_FUNCS:
            continue
        hs = set()
        for m in re.finditer(r'SpawnHardcodedPlm\(\(SpawnHardcodedPlmArgs\) \{[^}]*?, (0x[0-9a-fA-F]+) \}\)', body):
            hs.add(int(m.group(1), 16))
        calls = re.findall(r'\bSpawn(?:PLM|EnemyPLM)\(([^;]*)\);', body)
        for arg in calls:
            arg = arg.strip()
            if re.fullmatch(r'0x[0-9a-fA-F]+', arg):
                hs.add(int(arg, 16) & 0xFFFF)
            elif arg in consts:
                hs.add(consts[arg])
            else:
                # (una variable o una tabla: las cabeceras que la función nombra, y las de las tablas de PLMs que lee)
                cands = {consts[a] for a in re.findall(r'\baddr_\w+', body) if a in consts}
                for t in re.findall(r'\b(?:g_)?off_84([0-9A-Fa-f]{4})\b|\bkPlmHeaders?\w*_84([0-9A-F]{4})', body):
                    a = int(t[0] or t[1], 16)
                    for i in range(64):
                        v = w16(0x840000 | (a + 2 * i))
                        if v < 0x8000 or w16(0x840000 | v) not in plm_setups:
                            break
                        cands.add(v)
                cands = {h for h in cands if 0x8000 <= h and w16(0x840000 | h) in plm_setups}
                if cands:
                    hs |= cands
                else:
                    unresolved.append((name, addr, arg))
        hs = {h for h in hs if 0x8000 <= h and w16(0x840000 | h) in plm_setups}
        if hs:
            sites[name] = hs
    return sites, unresolved


def _callers(funcs):
    """función -> {funciones que la nombran (llamada, puntero en una tabla, FUNC16...)}"""
    names = set(funcs)
    callers = {}
    tok = re.compile(r'\b[A-Za-z_]\w*\b')
    for name, (_, _, body) in funcs.items():
        for t in set(tok.findall(body)) & names:
            if t != name:
                callers.setdefault(t, set()).add(name)
    # tablas de punteros a funciones fuera de las funciones (static Func_V *const off_...[] = { A, B };)
    for f in sorted(SRC.glob("sm_*.c")):
        t = f.read_text(errors="replace")
        for m in re.finditer(r'^static [^\n=]*\b(\w+)\[[^\]]*\] = \{(.*?)\};', t, re.M | re.S):
            for x in set(tok.findall(m.group(2))) & names:
                callers.setdefault(x, set()).add("@" + m.group(1))
            for name, (_, _, body) in funcs.items():
                pass
    # quién usa cada tabla
    tabs = {}
    for name, (_, _, body) in funcs.items():
        for x in re.findall(r'\b(off_\w+|g_off_\w+|k\w+)\b', body):
            tabs.setdefault("@" + x, set()).add(name)
    return callers, tabs


ENGINE_BANKS = set(range(0x80, 0x95)) | {0xA0}       # (y $A0: el motor de los enemigos)


def _bank(funcs, n):
    m = re.match(r"sm_([0-9a-fA-F]{2})\.c", funcs[n][1]) if n in funcs else None
    return int(m.group(1), 16) if m else None


def _fx_type_funcs():
    """tipo de efecto / 2 -> función (kFxTypeFuncPtrs, $89:AB82)"""
    t = (SRC / "sm_89.c").read_text()
    m = re.search(r'kFxTypeFuncPtrs\[\d+\] = \{[^\n]*\n(.*?)\};', t, re.S)
    return {i: n for i, n in enumerate(re.findall(r'(\w+),', m.group(1))) if not n.startswith("nullsub")}


def room_states(w16, ra):
    q, sts = 0x8F0000 | (ra + 11), []
    while True:
        n = SEL_LEN.get(w16(q))
        if n is None:
            return sts
        if n == 0:
            sts.append((q + 2) & 0xFFFF)
            return sts
        sts.append(w16(q + n))
        q += 2 + n


def code_plms(w16, rooms, fam_rooms, verbose=False):
    """{sala: {cabeceras}} de los PLMs que puede crear el código del juego en esa sala.
    rooms: {sala: [estados]}; fam_rooms: {nombre de función de IA o familia: {salas}}"""
    from plmlib import PLM_SETUPS, room_doors  # noqa: E402
    funcs = _functions()
    consts = _consts()
    sites, unresolved = spawn_sites(funcs, consts, w16, PLM_SETUPS)
    callers, tabs = _callers(funcs)
    by_addr = {a: n for n, (a, _, _) in funcs.items() if a}
    # raíces: el código de los estados y de las puertas de cada sala
    root_rooms = {}
    for ra, sts in rooms.items():
        for st in sts:
            for off in (18, 24):                      # código de la sala, código de inicio
                a = w16(0x8F0000 | (st + off))
                if a >= 0x8000 and (0x8F0000 | a) in by_addr:
                    root_rooms.setdefault(by_addr[0x8F0000 | a], set()).add(ra)
        # código de las puertas que llevan a la sala (la puerta de $83, desplazamiento 10: corre al entrar)
    for ra in rooms:
        for d in room_doors(w16, ra):
            dest = w16(0x830000 | d)
            a = w16(0x830000 | (d + 10))
            if dest in rooms and a >= 0x8000 and (0x8F0000 | a) in by_addr:
                root_rooms.setdefault(by_addr[0x8F0000 | a], set()).add(dest)
    for n, rs in fam_rooms.items():
        if n in funcs:
            root_rooms.setdefault(n, set()).update(rs)
    # el efecto de cada estado ($83, +6; tipo en +9): LoadFXHeader llama a kFxTypeFuncPtrs[tipo / 2] ($89:AB82)
    fx_funcs = _fx_type_funcs()
    for ra, sts in rooms.items():
        for st in sts:
            p = w16(0x8F0000 | (st + 6))
            for i in range(16 if p >= 0x8000 else 0):
                e = 0x830000 | (p + 16 * i)
                n = fx_funcs.get(w16(e + 8) >> 9)
                if n:
                    root_rooms.setdefault(n, set()).add(ra)
                if w16(e) in (0, 0xFFFF):
                    break
    out, report = {}, []
    for f, hs in sites.items():
        seen, todo, rs = {f}, [f], set()
        while todo:
            x = todo.pop()
            if x in root_rooms:
                rs |= root_rooms[x]
                continue                              # (una raíz: no seguir hacia arriba, sería otra sala)
            for c in callers.get(x, ()):
                ups = tabs.get(c, ()) if c.startswith("@") else (c,)
                for u in ups:
                    # (no subir al motor común desde otro banco: lo llama todo, en todas las salas)
                    if _bank(funcs, u) in ENGINE_BANKS and _bank(funcs, u) != _bank(funcs, x) and u not in root_rooms:
                        continue
                    if u not in seen and u not in SKIP_FUNCS:
                        seen.add(u)
                        todo.append(u)
        for ra in rs:
            out.setdefault(ra, set()).update(hs)
        report.append((f, funcs[f][0], sorted(hs), sorted(rs)))
    if verbose:
        return out, report, unresolved
    return out


def family_rooms(w16, rooms, rb):
    """{función: {salas}}: las funciones de IA de cada enemigo de la población (sus punteros en la definición) y las
    de su familia (Familia_*), en las salas donde está"""
    funcs = _functions()
    by_addr = {a: n for n, (a, _, _) in funcs.items() if a}
    fam = {}
    for ra, sts in rooms.items():
        for st in sts:
            p = 0xA10000 | w16(0x8F0000 | (st + 8))
            for _ in range(32):
                ed = w16(p)
                if ed == 0xFFFF:
                    break
                d = 0xA00000 | ed
                bank = rb(d + 0x0C)
                for o in (0x12, 0x18, 0x1A, 0x1C, 0x1E, 0x20, 0x28, 0x30, 0x32):
                    a = (bank << 16) | w16(d + o)
                    n = by_addr.get(a)
                    if n:
                        fam.setdefault(n, set()).add(ra)
                        pre = n.split("_")[0]
                        for n2, (a2, _, _) in funcs.items():
                            if n2.startswith(pre + "_") and (a2 >> 16) == bank:
                                fam.setdefault(n2, set()).add(ra)
                p += 16
    return fam


if __name__ == "__main__":
    import mkmd
    rom = mkmd.Rom(sys.argv[1])
    w16 = rom.w
    from plmlib import Plms, all_rooms  # noqa: E402
    plm_blocks = Plms(w16).blocks
    rooms = {ra: room_states(w16, ra) for ra in all_rooms(w16)}
    fr = family_rooms(w16, rooms, rom.b)
    cp, report, unresolved = code_plms(w16, rooms, fr, verbose=True)
    print("# llamadas que crean PLMs y en qué salas pueden correr")
    for f, a, hs, rs in sorted(report, key=lambda x: x[1]):
        print("%06X %-48s PLMs %s  salas %s" % (a, f, " ".join("%04X" % h for h in hs),
                                                  " ".join("%04X" % r for r in rs) or "NINGUNA"))
    print("# sin resolver (revisar a mano)")
    for n, a, arg in unresolved:
        print("%06X %s: SpawnPLM(%s)" % (a, n, arg))
    if len(sys.argv) > 2:
        have = {}
        for l in Path(sys.argv[2]).read_text().splitlines():
            f = l.split()
            if len(f) >= 2:
                have.setdefault(int(f[0], 16), []).append((int(f[1], 16), {int(x, 16) for x in f[2:]}))
        print("# bloques que faltan (sala estado PLM: bloques)")
        nmiss = 0
        for ra in sorted(cp):
            for h in sorted(cp[ra]):
                bl = {x & 0x3FF for x in plm_blocks(h)}
                for st, hb in have.get(ra, []):
                    miss = bl - hb
                    if miss:
                        nmiss += 1
                        print("%04X %04X %04X: %s" % (ra, st, h, " ".join("%03X" % x for x in sorted(miss))))
        print("# %d faltas" % nmiss)
    if len(sys.argv) > 3:
        # en ejecución: los bloques que los PLMs escribieron de verdad (MM_DRAWLOG de zcover, líneas plmblock)
        by_st = {st: hb for rs in have.values() for st, hb in rs}
        miss = {}
        for l in Path(sys.argv[3]).read_text().splitlines():
            f = l.split()
            if len(f) == 4 and f[1] == "plmblock":
                st, b = int(f[2], 16), int(f[3], 16)
                if b not in by_st.get(st, set()):
                    miss.setdefault((int(f[0], 16), st), set()).add(b)
        print("# en ejecución: bloques que escribió un PLM y la sala no tiene (sala estado: bloques)")
        for k in sorted(miss):
            print("%04X %04X: %s" % (k + (" ".join("%03X" % x for x in sorted(miss[k])),)))
        print("# %d estados con faltas" % len(miss))
