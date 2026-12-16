"""MegaMetroid — Shitroid_GraduallyAccelerateTowardsPt ($A9:F46B) y Shitroid_GraduallyAccelerateHoriz ($A9:F4E6) con
el acarreo del SNES.

Como Ridley (ridley_carry.py), el original encadena ADC/SBC sin CLC/SEC entre ellos ("CLC : ADC #8 : ADC $16 :
ADC $16"): el acarreo de una suma entra en la siguiente. Además, en la horizontal, con el bebé fuera de la pantalla
(JSL $A9F57A deja el acarreo en 1) suma "ADC $1A" con el acarreo puesto: la velocidad sube r26 + 1. El decomp suma
sin acarreo, y en la escena de Mother Brain el bebé llega a Samus más tarde (TAS: la energía se rellena 135 cuadros
después que en el SNES y un ataque de Mother Brain la alcanza).

replace_funcs(texto, estilo) cambia las dos definiciones: 'decomp' (sm/src, hlref, patch_decomp.py) o 'port'
(port_gen.c, port.py)."""

HELPERS = '''/* MegaMetroid: ADC/SBC del 65816 (acarreo de entrada y de salida), para $A9:F46B y $A9:F4E6 */
static __attribute__((noinline)) uint16 ShitroidCarry_Adc(uint16 a, uint16 b, int *c) { uint32 r = (uint32)a + b + *c; *c = r >> 16; return (uint16)r; }
static __attribute__((noinline)) uint16 ShitroidCarry_Sbc(uint16 a, uint16 b, int *c) { int32 r = (int32)a - b - !*c; *c = r >= 0; return (uint16)r; }
'''

TEMPLATE = '''{P}void Shitroid_GraduallyAccelerateTowardsPt(uint16 k, uint16 j, uint16 r18, uint16 r20, uint16 r26) {{  // 0xA9F46B (acarreo como el SNES)
  uint16 r24 = {T};
  Shitroid_GraduallyAccelerateHoriz(k, r18, r24, r26);
  {E}
  int16 dy = {Y} - r20;
  if (!dy)
    return;
  int c = (uint16){Y} >= (uint16)r20;   /* el acarreo de SEC : SBC (sin signo) */
  if (dy >= 0) {{
    uint16 r22 = SnesDivide(dy, r24);
    if (!r22) r22 = 1;
    uint16 v = {VC};
    if ((int16)v >= 0) {{
      c = 1;
      v = ShitroidCarry_Sbc(v, 8, &c);
      v = ShitroidCarry_Sbc(v, r22, &c);
    }}
    v = ShitroidCarry_Sbc(v, r22, &c);
    {VC} = sign16(v + 1280) ? 0xFB00 : v;
  }} else {{
    uint16 r22 = SnesDivide(r20 - {Y}, r24);
    if (!r22) r22 = 1;
    uint16 v = {VC};
    if ((int16)v < 0) {{
      c = 0;
      v = ShitroidCarry_Adc(v, 8, &c);
      v = ShitroidCarry_Adc(v, r22, &c);
    }}
    v = ShitroidCarry_Adc(v, r22, &c);
    {VC} = !sign16(v - 1280) ? 1280 : v;
  }}
}}
'''

TEMPLATE_H = '''{P}void Shitroid_GraduallyAccelerateHoriz(uint16 k, uint16 r18, uint16 r24, uint16 r26) {{  // 0xA9F4E6 (acarreo como el SNES)
  {E}
  int16 dx = {X} - r18;
  if (!dx)
    return;
  int c = (uint16){X} >= (uint16)r18;   /* el acarreo de SEC : SBC (sin signo) */
  if (dx >= 0) {{
    uint16 r22 = SnesDivide(dx, r24);
    if (!r22) r22 = 1;
    uint16 v = {VB};
    if ((int16)v >= 0) {{
      if (Shitroid_CheckIfOnScreen(k) & 1)
        v -= r26;   /* (SBC con el acarreo del JSL, 1) */
      c = 1;
      v = ShitroidCarry_Sbc(v, 8, &c);
      v = ShitroidCarry_Sbc(v, r22, &c);
    }}
    v = ShitroidCarry_Sbc(v, r22, &c);
    {VB} = sign16(v + 2048) ? 0xF800 : v;
  }} else {{
    uint16 r22 = SnesDivide(r18 - {X}, r24);
    if (!r22) r22 = 1;
    uint16 v = {VB};
    if ((int16)v < 0) {{
      if (Shitroid_CheckIfOnScreen(k) & 1)
        v += r26 + 1;   /* (ADC con el acarreo del JSL, 1) */
      c = 0;
      v = ShitroidCarry_Adc(v, 8, &c);
      v = ShitroidCarry_Adc(v, r22, &c);
    }}
    v = ShitroidCarry_Adc(v, r22, &c);
    {VB} = !sign16(v - 2048) ? 2048 : v;
  }}
}}
'''

STYLES = {
    'decomp': dict(E='Enemy_Shitroid *E = Get_Shitroid(k);', X='E->base.x_pos', Y='E->base.y_pos',
                   VB='E->shitr_var_B', VC='E->shitr_var_C', T='(uint8)g_byte_A9F56A[j]'),
    'port': dict(E='EnemyData *E = gEnemyData(k);', X='E->x_pos', Y='E->y_pos',
                 VB='E->ai_var_B', VC='E->ai_var_C', T='((uint8)BB_A9(0xF56A + (j)))'),
}


def replace_funcs(text, style):
    """cambia las dos definiciones de text (de "[NT_BOSS ]void Nombre(" a la primera "\\n}\\n"), con el prefijo que
    tengan; los ayudantes ADC/SBC van antes de la primera"""
    import re
    first = None
    for name, tpl in (('Shitroid_GraduallyAccelerateTowardsPt', TEMPLATE), ('Shitroid_GraduallyAccelerateHoriz', TEMPLATE_H)):
        m = re.search(r'^((?:NT_BOSS )?)void ' + name + r'\(uint16[^\n]*\{[^\n]*\n.*?\n\}\n', text, flags=re.M | re.S)
        assert m, 'shitroid_carry: no encuentro ' + name
        new = tpl.format(P=m.group(1), **STYLES[style])
        first = m.start() if first is None else min(first, m.start())
        text = text[:m.start()] + new + text[m.end():]
    return text[:first] + HELPERS + text[first:]
