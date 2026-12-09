"""Los textos de las huidas en español (tools/lang/huida_es.txt; docs/66). Lo usa mkmd.py.

Ceres (sala de Ridley, ceres_ridley.c): "EMERGENCY" (una entrada de la cola de VRAM, $A6:C15D, palabras 0x3982 +
letra) y la máquina de escribir ($A6:C450, 0x3582 + letra). Zebes (sala de Mother Brain, port_gen.c): la máquina de
escribir ($A6:C49C, tile 0x210 + letra; "!" = 0x22A). En los dos el juego escribe una letra inglesa por vez en una
celda del BG; la Genesis (esc_es, md_engine.c) cambia cada una por la parte proporcional de la línea española (sin
estado: sale de la columna de la letra inglesa), desde la misma columna ("EMERGENCIA": centrada).

El letrero "PLANET ZEBES" del viaje a Zebes ($8C:9654, [viaje]): otro spritemap con la clave (sm, chr | 1), que
DrawCinematicSpritemap busca primero en español (spr_letters).

Tabla (uint16): por línea [celda inglesa (VRAM del SNES), largo inglés, celda española, largo español,
largo inglés palabras (desde << 8 | hasta: letras españolas que salen con esa letra inglesa), largo español palabras
(0: espacio)], 0 al final. Las tildes de Ceres son otra línea (una fila más arriba, el mismo largo, solo las tildes).
"""
import re
from pathlib import Path

ES_TXT = Path(__file__).resolve().parent.parent / "lang" / "huida_es.txt"
ACC = {"Á": "A", "É": "E", "Í": "I", "Ó": "O", "Ú": "U"}
ACUTE = [(4, 4), (4, 5), (4, 6), (5, 3), (5, 4), (5, 5), (6, 2), (6, 3), (6, 4)]   # (como la intro: mkintro.ES_GLYPHS)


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


def typewriter_lines(rb, addr):
    """las líneas de la máquina de escribir ($A6:C2A7): [(celda, texto)]"""
    out, p, cell, txt = [], addr, None, ""
    while True:
        v = rb(p) | rb(p + 1) << 8
        if v == 0:
            break
        if v == 1:
            p += 4
            continue
        if v == 13:
            if txt:
                out.append((cell, txt))
            cell, txt = rb(p + 2) | rb(p + 3) << 8, ""
            p += 4
            continue
        txt += chr(v & 0xFF)
        p += 1
    if txt:
        out.append((cell, txt))
    return out


def acute_px():
    px = [[0] * 8 for _ in range(8)]
    for y, x in ACUTE:
        px[y][x] = 1
    for y, x in ACUTE:
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                yy, xx = y + dy, x + dx
                if 0 <= yy < 8 and 0 <= xx < 8 and not px[yy][xx]:
                    px[yy][xx] = 3
    return px


def table(lines, tr, word_of, acute_of=None):
    """lines: [(celda, texto inglés, palabra base)]; tr: inglés -> español; word_of(base, letra) -> palabra"""
    tab, used = [], set()
    for cell, en, base in lines:
        es = tr.get(en.strip())
        assert es, f"huida_es.txt: falta '{en.strip()}'"
        n = sum(1 for c in en if c != " ")
        L = len(es)
        # (la máquina de escribir: desde la misma columna que la inglesa; "EMERGENCY": centrado)
        start = cell + (round((len(en) - 1) / 2 - (L - 1) / 2) if base == 0x3982 else 0)
        assert (start & 31) + L <= 32 and start >> 5 == cell >> 5, f"huida_es.txt: '{es}' no entra en la fila"
        mp, k = [], 0
        for c in en:
            if c == " ":
                mp.append(0)
                continue
            k += 1
            a, b = -(-(k - 1) * L // n), -(-k * L // n)
            mp.append(a << 8 | b)
        words, accs = [], []
        for c in es:
            if c == " ":
                words.append(0)
                accs.append(0)
                continue
            base_c = ACC.get(c, c)
            if c in ACC:
                assert acute_of, f"huida_es.txt: '{c}' solo en Ceres"
            words.append(word_of(base, base_c))
            accs.append(acute_of(base) if c in ACC else 0)
        used |= {w for w in words + accs if w}
        tab += [cell, len(en), start, L] + mp + words
        if any(accs):
            tab += [cell, len(en), start - 32, L] + mp + accs
    return tab + [0], used


def spr_letters(pieces, en, es):
    """un spritemap de letras de 8x8 (pieces: (x, y, atributo) en orden de x, una por letra de en sin espacios) ->
    el mismo con el texto es (solo letras que ya están), centrado igual"""
    ps = sorted(pieces, key=lambda p: (p[0] & 0x1FF) - (0x200 if p[0] & 0x100 else 0))
    letters = [c for c in en if c != " "]
    assert len(ps) == len(letters), ("letrero: no es de letras", en)
    of = dict(zip(letters, ps))
    x0 = (ps[0][0] & 0x1FF) - (0x200 if ps[0][0] & 0x100 else 0) - 4 * (len(es) - len(en))
    out = []
    for k, c in enumerate(es):
        if c == " ":
            continue
        assert c in of, f"huida_es.txt: la letra '{c}' no está en '{en}'"
        x, y, t = of[c]
        out.append((((x0 + 8 * k) & 0x1FF) | (x & 0xFE00), y, t))
    return out


SPR8C = {0x9654: "PLANET ZEBES"}                  # spritemaps de $8C con letras ([viaje])


def build(rom_b):
    """-> (tabla de Ceres, palabras del BG1 del SNES que usa, tabla de Zebes, {palabra de tilde: píxeles})"""
    S = parse()

    def ceres_word(base, c):
        return base + (26 if c == "!" else ord(c) - 65)

    def zebes_word(base, c):
        return {"!": 0x22A, "¡": 0x22A | 0x8000}.get(c) or 0x210 + ord(c) - 65

    def ceres_acute(base):
        return (base & 0xFC00) | 0x3FF                         # (tile que no hay: mkmd lo dibuja)

    ce = [(0x50CB, "EMERGENCY", 0x3982)] + [(c, t, 0x3582) for c, t in typewriter_lines(rom_b, 0xA6C450)]
    ze = [(c, t, 0) for c, t in typewriter_lines(rom_b, 0xA6C49C)]
    tc, used = table(ce, S.get("ceres", {}), ceres_word, ceres_acute)
    tz, _ = table(ze, S.get("zebes", {}), zebes_word)
    acc = {w: acute_px() for w in used if (w & 0x3FF) == 0x3FF}
    return tc, used, tz, acc
