#!/usr/bin/env python3
"""MegaMetroid — compara dos mediciones de tools/perf/jefes/jefes.sh (docs/44).

Uso: cmp.py nombre_a nombre_b [jefe [n]]
  sin jefe: por jefe, el trabajo por cuadro del motor (ciclos de la CPU menos la espera del cuadro) y el dibujo de
  enemigos, de a y de b, con la diferencia; los cuadros perdidos solo como referencia (cambian con la disposición
  del código).
  con jefe: las n funciones (20) que más cambian, en ciclos por cuadro del motor.
"""
import signal
import sys
from pathlib import Path

signal.signal(signal.SIGPIPE, signal.SIG_DFL)   # (con | head)

W = Path(__file__).resolve().parents[3] / "work" / "perf" / "jefes"
IDLE = {"md_cone_idle", "md_wait_free", "md_test_halt"}


def resumen(nombre):
    out = {}
    for l in (W / nombre / "resumen.txt").read_text().splitlines():
        j, m, p, t, d, _ = l.split()
        out[j] = (int(m), int(p), int(t), int(d))
    return out


def rep(nombre, jefe):
    n, m = map(int, (W / nombre / f"{jefe}.frames").read_text().split())
    f = {}
    for l in (W / nombre / f"{jefe}.rep").read_text().splitlines():
        p = l.split()
        if len(p) >= 3 and p[2] not in IDLE:
            f[p[2]] = int(p[1]) / m / 7           # (reloj maestro: 7 por ciclo de la CPU)
    return f


def pct(a, b):
    return (b - a) * 100 / a if a else 0.0


a_, b_ = sys.argv[1], sys.argv[2]
if len(sys.argv) > 3:
    j, n = sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 20
    A, B = rep(a_, j), rep(b_, j)
    print(f"{j}: ciclos por cuadro del motor, {a_} -> {b_}")
    for k in sorted(set(A) | set(B), key=lambda k: -abs(B.get(k, 0) - A.get(k, 0)))[:n]:
        print(f"  {k:36s} {A.get(k, 0):9.0f} {B.get(k, 0):9.0f} {B.get(k, 0) - A.get(k, 0):+9.0f}")
    sys.exit(0)
A, B = resumen(a_), resumen(b_)
print(f"{'jefe':12s} {'trabajo/cuadro':>27s}        {'dibujo de enemigos/cuadro':>27s}        perdidos")
for j in [k for k in A if k in B]:
    (ma, pa, ta, da), (mb, pb, tb, db) = A[j], B[j]
    print(f"{j:12s} {ta:8d} -> {tb:8d} ({pct(ta, tb):+5.1f} %)   {da:8d} -> {db:8d} ({pct(da, db):+5.1f} %)   {pa:5d} -> {pb:5d}")
