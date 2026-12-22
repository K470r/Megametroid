#!/usr/bin/env python3
"""Copia el decomp (snesrev/sm, src/) a otra carpeta y le agrega el filtro de enemigos del visor de salas:
con g_viewer_noenemy = 1 (hlref lo enciende con HL_WARP) las salas de Zebes se cargan sin enemigos, salvo la nave
de Samus, igual que el visor de la Genesis (src/core/viewer.c).
Uso: patch_decomp.py smsrc/src destino"""
import shutil, sys
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
if dst.exists():
    shutil.rmtree(dst)
shutil.copytree(src, dst)
p = dst / 'sm_a0.c'
s = p.read_text()
old = '''  do {
    LoadEnemyGfxIndexes(v4, v5);
    EnemyPopulation *EP = get_EnemyPopulation(0xa1, v4);'''
assert old in s, 'no encuentro el bucle de InitializeEnemies'
s = s.replace(old, '''  do {
    { extern int g_viewer_noenemy; uint16 ep = get_EnemyPopulation(0xa1, v4)->enemy_ptr;
      if (g_viewer_noenemy && area_index != 6 && ep != 0xD07F && ep != 0xD0BF) { v4 += 16; continue; } }   /* MegaMetroid: visor */
    LoadEnemyGfxIndexes(v4, v5);
    EnemyPopulation *EP = get_EnemyPopulation(0xa1, v4);''')
p.write_text(s + '\nint g_viewer_noenemy;\n')
# HL_NOM7 (snap_getaway.py): la imagen sin la capa del modo 7 (BG1 en el modo 7 apagado al dibujar)
p = dst / 'snes' / 'ppu.c'
s = p.read_text()
old = '      layerActive = ppu->layer[curLayer].mainScreenEnabled && ('
assert old in s, 'no encuentro la prueba de capa activa de la PPU'
s = s.replace(old, '      layerActive = !(g_hl_nom7 && ppu->mode == 7 && curLayer == 0) && ppu->layer[curLayer].mainScreenEnabled && (')
old = '    PpuDrawBackground_mode7(ppu, y, sub, 0x5000);'
assert old in s, 'no encuentro el dibujo del modo 7 (camino rápido)'
s = s.replace(old, '    if (!g_hl_nom7) PpuDrawBackground_mode7(ppu, y, sub, 0x5000);')
p.write_text('int g_hl_nom7;\n' + s)
# Ridley_Func_104..107 con el acarreo encadenado del SNES (tools/port/ridley_carry.py; la Genesis lleva lo mismo)
# y $A9:F46B / $A9:F4E6 (el bebé metroide, tools/port/shitroid_carry.py). Con HL_SIN_ACARREOS=1 no van: las entradas
# del bot de Ceres (ceres_completo_in.txt, in_timeup.txt) se grabaron antes y con el acarreo Ridley vuela distinto, la
# huida se atrasa y las capturas de cuadros fijos de make_inputs.sh (las escenas de la huida y la llegada a Zebes)
# salían de otro momento: la ROM de un equipo nuevo salía rota en Ceres (make_inputs.sh arma hlref_ceres así).
import os
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'port'))
if not os.environ.get('HL_SIN_ACARREOS'):
    import ridley_carry
    p = dst / 'sm_a6.c'
    p.write_text(ridley_carry.replace_funcs(p.read_text(), 'decomp'))
    import shitroid_carry
    p = dst / 'sm_a9.c'
    p.write_text(shitroid_carry.replace_funcs(p.read_text(), 'decomp'))
# RestorePpuForMessageBox ($85:861A) termina en el SNES con JSL $8884B9 (objetos HDMA) y JSL $8289EF (efectos de
# sonido): el decomp no los tiene (la lava de Norfair y su RNG quedan un paso atrás después de cada caja; la Genesis,
# src/core/msgbox.c, lleva lo mismo)
p = dst / 'sm_85.c'
s = p.read_text()
old = '''  WriteReg(CGDATA, HIBYTE(palette_buffer[26]));
}
'''
i = s.index('static void RestorePpuForMessageBox(void) {')
j = s.index(old, i)
s = s[:j] + '''  WriteReg(CGDATA, HIBYTE(palette_buffer[26]));
  HdmaObjectHandler();   /* MegaMetroid: $85:8692 */
  HandleSoundEffects();
}
''' + s[j + len(old):]
p.write_text(s)
# HandleMessageBoxInteraction ($85:846D): pasados los 360 cuadros, el SNES ($85:84A7) espera en un bucle sin NMI a que
# el registro crudo del mando ($4218/$4219) no sea cero y cierra en ese mismo cuadro; no lee las pulsaciones del juego
# (joypad1_newkeys/lastkeys quedan como estaban). El decomp esperaba una pulsación nueva un cuadro después.
# (src/core/msgbox.c lleva lo mismo)
p = dst / 'sm_85.c'
s = p.read_text()
old = '''    do {
      COROUTINE_AWAIT(3, WaitForNMI_NoUpdate_Async());
      ReadJoypadInputs();
    } while ((bug_fix_counter < 1 ? joypad1_newkeys : joypad1_lastkeys) == 0);'''
assert old in s, 'no encuentro la espera de la tecla de la caja de mensaje'
s = s.replace(old, '''    while (ReadRegWord(JOY1L) == 0)   /* MegaMetroid: $85:84A7 */
      COROUTINE_AWAIT(3, WaitForNMI_NoUpdate_Async());''')
p.write_text(s)
# ProcessEnemyPowerBombInteraction ($A0:A306): el SNES guarda el radio en $12 (ancho) y $14 (alto) y los vuelve a
# leer con cada enemigo; EnemyDeathAnimation/RinkasDeathAnimation dejan en $12 el bit de reaparecer del enemigo
# muerto (0 casi siempre), así que tras matar a uno los demás de ese cuadro ya no entran (uno por cuadro). El alto
# es LSR : ADC $12 : LSR, con el acarreo del primer LSR. (src/core/enemy_main.c y port_gen.c llevan lo mismo)
p = dst / 'sm_a0.c'
s = p.read_text()
old = '''  uint16 rx = HIBYTE(power_bomb_explosion_radius);
  uint16 ry = (rx + (rx >> 1)) >> 1;
  for(int i = 0x7c0; rx && i >= 0; i -= 0x40) {'''
assert old in s, 'no encuentro el radio de la bomba de poder'
s = s.replace(old, '''  uint16 rx = HIBYTE(power_bomb_explosion_radius);
  uint16 ry = (rx + (rx >> 1) + (rx & 1)) >> 1;   /* MegaMetroid: el acarreo del LSR entra en el ADC */
  if (!rx) return;
  for(int i = 0x7c0; i >= 0; i -= 0x40) {''')
old = '''      CallEnemyAi(E->bank << 16 | func);
      E->properties |= 0x800;'''
assert old in s, 'no encuentro la llamada de la bomba de poder'
s = s.replace(old, '''      mm_dp12 = rx;
      CallEnemyAi(E->bank << 16 | func);
      rx = mm_dp12;   /* MegaMetroid: $12 pisado por la muerte del enemigo */
      E->properties |= 0x800;''')
old = 'void ProcessEnemyPowerBombInteraction(void) {'
s = s.replace(old, 'static uint16 mm_dp12;   /* MegaMetroid: $12 */\n' + old)
n = s.count('  uint16 r18 = E->properties & 0x4000;\n')
assert n >= 2, 'no encuentro las muertes de los enemigos'
s = s.replace('  uint16 r18 = E->properties & 0x4000;\n', '  uint16 r18 = E->properties & 0x4000;\n  mm_dp12 = r18;\n')
p.write_text(s)
