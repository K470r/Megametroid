"""El menú de fin de juego en español (docs/66). Lo llama mkmd.py.

En la Genesis el BG1 del menú es una "sala" (0xC0FF) hecha de la VRAM del SNES con el texto ya puesto (MENU.bin):
aquí sale la misma con el texto de tools/lang/gameover_es.txt (sala 0xC0FE). Las posiciones son las de
GameOverMenu_1_Init (gameover.c, $81:91A4): cada texto centrado donde estaba el inglés. Los tiles nuevos (¡, ¿ y la
tilde) van en tiles vacíos del BG1 en una copia de la VRAM, con la misma sombra que la fuente (un píxel abajo a la
derecha, color 13 bajo el 14)."""
from pathlib import Path

LANG = Path(__file__).resolve().parent.parent / "lang" / "gameover_es.txt"
BLANK = 0x000F                                   # GameOverMenu_1_Init llena menu_tilemap con 15
# letras grandes: (tile de arriba, tile de abajo), de kMenuTilemap_GameOver/SamusData/Yes/No
BIG = {"A": (0x0A, 0x1A), "B": (0x0B, 0x1B), "C": (0x0C, 0x1C), "D": (0x0D, 0x1D), "E": (0x0E, 0x1E),
       "F": (0x0E, 0x1F), "G": (0x0C, 0x30), "H": (0x21, 0x31), "I": (0x22, 0x11), "J": (0x23, 0x33),
       "K": (0x24, 0x34), "L": (0x25, 0x35), "M": (0x26, 0x36), "N": (0x27, 0x37), "O": (0x00, 0x10),
       "R": (0x0D, 0x3A), "S": (0x2B, 0x3B), "T": (0x2C, 0x11), "U": (0x2D, 0x10), "V": (0x2D, 0x3E),
       "W": (0x2F, 0x3F), "Y": (0x41, 0x17), " ": (BLANK, BLANK)}
SMALL = {chr(65 + i): 0x6A + i for i in range(26)}
SMALL.update({" ": BLANK, "!": 0x84, "?": 0x85, "(": 0x8A, ")": 0x8B})
T_INV_EXCL, T_INV_QUEST, T_ACUTE, T_ACUTE_BIG = 0x28, 0x29, 0x2A, 0x2E   # tiles vacíos de la VRAM del menú
ACCENTED = {"Í": "I"}
# filas de los textos ingleses (GameOverMenu_1_Init: 0x156, 0x38A, 0x414, 0x4CE, 0x5CE en bytes desde 7E:3600)
ROWS = (5, 6, 14, 16, 18, 19, 20, 22, 23, 24)


def get_px(vram, t):
    b = vram[t * 32:t * 32 + 32]
    return [[((b[2 * y] >> (7 - x)) & 1) | (((b[2 * y + 1] >> (7 - x)) & 1) << 1)
             | (((b[16 + 2 * y] >> (7 - x)) & 1) << 2) | (((b[17 + 2 * y] >> (7 - x)) & 1) << 3)
             for x in range(8)] for y in range(8)]


def put_px(vram, t, px):
    for y in range(8):
        v = [0, 0, 0, 0]
        for x in range(8):
            for p in range(4):
                v[p] |= ((px[y][x] >> p) & 1) << (7 - x)
        vram[t * 32 + 2 * y], vram[t * 32 + 2 * y + 1] = v[0], v[1]
        vram[t * 32 + 16 + 2 * y], vram[t * 32 + 17 + 2 * y] = v[2], v[3]


def shade(face):
    """face: puntos del trazo (color 14); la sombra (13) un píxel abajo a la derecha"""
    px = [[0] * 8 for _ in range(8)]
    for x, y in face:
        if x + 1 < 8 and y + 1 < 8:
            px[y + 1][x + 1] = 13
    for x, y in face:
        px[y][x] = 14
    return px


def face_of(px):
    return {(x, y) for y in range(8) for x in range(8) if px[y][x] == 14}


def texts():
    d = {}
    for ln in LANG.read_text(encoding="utf-8").splitlines():
        if ln.strip() and not ln.startswith("#"):
            k, v = ln.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def build(vram, words):
    """vram (64 KB del SNES) y las 32x32 palabras del BG1 inglés -> (vram, palabras) en español"""
    vram = bytearray(vram)
    for t in (T_INV_EXCL, T_INV_QUEST, T_ACUTE, T_ACUTE_BIG):
        assert not any(vram[t * 32:t * 32 + 32]), "tile %X ocupado" % t
    excl = face_of(get_px(vram, SMALL["!"]))
    put_px(vram, T_INV_EXCL, shade({(x, 6 - y) for x, y in excl}))          # al revés, un píxel más arriba
    quest = face_of(get_px(vram, SMALL["?"]))
    put_px(vram, T_INV_QUEST, shade({(6 - x, 6 - y) for x, y in quest}))    # girado (abajo-izquierda: 7-1)
    put_px(vram, T_ACUTE, shade({(4, 4), (5, 4), (3, 5), (4, 5)}))          # tilde: abajo en la fila de arriba
    put_px(vram, T_ACUTE_BIG, shade({(4, 5), (5, 5), (3, 6), (4, 6)}))      # (la I grande empieza en su fila 2)
    small = dict(SMALL, **{"¡": T_INV_EXCL, "¿": T_INV_QUEST})
    w = list(words)
    for r in ROWS:
        for c in range(32):
            w[r * 32 + c] = BLANK

    def put(r, c, v):
        assert 0 <= c < 32
        w[r * 32 + c] = v

    def small_at(r, c, s):
        for i, ch in enumerate(s):
            if ch in ACCENTED:
                put(r - 1, c + i, T_ACUTE)
                ch = ACCENTED[ch]
            put(r, c + i, small[ch])

    def big_at(r, c, s):
        for i, ch in enumerate(s):
            if ch in ACCENTED:
                put(r - 1, c + i, T_ACUTE_BIG)
                ch = ACCENTED[ch]
            put(r, c + i, BIG[ch][0])
            put(r + 1, c + i, BIG[ch][1])

    def centered(n, center2):                    # center2: el doble del centro del inglés
        return (center2 - n + 1) // 2

    t = texts()
    big_at(5, centered(len(t["titulo"]), 11 + 19), t["titulo"])             # GAME OVER: columnas 11-19
    small_at(14, centered(len(t["larva"]), 5 + 27), t["larva"])             # columnas 5-27
    small_at(16, centered(len(t["otra"]), 10 + 20), t["otra"])              # columnas 10-20
    big_at(19, 7, t["si"])                                                   # YES: columna 7, (...) en la 11
    small_at(20, 11, t["si2"])
    big_at(23, 7, t["no"])
    small_at(24, 11, t["no2"])
    return bytes(vram), w
