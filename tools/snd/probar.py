#!/usr/bin/env python3
"""probar.py: probar variantes de una canción sin compilar la ROM (genrender, el chip de la Genesis en el PC).

  probar.py sm.smc 0xSS/T --golpes MUESTRA
      cada nota de esa muestra en el SNES: segundos, cuadro (de 60 Hz), voz, altura del DSP, volumen I/D, lo que dura (hasta el
      KOF o el fin de la envolvente), con eco o no; y cada cuánto entra un golpe (para redobles y voces que se montan)
  probar.py sm.smc 0xSS/T --curva MUESTRA [paso]
      esa muestra sola en el SNES: el nivel y la curva derecha-izquierda cada `paso` s (0,1): dónde suena y hacia
      qué lado va (el paneo de la nave)
  probar.py sm.smc 0xSS/T --canales [desde hasta]
      los canales FM y PSG ocupados por cuadro con la elección de hoy (si hay lugar para otro instrumento)
  probar.py sm.smc 0xSS/T MUESTRA=variante[:clave=valor,...] ... [--guardar x.npy]
      la canción entera con esas variantes (las demás, las de eleccion_b.txt) y esas claves de más o cambiadas en la
      línea (por ejemplo 31=timbal_snes:pcm_cola=2,pcm_largo=14), contra el SNES: la armonía y la envolvente cada
      10 s (juego.py), las muestras PCM de la pista (el XGM2 lleva 123 como mucho) y sus KB. Varias pruebas
      separadas por "--": probar.py sm.smc 0x36/5 31=timbal_snes -- 31=timbal_pcm
Las medidas son de una ROM: no van a git.
"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bateria                                         # noqa: E402
import juego                                           # noqa: E402
import mksnd                                           # noqa: E402
import oido                                            # noqa: E402
import timbres as T                                    # noqa: E402

FS = T.FS
FPS = 60.0
WORK = T.ROOT / "work" / "snd" / "probar"


mksnd.brr.SEGUIR = True                         # (como mksnd.py con un estilo)


class Prueba:
    def __init__(self, rom, song, track):
        self.rom, self.song, self.track = rom, song, track
        mksnd.banco.ROM = rom
        self.spc = mksnd.Spc(rom, WORK / "spc")
        self.c = T.Cancion(rom, song, track, self.spc)
        self.frames = self.c.end                     # (cuadros de 60 Hz, como mksnd)
        self.n = int(self.frames / 60 * FS)
        self._snes = None

    def snes(self, solo=None):
        if self._snes is None or solo:
            so = f"solo {solo}\n" if solo else ""
            a, _, _ = self.spc.run(f"{so}f 1\nup {self.song:#04x}\nf 2\np 0 {self.track}\nf {self.frames + 2}\n")
            a = a[2 * 534:][:self.n]
            if solo:
                return a
            self._snes = a
        return self._snes

    def tablas(self, elec, extra):
        """las tablas de B con eleccion_b.txt, `elec` {muestra: variante} y `extra` {muestra: {clave: valor}}"""
        real = mksnd.read_choice

        def ch(e):
            c = real(e)
            c.update({(self.song, k): v for k, v in elec.items()})
            return c
        mksnd.read_choice = ch
        try:
            tab, pat, reg = T.tablas("b", "eleccion")
        finally:
            mksnd.read_choice = real
        tab = dict(tab)
        for k, kv in extra.items():
            ln = dict(tab.get((self.song, k), {}))
            ln.update(kv)
            for n in [n for n in ln if n.startswith("@pista")]:   # (y en la variante de una pista, pista=N)
                ln[n] = dict(ln[n], **kv)
            tab[(self.song, k)] = ln
        return tab, pat, reg

    def convertir(self, elec=None, extra=None, trace=None):
        tab, pat, reg = self.tablas(elec or {}, extra or {})
        c = self.c
        instrs = {x: mksnd.make_instr(c.ram, self.song, x, tab, pat) for x in c.used}
        mksnd.apply_track_level(instrs, self.track)
        want = ({m for i in instrs.values() if i.kind == "bateria" for _, m in i.golpes}
                | {i.pcm for i in instrs.values() if i.kind == "bateria" and i.pcm})
        drums = {k: b for k, b in bateria.kit("b").items() if k in want} or None
        pcm = {}
        real = mksnd.pcm_alto_plan

        def plan(*a, **k):
            r = real(*a, **k)
            pcm.update(n=len(r[1]), kb=sum(len(b) for b, _ in r[1].values()) // 1024)
            return r
        real_mz = mksnd.pcm_mezcla_plan

        def plan_mz(*a, **k):                         # (pcm_mezcla: sus copias también)
            r = real_mz(*a, **k)
            pcm.update(n=pcm.get("n", 0) + len(r[1]), kb=pcm.get("kb", 0) + sum(len(b) for b, _ in r[1].values()) // 1024)
            return r
        real_bc = mksnd.banco.plan

        def plan_bc(*a, **k):                         # (y las del banco común)
            r = real_bc(*a, **k)
            pcm.update(n=pcm.get("n", 0) + len(r[1]), kb=pcm.get("kb", 0) + sum(len(b) for b, _ in r[1].values()) // 1024)
            return r
        mksnd.banco.plan = plan_bc
        mksnd.pcm_alto_plan = plan
        mksnd.pcm_mezcla_plan = plan_mz
        try:
            vg = mksnd.convert_track(c.st[:self.frames], instrs, None, self.frames, mksnd.MIX, trace=trace,
                                     rules=mksnd.Rules(reg.get((self.song, self.track), [("estilo", {})]), pat), drums=drums)
        finally:
            mksnd.pcm_alto_plan = real
            mksnd.pcm_mezcla_plan = real_mz
            mksnd.banco.plan = real_bc
        return vg, pcm

    def genesis(self, elec=None, extra=None):
        vg, pcm = self.convertir(elec, extra)
        g = T.to_fs(T.render_vgm(vg.bytes(), self.frames / 60 + 0.5, pcm=True), T.GEN_RATE)
        return g[:self.n], pcm


def golpes(p, srcn):
    V, n = p.c.V, p.frames
    fs, vs = np.nonzero(V["kon"][:n] & (V["srcn"][:n] == srcn))
    L = [f"# la muestra {srcn} en el SNES: {len(fs)} notas", "#   s       cuadro voz altura  vol I/D  dura  eco"]
    for f, vo in zip(fs.tolist(), vs.tolist()):
        nx = np.nonzero(V["kon"][f + 1:n, vo])[0]
        fin = f + 1 + int(nx[0]) if len(nx) else n
        q = np.nonzero(V["env"][f + 1:fin, vo] == 0)[0]
        d = (f + 1 + int(q[0]) if len(q) else fin) - f
        L.append(f"  {f / FPS:7.2f} {f:6d}  {vo}   ${int(V['pitch'][f, vo]):04X}  {int(V['volL'][f, vo]):4d} "
                 f"{int(V['volR'][f, vo]):4d}  {d:4d}  {'sí' if V['eon'][f, vo] else 'no'}")
    hs = sorted(set(fs.tolist()))
    if len(hs) > 1:
        dif, cuenta = np.unique(np.diff(hs), return_counts=True)
        L.append("# cada cuánto entra un golpe (cuadros: veces): " + ", ".join(
            f"{d}: {c}" for d, c in sorted(zip(dif.tolist(), cuenta.tolist()), key=lambda x: -x[1])[:8]))
    return "\n".join(L) + "\n"


def canales(p, a=0, b=None):
    b = b or p.frames
    trace = []
    p.convertir(trace=trace)
    ev = {}
    for t in trace:
        ev.setdefault(t[0], []).append(t)
    names = [("fm", i) for i in range(6)] + [("psg", i) for i in range(3)] + [("ruido", 3)]
    cur, busy = {}, np.zeros((p.frames, len(names)), bool)
    for f in range(p.frames):
        for t in ev.get(f, []):
            cur[t[1]] = t[2] is not None
        for j, cn in enumerate(names):
            busy[f, j] = cur.get(cn, False)
    fm, ps = busy[a:b, :6].sum(1), busy[a:b, 6:9].sum(1)
    return (f"cuadros {a}-{b} ({a / FPS:.1f}-{b / FPS:.1f} s): FM ocupados mín. {fm.min()}, medio {fm.mean():.1f}, "
            f"máx. {fm.max()}; tono del PSG máx. {ps.max()}; cuadros con 2 FM libres o más {np.mean(fm <= 4) * 100:.0f} %")


def prueba(p, args, guardar=None, solo=None):
    elec, extra = {}, {}
    for x in args:
        k, v = x.split("=", 1)
        var, _, op = v.partition(":")
        elec[int(k)] = var
        if op:
            extra[int(k)] = dict(o.replace("|", ",").split("=", 1) for o in op.split(","))
    conv = mksnd.convert_track
    if solo:                                         # (solo esos instrumentos, en los dos)
        mksnd.convert_track = lambda *a, **k: conv(*a, **dict(k, oir=set(solo)))
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            g, pcm = p.genesis(elec, extra)
    finally:
        mksnd.convert_track = conv
    if guardar:
        np.save(guardar, g)
    s = p.snes(solo=",".join(map(str, solo)) if solo else None)
    r = oido.compara(oido.a_fs(s), oido.a_fs(g))[0]
    cr, ev = juego.comparar_croma(s, g), juego.comparar_env(s, g)
    return (f"{' '.join(args):50s} croma {np.mean(cr):.3f} env {np.mean(ev):.3f}  PCM {pcm.get('n', 0)} muestras "
            f"{pcm.get('kb', 0)} KB\n{'':50s} oído  " + " ".join(f"{c} {r[c]:.1f}" for c in oido.COLS)
            + f" | {oido.dice(r)}\n{'':50s} croma " + " ".join(f"{x:.2f}" for x in cr)
            + f"\n{'':50s} env   " + " ".join(f"{x:.2f}" for x in ev))


def main():
    a = sys.argv[1:]
    if len(a) < 3:
        print(__doc__)
        return 1
    rom, (song, track) = a[0], (int(x, 0) for x in a[1].split("/"))
    p = Prueba(rom, song, track)
    if a[2] == "--golpes":
        print(golpes(p, int(a[3])))
    elif a[2] == "--curva":
        paso = float(a[4]) if len(a) > 4 else 0.1
        nv, di = juego.curva_di(p.snes(solo=int(a[3])), paso)
        top = nv.max()
        for i, (x, d) in enumerate(zip(nv, di)):
            if x > top - 40:
                print(f"  {i * paso:6.1f} s  nivel {x - top:6.1f} dB  D-I {d:+6.1f} dB")
    elif a[2] == "--canales":
        print(canales(p, *(int(x) for x in a[3:5])))
    else:
        guardar = a.pop(a.index("--guardar") + 1) if "--guardar" in a else None
        solo = [int(x) for x in a.pop(a.index("--solo") + 1).split(",")] if "--solo" in a else None
        grupos, cur = [], []
        for x in a[2:] + ["--"]:
            if x == "--":
                if cur:
                    grupos.append(cur)
                cur = []
            elif x not in ("--guardar", "--solo"):
                cur.append(x)
        for gr in grupos:
            print(prueba(p, gr, guardar, solo), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
