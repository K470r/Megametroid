#!/usr/bin/env python3
"""MegaMetroid — el plato del título (docs/55, "El plato del título"): la muestra 28 del conjunto $03 en la canción del
título ($03/5) con cada variante del estilo B, medida contra el SNES.

El plato es la muestra BRR 28 (la 27 apunta a los mismos datos), tocada 3 octavas más grave que su altura natural
(alturas $1EE y $2ED del DSP): un lavado metálico de 0,5-2,5 kHz, sin golpe de palillo, que crece hasta 0,3 s, se
sostiene y se apaga en 2 s (el DSP corta la voz al final de la muestra; sin eco). Las variantes (tools/snd/
variantes_b.txt, líneas "0x03 28 VARIANTE"; se elige con tools/snd/eleccion_b.txt):
  b            el ruido del PSG (B3)
  plato_fm     plato FM metálico (bateria capa=@b_plato): ocupa un canal FM
  plato_mixto  el roce en PCM (bateria.py plato_roce) y el cuerpo FM metálico
  plato_snes   la muestra del SNES en el canal PCM 1 de la música, a la altura de cada golpe (se saca de tu ROM al
               compilar: va a res/gen, nunca a git)
  plato_pcm    un plato nuestro (bateria.py plato_b) en el canal PCM 1, a la altura de cada golpe

Mide, en la canción entera (90 s y más) y golpe por golpe (timbres.medidas / distancias / costo / nota100):
  - la sonoridad K del plato solo contra la canción entera, SNES y Genesis (lo que suena dentro de la mezcla);
  - la envolvente (cada 10 ms) de cada golpe y la del plato en toda la canción (correlación del log RMS cada 50 ms);
  - el brillo (centroide), el espectro (bandas mel) y las bandas en el tiempo;
  - cuántos cuadros suena cada voz del SNES (que el plato no le quite un canal a una nota).

Uso:
  plato.py sm.smc --medir [--variantes b,plato_fm,...]        las medidas (texto)
  plato.py sm.smc --entrega carpeta [--variantes ...]         y los audios (SNES a la izquierda y Genesis a la derecha)
Todo lo que graba va a work/snd/plato/ y a la carpeta: son grabaciones del juego, no van a git."""
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mksnd                                           # noqa: E402
import timbres as T                                    # noqa: E402

SONG, TRACK, SRCN = 0x03, 5, 28
VARIANTES = ["b", "plato_fm", "plato_mixto", "plato_snes", "plato_pcm"]
NOMBRE = {"b": "B3 (ruido del PSG)", "plato_fm": "a. plato FM metálico", "plato_mixto": "b. mixto: roce PCM + cuerpo FM",
          "plato_snes": "c. la muestra del SNES en PCM", "plato_pcm": "d. plato PCM nuestro"}
WORK = T.ROOT / "work" / "snd" / "plato"
FS = T.FS


def tabla(variante):
    """(tabla, parches, reglas) de la elección de hoy con el plato en esa variante"""
    real = mksnd.read_choice
    try:
        def choice(estilo):
            ch = real(estilo)
            ch[(SONG, SRCN)] = variante
            return ch
        mksnd.read_choice = choice
        return T.tablas("b", "eleccion")
    finally:
        mksnd.read_choice = real


class Titulo:
    def __init__(self, rom, secs=None):
        self.c = T.Cancion(rom, SONG, TRACK, mksnd.Spc(rom, WORK / "spc"))
        self.frames = min(self.c.end, int(secs * 60)) if secs else self.c.end
        self.n = int(self.frames / 60 * FS)
        WORK.mkdir(parents=True, exist_ok=True)
        self._snes = {}

    def snes(self, solo=None):
        key = "todo" if solo is None else "solo"
        if key not in self._snes:
            f = WORK / f"snes_{key}_{self.frames}.npy"
            if f.exists():
                self._snes[key] = np.load(f)
            else:
                so = f"solo {SRCN}\n" if solo else ""
                a, _, _ = self.c.spc.run(f"{so}f 1\nup {SONG}\nf 2\np 0 {TRACK}\nf {self.frames + 2}\n")
                self._snes[key] = a[2 * 534:][:self.n]
                np.save(f, self._snes[key])
        return self._snes[key]

    def genesis(self, variante, solo=False, stats=None):
        import bateria
        tab, pat, reglas = tabla(variante)
        c = self.c
        instrs = {s: mksnd.make_instr(c.ram, SONG, s, tab, pat) for s in c.used}
        mksnd.apply_track_level(instrs, TRACK)
        st = c.st[:self.frames]                      # (solo: los canales se reparten como en la mezcla)
        want = {m for ins in instrs.values() if ins.kind == "bateria" for _, m in ins.golpes} | \
            {ins.pcm for ins in instrs.values() if ins.kind == "bateria" and ins.pcm}
        drums = {k: b for k, b in bateria.kit("b").items() if k in want} or None
        vg = mksnd.convert_track(st, instrs, None, self.frames, mksnd.MIX,
                                 rules=mksnd.Rules(reglas[(SONG, TRACK)], pat), drums=drums, stats=stats,
                                 oir={SRCN} if solo else None)
        self.pcm_bytes = sum(ln for _, ln, _ in getattr(vg, "pcm_at", {}).values())
        a = T.to_fs(T.render_vgm(vg.bytes(), self.frames / 60.0 + 0.5, pcm=True), T.GEN_RATE)[:self.n]
        return a

    def golpes(self):
        """los golpes del plato: (cuadro, voz, altura, nivel dB del más fuerte, cuadros que dura)"""
        V = self.c.V
        out = []
        for nt in self.c.notas(SRCN):
            if nt["on"] < self.frames:
                out.append(nt)
        top = max(x["vel"] for x in out)
        for x in out:
            x["db"] = 20 * np.log10(x["vel"] / top)
        return sorted(out, key=lambda x: (x["on"], x["voz"])), V


def son(x):
    k = T._kweight(x.mean(1) if x.ndim == 2 else x, FS)
    return 10 * np.log10(np.mean(k ** 2) + 1e-12)


def env10(x):
    """el log RMS cada 10 ms, con piso 40 dB debajo del máximo"""
    h = int(FS * 0.01)
    m = x.mean(1) if x.ndim == 2 else x
    k = len(m) // h
    e = 10 * np.log10(np.mean(m[:k * h].reshape(k, h) ** 2, axis=1) + 1e-6)
    return np.maximum(e, e.max() - 40)


def cor_env(a, b):
    """la correlación de las dos envolventes en toda la canción (la mejor con hasta 30 ms de desfase: el DSP del SNES
    empieza la nota unos milisegundos después)"""
    k = min(len(a), len(b)) - 6
    return max(float(np.corrcoef(a[3:3 + k], b[3 + l:3 + l + k])[0, 1]) for l in range(-3, 4))


def medir(rom, variantes, secs=None, audio=None):
    t = Titulo(rom, secs)
    gs, V = t.golpes()
    s_todo, s_solo = t.snes(), t.snes(solo=True)
    ks_todo, ks_solo = son(s_todo), son(s_solo)
    e_s = env10(s_solo)
    cr_s = T.croma_rapido(s_todo.mean(1))           # (la armonía de la canción entera: que el plato no la ensucie)
    # los golpes que se miden: uno de cada clase (altura, nivel, largo) y que no lo pise otro
    vistos, elegidos = set(), []
    for g in gs:
        if g["db"] < -24:
            continue
        key = (g["pitch"], round(g["db"]), g["fin"] - g["on"] > 100)
        same = [h for h in gs if h["on"] == g["on"] and h["voz"] != g["voz"] and h["db"] >= -24]
        key = key + (tuple(sorted(h["pitch"] for h in same)),)
        if key in vistos:
            continue
        vistos.add(key)
        elegidos.append(g)

    ons = sorted({h["on"] for h in gs if h["db"] >= -24})

    def corte(a, g):
        """el golpe: desde su KON hasta 0,6 s después de que termina, o hasta el golpe siguiente"""
        nx = [o for o in ons if o > g["on"]]
        fin = min(g["fin"] + 36, nx[0] if nx else 10 ** 9)
        return a[int(g["on"] / 60.0 * FS):int(fin / 60.0 * FS)]

    def forma(ms):
        """con la envolvente cada 50 ms (sin el ruido de la de 5 ms): cuánto tarda en llegar a 3 dB de su máximo
        (sube), cuánto está a menos de 6 dB del máximo (cuerpo) y cuánto suena a menos de 20 dB (dura), en ms"""
        out = []
        for m in ms:
            e = m["env_db"]
            k = len(e) // 10
            if not k:                                 # (un golpe de menos de 50 ms: el siguiente lo pisa)
                out.append((0, 0, 0))
                continue
            e = 10 * np.log10(np.mean(10 ** (e[:k * 10].reshape(k, 10) / 10), axis=1))
            pk = e.max()
            on = np.nonzero(e > pk - 30)[0]
            if not len(on):
                out.append((0, 0, 0))
                continue
            e = e[on[0]:]
            sube = int(np.nonzero(e > pk - 3)[0][0]) * 50
            cuerpo = int(np.nonzero(e > pk - 6)[0][-1] + 1) * 50
            dura = int(np.nonzero(e > pk - 20)[0][-1] + 1) * 50
            out.append((sube, cuerpo, dura))
        return np.array(out, dtype=float)
    m_snes = [T.medidas(corte(s_solo, g), None) for g in elegidos]
    filas, audios = [], {}
    stats0 = {}
    t.genesis("b", stats=stats0)
    for v in variantes:
        stats = {}
        g_todo = t.genesis(v, stats=stats)
        pcm_b = t.pcm_bytes
        g_solo = t.genesis(v, solo=True)
        kg_todo, kg_solo = son(g_todo), son(g_solo)
        off = kg_todo - ks_todo
        m_gen = [T.medidas(corte(g_solo, g), None) for g in elegidos]
        ds = [T.distancias(a, b) for a, b in zip(m_snes, m_gen)]
        nota = T.nota100(T.costo(ds, off=off))
        cor = cor_env(e_s, env10(g_solo))
        cg = T.croma_rapido(g_todo.mean(1))
        k = min(len(cr_s), len(cg))
        croma = float(np.nanmean(T.corr_filas(cr_s[:k], cg[:k])))
        # (cuadros en que una voz del SNES que toca otra cosa que el plato tenía canal con B3 y ahora no; 8+: el eco
        # de mentira de los leads)
        sr = t.c.V["srcn"]
        son_ = ((t.c.V["env"] > 0) | t.c.V["kon"])[:t.frames, :8] & (sr[:t.frames, :8] == SRCN)
        tot = [f for f in range(len(stats["cuadros"])) if son_[f].any()]
        ins28 = mksnd.make_instr(t.c.ram, SONG, SRCN, tabla(v)[0], tabla(v)[1])
        cob = 1.0 if ins28.kind == "bateria" and ins28.pcm and not ins28.capa else sum(bool(set(np.nonzero(son_[f])[0].tolist()) & stats["cuadros"][f]) for f in tot) / max(1, len(tot))
        perd = {}
        for f, (a0, a1) in enumerate(zip(stats0["cuadros"], stats["cuadros"])):
            for vo in a0 - a1:
                if vo >= 8 or sr[f, vo] != SRCN:
                    perd[vo] = perd.get(vo, 0) + 1
        f = dict(v=v, cob=cob, croma=croma, mezcla_s=ks_solo - ks_todo, mezcla_g=kg_solo - kg_todo, off=off, nota=nota, cor=cor, pcm=pcm_b,
                 perd=perd, ds=ds, m_gen=m_gen)
        for key in ("envolvente_db", "duracion_oct", "ataque_ms", "brillo_oct", "espectro_db", "tiempo_db", "mfcc"):
            f[key] = float(np.mean([d[key] for d in ds]))
        f["cent_s"] = float(np.mean([m["centroide"] for m in m_snes]))
        f["cent_g"] = float(np.mean([m["centroide"] for m in m_gen]))
        fs_, fg_ = forma(m_snes), forma(m_gen)
        f["at_s"], f["c6_s"], f["du_s"] = fs_.mean(0)
        f["at_g"], f["c6_g"], f["du_g"] = fg_.mean(0)
        filas.append(f)
        audios[v] = (g_todo, g_solo, off)
        T.log(f"  {v}: dentro de la mezcla {f['mezcla_g']:+.1f} dB (SNES {f['mezcla_s']:+.1f}), nota {nota:.0f}")
    txt = texto(filas, elegidos, gs)
    if audio:
        escribir_audios(audio, t, s_todo, s_solo, audios, gs)
    return filas, txt


def texto(filas, elegidos, gs):
    L = ["# El plato del título ($03/5, muestra 28), cada variante contra el SNES (tools/snd/plato.py)",
         f"# golpes medidos uno por uno: {len(elegidos)} (uno de cada altura, nivel y largo): " +
         ", ".join(f"{g['on'] / 60:.2f} s voz {g['voz']}" for g in elegidos),
         "# mezcla: la sonoridad K del plato solo contra la canción entera (dB; el SNES al lado). nota: 0-100 (timbres.py,",
         "# con la sonoridad dentro de la mezcla). env: la envolvente de cada golpe (dB de diferencia media); cor: la del",
         "# plato en toda la canción (cada 10 ms, correlación, 1 igual). brillo: centroide (Hz) y la diferencia en octavas; espectro:",
         "# las bandas mel (dB); tiempo: las bandas en el tiempo (dB). PCM: los bytes de muestras de la pista.",
         "# canal: los cuadros en que suena el plato en el SNES y en la Genesis tiene canal (el ruido o un FM: en el PCM",
         "# siempre, si no lo pisa un efecto). voces sin canal: cuadros que cada voz del SNES que toca otra cosa suena de",
         "# menos contra B3 (que el plato no le quite un canal a una nota). El plato solo se graba con los canales",
         "# repartidos como en la mezcla entera (convert_track oir=): lo que se oye de verdad. croma: la armonía de la",
         "# canción entera contra el SNES (cada 0,1 s, timbres.croma_rapido; 1 igual)",
         "",
         f"{'variante':32s} {'mezcla':>13s} {'nota':>4s} {'env':>5s} {'cor':>5s} {'sube ms':>9s} {'cuerpo ms':>10s} "
         f"{'dura ms':>10s} {'brillo Hz':>15s} {'espectro':>8s} {'tiempo':>6s} {'PCM':>6s}  voces sin canal"]
    for f in filas:
        perd = ", ".join(f"v{k}:{v}" for k, v in sorted(f["perd"].items()) if v) or "-"
        L.append(f"{NOMBRE.get(f['v'], f['v']):32s} {f['mezcla_g']:+5.1f} ({f['mezcla_s']:+5.1f}) {f['nota']:4.0f} "
                 f"{f['envolvente_db']:5.1f} {f['cor']:5.2f} {f['at_g']:4.0f}/{f['at_s']:<4.0f} "
                 f"{f['c6_g']:5.0f}/{f['c6_s']:<4.0f} {f['du_g']:5.0f}/{f['du_s']:<4.0f} "
                 f"{f['cent_g']:5.0f}/{f['cent_s']:<4.0f}{f['brillo_oct']:+5.2f} {f['espectro_db']:8.1f} "
                 f"{f['tiempo_db']:6.1f} {f['pcm']:6d} {100 * f['cob']:4.0f}% {f['croma']:5.3f}  {perd}")
    L += ["", "# sube: ms hasta 3 dB del máximo del golpe; cuerpo: ms a menos de 6 dB del máximo; dura: ms a menos de 20 dB",
          "# (la envolvente cada 50 ms; Genesis/SNES, el promedio de los golpes medidos)",
          "# (la canción entera, Genesis contra el SNES: " +
          ", ".join(f"{f['v']} {f['off']:+.1f} dB" for f in filas) + ")"]
    return "\n".join(L) + "\n"


def tiempos(gs):
    L = ["Cuándo suena el plato en el SNES (segundos desde que empieza la canción del título; voz, altura del DSP y",
         "nivel contra el golpe más fuerte). La canción vuelve a empezar en el segundo 25,20 (el lazo) y repite cada",
         "81,8 s. Los golpes de -33 dB del 24,62 casi no se oyen (en el PCM no suenan: pcm_min).", ""]
    for g in gs:
        L.append(f"  {g['on'] / 60:6.2f} s  voz {g['voz']}  altura ${g['pitch']:03X}  {g['db']:6.1f} dB  "
                 f"dura {(g['fin'] - g['on']) / 60:.2f} s")
    return "\n".join(L) + "\n"


def escribir_audios(carpeta, t, s_todo, s_solo, audios, gs):
    carpeta.mkdir(parents=True, exist_ok=True)
    ks = son(s_todo)

    def norm(*xs):
        top = max(np.abs(x).max() for x in xs)
        return 0.9 * 32767 / top if top > 0.9 * 32767 else 1.0
    k = norm(s_todo)
    T.guardar_audio(carpeta / "titulo_0_snes", s_todo * k)
    T.guardar_audio(carpeta / "plato_0_snes", s_solo * k)
    for i, (v, (g_todo, g_solo, off)) in enumerate(audios.items(), 1):
        g = 10 ** (-off / 20)                           # (la Genesis tan fuerte como el SNES: queda la diferencia del plato)
        kk = min(k, norm(g_todo * g, s_todo))
        T.guardar_audio(carpeta / f"titulo_{i}_{v}", g_todo * g * kk)
        T.guardar_audio(carpeta / f"titulo_{i}_{v}_snes_izq_genesis_der",
                        np.stack([s_todo.mean(1), (g_todo * g)[:len(s_todo)].mean(1)], 1) * kk)
        T.guardar_audio(carpeta / f"plato_{i}_{v}", g_solo * g * kk)
        T.guardar_audio(carpeta / f"plato_{i}_{v}_snes_izq_genesis_der",
                        np.stack([s_solo.mean(1), (g_solo * g)[:len(s_solo)].mean(1)], 1) * kk)
    (carpeta / "tiempos.txt").write_text(tiempos(gs))
    elec = mksnd.read_choice("b").get((SONG, SRCN), "b")
    L = ["El plato del título (la canción del principio, $03/5): el SNES y cada variante para la Genesis (estilo B, B3)",
         "",
         "Qué es: la muestra 28 del SNES (la 27 apunta a los mismos datos). Es un plato (un crash) grabado brillante",
         "(7776 muestras, 0,24 s a 32 kHz) que el SNES toca 3 octavas más grave (alturas $1EE y $2ED del DSP): suena como",
         "un plato suspendido grande tocado con maza. Sin golpe de palillo: entra en 10-20 ms, crece hasta los 0,3 s, se",
         "sostiene hasta 1 s y se apaga (-20 dB a los 1,7 s); el DSP lo corta al final de la muestra, a los 2,0 s",
         "(1,33 s el agudo). Todo entre 0,5 y 2,5 kHz, nada arriba de 2,5 kHz. Sin eco. B3 lo tocaba con el ruido del",
         "PSG (más siseo, sin el cuerpo metálico).",
         "",
         "Los archivos (todo a la misma ganancia que su canción, con la Genesis tan fuerte como el SNES):",
         "  titulo_0_snes            la canción entera en el SNES",
         "  plato_0_snes             el plato solo en el SNES"]
    for i, v in enumerate(audios, 1):
        L.append(f"  titulo_{i}_{v:12s} la canción con {NOMBRE.get(v, v)}" + ("   <- la elegida por defecto" if v == elec else ""))
        L.append(f"  plato_{i}_{v:13s} el plato solo, con los canales como en la canción")
        L.append(f"  *_{i}_{v}_snes_izq_genesis_der   el SNES a la izquierda y esa variante a la derecha, a la vez")
    L += ["", "Ojo con a y b (las FM): los 5 canales FM del título van llenos. Para sonar enteras le quitan el canal a la",
          "voz 5 del acorde (el órgano, 03 24), que casi no suena (4900 cuadros de 4933); sin eso el plato FM suena solo",
          "el 41-49 % del tiempo. c y d van por el canal PCM 1 de la música, libre en el título: no le quitan nada a",
          "nadie (si un efecto lo pisa, ese golpe se pierde). Los audios son de los chips de Genesis Plus GX",
          "(tools/snd/genrender); la rocola con el XGM2 de verdad da lo mismo dentro de 0,5 dB por banda.",
          "", "Para elegir otra: en tools/snd/eleccion_b.txt la línea \"0x03 28 plato_pcm\" (b, plato_fm, plato_mixto,",
          "plato_snes o plato_pcm) y make snd MM_SND_ESTILO=b MM_SND_VARIANTE=eleccion. Las medidas, en medidas.txt.", "",
          tiempos(gs)]
    (carpeta / "LEEME.txt").write_text("\n".join(L) + "\n")


def main():
    a = sys.argv[1:]
    rom = a[0]
    vs = VARIANTES
    if "--variantes" in a:
        vs = a[a.index("--variantes") + 1].split(",")
    secs = float(a[a.index("--segundos") + 1]) if "--segundos" in a else None
    carpeta = Path(a[a.index("--entrega") + 1]) if "--entrega" in a else None
    filas, txt = medir(rom, vs, secs, carpeta)
    print(txt)
    if carpeta:
        (carpeta / "medidas.txt").write_text(txt)


if __name__ == "__main__":
    main()
