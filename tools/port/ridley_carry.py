"""MegaMetroid — Ridley_Func_104..107 ($A6:D526..D712) con el acarreo del SNES.

El original encadena ADC/SBC sin CLC/SEC entre ellos ("LDA vel : ADC $16 : ADC $16 : ADC $16"): el acarreo de una
suma entra en la siguiente, y el de la resta que compara la posición (SEC : SBC objetivo, sin signo: con el objetivo en -128 la rama es la
de "más abajo" pero el acarreo es 0) entra en la primera. El
decomp suma sin acarreo y a veces la velocidad de Ridley sale 1 menos (TAS, Ceres: -5 + 3 + 3 + 3 = 4 en el decomp,
5 en el SNES), y el resto de la pelea se va por otro lado.

code(estilo) da el texto C de las cuatro funciones: 'decomp' (sm/src: Enemy_Ridley, hlref, patch_decomp.py) o
'port' (port_gen.c, port.py; ceres_ridley.c las llama con k = 0)."""

HELPERS = '''/* MegaMetroid: ADC/SBC del 65816 (acarreo de entrada y de salida), para Ridley_Func_104..107 */
static __attribute__((noinline)) uint16 RidleyCarry_Adc(uint16 a, uint16 b, int *c) { uint32 r = (uint32)a + b + *c; *c = r >> 16; return (uint16)r; }
static __attribute__((noinline)) uint16 RidleyCarry_Sbc(uint16 a, uint16 b, int *c) { int32 r = (int32)a - b - !*c; *c = r >= 0; return (uint16)r; }
'''

# {E} declaración del enemigo, {X}/{Y} posición, {VB}/{VC} velocidades, {T104}/{T106} tablas de divisores
TEMPLATE = '''void Ridley_Func_104({K}uint16 j, uint16 a, uint16 r18, uint16 r20) {{  // 0xA6D526 (acarreo como el SNES)
  uint16 r24 = {T104};
  Ridley_Func_105({KA}r18, r24, a);
  {E}
  int16 dy = {Y} - r20;
  if (!dy)
    return;
  if (dy >= 0) {{
    uint16 r22 = SnesDivide(dy, r24);
    if (!r22) r22 = 1;
    int c = (uint16){Y} >= (uint16)r20;   /* el acarreo de SEC : SBC (sin signo) */
    uint16 v = {VC};
    if ((int16)v >= 0) {{
      v -= a;
      v = RidleyCarry_Sbc(v, 8, &c);
      v = RidleyCarry_Sbc(v, r22, &c);
    }}
    v = RidleyCarry_Sbc(v, r22, &c);
    {VC} = sign16(v + 1280) ? 0xFB00 : v;
  }} else {{
    uint16 r22 = SnesDivide(r20 - {Y}, r24);
    if (!r22) r22 = 1;
    int c = (uint16){Y} >= (uint16)r20;
    uint16 v = {VC};
    if ((int16)v < 0) {{
      v += a;
      v = RidleyCarry_Adc(v, 8, &c);
      v = RidleyCarry_Adc(v, r22, &c);
    }}
    v = RidleyCarry_Adc(v, r22, &c);
    {VC} = !sign16(v - 1280) ? 1280 : v;
  }}
}}
void Ridley_Func_105({K}uint16 r18, uint16 r24, uint16 r26) {{  // 0xA6D5A9 (acarreo como el SNES)
  {E}
  int16 dx = {X} - r18;
  if (!dx)
    return;
  if (dx >= 0) {{
    uint16 r22 = SnesDivide(dx, r24);
    if (!r22) r22 = 1;
    int c = (uint16){X} >= (uint16)r18;   /* el acarreo de SEC : SBC (sin signo) */
    uint16 v = {VB};
    if ((int16)v >= 0) {{
      v -= r26;
      v = RidleyCarry_Sbc(v, 8, &c);
      v = RidleyCarry_Sbc(v, r22, &c);
    }}
    v = RidleyCarry_Sbc(v, r22, &c);
    {VB} = sign16(v + 1280) ? 0xFB00 : v;
  }} else {{
    uint16 r22 = SnesDivide(r18 - {X}, r24);
    if (!r22) r22 = 1;
    int c = (uint16){X} >= (uint16)r18;
    uint16 v = {VB};
    if ((int16)v < 0) {{
      v += r26;
      v = RidleyCarry_Adc(v, 8, &c);
      v = RidleyCarry_Adc(v, r22, &c);
    }}
    v = RidleyCarry_Adc(v, r22, &c);
    {VB} = !sign16(v - 1280) ? 1280 : v;
  }}
}}
void Ridley_Func_106({K}uint16 j, uint16 r18, uint16 r20) {{  // 0xA6D62F (acarreo como el SNES)
  uint16 r24 = {T106};
  Ridley_Func_107({KA}r18, r24);
  {E}
  int16 dy = {Y} - r20;
  if (!dy)
    return;
  if (dy >= 0) {{
    uint16 r22 = SnesDivide(dy, r24);
    if (!r22) r22 = 1;
    int c = (uint16){Y} >= (uint16)r20;   /* el acarreo de SEC : SBC (sin signo) */
    uint16 v = {VC};
    if ((int16)v >= 0) {{
      v = RidleyCarry_Sbc(v, r22, &c);
      v = RidleyCarry_Sbc(v, r22, &c);
    }}
    v = RidleyCarry_Sbc(v, r22, &c);
    {VC} = sign16(v + 1280) ? 0xFB00 : v;
  }} else {{
    uint16 r22 = SnesDivide(r20 - {Y}, r24);
    if (!r22) r22 = 1;
    int c = (uint16){Y} >= (uint16)r20;
    uint16 v = {VC};
    if ((int16)v < 0) {{
      v = RidleyCarry_Adc(v, r22, &c);
      v = RidleyCarry_Adc(v, r22, &c);
    }}
    v = RidleyCarry_Adc(v, r22, &c);
    {VC} = !sign16(v - 1280) ? 1280 : v;
  }}
}}
void Ridley_Func_107({K}uint16 r18, uint16 r24) {{  // 0xA6D6A6 (acarreo como el SNES)
  {E}
  int16 dx = {X} - r18;
  if (!dx)
    return;
  if (dx >= 0) {{
    uint16 r22 = SnesDivide(dx, r24);
    if (!r22) r22 = 1;
    int c = (uint16){X} >= (uint16)r18;   /* el acarreo de SEC : SBC (sin signo) */
    uint16 v = {VB};
    if ((int16)v >= 0) {{
      v = RidleyCarry_Sbc(v, r22, &c);
      v = RidleyCarry_Sbc(v, r22, &c);
    }}
    v = RidleyCarry_Sbc(v, r22, &c);
    {VB} = sign16(v + 1280) ? 0xFB00 : v;
  }} else {{
    uint16 r22 = SnesDivide(r18 - {X}, r24);
    if (!r22) r22 = 1;
    int c = (uint16){X} >= (uint16)r18;
    uint16 v = {VB};
    if ((int16)v < 0) {{
      v = RidleyCarry_Adc(v, r22, &c);
      v = RidleyCarry_Adc(v, r22, &c);
    }}
    v = RidleyCarry_Adc(v, r22, &c);
    {VB} = !sign16(v - 1280) ? 1280 : v;
  }}
}}
'''

STYLES = {
    'decomp': dict(K='uint16 k, ', KA='k, ', E='Enemy_Ridley *E = Get_Ridley(k);', X='E->base.x_pos', Y='E->base.y_pos',
                   VB='E->ridley_var_B', VC='E->ridley_var_C', T104='g_byte_A6D61F[j]', T106='g_byte_A6D712[j]'),
    'port': dict(K='uint16 k, ', KA='k, ', E='EnemyData *E = gEnemyData(k);', X='E->x_pos', Y='E->y_pos',
                 VB='E->ai_var_B', VC='E->ai_var_C', T104='((uint8)BB_A6(0xD61F + (j)))', T106='((uint8)BB_A6(0xD712 + (j)))'),
}

NAMES = ('Ridley_Func_104', 'Ridley_Func_105', 'Ridley_Func_106', 'Ridley_Func_107')


def code(style):
    """las cuatro funciones, en el orden del original"""
    return TEMPLATE.format(**STYLES[style])


def replace_funcs(text, style):
    """cambia las cuatro definiciones de text (cada una de "void Nombre(" a la primera "\\n}\\n") por las de code();
    los ayudantes ADC/SBC van antes de la primera"""
    import re
    new = code(style)
    parts = dict(zip(NAMES, re.split(r'(?=^void Ridley_Func_10[4-7]\()', new, flags=re.M)[1:]))
    first = None
    for n in NAMES:
        m = re.search(r'^((?:NT_BOSS )?)void ' + n + r'\(uint16[^\n]*\{[^\n]*\n.*?\n\}\n', text, flags=re.M | re.S)
        assert m, 'ridley_carry: no encuentro ' + n
        first = m.start() if first is None else min(first, m.start())
        text = text[:m.start()] + m.group(1) + parts[n] + text[m.end():]
    return text[:first] + HELPERS + text[first:]
