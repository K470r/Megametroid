"""El final en español (docs/66). Lo usa mkending.py en cada grupo de escenas.

El texto del final en la Genesis sale de lo que el juego escribe (filas de 7E:3000 con las palabras del SNES y los
spritemaps de $8C), así que la traducción va en el dibujo, sin tocar la lógica del juego:
  - filas: una tabla por grupo (página del final) con las letras de cada texto inglés y la fila en español (32
    palabras del SNES). md_ending.c (ed_es_row), al convertir una fila: si sus letras son las de un texto inglés (o
    las primeras, en los textos que aparecen letra por letra) la cambia por la española (la misma parte del texto).
  - sprites ("THE OPERATION WAS...", el tiempo): por cada spritemap con letras, otro en español con la clave
    (spritemap, chr | 1); ed_spr lo busca primero si el idioma es el español.
Las letras con tilde y la Ñ son tiles nuevos en tiles vacíos de la VRAM del SNES del grupo (una copia): en la letra
grande (dos tiles de alto) la tilde va en las dos filas libres de arriba; en la chica (7 filas) la letra pierde una
fila repetida y la tilde va en la de arriba."""
from pathlib import Path

LANG = Path(__file__).resolve().parent.parent / "lang" / "ending_es.txt"
BLANK = 0x7F                                   # tile vacío del texto del final
ACC = {"Á": "A", "É": "E", "Í": "I", "Ó": "O", "Ú": "U", "Ñ": "N"}


def texts():
    sec, out = None, {}
    for ln in LANG.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("["):
            sec = s.strip("[]")
            out[sec] = {}
            continue
        en, es = s.split("=", 1)
        out[sec][" ".join(en.split())] = es.strip()
    return out


# ------------------------------------------------------------------ fuentes
def small_tile(ch):                            # letra chica: tile = letra (A = 0)
    return ord(ch) - 65


def big_tiles(ch, base=0):                     # letra grande: (arriba, abajo)
    sp = {"&": (0x7B, 0x7C), "1": (0x7D, 0x7E)}
    if ch in sp:
        t = sp[ch]
        return base + t[0], base + t[1]
    n = ord(ch) - 65
    t0 = 0x20 + n if n < 16 else 0x40 + n - 16
    return base + t0, base + t0 + 0x10


def dec_small(t):
    return chr(65 + t) if t < 26 else None


def dec_big_top(t, base=0):
    t -= base
    if t == 0x7B:
        return "&"
    if t == 0x7D:
        return "1"
    if 0x20 <= t < 0x30:
        return chr(65 + t - 0x20)
    if 0x40 <= t < 0x4A:
        return chr(81 + t - 0x40)
    return None


def dec_big_bot(t, base=0):
    return dec_big_top(t - 0x10, base) if (t - base) not in (0x7C, 0x7E) else {0x7C: "&", 0x7E: "1"}[t - base]


# ------------------------------------------------------------------ píxeles de la VRAM del SNES (4bpp)
def get_px(vram, a):
    b = vram[a:a + 32]
    return [[((b[2 * y] >> (7 - x)) & 1) | (((b[2 * y + 1] >> (7 - x)) & 1) << 1)
             | (((b[16 + 2 * y] >> (7 - x)) & 1) << 2) | (((b[17 + 2 * y] >> (7 - x)) & 1) << 3)
             for x in range(8)] for y in range(8)]


def put_px(vram, a, px):
    for y in range(8):
        v = [0, 0, 0, 0]
        for x in range(8):
            for p in range(4):
                v[p] |= ((px[y][x] >> p) & 1) << (7 - x)
        vram[a + 2 * y], vram[a + 2 * y + 1], vram[a + 16 + 2 * y], vram[a + 17 + 2 * y] = v


def colors(px):
    """(contorno, relleno) de la fuente: el color de la esquina de arriba del trazo y el de adentro"""
    cnt = {}
    for r in px:
        for c in r:
            if c:
                cnt[c] = cnt.get(c, 0) + 1
    ks = sorted(cnt, key=lambda c: -cnt[c])
    return ks[0], (ks[1] if len(ks) > 1 else ks[0])


ACUTE2 = ("....OFO.", "...OFO..")          # tilde en dos filas (O contorno, F relleno)
ACUTE1 = ("...FF...",)
TILDE2 = ("..OFO.O.", ".O.OFO..")
TILDE1 = (".FF.FF..",)


def draw(rows, outline, fill):
    return [[{"O": outline, "F": fill}.get(c, 0) for c in r] for r in rows]


def big_accent_top(px, ch):
    """la mitad de arriba de una letra grande con la marca en sus dos filas libres"""
    out = [r[:] for r in px]
    assert not any(out[0]) and not any(out[1]), "letra grande sin filas libres arriba"
    o, f = colors(px)
    for y, r in enumerate(draw(TILDE2 if ch == "Ñ" else ACUTE2, o, f)):
        out[y] = r
    return out


def small_accent(px, ch):
    """una letra chica (filas 0-6) con una fila repetida menos y la marca en la fila 0"""
    rows = [r[:] for r in px[:7]]
    drop = None
    for y in (3, 4, 2, 5, 1):                   # una fila igual a la de al lado (del medio primero)
        if rows[y] == rows[y - 1] or rows[y] == rows[y + 1]:
            drop = y
            break
    if drop is None:
        drop = 3
    rows = rows[:drop] + rows[drop + 1:]
    o, f = colors(px)
    mark = draw(TILDE1 if ch == "Ñ" else ACUTE1, o, f)
    return mark + rows + [px[7][:]]


# ------------------------------------------------------------------ filas (BG1)
def row_letters(ws):
    """las letras de una fila (tiles, en orden) y su texto: chico, grande arriba o grande abajo"""
    ts = [w & 0x3FF for w in ws if (w & 0x3FF) != BLANK]
    return ts


def row_text(ws):
    ts = row_letters(ws)
    if not ts:
        return None, None
    for kind, dec in (("s", dec_small), ("t", dec_big_top), ("b", dec_big_bot)):
        if all(dec(t) for t in ts):
            # el texto con sus espacios (por columnas)
            cols = [(c, dec(w & 0x3FF)) for c, w in enumerate(ws) if (w & 0x3FF) != BLANK]
            s, prev = "", None
            for c, ch in cols:
                if prev is not None and c > prev + 1:
                    s += " " * (c - prev - 1)
                s += ch
                prev = c
            return kind, " ".join(s.split())
    return None, None


class Customs:
    """tiles nuevos (letras con marca) en tiles que el grupo no usa, en una copia de la VRAM"""

    def __init__(self, vram, base_w, lo, hi, used):
        self.vram, self.base, self.made = vram, base_w * 2, {}
        # (una copia de la VRAM: sirve cualquier tile que no use el grupo; los vacíos primero)
        cand = [t for t in range(lo, hi) if t not in used]
        empty = lambda t: not any(vram[(self.base + t * 32) & 0xFFFF:((self.base + t * 32) & 0xFFFF) + 32])
        self.free = [t for t in cand if empty(t)] + [t for t in cand if not empty(t)]

    def get(self, key, px):
        if key not in self.made:
            assert self.free, "mkending_es: no hay tiles vacíos"
            t = self.free.pop(0)
            put_px(self.vram, (self.base + t * 32) & 0xFFFF, px)
            self.made[key] = t
        return self.made[key]

    def px(self, t):
        return get_px(self.vram, (self.base + t * 32) & 0xFFFF)


def es_row(kind, es, ws_en, pal_word, blank_word, cust):
    """la fila española (32 palabras) de un texto: centrada como la inglesa, o en su misma columna"""
    cols = [c for c, w in enumerate(ws_en) if (w & 0x3FF) != BLANK]
    c0, c1 = cols[0], cols[-1]
    right = es.startswith(">")
    es = es.lstrip(">")
    n = len(es)
    if right:
        x0 = c1 + 1 - n
    elif abs(c0 - (31 - c1)) <= 3:                 # (centrado, a una o dos columnas)
        x0 = (c0 + c1 + 1 - n + 1) // 2
    else:
        x0 = c0
    x0 = max(0, min(32 - n, x0))
    out = [blank_word] * 32
    for i, ch in enumerate(es):
        if ch == " ":
            continue
        base = ACC.get(ch, ch)
        if kind == "s":
            t = small_tile(base)
            if ch in ACC:
                t = cust.get(("s", ch), small_accent(cust.px(t), ch))
        else:
            top, bot = big_tiles(base)
            t = top if kind == "t" else bot
            if ch in ACC and kind == "t":
                t = cust.get(("t", ch), big_accent_top(cust.px(top), ch))
        out[x0 + i] = pal_word | t
    return out


def rows_for(gname, vram, bg1_chr, used, credits, screen_rows):
    """las filas a cambiar del grupo: [(progresiva, letras inglesas, 32 palabras en español)], palabras nuevas"""
    T = texts()
    src = []
    if gname.startswith("D1"):
        src += [(False, ws, T["creditos"]) for ws in credits]
    if gname.startswith("D3"):
        src += [(True, ws, T["pantalla"]) for ws in screen_rows]
    cust = Customs(vram, bg1_chr, 0x60, 0x100, {w & 0x3FF for w in used})
    out, seen = [], set()
    for prog, ws, tab in src:
        kind, s = row_text(ws)
        if not s or s not in tab:
            continue
        letters = tuple(row_letters(ws))
        if letters in seen:
            continue
        seen.add(letters)
        w0 = next(w for w in ws if (w & 0x3FF) != BLANK)
        blank = next((w for w in ws if (w & 0x3FF) == BLANK), BLANK)
        out.append((prog, list(letters), es_row(kind, tab[s], ws, w0 & 0xFC00, blank, cust)))
    used_new = {w for _, _, ws in out for w in ws}
    return out, used_new


def rows_blob(entries):
    """tabla de la página: por texto n (bit 15: aparece letra por letra), n letras inglesas (tiles), m (letras en
    español) y 32 palabras; 0 al final"""
    v = []
    for prog, letters, ws in entries:
        m = sum(1 for w in ws if (w & 0x3FF) != BLANK)
        v += [len(letters) | (0x8000 if prog else 0)] + letters + [m] + ws
    return v + [0]


# ------------------------------------------------------------------ sprites (la nave)
def sprite_text(pieces, base):
    """los spritemaps de letras grandes: {(sm, chr): [(x, y_arriba, tile_arriba, attr)]} ordenados por x"""
    out = {}
    for k, lst in pieces.items():
        if k[0] == "star" or not lst:
            continue
        tops = {}
        ok = True
        for x, y, size, attr in lst:
            t = attr & 0x1FF
            if size != 8:
                ok = False
                break
            if dec_big_top(t, base):
                tops[(x, y)] = (t, attr)
            elif not dec_big_bot(t, base):
                ok = False
                break
        if ok and tops:
            out[k] = sorted((x, y, t, a) for (x, y), (t, a) in tops.items())
    return out


def sprites_for(pieces, vram, obj_w, base):
    """spritemaps en español: {(sm, chr | 1): piezas}. Cada cadena de spritemaps (cada uno con una letra más) es un
    texto; el k-ésimo muestra la misma parte del español."""
    T = texts()["nave"]
    st = sprite_text(pieces, base)
    used = {a & 0x1FF for lst in pieces.values() for _, _, _, a in lst}
    cust = Customs(vram, obj_w, 0x100, 0x200, used)
    full = {}
    for k, ls in st.items():                    # el texto entero de cada fila (y y chr): el que tiene más letras
        y = ls[0][1]
        if all(l[1] == y for l in ls):
            if (y, k[1]) not in full or len(ls) > len(full[(y, k[1])][1]):
                full[(y, k[1])] = (k, ls)
    out = {}
    for k, ls in st.items():
        y = ls[0][1]
        if (y, k[1]) not in full:
            continue
        fk, fl = full[(y, k[1])]
        if not set(ls) <= set(fl):
            continue
        s, prev = "", None
        for x, _, t, _ in fl:
            if prev is not None and x > prev + 8:
                s += " " * ((x - prev) // 8 - 1)
            s += dec_big_top(t, base)
            prev = x
        s = " ".join(s.split())
        if s not in T:
            continue
        es = T[s]
        right = es.startswith(">")
        es = es.lstrip(">")
        n_en, m = len(fl), sum(1 for c in es if c != " ")
        shown = (len(ls) * m + n_en - 1) // n_en      # (hacia arriba, como ed_es_row)
        x_en0, x_en1 = fl[0][0], fl[-1][0] + 8
        w = len(es) * 8
        x0 = x_en1 - w if right else (x_en0 + x_en1 - w) // 2
        attr0 = fl[0][3] & ~0x1FF
        lst, i = [], 0
        for j, ch in enumerate(es):
            if ch == " ":
                continue
            if i >= shown:
                break
            i += 1
            top, bot = big_tiles(ACC.get(ch, ch), base)
            if ch in ACC:                       # (los tiles de sprite 0x100-0x1FF: la segunda mitad, como obj_tile)
                top = cust.get(("t", ch), big_accent_top(cust.px(top), ch))
            lst += [(x0 + 8 * j, y, 8, attr0 | top), (x0 + 8 * j, y + 8, 8, attr0 | bot)]
        out[(k[0], k[1] | 1)] = lst
    return out


# ------------------------------------------------------------------ fuentes del inglés en la ROM
def decompress(rom, ea):
    """LZ de Super Metroid (como mkdata.py)"""
    p = ((ea >> 16) & 0x7F) * 0x8000 + (ea & 0x7FFF)
    rv = bytearray()
    while True:
        b = rom[p]
        p += 1
        if b == 0xFF:
            return bytes(rv)
        if (b & 0xE0) == 0xE0:
            cmd = (8 * b) & 0xE0
            size = ((b & 3) << 8 | rom[p]) + 1
            p += 1
        else:
            cmd = b & 0xE0
            size = (b & 0x1F) + 1
        if cmd & 0x80:
            x = 0xFF if cmd & 0x20 else 0
            if cmd >= 0xC0:
                src = len(rv) - rom[p]
                p += 1
            else:
                src = rom[p] | rom[p + 1] << 8
                p += 2
            for i in range(size):
                rv.append(rv[src + i] ^ x)
        elif cmd == 0x20:
            rv += bytes([rom[p]]) * size
            p += 1
        elif cmd == 0x40:
            b1, b2 = rom[p], rom[p + 1]
            p += 2
            for i in range(size):
                rv.append(b1 if i % 2 == 0 else b2)
        elif cmd == 0x60:
            b1 = rom[p]
            p += 1
            for i in range(size):
                rv.append((b1 + i) & 0xFF)
        else:
            rv += rom[p:p + size]
            p += size


def credit_rows(rom):
    """las filas de los créditos ($97:EEFF, CreditsObject_Func1): 128 de 32 palabras"""
    d = decompress(rom, 0x97EEFF)
    ws = [d[2 * i] | d[2 * i + 1] << 8 for i in range(len(d) // 2)]
    return [ws[r * 32:r * 32 + 32] for r in range(len(ws) // 32)]


def screen_rows(rw, rb):
    """las filas de la última pantalla: las listas de los objetos de fondo $8B:F748 ("SEE YOU NEXT MISSION") y F74E
    ("YOUR RATE FOR..."): cada letra es un objeto de 1x1 o 1x2 en (fila, columna)"""
    grid = {}
    for d in (0xF748, 0xF74E):
        p = 0x8C0000 | rw(0x8B0000 | (d + 4))
        while not rw(p) & 0x8000:
            pos, j = rw(p + 2), 0x8C0000 | rw(p + 4)
            w, h = rb(j + 2), rb(j + 3)
            if w == 1 and h in (1, 2):
                for k in range(h):
                    grid.setdefault((pos >> 8) + k, [BLANK] * 32)[pos & 0xFF] = rw(j + 4 + 2 * k)
            p += 6
    return [grid[r] for r in sorted(grid)]
