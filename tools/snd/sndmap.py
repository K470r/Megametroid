#!/usr/bin/env python3
"""MegaMetroid — qué efectos de sonido pueden sonar con cada conjunto de música cargado (docs/55).

La Genesis guarda la música y los efectos de cada conjunto en una página del SSF2 que se ve en la ventana 6
(0x300000-0x37FFFF) y que se cambia solo al subir un conjunto (music_upload, como APU_UploadBank $80:8F0C). Hace falta
saber qué efectos se pueden pedir mientras cada conjunto está cargado. Todo sale del decomp (sm/src) y de tu ROM:

1. Quién pide cada efecto (tools/snd/sfxscan.py): una función del decomp, o una instrucción con el número en la
   lista (PlmInstr_QueueSfx*, EprojInstr_QueueSfx*, las de los enemigos...).
2. Qué alcanza cada "entrada" (hacia abajo, siguiendo el decomp):
   - un enemigo (EnemyDef en $A0: sus punteros de IA, en su banco);
   - un proyectil de enemigo (EprojDef en $86: init, pre-instrucción, listas);
   - un PLM (cabecera en $84: su inicio y sus listas, recorridas con las instrucciones de src/core/plm.c);
   - el código de la sala (RoomDefRoomstate: main_code_ptr, room_setup_code; $8F).
   De una función: las funciones que llama o que nombra (FUNC16, fn...), los datos que nombra (addr_..., RomPtr) y,
   si un dato es una lista de instrucciones, las funciones de su banco cuyas direcciones aparecen en la lista (desde
   el dato hasta el siguiente que el decomp nombra) con el número que sigue a las que lo llevan. Los despachadores
   (funciones con muchos `case fn...`) no se siguen. Puede dar de más (una palabra de datos igual a una dirección);
   de menos solo si el decomp no nombra algo.
3. Cada sala: sus enemigos, PLM, efectos de la capa 3 (lava/ácido) y su código; los conjuntos que se pueden escuchar en
   ella: el de su cabecera (estado), o, si es 0 (sin cambio), los de las salas vecinas por puertas; más los que pide
   el código de sus enemigos/PLM (los jefes: QueueMusic_Delayed8(0xFFxx)).
   Además (docs/55, "Los efectos mudos"), lo que no está en esas listas y se crea al jugar:
   - los PLM que crean los bloques de la sala al romperse, dispararles, pisarlos...: el tipo y el BTS de cada bloque del
     nivel (y los que ponen los PLM) con las tablas del banco $94 (block_plms);
   - lo que crea el código común (bancos globales) en cualquier sala: la explosión de un enemigo que muere (comunes);
   - el grito de cada enemigo al que le hacen daño (EnemyDef.hurt_sfx) y los que otros crean;
   - las constantes del decomp con nombre (addr_kEproj_EnemyDeathExplosion), las tablas de la ROM y del decomp que una
     función lee (g_off_A3AAD2, off_86B209): las listas que llevan se recorren con el largo de cada instrucción.
4. Efectos globales: los que pide el código de Samus, proyectiles, HUD, pausa, puertas, el código común de enemigos
   ($A0) y las cajas de mensaje: suenan en cualquier conjunto y van en la parte fija.

Uso: sndmap.py sm.smc [--salas]"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools" / "conv"))
import sfxscan                                       # noqa: E402
import sfxlist                                       # noqa: E402
from plmscan import instr_table                       # noqa: E402

SMSRC = sfxscan.SMSRC
GLOBAL_BANKS = {0x80, 0x81, 0x82, 0x85, 0x90, 0x91, 0x92, 0x93, 0x94, 0x9B, 0xA0}
# $88 (HDMA): la lava y el ácido (HdmaobjPreInstr_LavaAcidBG3YScroll) van con las salas que tienen esa capa 3; lo demás
# del banco (rayos X, bomba de poder, terremoto) es global
# Lo que alcanza una sala no entra en los bancos globales ni en el de las cinemáticas ($8B): lo que piden ahí es global
# o va con la cinemática (los cambios de estado del juego, como el final que arranca la nave, llevan a todo)
STOP_BANKS = GLOBAL_BANKS | {0x8B}
FX_LAVA_ACID = {2, 4}                                # FxDef.type: 2 lava, 4 ácido (sm_88.c: kFxTypeFuncPtrs)
SEL_LEN = {0xE5E6: 0, 0xE5FF: 2, 0xE612: 3, 0xE629: 3, 0xE652: 2, 0xE669: 2}
CONST_BANK = (("addr_kEproj_", 0x86), ("addr_kPlmHeader", 0x84), ("addr_kEnemyDef_", 0xA0), ("addr_kAnimtiles", 0x87), ("addr_kPalfx", 0x8D))
# las tablas del banco $94 que dan el PLM de un bloque (sm_94.c): por tipo, (tabla con BTS < 0x80, tablas por área con el
# resto): BlockColl_*_SpecialAir/SpecialBlock (los que se pisan), BlockBombedReact_Special, BlockReact_Shootable*
# (disparo y bomba), *_BombableBlock y BlockReactGrapple_*. 9966[0x46] (BlockInsideReact_SpecialAir_70): $84:B6FF
BLOCK_PLMS = {0x3: ((0x9139,), (0x92D9, 0x9B06)), 0xB: ((0x9139, 0x9DA4), (0x92E9, 0x9E44)), 0x4: ((0x9EA6,), ()),
              0xC: ((0x9EA6,), (0x9FC6,)), 0x7: ((0x936B, 0xA012), ()), 0xF: ((0x936B, 0xA012), ())}
MUSIC_CALL = re.compile(r"\bQueueMusic_Delayed8\((0x[0-9A-Fa-f]+)\)")


class Rom:
    def __init__(self, path):
        b = open(path, "rb").read()
        self.b = b[len(b) & 0x7FFF:]

    def w(self, a):
        o = sfxscan.lorom(a)
        return self.b[o] | self.b[o + 1] << 8

    def byte(self, a):
        return self.b[sfxscan.lorom(a)]


class Decomp:
    """las funciones del decomp con sus referencias (funciones y datos) y sus pedidos de efectos"""

    def __init__(self, rom):
        self.rom, self.justo = rom, False
        self.niveles = {}
        reqs, unknown, funcs = sfxscan.scan(rom.b)
        self.unknown = unknown
        self.pega = {}                               # EnemyDef -> le pueden hacer daño (hurt)
        self.funcs = {}                              # nombre -> (dirección, cuerpo)
        self.by_addr = {}
        for fn, name, addr, params, body in funcs:
            if name not in self.funcs:
                self.funcs[name] = (addr, body)
                if addr & 0x8000:
                    self.by_addr[addr] = name
        self.req_func = {}                           # nombre -> {(lib, id)}
        self.req_param = {}                          # (banco, dirección de la instrucción en la lista) -> {(lib, id)}
        for k, whos in reqs.items():
            for bank, who in whos:
                m = re.match(r"(\w+)@([0-9A-F]{4})$", who)
                if m:
                    self.req_param.setdefault((bank, int(m.group(2), 16)), set()).add(k)
                elif "(EnemyDef_" not in who:         # (el grito de cada enemigo va con él: hurt)
                    self.req_func.setdefault(re.sub(r"\(.*", "", who), set()).add(k)
        self.music = {}                              # nombre -> {conjunto} (QueueMusic_Delayed8(0xFFxx))
        names = set(self.funcs)
        self.refs, self.data = {}, {}
        self.data2, self.blocks = {}, {}             # lo que nombra con una constante o una tabla; los bloques que pone
        consts = dict(re.findall(r"\b(addr_\w+) = (0x[0-9A-Fa-f]+)", (SMSRC / "ida_types.h").read_text()))
        # las tablas del decomp fuera de las funciones (static ... off_86B209[2] = { addr_..., Función })
        tabs, romtabs = {}, {}
        for f in sorted(SMSRC.glob("sm_*.c")):         # y las de la ROM con nombre (kDowardGateLeftBlockBts)
            for n, a in re.findall(r"#define (k\w+) \(\(uint16 ?\*\) ?RomFixedPtr\(0x([0-9A-Fa-f]{6})\)\)", f.read_text(errors="replace")):
                romtabs[n] = int(a, 16)
        for f in sorted(SMSRC.glob("sm_*.c")):
            for m in re.finditer(r"^static [^\n=;(]*\b(\w+)\[[^=;]*= *\{(.*?)\};", f.read_text(errors="replace"), re.M | re.S):
                tabs.setdefault(m.group(1), m.group(2))
        lab = {}
        for name, (addr, body) in self.funcs.items():
            bank = addr >> 16
            toks = set(re.findall(r"\b(?:fn|FUNC16\()?([A-Za-z_]\w*)", body))
            self.refs[name] = {t for t in toks if t in names and t != name} | \
                {t[2:] for t in toks if t.startswith("fn") and t[2:] in names}
            d = set()
            for m in re.finditer(r"\baddr_\w*?_([0-9A-F]{6}|[0-9A-F]{4})\b", body):
                v = int(m.group(1), 16)
                d.add(v if v > 0xFFFF else bank << 16 | v)
            for m in re.finditer(r"RomPtr_([0-9A-F]{2})\((0x[0-9A-Fa-f]+)\)", body):
                d.add(int(m.group(1), 16) << 16 | int(m.group(2), 16))
            for m in re.finditer(r"\b0x([89ABab][0-9A-Fa-f])([89A-Fa-f][0-9A-Fa-f]{3})\b", body):
                d.add(int(m.group(1) + m.group(2), 16))
            self.data[name] = {a for a in d if a & 0x8000}
            txt = body + " ".join(tabs[t] for t in toks if t in tabs)
            self.refs[name] |= {t for t in re.findall(r"\b(?:fn)?([A-Za-z_]\w*)", txt) if t in names and t != name}
            d = set()
            for t in set(re.findall(r"\baddr_\w+", txt)):
                m = re.search(r"_(8[0-9A-F]|[9AB][0-9A-F])([0-9A-F]{4})$", t)
                if m:
                    d.add(int(m.group(1) + m.group(2), 16))
                elif t in consts:
                    b = next((b for p, b in CONST_BANK if t.startswith(p)), bank)
                    d.add(b << 16 | int(consts[t], 16) & 0xFFFF)
            for t in re.findall(r"\bSpawnEproj\w*\([^;]*\baddr_\w*?([0-9A-F]{4})\);", body):   # (addr_loc_A8D02E: es de $86)
                d.add(0x860000 | int(t, 16))
            for a in re.findall(r"\bSpawnHardcodedPlmArgs\) \{[^}]*(0x[0-9a-fA-F]{4}) \}", body):
                d.add(0x840000 | int(a, 16))
            punt = [int(b + a, 16) for o, b, a in re.findall(r"\b(addr_|g_)?off_([0-9A-F]{2})([0-9A-F]{4})\b", txt)
                    if o == "addr_" or f"{o}off_{b}{a}" not in tabs]
            for t in set(punt) | {romtabs[t] for t in toks if t in romtabs}:   # una tabla de punteros de la ROM
                if t in self.by_addr:
                    continue
                for i in range(64):
                    v = rom.w(t + 2 * i) if (t & 0xFFFF) + 2 * i < 0xFFFF else 0
                    if v < 0x8000:
                        break
                    d.add(t & 0xFF0000 | v)
            self.data2[name] = {a for a in d if a & 0x8000}
            self.blocks[name] = {int(x, 16) for x in
                                 re.findall(r"WriteLevelDataBlockTypeAndBts\([^;]*(0x[0-9A-Fa-f]{4})\);", body)}
            if "WriteLevelDataBlockTypeAndBts" in body:   # (las barreras: de una tabla, por el argumento)
                self.blocks[name] |= {rom.w(romtabs[t] + 2 * i) for t in toks if t in romtabs for i in range(8)}
            # SpawnEnemy(banco, entrada): la entrada es como las de la población (EnemyPopulation): el enemigo primero
            for b, a in re.findall(r"\bSpawnEnemy\(0x([0-9A-Fa-f]{2}), addr_\w*?_([0-9A-F]{4,6})\)", body):
                v = int(a, 16) & 0xFFFF
                self.data[name].add(0xA00000 | rom.w(int(b, 16) << 16 | v))
            for a in self.data[name]:
                lab.setdefault(a >> 16, set()).add(a & 0xFFFF)
            for m in MUSIC_CALL.findall(body):
                v = int(m, 16)
                if v >> 8 == 0xFF:
                    self.music.setdefault(name, set()).add(v & 0xFF)
        # los despachadores (muchos case fn...) no se siguen: llevan a todo
        self.dispatch = {n for n, (a, b) in self.funcs.items() if len(re.findall(r"\bcase fn", b)) >= 8}
        for n in self.funcs:
            if not self.funcs[n][0] & 0x8000:          # (sin dirección en el decomp: functions, sfxscan.py)
                continue
            lab.setdefault(self.funcs[n][0] >> 16, set()).add(self.funcs[n][0] & 0xFFFF)
        self.labels = {b: sorted(v) for b, v in lab.items()}
        self.datalabels = {b: set(v) - {self.funcs[n][0] & 0xFFFF for n in self.funcs if self.funcs[n][0] >> 16 == b}
                           for b, v in lab.items()}
        self.enemy_defs = {int(x, 16) for x in re.findall(r"addr_kEnemyDef_([0-9A-F]{4})",
                                                          (SMSRC / "ida_types.h").read_text())}
        self.addr_of = {n: a for n, (a, _) in self.funcs.items()}
        # las instrucciones de las listas de enemigos y de proyectiles: bytes que llevan detrás (None: la lista termina) y
        # dónde van los saltos (return jp + 1; return epjp + 2; INSTR_RETURN_ADDR(jp[1]); GET_WORD(epjp))
        self.instr = {}
        for _, name, _, params, body in funcs:
            m = re.search(r"const (uint8|uint16) \*(\w+)\)?$", params)
            if not m:
                continue
            u, j = (1 if m.group(1) == "uint8" else 2), m.group(2)
            ln = [int(x or 0) * u for x in re.findall(r"return %s(?: \+ (\d+))?;" % j, body)]
            br = [0 for _ in re.findall(r"(?:GET_WORD\(%s\)|RETURN_ADDR\(\*%s\))" % (j, j), body)] + \
                [int(x) * u for x in re.findall(r"(?:GET_WORD\(%s \+ (?=\d)|RETURN_ADDR\(%s\[)(\d+)" % (j, j), body)]
            fin = not ln and re.search(r"return (?:0|\w*RETURN_ADDR)", body)
            self.instr[name] = (None if fin else max(ln, default=0), br)
        # (las de una lista de animación de tiles, $87: con la dirección en vez del puntero)
        for _, name, addr, params, body in funcs:
            if addr >> 16 == 0x87 and name.startswith("AnimtilesInstr_"):
                m = re.search(r"uint16 v3 = j \+ (\d+);", body)
                v3 = int(m.group(1)) if m else 0
                ln = [int(x or 0) for x in re.findall(r"return j(?: \+ (\d+))?;", body)] + \
                    [v3 + int(x) for x in re.findall(r"return v3 \+ (\d+);", body)]
                br = [v3] if re.search(r"return \*\(uint16 \*\)RomPtr_87\(j\);|AnimtilesInstr_Goto\(k, (?:j|v3)\)", body) else []
                self.instr[name] = (max(ln) if ln else None, br)
            elif addr >> 16 == 0x8D and name.startswith("PalInstr_") and name != "PalInstr_Wait":   # (colores, $8D)
                ln = [int(x or 0) for x in re.findall(r"return MakePairU16\([^;]*, j(?: \+ (\d+))?\);", body)]
                self.instr[name] = (max(ln) if ln else None, [0] if "Goto" in name else [])
        # las instrucciones comunes a todos los enemigos ($A0-$B3:8000-8686, iguales en cada banco)
        self.comun = {a & 0xFFFF: n for a, n in self.by_addr.items() if a >> 16 >= 0xA0 and 0x8000 <= a & 0xFFFF < 0x8687}
        self.plm_tab = instr_table()

    def region(self, a):
        """[a, siguiente dato o función nombrados) en el banco de a"""
        lst = self.labels.get(a >> 16, [])
        import bisect
        i = bisect.bisect_right(lst, a & 0xFFFF)
        end = lst[i] if i < len(lst) else 0x10000
        return a & 0xFFFF, min(end, (a & 0xFFFF) + 0x800)

    def scan_list(self, a):
        """funciones del banco cuyas direcciones aparecen en la lista de a, y efectos de instrucciones con número"""
        bank = a >> 16
        lo, hi = self.region(a)
        fs, sfx, ds = set(), set(), set()
        dl = self.datalabels.get(bank, set())
        for p in range(lo, hi - 1):
            v = self.rom.w(bank << 16 | p)
            n = self.by_addr.get(bank << 16 | v)
            if n:
                fs.add(n)
            elif v in dl and v != lo:                 # otra lista o dato que el decomp nombra (las listas de un
                ds.add(bank << 16 | v)                 # EprojDef, los saltos de una lista)
            sfx |= self.req_param.get((bank, p), set())
        return fs, sfx, ds

    def hitboxes(self, bank, m):
        """las funciones de tocar y de disparar de los rectángulos de un dibujo compuesto (ExtendedSpriteMap, Hitbox), si
        m lo es: los piratas (WalkingSpacePirates_883E: la armadura)"""
        w = lambda a: self.rom.w(bank << 16 | a & 0xFFFF)   # noqa: E731
        f = lambda x: self.by_addr.get(bank << 16 | x) or self.comun.get(x)   # noqa: E731
        out = set()
        for i in range(w(m) if 1 <= w(m) <= 12 else 0):
            h = w(m + 2 + 8 * i + 6)
            if h < 0x8000 or w(h) > 12:
                return set()
            for j in range(w(h)):
                x = [f(w(h + 2 + 12 * j + o)) for o in (8, 10)]
                if None in x:
                    return set()
                out.update(x)
        return out

    def walk(self, a):
        """una lista de instrucciones (enemigo o proyectil), instrucción por instrucción: (funciones, efectos)"""
        bank = a >> 16
        fs, sfx, seen, todo = set(), set(), set(), [a & 0xFFFF]
        while todo:
            p = todo.pop()
            while 0x8000 <= p < 0xFFF0 and p not in seen and len(seen) < 600:
                seen.add(p)
                v = self.rom.w(bank << 16 | p)
                if bank == 0x8D and (v < 0x8000 or v == 0xC595):   # cuadros, colores y PalInstr_Wait
                    p += 2
                    continue
                if v < 0x8000:                        # cuadros y el dibujo
                    if v > 0x800 or bank != 0x87 and self.rom.w(bank << 16 | p + 2) < 0x8000:
                        break
                    if bank >= 0xA0:
                        fs |= self.hitboxes(bank, self.rom.w(bank << 16 | p + 2))
                    p += 4
                    continue
                n = self.by_addr.get(bank << 16 | v) or (self.comun.get(v) if bank >= 0xA0 else None)
                if n is None or n not in self.instr:
                    break
                sfx |= self.req_param.get((bank, p), set())
                fs.add(n)
                ln, br = self.instr[n]
                todo += [self.rom.w(bank << 16 | p + 2 + b) for b in br]
                if n.endswith("Instr_Sleep") and bank == 0x86:   # (la pre-instrucción la despierta y sigue: el huevo del
                    ln = 0                            # Torizo dorado, $86:B043)
                if ln is None:
                    break
                for k in range(0, ln - 1, 2):         # (detrás, una función, la pre-instrucción, o una lista)
                    x = self.rom.w(bank << 16 | p + 2 + k)
                    if bank << 16 | x in self.by_addr:
                        fs.add(self.by_addr[bank << 16 | x])
                    elif x >= 0x8000 and bank >= 0xA0:
                        todo.append(x)
                p += 2 + ln
        return fs, sfx

    def plm_setup(self, h):
        """la función de inicio si $84:h es la cabecera de un PLM"""
        n = self.by_addr.get(0x840000 | self.rom.w(0x840000 | h)) if 0x8000 <= h < 0xFFFC else None
        return n if n and self.rom.w(0x840000 | h + 2) >= 0x8000 and "Instr" not in n else None

    def walk_plm(self, h):
        """un PLM ($84:h: la cabecera o una lista): (funciones, efectos) con las instrucciones de src/core/plm.c"""
        rom, fs, sfx, seen = self.rom, set(), set(), set()
        f = self.plm_setup(h)
        todo = [h]
        if f:
            fs.add(f)
            todo = [rom.w(0x840000 | h + off) for off in (2, 4)]
        while todo:
            p = todo.pop()
            while 0x8000 <= p < 0x10000 and p not in seen:
                seen.add(p)
                v = rom.w(0x840000 | p)
                if v < 0x8000:
                    p += 4
                    continue
                n = self.by_addr.get(0x840000 | v)
                t = self.plm_tab.get(v)
                if t is None:
                    break
                if n:
                    fs.add(n)
                sfx |= self.req_param.get((0x84, p), set())
                ln, br, stop, name = t
                for b in br:
                    todo.append(rom.w(0x840000 | p + 2 + b))
                if name == "PlmInstr_Call":
                    todo.append(p + 4)
                if name == "PlmInstr_Sleep":          # (otro la despierta y sigue: una estación, un interruptor)
                    p += 2
                    continue
                for k in range(0, ln - 1, 2):         # (una función: la pre-instrucción; o la lista que se despierta)
                    x = rom.w(0x840000 | p + 2 + k)
                    if 0x840000 | x in self.by_addr and "PreInstr" in self.by_addr[0x840000 | x]:
                        fs.add(self.by_addr[0x840000 | x])
                    elif "Link" in name and x >= 0x8000:
                        todo.append(x)
                if stop or name in ("PlmInstr_Goto", "PlmInstr_Return", "PlmInstr_Call", "PlmInstr_Delete",
                                    "PlmInstr_DrawPlmBlock", "PlmInstr_DrawItemFrame_Common"):
                    break
                p += 2 + ln
        return fs, sfx

    def block_plms(self, tipo, bts, area):
        """los PLM que puede crear un bloque del nivel (BLOCK_PLMS)"""
        w = lambda a: self.rom.w(0x940000 | a)       # noqa: E731
        out = []
        if tipo == 0xE and bts < 4:                   # BlockReactGrapple_GrappleBlock / _SpikeBlock
            out = [(0xD0D8, 0xD0DC, 0xD0E0, 0xD0D8)[bts]]
        elif tipo == 0xA and bts < 16:
            out = [0xD0E8 if bts == 3 else 0xD0E4]
        elif tipo in BLOCK_PLMS:
            a, b = BLOCK_PLMS[tipo]
            out = [w(t + 2 * bts) for t in a] if bts < 0x80 else [w(w(t + 2 * area) + 2 * (bts & 0x7F)) for t in b]
            if tipo == 3 and bts == 0x46:
                out.append(0xB6FF)
        return {h for h in out if self.plm_setup(h)}

    def room_blocks(self, st):
        """{(tipo, BTS)} de los bloques del nivel de un estado ($8F:st)"""
        rom, s = self.rom, 0x8F0000 | st
        a = rom.w(s) | rom.byte(s + 2) << 16
        if a not in self.niveles:
            from mkending_es import decompress
            b = decompress(rom.b, a)
            n = (b[0] | b[1] << 8) // 2
            self.niveles[a] = {(b[3 + 2 * i] >> 4, b[2 + 2 * n + i]) for i in range(n)}
        return self.niveles[a]

    def closure(self, funcs, lists=(), lists2=(), area=None):
        """efectos y conjuntos que pueden pedir esas funciones y listas (hacia abajo)"""
        sfx, music = set(), set()
        seen_f, seen_d, seen_2 = set(), set(), set()
        todo_f, todo_d, todo_2 = list(funcs), list(lists), list(lists2)
        while todo_f or todo_d or todo_2:
            while todo_2:                             # lo que se recorre instrucción por instrucción
                a = todo_2.pop()
                if a in seen_2:
                    continue
                seen_2.add(a)
                bank, v = a >> 16, a & 0xFFFF
                if a in self.by_addr:
                    todo_f.append(self.by_addr[a])
                elif bank == 0xA0:
                    if self.is_enemy_def(v):          # un enemigo que crea el código
                        fs, ls = self.enemy_ptrs(v)
                        todo_f += fs
                        todo_2 += ls
                        sfx |= self.hurt(v)
                elif bank == 0x84:
                    fs, s = self.walk_plm(v)
                    todo_f += fs
                    sfx |= s
                elif bank == 0x86 and self.is_eproj(v):
                    w = [self.rom.w(a + 2 * i) for i in range(7)]
                    todo_f += [self.by_addr[0x860000 | x] for x in w[:2] if 0x860000 | x in self.by_addr]
                    todo_2 += [0x860000 | x for x in (w[2], w[5], w[6]) if x >= 0x8000]
                elif bank == 0x8D and self.rom.w(a) >= 0x8000 and self.rom.w(a + 2) >= 0x8000 and \
                        "Instr" not in self.by_addr.get(0x8D0000 | self.rom.w(a), ""):    # un PalFxDef
                    todo_2.append(0x8D0000 | self.rom.w(a + 2))
                    todo_f += [n for n in (self.by_addr.get(0x8D0000 | self.rom.w(a)),) if n]
                elif bank == 0x87 and self.rom.w(a) >= 0x8000 and 0x870000 | self.rom.w(a) not in self.by_addr:
                    todo_2.append(0x870000 | self.rom.w(a))   # un AnimtilesDef: su lista
                elif bank >= 0x84:
                    fs, s = self.walk(a)
                    todo_f += fs
                    sfx |= s
            while todo_d:
                a = todo_d.pop()
                if a in seen_d:
                    continue
                seen_d.add(a)
                todo_2.append(a)
                if a in self.by_addr:
                    todo_f.append(self.by_addr[a])
                    continue
                if a >> 16 == 0xA0 and self.is_enemy_def(a & 0xFFFF):     # un enemigo que crea el código
                    fs, ls = self.enemy_ptrs(a & 0xFFFF)
                    todo_f += fs
                    todo_d += ls
                    continue
                fs, s, ds = self.scan_list(a)
                sfx |= s
                todo_f += fs
                todo_d += ds
            while todo_f:
                n = todo_f.pop()
                if n in seen_f or n not in self.funcs or (self.addr_of[n] >> 16) in STOP_BANKS:
                    continue
                seen_f.add(n)
                sfx |= self.req_func.get(n, set())
                music |= self.music.get(n, set())
                if n in self.dispatch:
                    continue
                todo_f += self.refs[n]
                todo_d += self.data[n]
                todo_2 += self.data2[n]
                if area is not None:                  # los bloques que pone un PLM en el nivel, y sus PLM
                    todo_2 += [0x840000 | h for b in self.blocks[n] for h in self.block_plms(b >> 12, b & 0xFF, area)]
        return sfx, music, seen_f

    def is_eproj(self, d):
        """un EprojDef de $86: su inicio es una función que no es una instrucción, y sigue con dos punteros"""
        n = self.by_addr.get(0x860000 | self.rom.w(0x860000 | d))
        return bool(n) and "Instr" not in n and all(self.rom.w(0x860000 | d + o) >= 0x8000 for o in (2, 4))

    def hurt(self, d):
        """el efecto del enemigo al que le hacen daño (EnemyDef.hurt_sfx: NormalEnemyShotAiSkipDeathAnim, $A0:A6DE), si
        algo de lo que alcanza lo llama: los ascensores (D73F) tienen uno y nadie les puede hacer daño"""
        v = self.rom.w(0xA00000 | d + sfxscan.HURT_SFX)
        if not 0 < v < 0x80:
            return set()
        if d not in self.pega:
            self.pega[d] = False                      # (uno que se crea a sí mismo)
            fs, ls = self.enemy_ptrs(d)
            r = r"NormalEnemyShotAi|EnemyFunc_A6B4_UsedBySporeSpawn|Enemy_NormalShotAI"
            self.pega[d] = any(re.search(r, n) or n in self.funcs and re.search(r, self.funcs[n][1])
                               for n in {*fs, *self.closure(fs, ls, ls)[2]})
        return {(2, v)} if self.pega[d] else set()

    def is_enemy_def(self, d):
        """un EnemyDef: los del decomp (addr_kEnemyDef_...) o uno con banco de enemigos y su inicio en ese banco"""
        if d in self.enemy_defs:
            return True
        bank = self.rom.byte(0xA00000 | d + 0x0C)
        return 0xA2 <= bank <= 0xB3 and (bank << 16 | self.rom.w(0xA00000 | d + 0x12)) in self.by_addr

    def enemy_ptrs(self, d):
        """los punteros de IA de un enemigo (EnemyDef $A0:d, ida_types.h), en su banco: (funciones, datos)"""
        base = 0xA00000 | d
        bank = self.rom.byte(base + 0x0C)
        fs, ls = [], []
        for off in (0x12, 0x18, 0x1A, 0x1C, 0x1E, 0x20, 0x28, 0x2A, 0x30, 0x32, 0x34):
            p = self.rom.w(base + off)
            if p >= 0x8000:
                a = bank << 16 | p
                if a in self.by_addr:
                    fs.append(self.by_addr[a])
                elif not (self.justo and p < 0x8687):
                    ls.append(a)
        return fs, ls

    def func_at(self, a):
        return self.by_addr.get(a)


def enemy_entry(rom, dec, d):
    """lo que alcanza un enemigo (EnemyDef $A0:d)"""
    fs, ls = dec.enemy_ptrs(d)
    sfx, music, seen = dec.closure(fs, ls, ls)
    return sfx | dec.hurt(d), music, seen


def plm_entry(rom, dec, h, area):
    """lo que alcanza un PLM (cabecera $84:h): su inicio y sus listas (instrucciones de src/core/plm.c)"""
    fs, sfx = dec.walk_plm(h)
    s, m, _ = dec.closure(fs, area=area)
    return sfx | s, m


def all_rooms(rom):
    seen, todo = set(), [0xDF45, 0x91F8]
    while todo:
        ra = todo.pop()
        if ra in seen:
            continue
        seen.add(ra)
        for d in room_doors(rom, ra):
            dest = rom.w(0x830000 | d)
            if dest >= 0x8000 and dest not in seen:
                todo.append(dest)
    return sorted(seen)


def room_doors(rom, ra):
    dl = 0x8F0000 | rom.w(0x8F0000 | ra + 9)
    out, i = [], 0
    while True:
        d = rom.w(dl + 2 * i)
        if d < 0x8000:
            return out
        out.append(d)
        i += 1


def room_states(rom, ra, cond=False):
    """los estados de la sala (RoomDefStateSelect); con cond, (estado, condición): (tipo, argumento) o None (el de
    siempre, el último)"""
    q, sts = 0x8F0000 | ra + 11, []
    while True:
        k = rom.w(q)
        n = SEL_LEN[k]
        if n == 0:
            sts.append(((q + 2) & 0xFFFF, None))
            return sts if cond else [x for x, _ in sts]
        sts.append((rom.w(q + 2 + n - 2), (k, rom.byte(q + 2) if n == 3 else None)))
        q += 2 + n


def read_fuera(path):
    """efectos_fuera.txt: {(biblioteca, efecto): {conjunto}} que no se pueden pedir (con el sonido con estilo); conjunto 0
    ("salas" en el archivo): al revés, va con los de todas las salas; conjunto negativo ("+XX"): va con ese"""
    out = {}
    for ln in open(path):
        v = ln.split("#")[0].split()
        if v:
            lib, i = v[0].split("/")
            out.setdefault((int(lib), int(i, 16)), set()).update(0 if x == "salas" else -int(x[1:], 16) if x[0] == "+" else int(x, 16) for x in v[1:])
    return out


def build(rom_path, log=None, justo=True):
    """justo: sin lo que se agregaba de más (docs/48, "El sonido B3 más chico"): el ácido no burbujea
    (HdmaobjPreInstr_LavaAcidBG3YScroll, $88:B3B0: solo con fx_type 2) ni una capa 3 vacía (puerta 0xFFFF: lo que sigue es
    de otra sala), los punteros de IA a la cabecera común de cada banco ($xx:8000-$xx:8686, igual
    en todos) no se recorren como si fueran una lista del enemigo, y los pares de efectos_fuera.txt"""
    rom = Rom(rom_path)
    dec = Decomp(rom)
    dec.justo = justo
    glob = set(sfxlist.zebes_sfx(rom.b))
    for name, s in dec.req_func.items():
        bank = dec.addr_of[name] >> 16
        if bank in GLOBAL_BANKS or (bank == 0x88 and "LavaAcid" not in name) or name.startswith("Eproj_Pickup") \
                or name in ("DisplayMessageBox_Async",):
            glob |= s
    lava = dec.req_func.get("HdmaobjPreInstr_LavaAcidBG3YScroll", set())
    glob -= lava
    # lo que crea el código común (los bancos globales) en cualquier sala: la explosión de un enemigo que muere...
    com = {a for n in dec.funcs if dec.addr_of[n] >> 16 in GLOBAL_BANKS for a in dec.data2[n] if a >> 16 in (0x84, 0x86)}
    comunes = dec.closure([], [], sorted(com))[0] - glob - lava
    cache_e, cache_p = {}, {}
    rooms = all_rooms(rom)
    # cada estado de cada sala (RoomDefRoomstate): su conjunto (0: sin cambio), sus efectos, los conjuntos que carga su
    # código (los jefes)
    info = {}
    llega = {}                                        # {sala: el código de las puertas que llevan a ella (+10)}
    for ra in rooms:
        for d in room_doors(rom, ra):
            llega.setdefault(rom.w(0x830000 | d), set()).add(dec.func_at(0x8F0000 | rom.w(0x830000 | d + 10)))
    for ra in rooms:
        doors = [rom.w(0x830000 | d) for d in room_doors(rom, ra)]
        for st, cond in room_states(rom, ra, True):
            s = 0x8F0000 | st
            sfx, music_code = set(comunes), set()
            area = rom.byte(0x8F0000 | ra + 1)

            def plm(h):
                if (h, area) not in cache_p:
                    cache_p[(h, area)] = plm_entry(rom, dec, h, area)
                music_code.update(cache_p[(h, area)][1])
                sfx.update(cache_p[(h, area)][0])
            # enemigos ($A1)
            pop = rom.w(s + 8)
            if pop >= 0x8000:
                p = 0xA10000 | pop
                while rom.w(p) != 0xFFFF and rom.w(p) >= 0x8000:
                    d = rom.w(p)
                    if d not in cache_e:
                        cache_e[d] = enemy_entry(rom, dec, d)[:2]
                    sfx |= cache_e[d][0]
                    music_code |= cache_e[d][1]
                    p += 16
            # PLM ($8F)
            pl = rom.w(s + 20)
            if pl >= 0x8000:
                p = 0x8F0000 | pl
                while rom.w(p):
                    plm(rom.w(p))
                    p += 6
            for tipo, bts in dec.room_blocks(st):     # los que crean los bloques del nivel
                for h in dec.block_plms(tipo, bts, area):
                    plm(h)
            # código de la sala
            fs = [dec.func_at(0x8F0000 | rom.w(s + off)) for off in (18, 24)]
            s2, m2, _ = dec.closure([f for f in [*fs, *sorted(llega.get(ra, set()) - {None})] if f], area=area)
            sfx |= s2
            music_code |= m2
            # capa 3 ($83): lava y ácido
            fx = rom.w(s + 6)
            if fx >= 0x8000:
                p = 0x830000 | fx
                for _ in range(16):
                    door = rom.w(p)
                    if justo and door == 0xFFFF:
                        break
                    if rom.byte(p + 9) in ({2} if justo else FX_LAVA_ACID):
                        sfx |= lava
                    # los colores y los tiles animados (LoadFXHeader: kAreaPalFxListPointers, kAreaAnimtilesListPtrs)
                    for o, bk, tb in ((13, 0x8D0000, 0x83AC46), (14, 0x870000, 0x83AC56)):
                        w = 0x830000 | rom.w(tb + 2 * area)
                        for b in range(8):            # (el latido de los pasillos rojos de Brinstar y Maridia: 2/18)
                            if rom.byte(p + o) >> b & 1:
                                s2, m2, _ = dec.closure([], [], [bk | rom.w(w + 2 * b)])
                                sfx |= s2
                                music_code |= m2
                    if door in (0, 0xFFFF):
                        break
                    p += 16
            info[(ra, st)] = {"set": rom.byte(s + 4), "track": rom.byte(s + 5), "sfx": sfx - glob, "code_sets": music_code, "doors": doors,
                              "cond": cond}
    by_room, viene = {}, {}                           # sala -> sus estados; sala -> las que tienen una puerta a ella
    for (ra, st), i in info.items():
        by_room.setdefault(ra, []).append((ra, st))
        for nb in i["doors"]:
            viene.setdefault(nb, set()).add(ra)
    # Lo que puede sonar en cada estado: (conjunto, pista, fase). Con el conjunto 0 la sala sigue con lo que traía (de
    # las salas con una puerta a ella), y si tiene pista (los ascensores, la 3) la cambia. El código (jefes) carga otros
    # conjuntos: pista None. Fases de la partida: 0 Zebes dormida, 1 despierta (el suceso 0, en 975C), 2 la huida (el 14,
    # en DD58); el estado de una sala dice en cuáles puede estar, y lo que suena no pasa de una fase a otra por una puerta
    dorm, huida = (0xE612, 0), (0xE612, 14)
    fases = {}
    for k, i in info.items():
        otros = {info[x]["cond"] for x in by_room[k[0]]}
        c = i["cond"]
        f = {2} if c == huida else {1, 2} if c == dorm else {0} if c is None and dorm in otros else {0, 1, 2}
        fases[k] = f - {2} if c != huida and huida in otros else f
    pasa = {0x975C: (0, 1), 0xDD58: (1, 2)}           # (el suceso ocurre ahí: sigue lo que sonaba)
    act_t = {k: {(s, t, f) for f in fases[k] for s, t in
                 ([(i["set"], i["track"])] if i["set"] else []) + [(s, None) for s in i["code_sets"]]}
             for k, i in info.items()}

    def sale(k):
        i = info[k]
        r = {(s, i["track"] if i["track"] and s not in i["code_sets"] else t, f) for s, t, f in act_t[k]}
        a, b = pasa.get(k[0], (None, None))
        return r | {(s, t, b) for s, t, f in r if f == a}

    changed = True
    while changed:
        changed = False
        for k, i in info.items():
            if i["set"]:
                continue
            for nb in viene.get(k[0], ()):
                for k2 in by_room[nb]:
                    x = {y for y in sale(k2) if y[2] in fases[k]}
                    if not x <= act_t[k]:
                        act_t[k] |= x
                        changed = True
    active = {k: {s for s, _, _ in act_t[k]} for k in info}
    per_track = {}
    for k, i in info.items():
        for s, t, _ in act_t[k] | sale(k):
            for q in {x["track"] for x in info.values() if x["set"] == s} if t is None else {t}:
                per_track.setdefault((s, q), set()).update(i["sfx"])
    per_set = {}
    for k, i in info.items():
        for s in active[k]:
            per_set.setdefault(s, set()).update(i["sfx"])
    # las cinemáticas ($8B) y las pantallas de antes del juego: sus efectos van con los conjuntos que cargan ellas
    cine_sfx, cine_sets = set(), set()
    for name, addr in dec.addr_of.items():
        if addr >> 16 == 0x8B:
            cine_sfx |= dec.req_func.get(name, set())
        if addr >> 16 in (0x8B, 0x81, 0x82):
            cine_sets |= dec.music.get(name, set())
    cine_sfx |= {k for (b, _), ks in dec.req_param.items() if b == 0x8B for k in ks}
    for s in cine_sets:
        per_set.setdefault(s, set()).update(cine_sfx - glob)
    if justo:
        for k, sets in read_fuera(HERE / "efectos_fuera.txt").items():
            if 0 in sets:
                for s in set().union(*active.values()):
                    per_set.setdefault(s, set()).add(k)
                continue
            for s in sets:
                if s < 0:
                    per_set.setdefault(-s, set()).add(k)
                else:
                    per_set.get(s, set()).discard(k)
    return {"global": glob, "comunes": comunes, "per_set": per_set, "rooms": info, "active": active, "per_track": per_track, "dec": dec, "cine_sets": cine_sets}


def main():
    m = build(sys.argv[1])
    print(f"globales: {len(m['global'])}")
    print(" ".join(f"{a}/{b:#04x}" for a, b in sorted(m["global"])))
    for s in sorted(m["per_set"]):
        print(f"conjunto {s:#04x}: {len(m['per_set'][s])} efectos:",
              " ".join(f"{a}/{b:#04x}" for a, b in sorted(m["per_set"][s])))
    if "--salas" in sys.argv:
        for (ra, st), i in sorted(m["rooms"].items()):
            print(f"sala {ra:04X} estado {st:04X}: conjunto {i['set']:#04x}, se escuchan "
                  f"{[hex(x) for x in sorted(m['active'][(ra, st)])]}, efectos {len(i['sfx'])}")


if __name__ == "__main__":
    main()
