"""MegaMetroid — lo común de los PLMs para mkzebes.py y plmaudit.py: las salas de Zebes, las funciones de inicio de
PLM conocidas y los bloques que puede dibujar cada PLM (plmscan.py)."""
import re
from pathlib import Path

from plmscan import PlmScan

HERE = Path(__file__).resolve().parent
_FUNCS = (HERE.parent.parent / "sm" / "src" / "funcs.h").read_text()
# funciones de inicio de PLM conocidas (el decomp): una "cabecera" cuyo inicio no es una de estas no es un PLM
PLM_SETUPS = {int(m.group(1), 16) & 0xFFFF for m in re.finditer(r'#define fn\w+ 0x(84[0-9A-F]{4})', _FUNCS)
              if 'PlmSetup' in m.group(0) or 'sub_84' in m.group(0) or 'nullsub' in m.group(0)}
DOOR_SETUPS = {0xC794, 0xC7B1, 0xC7BB, 0xDA8C, 0xDAB9}
# los pestillos de las barreras (PlmSetup_C836/C73A $84:C6E0/C73A): la lista sale del argumento de la sala
# (kDowardGatePlmListPtrs $84:C70A, la de arriba $84:C764: el color y el lado), no de la cabecera
GATE_SHOOTBLOCKS = {0xC836: 0xC70A, 0xC73A: 0xC764}


class Plms:
    def __init__(self, w16):
        self.w16 = w16
        self.scan = PlmScan(w16)
        self._cache = {}

    def is_plm(self, h):
        w16 = self.w16
        return 0x8000 <= h and w16(0x840000 | h) in PLM_SETUPS and 0x8000 <= w16(0x840000 | (h + 2))

    def blocks(self, h):
        """bloques (con sus bits de volteo y tipo) que puede dibujar el PLM de cabecera h"""
        if h not in self._cache:
            w16, scan = self.w16, self.scan
            bl = scan.blocks_of_plm(h) if (w16(0x840000 | h) & 0xFFFF) in DOOR_SETUPS else \
                set().union(*[scan.blocks_of_draw(d) for d in scan.draws_of_list(w16(0x840000 | (h + 2)), set())])
            if h in GATE_SHOOTBLOCKS:
                for i in range(8):
                    for d in scan.draws_of_list(w16(0x840000 | (GATE_SHOOTBLOCKS[h] + 2 * i)), set()):
                        bl |= set(scan.blocks_of_draw(d))
            self._cache[h] = bl | scan.blocks_of_setup(h)
        return self._cache[h]


def all_rooms(w16):
    """las salas alcanzables por puertas desde Ceres y el aterrizaje"""
    seen, todo = set(), [0xDF45, 0x91F8]
    while todo:
        ra = todo.pop()
        if ra in seen:
            continue
        seen.add(ra)
        dl = 0x8F0000 | w16(0x8F0000 | (ra + 9))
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


def room_doors(w16, ra):
    """las puertas de la sala (direcciones en $83)"""
    dl = 0x8F0000 | w16(0x8F0000 | (ra + 9))
    out = []
    i = 0
    while True:
        d = w16(dl + 2 * i)
        if d < 0x8000:
            return out
        out.append(d)
        i += 1
