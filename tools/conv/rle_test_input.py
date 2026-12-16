#!/usr/bin/env python3
"""MegaMetroid — la entrada de prueba (kTestInput: una palabra por cuadro) en tramos (kTestRle: cuántos cuadros, botones),
para la ROM de prueba: la plana ocupaba ~31 KB de la parte común (debajo de 0x300000) y con Kraid ya no entraba.
Los botones del SNES no usan los 4 bits bajos: ahí va el largo del tramo (1-15, una palabra); 0 = tramo largo, su
largo (hasta 0x7FFF) en la palabra siguiente.
Uso: rle_test_input.py entrada.s salida.s [página [pokes.txt [anclas.txt]]]   (md_main.c la lee por tramos)
Con página (TEST_PAGE=n de Makefile) los tramos van en la página n del SSF2 (sección .bank<n>, ventana 7: md_main.c
la pone para leer): una entrada larga (el TAS, docs) no entra en la parte común. pokes.txt (TEST_POKES): líneas
"cuadro dirección valor" (hex la dirección y el valor; cuadros de la entrada, en orden): kTestPokes en la misma
página, como MD_TEST_POKES."""
import re
import sys

t = open(sys.argv[1]).read()
n = int(re.search(r'kTestInputLen:\s*\.word\s+(\d+)', t).group(1))
body = t[t.index('kTestInput:') + len('kTestInput:'):]
vals = [int(x, 0) for x in re.findall(r'(?:0x[0-9A-Fa-f]+|\b\d+\b)', ' '.join(
    l.split('.word', 1)[1] for l in body.splitlines() if '.word' in l))][:n]
runs = []
for v in vals:
    if runs and runs[-1][1] == v and runs[-1][0] < 0x7FFF:
        runs[-1][0] += 1
    else:
        runs.append([1, v])
page = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
pokes = []
if len(sys.argv) > 4 and sys.argv[4]:
    for l in open(sys.argv[4]):
        f, a, v = l.split()
        pokes.append((int(f), int(a, 16), int(v, 16)))
# (TEST_ANCHORS: md_main.c) "entrada rng": el fin de una puerta de hl y su RNG al terminar ese cuadro
anchors = [tuple(int(x, 0) for x in l.split()) for l in open(sys.argv[5])] if len(sys.argv) > 5 and sys.argv[5] else []
with open(sys.argv[2], 'w') as o:
    # (con página, el largo y los cuadros de los pokes en 32 bits: el TAS pasa de 65535 cuadros; md_main.c)
    W = '.long' if page else '.word'
    o.write("    .section .rodata\n    .align 2\n    .global kTestInputLen\nkTestInputLen:\n    %s %d\n" % (W, len(vals)))
    if pokes:
        o.write("    .global kTestPokeN\nkTestPokeN:\n    .long %d\n" % len(pokes))
    if anchors:
        o.write("    .global kTestAnchorN\nkTestAnchorN:\n    .long %d\n" % len(anchors))
    if page:
        o.write('    .section .bank%s,"a"\n    .align 2\n' % page)
    if anchors:
        o.write("    .global kTestAnchors\nkTestAnchors:\n")
        for a, r in anchors:
            o.write("    .word %d,%d,0x%04X\n" % (a >> 16, a & 0xFFFF, r))
    if pokes:
        o.write("    .global kTestPokes\nkTestPokes:\n")
        for f, a, v in pokes:
            o.write("    .word %d,%d,0x%04X,0x%04X\n" % (f >> 16, f & 0xFFFF, a, v))
    o.write("    .global kTestRle\nkTestRle:\n")
    w = []
    for c, v in runs:
        assert not v & 15, "botones en los 4 bits bajos: 0x%04X" % v
        w += [v | c] if c < 16 else [v, c]
    for i in range(0, len(w), 16):
        o.write("    .word " + ",".join("0x%04X" % x for x in w[i:i + 16]) + "\n")
