"""Cajas de mensaje en español (tools/lang/msgbox_es.txt): mapas completos de cada caja (bordes incluidos, para la
tilde de una mayúscula en la fila de arriba) con palabras del BG3 del SNES; las celdas nuevas (minúsculas, tildes, ¿)
son palabras con tile 0x200 y más, que el SNES no tiene: mkmd.py les da sus píxeles (msg_px) y entran en kMsgCells.

kMsgEs (bytes en el orden del SNES, página fría; msgbox.c, NT_SSF2 y g_lang):
  palabra 0-27   desplazamiento del mapa del mensaje 1-28 (0: en inglés); el mapa tiene 32 * (filas + 2) palabras
  palabra 28-55  kMsgBoxSpecialButtonTilemapOffs en español (bytes desde el borde de arriba)
  palabra 56     desplazamiento de las filas 3-4 de la confirmación de guardar: 3 variantes como
                 kSaveConfirmationSelectionTilemap ($85:8507), de 64 palabras cada una (SÍ con la tilde arriba)
"""
import re
import struct
from pathlib import Path

import numpy as np

ES_TXT = Path(__file__).resolve().parent.parent / "lang" / "msgbox_es.txt"

# minúsculas (color 2 sobre el fondo 3), como las palabras del juego ($9A:B200, tiles 0xB0-0xCB): la altura de la x
# en las filas 1-5, las astas en la 0, las colas en la 6-7; un píxel entre letras
LOWER = {
    "a": ["....", ".oo.", "...o", ".ooo", "o..o", ".ooo"],
    "c": ["....", ".oo.", "o..o", "o...", "o..o", ".oo."],
    "d": ["...o", "...o", ".ooo", "o..o", "o..o", ".ooo"],
    "e": ["....", ".oo.", "o..o", "oooo", "o...", ".ooo"],
    "é": ["..o.", ".oo.", "o..o", "oooo", "o...", ".ooo"],
    "g": ["....", ".ooo", "o..o", "o..o", "o..o", ".ooo", "...o", "ooo."],
    "i": ["o", ".", "o", "o", "o", "o"],
    "l": ["o", "o", "o", "o", "o", "o"],
    "m": [".....", "oo.o.", "o.o.o", "o.o.o", "o.o.o", "o.o.o"],
    "n": ["....", "ooo.", "o..o", "o..o", "o..o", "o..o"],
    "o": ["....", ".oo.", "o..o", "o..o", "o..o", ".oo."],
    "p": ["....", "ooo.", "o..o", "o..o", "o..o", "ooo.", "o...", "o..."],
    "r": ["...", "o.o", "oo.", "o..", "o..", "o.."],
    "s": ["...", ".oo", "o..", "ooo", "..o", "oo."],
    "t": [".o.", "ooo", ".o.", ".o.", ".o.", ".oo"],
    "u": ["....", "o..o", "o..o", "o..o", "o..o", ".oo."],
    "y": ["....", "o..o", "o..o", "o..o", "o..o", ".ooo", "...o", "ooo."],
    ".": [".", ".", ".", ".", ".", "o"],
    " ": ["...", "...", "...", "...", "...", "..."],
}
UPPER = {chr(65 + i): 0xE0 + i for i in range(26)}
UPPER.update({".": 0xFA, "?": 0xFE, "!": 0xFF, " ": 0x4E, "-": 0xCF})
ACCENTED = {"Á": ("A", "acute"), "É": ("E", "acute"), "Í": ("I", "acute"), "Ó": ("O", "acute"),
            "Ú": ("U", "acute"), "Ñ": ("N", "tilde")}
LOWER_TILES = set(range(0xB0, 0xCC)) | {0xD1, 0xD3}   # minúsculas del juego, con '.' y '&' (0xD1 y 0xD3: el ':' y la
                                                      # 'b' de 'button' a los lados de la letra del botón)
BG_LOW, FG_LOW = 3, 2                   # colores de las minúsculas
NEW_TILE0 = 0x200                       # celdas nuevas: tiles que el BG3 del SNES no tiene


def parse(path=ES_TXT):
    msgs, cur = {}, None
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        m = re.fullmatch(r"\[(\d+)\]", ln.strip())
        if m:
            cur = msgs.setdefault(int(m.group(1)), [])
        else:
            cur.append(ln.rstrip())
    return msgs


class Builder:
    def __init__(self, rom, snes_tile2):
        self.rom, self.t2 = rom, snes_tile2
        self.gfx = rom.bytes(0x9AB200, 0x2000)
        self.new = {}                   # píxeles -> tile nuevo
        self.px = {}                    # palabra nueva & 0x7FFF -> píxeles 8x8

    def tile_px(self, t):
        return self.t2(self.gfx[t * 16:t * 16 + 16])

    def new_word(self, px, pal):
        px = np.asarray(px, np.int32)
        k = px.tobytes()
        if k not in self.new:
            self.new[k] = NEW_TILE0 + len(self.new)
            assert self.new[k] < 0x400, "cajas en español: demasiadas celdas nuevas"
        w = (0x2000 | pal << 10) | self.new[k]
        self.px[w] = px
        return w

    def accent_word(self, letter, kind, pal):
        """celda de arriba de una mayúscula con tilde: la marca en las filas 5-6, centrada sobre la letra"""
        lp = self.tile_px(UPPER[letter])
        bg = int(lp[7][0])
        cols = [c for c in range(8) if any(lp[r][c] == 1 for r in range(6))]
        cx = (cols[0] + cols[-1] + 1) // 2
        px = np.full((8, 8), bg, np.int32)
        if kind == "acute":
            px[5, cx:cx + 2] = 1
            px[6, cx - 1:cx + 1] = 1
        else:
            px[5, cx - 2:cx] = 1
            px[6, cx:cx + 2] = 1
            px[6, cx - 2] = 1
            px[5, cx + 1] = 1
        return self.new_word(px, pal)

    def iquestion_word(self, pal):
        q = self.tile_px(UPPER["?"])
        px = np.full((8, 8), int(q[7][0]), np.int32)
        px[0:7] = q[6::-1, ::-1]
        return self.new_word(px, pal)

    def lower_run(self, text, lead):
        """palabras de una tira de minúsculas (empieza en el píxel lead de su primera celda)"""
        bg = int(self.tile_px(0xB0)[0][0])
        cols = []
        for i, ch in enumerate(text):
            g = LOWER[ch]
            w = len(g[0])
            for x in range(w):
                cols.append([2 if r < len(g) and g[r][x] == "o" else 0 for r in range(8)])
            if ch != " " and i + 1 < len(text) and text[i + 1] != " ":
                cols.append([0] * 8)
        cols = [[0] * 8] * lead + cols
        n = (len(cols) + 7) // 8
        cols += [[0] * 8] * (n * 8 - len(cols))
        a = np.array(cols, np.int32).T
        a[a == 0] = bg
        return [self.new_word(a[:, 8 * k:8 * k + 8], 2) for k in range(n)]


def build(rom, snes_tile2):
    """-> (bytes de kMsgEs, palabras de los mapas, {palabra nueva: píxeles})"""
    B = Builder(rom, snes_tile2)
    W = lambda a: rom.w(0x850000 | a)
    # kLarge/kSmallMsgBoxTopBottomBorderTilemap y kSaveConfirmationSelectionTilemap (msgbox.c)
    large = [0xE] * 3 + [0x284E] * 6 + [0x280F] * 18 + [0x284E] * 2 + [0xE] * 3
    small = [0xE] * 6 + [0x284E] * 19 + [0xE] * 7
    # kMsgBoxSpecialButtonTilemapOffs (msgbox.c; el decomp la tiene como tabla de C)
    btn_en = [0, 0x12A, 0x12A, 0x12C, 0x12C, 0x12C, 0, 0, 0, 0, 0, 0, 0x120, 0, 0, 0,
              0, 0, 0x12A, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    spec = parse()
    maps, btns = {}, [0] * 28

    def is_upper(w):
        t = w & 0x3FF
        return 0xE0 <= t <= 0xFF or t == 0xCF

    def is_lower(w):                    # (en la paleta 2: en otras, esos tiles son íconos)
        return (w & 0x3FF) in LOWER_TILES and (w >> 10) & 7 == 2

    def blank_of(row):
        bl = [w for w in row if (w & 0x3FF) == 0x4E]
        return max(set(bl), key=bl.count)

    def put_upper(rows, r, c, text, pal):
        for ch in text:
            if ch in ACCENTED:
                letter, kind = ACCENTED[ch]
                rows[r][c] = (0x2000 | pal << 10) | UPPER[letter]
                rows[r - 1][c] = B.accent_word(letter, kind, pal)
            elif ch == "¿":
                rows[r][c] = B.iquestion_word(pal)
            elif ch == " ":
                rows[r][c] = blank_of(rows[r])
            else:
                rows[r][c] = (0x2000 | pal << 10) | UPPER[ch]
            c += 1

    for k in range(1, 29):
        d = 0x869B + 6 * (k - 1)
        p0, p1 = W(d + 4), W(d + 10)
        if k not in spec or p1 <= p0:
            continue
        draw = W(d + 2)
        n = (p1 - p0) // 64
        border = large if draw == 0x825A else small
        rows = [list(border)] + [[W(p0 + 2 * (r * 32 + c)) for c in range(32)] for r in range(n)] + [list(border)]
        lines = list(spec[k])
        btn = btn_en[k - 1] >> 1
        text_rows = set()                   # filas con texto: los íconos de dos filas no se llevan nada de ellas
        for r in range(1, n + 1):
            row = rows[r]
            low = any(is_lower(w) for w in row)
            up = any(is_upper(w) for w in row)
            if not (low or up) or not lines:
                continue
            ln = lines.pop(0)
            text_rows.add(r)
            inside = [c for c in range(32) if (row[c] & 0x3FF) != 0x0E]
            lo_c, n_in = inside[0], len(inside)
            blank = blank_of(row)
            if not low:
                assert not ln.startswith("~"), (k, ln)
                cols = [c for c in range(32) if is_upper(row[c])]
                pal = (row[cols[0]] >> 10) & 7
                for c in cols:
                    row[c] = blank
                text = ln.lstrip("<")
                c0 = cols[0] if ln.startswith("<") else lo_c + (n_in - len(text) + 1) // 2
                assert lo_c <= c0 and c0 + len(text) <= lo_c + n_in, (k, ln)
                put_upper(rows, r, c0, text, pal)
                continue
            assert ln.startswith("~"), (k, ln)
            # grupos fijos del inglés (íconos, botón): celdas que no son minúsculas ni vacías, seguidas
            groups, cur = [], None
            for c in inside:
                t = row[c] & 0x3FF
                fixed = t != 0x4E and not is_lower(row[c])
                if fixed and cur is not None and cur[-1] == c - 1:
                    cur.append(c)
                elif fixed:
                    cur = [c]
                    groups.append(cur)
            gcells = [[[rows[rr][c] if rr == r or rr not in text_rows else 0x4E for rr in range(r + 1)] for c in g]
                      for g in groups]
            for c in inside:
                row[c] = blank
                for rr in range(1, r):
                    if rr not in text_rows and c in sum(groups, []) and (rows[rr][c] & 0x3FF) != 0x4E:
                        rows[rr][c] = blank_of(rows[rr])
            seq, bpos = [], None            # (palabras por fila de abajo hacia arriba)
            parts = re.split(r"(\{\d\})", ln[1:].strip())
            for i, part in enumerate(parts):
                if not part:
                    continue
                m = re.fullmatch(r"\{(\d)\}", part)
                if m:
                    g = int(m.group(1))
                    for j, c in enumerate(groups[g]):
                        if c == btn % 32 and r == btn // 32:
                            bpos = len(seq)
                        seq.append(gcells[g][j])
                else:
                    lead = 1 if i > 0 else 0
                    seq += [[None] * r + [w] for w in B.lower_run(part, lead)]
            assert len(seq) <= n_in - 2, (k, ln, len(seq))
            c0 = lo_c + (n_in - len(seq) + 1) // 2
            for j, cells in enumerate(seq):
                for rr in range(1, r + 1):
                    if cells[rr] is not None and ((cells[rr] & 0x3FF) != 0x4E or rr == r):
                        rows[rr][c0 + j] = cells[rr]
            if bpos is not None:
                btn = r * 32 + c0 + bpos
            elif btn_en[k - 1]:
                raise AssertionError(("cajas en español: el botón no quedó", k))
        assert not lines, (k, "sobran líneas", lines)
        if k in (23, 28):
            yes_to_si(rows, 4, B)
        maps[k] = rows
        btns[k - 1] = btn * 2 if btn_en[k - 1] else 0

    # confirmación de guardar: las 3 variantes, filas 3 y 4
    yes = [0x38CC, 0x38CD, 0x3CF8, 0x3CE4, 0x3CF2] + [0x3C4E] * 6 + [0x2CED, 0x2CEE]
    no = [0x3C4E, 0x3C4E, 0x2CF8, 0x2CE4, 0x2CF2] + [0x3C4E] * 4 + [0x38CC, 0x38CD, 0x3CED, 0x3CEE]
    conf = []
    for mid in (yes, yes, no):
        conf += [0xE] * 6 + [0x3C4E] * 2 + mid + [0x3C4E] * (17 - len(mid)) + [0xE] * 7
    row3 = maps[23][3]
    toggles = []
    for v in range(3):
        rr = [list(row3), conf[32 * v:32 * v + 32]]
        yes_to_si(rr, 1, B)
        toggles.append(rr)

    out = bytearray(2 * 57)
    words = set()
    for k, rows in maps.items():
        struct.pack_into("<H", out, 2 * (k - 1), len(out))
        for row in rows:
            out += struct.pack("<32H", *row)
            words |= set(row)
    for i, b in enumerate(btns):
        struct.pack_into("<H", out, 2 * (28 + i), b)
    struct.pack_into("<H", out, 2 * 56, len(out))
    for rr in toggles:
        for row in rr:
            out += struct.pack("<32H", *row)
            words |= set(row)
    return bytes(out), words, B.px


def yes_to_si(rows, r, B):
    """YES -> SÍ (con la tilde en la fila de arriba) en la fila r"""
    row = rows[r]
    for c in range(30):
        if [w & 0x3FF for w in row[c:c + 3]] == [0xF8, 0xE4, 0xF2]:
            pal = (row[c] >> 10) & 7
            bl = [w for w in row if (w & 0x3FF) == 0x4E][0]
            row[c], row[c + 1], row[c + 2] = (0x2000 | pal << 10) | 0xF2, (0x2000 | pal << 10) | 0xE8, bl
            rows[r - 1][c + 1] = B.accent_word("I", "acute", pal)
