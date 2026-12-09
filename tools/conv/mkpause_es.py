"""La pausa en español (tools/lang/pause_es.txt; docs/66): textos nuevos dibujados con las letras del juego.

Las palabras del equipo, los títulos de los recuadros, MODE / RESERVE TANK y los botones de abajo son dibujos de
palabras enteras (letras de 4x5 o 4x6 que cruzan los tiles), así que se dibujan de nuevo: las letras salen de las
palabras inglesas ($B6:8000) y las que faltan (F, Z, R, V, J de los títulos, las de SALIR) se dibujan aquí. Los tiles
nuevos van en los números 0x300-0x3FF del BG (que el SNES no usa en la pausa). Los nombres de las áreas usan las
letras de 8x8 que ya están (0x30 + letra).

Resultado (mkpause.py los escribe en md_pause_data.c):
  src   [(puntero del SNES en $82 de un mapa de texto, palabras en español)]: CopyFrom82 y pz_label los cambian
  pmt   [(índice de 7E:3000, palabra)]: se escriben encima después de LoadPauseScreenBaseTilemaps (títulos en 7E:3800,
        botones en 7E:3640, que también se dibujan en el plano B desde $B6:E640)
"""
import re
from pathlib import Path

ES_TXT = Path(__file__).resolve().parent.parent / "lang" / "pause_es.txt"

# letras de 4x5 (las de las palabras del equipo, $82:BF64...; faltan F y Z)
F5 = {
    "A": ".##. #..# #..# #### #..#", "B": "###. #..# ###. #..# ###.", "C": ".##. #..# #... #..# .##.",
    "D": "###. #..# #..# #..# ###.", "E": "#### #... ###. #... ####", "F": "#### #... ###. #... #...",
    "G": ".### #... #.## #..# .###", "H": "#..# #..# #### #..# #..#", "I": "### .#. .#. .#. ###",
    "J": "..## ...# ...# #..# .##.", "K": "#..# #.#. ##.. #.#. #..#", "L": "#.. #.. #.. #.. ###",
    "M": "#...# ##.## ##### #.#.# #...#", "N": "#..# ##.# #### #.## #..#", "O": ".##. #..# #..# #..# .##.",
    "P": "###. #..# ###. #... #...", "R": "###. #..# ###. #..# #..#", "S": ".### #... #### ...# ###.",
    "T": "### .#. .#. .#. .#.", "U": "#..# #..# #..# #..# .##.", "V": "#..# #..# #..# #.#. .#..",
    "W": "#...# #.#.# #.#.# .###. .#.#.", "Y": "#.# #.# .#. .#. .#.", "Z": "#### ...# .##. #... ####",
    "-": ".. .. ## .. ..", ".": ". . . . #",
}
# letras de 4x6 de los títulos (SUPPLY, BEAM, SUIT, MISC., BOOTS); R, V y J dibujadas aquí
F6 = {
    "A": ".##. #..# #..# #### #..# #..#", "B": "###. #..# ###. #..# #..# ###.", "C": ".##. #..# #... #... #..# .##.",
    "E": "#### #... ###. #... #... ####", "I": "### .#. .#. .#. .#. ###", "J": "...# ...# ...# ...# #..# .##.",
    "L": "#... #... #... #... #... ####", "M": "#...# ##.## ##### #.#.# #...# #...#",
    "O": ".##. #..# #..# #..# #..# .##.", "P": "###. #..# #..# ###. #... #...", "R": "###. #..# #..# ###. #.#. #..#",
    "S": ".### #... #### ...# ...# ###.", "T": "##### ..#.. ..#.. ..#.. ..#.. ..#..", "U": "#..# #..# #..# #..# #..# .##.",
    "V": "#..# #..# #..# #..# .##. .##.", "Y": "#...# .#.#. ..#.. ..#.. ..#.. ..#..", ".": ". . . . . #",
}
# letras grandes de los botones de abajo (8 filas, trazo de 2: M, A y P de "MAP")
BIG = {
    "M": "##...## ###.### ####### ####### ##.#.## ##...## ##...## ##...##",
    "A": ".###. ##### ##.## ##.## ##### ##### ##.## ##.##",
    "P": "#####. ###### ##..## ##..## ###### #####. ##.... ##....",
}
# letras de EXIT (5 filas, trazo de 2); S, A, L, R e I para SALIR
EXITF = {
    "S": ".#### ##... .###. ...## ####.", "A": ".###. ##.## ##### ##.## ##.##", "L": "##.. ##.. ##.. ##.. ####",
    "I": "## ## ## ## ##", "R": "####. ##.## ####. ##.## ##.##",
}


def glyph(font, ch):
    return [r for r in font[ch].split()]


def parse(path=ES_TXT):
    secs, cur = {}, None
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.startswith("#"):
            continue
        m = re.fullmatch(r"\[(\w+)\]", ln.strip())
        if m:
            cur = secs.setdefault(m.group(1), {})
        else:
            en, es = (s.strip() for s in ln.split("=", 1))
            cur[en] = es
    return secs


def text_cols(font, text, space=3):
    """columnas de píxeles (listas de filas) de un texto: un píxel entre letras"""
    cols = []
    for i, ch in enumerate(text):
        if ch == " ":
            cols += [[0] * len(glyph(font, "A"))] * space
            continue
        g = glyph(font, ch)
        for x in range(len(g[0])):
            cols.append([1 if r[x] == "#" else 0 for r in g])
        if i + 1 < len(text) and text[i + 1] != " ":
            cols.append([0] * len(g))
    return cols


def build(w, ws, tile_px, put_tile):
    """w/ws: lectura de la ROM; tile_px(t): 8x8 colores del tile t del BG; put_tile(px) -> número de tile nuevo.
    Devuelve (src, pmt, palabras nuevas a agregar)"""
    S = parse()
    src, pmt, new_words = [], [], set()

    def draw(cells, x0, y0, fg, cols, base_px):
        """dibuja cols (texto) desde (x0, y0) sobre las celdas base_px (lista de 8x8) -> palabras de tiles nuevos"""
        n = len(cells)
        img = [[base_px[i // 8][y][i % 8] for i in range(8 * n)] for y in range(8)]
        assert x0 + len(cols) <= 8 * n, ("pausa en español: no entra", len(cols), 8 * n)
        for x, col in enumerate(cols):
            for y, v in enumerate(col):
                if v:
                    img[y0 + y][x0 + x] = fg
        out = []
        for k in range(n):
            t = put_tile([row[8 * k:8 * k + 8] for row in img])
            out.append((cells[k] & 0xFC00) | t)
        return out

    def blank_like(t, bg):
        return [[bg] * 8 for _ in range(8)]

    # ---- palabras del equipo: celda 0 la viñeta (se queda), el texto desde x=1 de la celda 1; color 10 sobre 11
    items = [(0x82C08C, i) for i in range(5)] + [(0x82C0A8, 2)] + [(0x82C096, i) for i in range(6)] + \
            [(0x82C0A2, i) for i in range(3)]
    names = ["CHARGE", "ICE", "WAVE", "SPAZER", "PLASMA", "HYPER", "VARIA SUIT", "GRAVITY SUIT", "MORPHING BALL",
             "BOMB", "SPRING BALL", "SCREW ATTACK", "HI-JUMP BOOTS", "SPACE JUMP", "SPEED BOOSTER"]
    tr = {**S.get("rayos", {}), **S.get("equipo", {})}
    for (tab, i), en in zip(items, names):
        if en not in tr:
            continue
        p = w(tab + 2 * i)
        ln = 5 if tab in (0x82C08C, 0x82C0A8) else 9
        eng = ws(0x820000 | p, ln)
        cells = eng[1:]
        bg = [blank_like(0, 11) for _ in cells]
        words = [eng[0]] + draw(cells, 1, 2, 10, text_cols(F5, tr[en]), bg)
        src.append((p, words))
        for v in words[1:]:
            new_words |= {v & 0x1FFF, ((v & 0xE3FF) | 3 << 10) & 0x1FFF}   # (paleta 3: sin equipar)

    # ---- MODE (celdas 0-2 de $82:BF06: color 14 sobre 4, filas 1-5) y RESERVE TANK ($82:BF14: 13 sobre 4, filas 2-6)
    rv = S.get("reserva", {})
    p0, p1 = w(0x82C088), w(0x82C088 + 2)
    eng0, eng1 = ws(0x820000 | p0, 7), ws(0x820000 | p1, 7)
    if "MODE" in rv:
        words = draw(eng0[:3], 1, 1, 14, text_cols(F5, rv["MODE"]), [blank_like(0, 4)] * 3) + eng0[3:]
        src.append((p0, words))
        new_words |= {v & 0x1FFF for v in words}
    if "RESERVE TANK" in rv:
        words = draw(eng1, 1, 2, 13, text_cols(F5, rv["RESERVE TANK"]), [blank_like(0, 4)] * 7)
        src.append((p1, words))
        new_words |= {v & 0x1FFF for v in words}

    # ---- títulos de los recuadros ($B6:E800, 7E:3800): [esquina][borde...][tapa][texto][tapa][borde...][esquina]
    base = ws(0xB6E800, 1024)
    heads = {"SUPPLY": (9, 2, 11), "BEAM": (15, 3, 9), "SUIT": (8, 20, 30), "MISC.": (12, 20, 30), "BOOTS": (18, 20, 30)}
    for en, (r, cl, cr) in heads.items():
        es = S.get("titulos", {}).get(en)
        if not es:
            continue
        row = [base[r * 32 + c] for c in range(32)]
        caps = [c for c in range(cl + 1, cr) if (row[c] & 0x3FF) == 0x143]
        capl, capr = row[caps[0]], row[caps[-1]]
        fill = ([row[c] for c in range(cl + 1, cr) if (row[c] & 0x3FF) == 0x142] or [capl & 0xBC00 | 0x142])[0]
        txt = row[caps[0] + 1]
        cols = text_cols(F6, es)
        n = (len(cols) + 7) // 8
        inner = cr - cl - 1
        free = inner - n - 2
        assert free >= 0, ("título: no entra", es)
        lf = free // 2
        x0 = (8 * n - len(cols)) // 2
        tw = draw([txt] * n, x0, 1, 13, cols, [blank_like(0, 4)] * n)
        seq = [fill] * lf + [capl] + tw + [capr] + [fill] * (free - lf)
        for k, v in enumerate(seq):
            pmt.append((0x400 + r * 32 + cl + 1 + k, v))
            new_words.add(v & 0x1FFF)

    # ---- botones de abajo ($B6:E640 -> 7E:3640, filas 25-26): MAP (columnas 5-9) y EXIT (12-15)
    bg2 = ws(0xB6E000, 1024)
    bt = S.get("botones", {})
    for en, c0, n, font, (gx0, gx1, gy0, gy1), fg, bgc in (
            ("MAP", 5, 5, BIG, (2, 37, 4, 12), 4, 11), ("EXIT", 12, 4, EXITF, (4, 29, 6, 11), 4, 7)):
        es = bt.get(en)
        if not es:
            continue
        cells = [bg2[r * 32 + c] for r in (25, 26) for c in range(c0, c0 + n)]
        px = [[tile_px(cells[(y // 8) * n + x // 8] & 0x3FF)[y % 8][x % 8] for x in range(8 * n)] for y in range(16)]
        for y in range(gy0, gy1):
            for x in range(gx0, gx1):
                px[y][x] = bgc
        cols = text_cols(font, es, space=2)
        assert len(cols) <= gx1 - gx0, ("botón: no entra", es)
        x0 = gx0 + (gx1 - gx0 - len(cols)) // 2
        for x, col in enumerate(cols):
            for y, v in enumerate(col):
                if v:
                    px[gy0 + y][x0 + x] = fg
        for k, v in enumerate(cells):
            r, c = k // n, k % n
            t = put_tile([row[8 * c:8 * c + 8] for row in px[8 * r:8 * r + 8]])
            nw = (v & 0xFC00) | t
            pmt.append((0x320 + r * 32 + c0 + c, nw))
            new_words |= {nw & 0x1FFF, ((nw & 0xE3FF) | 2 << 10) & 0x1FFF, ((nw & 0xE3FF) | 5 << 10) & 0x1FFF}

    # ---- nombres de las áreas ($82:965F): letras de 8x8 (0x30 + letra, paleta de la letra), 12 celdas
    ar = S.get("areas", {})
    en_names = ["CRATERIA", "BRINSTAR", "NORFAIR", "WRECKED SHIP", "MARIDIA", "TOURIAN", "COLONY", "TOURIAN"]
    for a, en in enumerate(en_names):
        if en not in ar:
            continue
        p = w(0x82965F + 2 * a)
        eng = ws(0x820000 | p, 12)
        let = [v for v in eng if (v & 0x3FF) != 0x001][0] & 0xFC00
        sp = [v for v in eng if (v & 0x3FF) == 0x001]
        sp = sp[0] if sp else 0x2801
        es = ar[en]
        assert len(es) <= 12, ("área: no entra", es)
        c0 = (12 - len(es) + 1) // 2
        words = [sp] * 12
        for k, ch in enumerate(es):
            words[c0 + k] = sp if ch == " " else let | (0x30 + ord(ch) - 65)
        src.append((p, words))
        new_words |= {v & 0x1FFF for v in words} | {v & 0xEFFF & 0x1FFF for v in words}   # (y en el mapa de la partida)
    return src, pmt, new_words
