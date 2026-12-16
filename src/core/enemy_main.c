/* MegaMetroid — motor nativo: marco de enemigos (banco $A0 del decomp, docs/31).
 * Escrito a mano desde snesrev/sm sm_a0.c: carga de la población de la sala, EnemyMain (IA, instrucciones,
 * colisiones con Samus y con sus disparos), cola de dibujo por capas. Las cabeceras de enemigo, poblaciones y
 * sets de tiles vienen preparados en el PC (gen/tables.c: kEnemyDefs, kEnemyPopulations, kEnemyTilesets).
 * La IA de cada enemigo está en su archivo (ceres_door.c...). Los tiles de los enemigos los carga la Genesis. */
#include <string.h>
#include "samus.h"
#include "game.h"
#include "enemies.h"
#include "viewer.h"
#include "nmath.h"

EnemySpawnData enemy_spawn_data[ENEMY_COUNT];
uint16 enemy_ram7800[ERAM_WORDS];

static inline uint16 abs16(uint16 t) { return sign16(t) ? (uint16)-t : t; }

/* palabra de un banco de datos de enemigos (punteros de 16 bits del SNES, palabras ya nativas) */
/* (el comienzo de la copia del banco se recuerda: las cajas de golpe de los spritemaps extendidos, Crocomire, leen
   cientos de palabras por cuadro y el switch de port_bank_word era el 12 % del cuadro) */
static uint8 bw_bank;
static const uint8 *bw_base;
static inline uint16 BankW(uint8 bank, uint16 a) {
  if (bank != bw_bank || !bw_base) {
    extern const uint8 *port_bank_base(uint8 bank);
    const uint8 *b = bank == 0xA6 ? kBankA6B : port_bank_base(bank);
    if (!b) { nt_unimpl_v("BankW (banco sin preparar)", bank); return 0; }
    bw_bank = bank; bw_base = b;
  }
  return BANKB_W(bw_base, a);
}

#define RW(a) BANKB_W(bb_, (a))
/* la copia del banco (para leer varias palabras sin volver a mirar el banco en cada una) */
static inline const uint8 *BankBase(uint8 bank) {
  if (bank != bw_bank || !bw_base) BankW(bank, 0x8000);
  return bw_base;
}

/* palabra de cualquier banco de datos ya preparado (RomPtrWithBank del decomp: WriteColorsToPalette $A9:D2E4) */
uint16 nt_bank_w(uint8 bank, uint16 a) { return BankW(bank, a); }

/* $A9:D2E4 / D2F6, a mano (traducidas, cada color eran dos llamadas, nt_bank_w y nt_pal_dirty: Mother Brain las
   llama muchas veces por cuadro, ~5 % del cuadro; docs/44). Solo se avisan los colores que cambian: la Genesis rehace
   los avisados, y uno igual queda igual */
void WriteColorsToPalette(uint16 k, uint8 db, uint16 j, uint16 a) {  // 0xA9D2E4
  const uint8 *b = BankBase(db);
  uint16 n = a;
  do {
    uint8 i = (uint8)(k >> 1);
    uint16 v = BANKB_W(b, j);
    if (palette_buffer[i] != v) { palette_buffer[i] = v; nt_pal_dirty(i, i); }
    k += 2;
    j += 2;
  } while (--n);
}
void WriteColorsToTargetPalette(uint8 db, uint16 k, uint16 j, uint16 a) {  // 0xA9D2F6
  const uint8 *b = BankBase(db);
  uint16 n = a;
  do {
    target_palettes[k >> 1] = BANKB_W(b, j);
    k += 2;
    j += 2;
  } while (--n);
}

/* Definición de enemigo por su dirección: búsqueda binaria (mkdata.py los deja ordenados), con una caché de las
   últimas: el bucle de enemigos la pide muchas veces por cuadro y con todos los enemigos de Zebes la búsqueda son
   8 pasos (en la Genesis se notaba en la pelea con Ridley). */
const EnemyDefN *enemy_def_cache[8];
const EnemyDefN *enemy_def_slow(uint16 a) {
  const EnemyDefN **c = &enemy_def_cache[(a >> 6) & 7];
  int lo = 0, hi = (int)(sizeof kEnemyDefs / sizeof kEnemyDefs[0]) - 1;
  while (lo <= hi) {
    int m = (lo + hi) >> 1;
    if (kEnemyDefs[m].addr == a) return *c = &kEnemyDefs[m];
    if (kEnemyDefs[m].addr < a) lo = m + 1; else hi = m - 1;
  }
  nt_unimpl_v("enemy_def (enemigo sin preparar)", a);
  return &kEnemyDefs[0];
}
static const EnemyPopulationN *enemy_population(uint16 a) {   /* ordenadas por dirección (mkdata.py) */
  int lo = 0, hi = (int)(sizeof kEnemyPopulations / sizeof kEnemyPopulations[0]) - 1;
  while (lo <= hi) {
    int m = (lo + hi) >> 1;
    if (kEnemyPopulations[m].addr == a) return &kEnemyPopulations[m];
    if (kEnemyPopulations[m].addr < a) lo = m + 1; else hi = m - 1;
  }
  nt_unimpl("enemy_population (población sin preparar)");
  return &kEnemyPopulations[0];
}
static const EnemyTilesetN *enemy_tileset(uint16 a) {
  for (unsigned i = 0; i < sizeof kEnemyTilesets / sizeof kEnemyTilesets[0]; i++)
    if (kEnemyTilesets[i].addr == a) return &kEnemyTilesets[i];
  nt_unimpl("enemy_tileset (set sin preparar)");
  return &kEnemyTilesets[0];
}

/* ------------------------------------------------------------------ IA (CallEnemyAi) */
typedef void (*PortFnV)(void);
PortFnV port_FindCallEnemyAi(uint32 ea);
void port_nop_v(void);
uint8 Enemy_GrappleReact(uint16 f);
static uint32 cea[16];                           /* traducidas ya buscadas (casi siempre las mismas cada cuadro) */
static PortFnV cfn[16];
void CallEnemyAi(uint8 bank, uint16 f) {
  uint32 ea = (uint32)bank << 16 | f;
  uint16 h = (f ^ (f >> 4) ^ bank) & 14;         /* dos vías: (h, h + 1); la nueva entra en h, la de h pasa a h + 1 */
  if (cea[h] == ea) { if (cfn[h] != port_nop_v) cfn[h](); return; }
  if (cea[h + 1] == ea) { if (cfn[h + 1] != port_nop_v) cfn[h + 1](); return; }
  switch (ea) {
  case 0xA0804C: case 0xA0804B: case 0xA6804C: case 0xA6F920: return;     // nullsub_170 / 169 / 170_A6 / 41
  case 0xA6F6C5: CeresDoor_Init(); return;
  case 0xA6F765: CeresDoor_Main(); return;
  case 0xA6EFB1: CeresSteam_Init(); return;
  case 0xA6F00D: CeresSteam_Main(); return;
  case 0xA6F03F: CeresSteam_Touch(); return;
  case 0xA6A0F5: CeresRidley_Init(); return;
  case 0xA6A288: CeresRidley_Main(); return;
  case 0xA6A2D3: CeresRidley_Hurt(); return;
  case 0xA6DF8A: Ridley_Shot(); return;
  case 0xA6DFB2: Ridley_Powerbomb(); return;
  case 0xA6DF59: NormalEnemyTouchAiSkipDeathAnim(); return;      // sub_A6DF59 (cajas de Ridley)
  case 0xA2804C: return;                                          // nullsub_170_A2 ($A2:800F es la reacción al
                                                                   // gancho y $A2:8041 Enemy_NormalFrozenAI_A2: los
                                                                   // enemigos congelados de $A2 no se descongelaban)
  case 0xA2A644: GunshipTop_Init(); return;
  case 0xA2A6D2: GunshipBottom_Init(); return;
  case 0xA2A759: GunshipTop_Main(); return;
  default:
    if (f >= 0x8000 && f <= 0x801E && Enemy_GrappleReact(f)) return;   /* reacciones al gancho (grapple.c) */
    { PortFnV fn = port_FindCallEnemyAi(ea);      /* traducidas del decomp (docs/42) */
      if (fn) { cea[h + 1] = cea[h]; cfn[h + 1] = cfn[h]; cea[h] = ea; cfn[h] = fn; if (fn != port_nop_v) fn(); return; } }
#ifndef __mc68000__
    { extern int printf(const char *, ...); printf("CallEnemyAi %06X enemy %u ptr %04X stage %u\n", (unsigned)ea, cur_enemy_index >> 6, gEnemyData(cur_enemy_index)->enemy_ptr, enemy_processing_stage); }
#endif
    nt_unimpl_v("CallEnemyAi (IA de enemigo sin portar)", ea); return;
  }
}

/* tilemap de un spritemap extendido (0xFFFE): bloques (destino en la RAM, palabras, datos) hasta 0xFFFF, casi siempre
   en tilemap_stuff (7E:2000, el BG2 de los jefes grandes: Phantoon, Draygon, Crocomire); la NMI lo sube a la VRAM
   (QueueEnemyBG2TilemapTransfers; en la Genesis, la plataforma) */
/* Genesis (docs/44, punto A): el jefe copia casi siempre los mismos trozos (Crocomire: ~1000 palabras por cuadro).
   Si la secuencia de trozos (banco, spritemap) del cuadro es la del anterior, la copia daría lo mismo que ya hay,
   salvo que otro código haya escrito en tilemap_stuff entre medio (Crocomire_Func_57; Ridley lo usa como variables).
   Entonces no se copia, y en QueueEnemyBG2TilemapTransfers (entre el dibujo y la subida no corre nada) la plataforma
   compara las filas con las que subió (nt_enemy_bg2_unchanged): si alguna cambió, se rehace la secuencia entera.
   Solo con trozos que caen enteros en las filas que la plataforma suma. */
#define EXT_SEQ 4                                 /* (Crocomire copia hasta 4 trozos por cuadro, Phantoon 2) */
/* (la RAM de la partida está justa, docs/60: 12 bytes. Una sola lista: la del cuadro anterior se pisa al comparar;
   los lugares de más quedan en 0. Un solo banco por cuadro: con trozos de dos bancos no se salta) */
static struct {
  uint16 sm[EXT_SEQ];
  uint8 bank, n, fl;
  uint8 rows;                                     /* filas de 32 palabras que tapa lo copiado en este cuadro */
} ext;
#define EXT_DIFF 1                                /* (ext.fl) la secuencia ya se apartó de la del cuadro anterior */
#define EXT_SKIPPED 2                             /* se saltó algún trozo */
#define EXT_OUT 4                                 /* algún trozo no se puede saltar el próximo cuadro */
#define EXT_PREV_OK 8                             /* la secuencia anterior se puede volver a saltar */
static void ext_copy(uint8 db, uint16 r22) {
  /* (la copia del banco una vez: Crocomire copia ~1000 palabras por cuadro; las que van a tilemap_stuff, con lectura de
     palabra y vuelta de bytes cuando la dirección es par, sin mirar el banco en cada una) */
  const uint8 *b = BankBase(db);
  if (!b) return;
  uint16 p = r22 + 2;
  for (;;) {
    uint16 dst = BANKB_W(b, p);
    if (dst == 0xFFFF)
      break;
    uint16 n = BANKB_W(b, p + 2);
    p += 4;
    uint16 o = (uint16)(dst - 0x2000);
    if (o < 0x1000 && (uint16)(o + 2 * n) <= 0x1000 && !(o & 1) && (uint16)(p - 0x8000) + 2 * (uint32)n <= 0x8000) {
      uint16 *t = &tilemap_stuff[o >> 1];
      const uint8 *s = b + (uint16)(p - 0x8000);
      if (!((uint32)s & 1)) {
        const uint16 *w = (const uint16 *)s;
        for (uint16 i = 0; i < n; i++) { uint16 v = w[i]; t[i] = (uint16)(v << 8 | v >> 8); }
      } else {
        for (uint16 i = 0; i < n; i++) { uint8 lo = s[2 * i], hi = s[2 * i + 1]; __asm__("" : "+d"(hi)); t[i] = (uint16)(lo | hi << 8); }
      }
      { uint8 r = (uint8)((o + 2 * n + 63) >> 6); if (r > ext.rows) ext.rows = r; }
      p += 2 * n;
      continue;
    }
    ext.fl |= EXT_OUT;                            /* (fuera de tilemap_stuff o por palabras sueltas: sin saltar) */
    for (uint16 i = 0; i < n; i++, p += 2, dst += 2) {
      uint16 w = BANKB_W(b, p);
      if ((uint16)(dst - 0x2000) < 0x1000)
        tilemap_stuff[(dst - 0x2000) >> 1] = w;
      else
        nt_ram_set_w(dst, w);
    }
  }
}

void ProcessExtendedTilemap(uint8 db, uint16 r22) {  // 0xA096CA
  uint8 i = ext.n;
  if (i >= EXT_SEQ || (i && db != ext.bank)) {    /* (más trozos que lugares u otro banco: sin saltar; lo saltado se
                                                     copia ya, en orden, porque al final no se podría rehacer) */
    if (ext.fl & EXT_SKIPPED)
      for (uint8 j = 0; j < i; j++) ext_copy(ext.bank, ext.sm[j]);
    ext.fl = (ext.fl & ~EXT_SKIPPED) | EXT_DIFF | EXT_OUT;
    ext_copy(db, r22);
  } else if (!(ext.fl & EXT_DIFF) && (ext.fl & EXT_PREV_OK) && ext.sm[i] == r22 && ext.bank == db) {
    ext.fl |= EXT_SKIPPED;                        /* (lo saltado está en las filas que suma la plataforma) */
    ext.n++;
  } else {
    ext.fl |= EXT_DIFF;
    ext.sm[i] = r22; ext.bank = db; ext.n++;
    ext_copy(db, r22);
  }
  ++nmi_flag_bg2_enemy_vram_transfer;
}

/* (QueueEnemyBG2TilemapTransfers) los trozos saltados: rehacer la secuencia si tilemap_stuff no es lo que se subió
   (devuelve 1 si quedó igual a lo subido: no hay nada que subir); después, esta secuencia pasa a ser la anterior */
uint8 ext_tilemap_frame_end(uint8 transfer) {
  uint8 same = 0;
  if ((ext.fl & EXT_SKIPPED) && !(transfer && (same = nt_enemy_bg2_unchanged()))) {
    for (uint8 i = 0; i < ext.n; i++) ext_copy(ext.bank, ext.sm[i]);
  }
  for (uint8 i = ext.n; i < EXT_SEQ; i++) ext.sm[i] = 0;   /* (0: ningún spritemap; el cuadro que sigue no salta ahí) */
  /* (lo saltado vale lo de la vez que se copió: las filas que tapa siguen siendo las de entonces) */
  if (!(ext.fl & EXT_PREV_OK) || (ext.fl & EXT_DIFF)) ext.fl = (ext.fl & ~EXT_PREV_OK) |
      (ext.n && !(ext.fl & EXT_OUT) && nt_enemy_bg2_covers(ext.rows) ? EXT_PREV_OK : 0);
  ext.fl &= EXT_PREV_OK;
  ext.n = 0; ext.rows = 0;
  return same;
}

/* ------------------------------------------------------------------ carga ($A0:8A1E) */
static void ClearSpriteObjects(void) {  // 0xB4BD97 (el original borra 511 palabras: los 8 arreglos menos la primera)
  /* (cada arreglo tiene aquí los 32 lugares que se usan, docs/60: el resto del tramo del SNES no lo lee nadie) */
  for (int i = 1; i < 32; i++) sprite_instr_list_ptrs[i] = 0;
  for (int i = 0; i < 32; i++) {
    sprite_instr_timer[i] = 0; sprite_palettes[i] = 0; sprite_x_pos[i] = 0; sprite_x_subpos[i] = 0;
    sprite_y_pos[i] = 0; sprite_y_subpos[i] = 0; sprite_disable_flag[i] = 0;
  }
  sprobj_lw = sprite_instr_list_ptrs[0] ? 0 : 32;
}

static void ProcessEnemyTilesets(void) {  // 0xA08D64
  enemy_tile_load_data_write_pos = 0;
  for (int i = 0; i < 4; i++) {
    enemy_def_ptr[i] = 0;
    enemy_gfxdata_tiles_index[i] = 0;
    enemy_gfxdata_vram_ptr[i] = 0;
  }
  uint16 w = 0, next_enemy_tiles_index = 0;
  const EnemyTilesetN *ET = enemy_tileset(room_enemy_tilesets_ptr);
  for (int i = 0; i < ET->n; i++) {
    const EnemyDefN *ED = enemy_def(ET->enemy_def[i]);
    uint16 p = (LO8(ET->vram_dst[i]) + 8) * 16;
    for (int c = 0; c < 16; c++)
      target_palettes[p + c] = ED->palette[c];
    /* enemy_tile_load_data: qué tiles copiar; la Genesis tiene los tiles ya convertidos */
    enemy_tile_load_data_write_pos += 7;
    enemy_gfxdata_tiles_index[w] = next_enemy_tiles_index;
    enemy_def_ptr[w] = ET->enemy_def[i];
    enemy_gfxdata_vram_ptr[w] = ET->vram_dst[i];
    w++;
    next_enemy_tiles_index += ED->tile_data_size >> 5;
  }
}

void LoadEnemies(void) {  // 0xA08A1E
  debug_time_frozen_for_enemies = 0;
  nt_enemy_gfx_drawn_hook = 0;                               // enemy_gfx_drawn_hook = nullsub_170
  { extern uint8 nt_gfx_hook_bank; nt_gfx_hook_bank = 0; }
  enemy_bg2_tilemap_size = 2048;
  boss_id = 0;
  memset(enemy_data, 0, sizeof enemy_data);                  // ClearEnemyDataAndProcessEnemySet
  enemy_hw = 0;
  if (enemy_population(room_enemy_population_ptr)->n)
    ProcessEnemyTilesets();
  enemy_tile_load_data_write_pos = 0;                        // LoadEnemyTileData (los tiles: la Genesis)
  enemy_tile_vram_src = 0;
  flag_disable_projectile_interaction = 0;
  ClearSpriteObjects();
}

static void LoadEnemyGfxIndexes(const EnemyPopEntryN *P, uint16 j) {  // 0xA08BF3
  EnemyData *E = gEnemyData(j);
  EnemySpawnData *ES = gEnemySpawnData(j);
  const EnemyTilesetN *ET = enemy_tileset(room_enemy_tilesets_ptr);
  uint16 f = 0;
  for (int i = 0; i < ET->n; i++) {
    if (P->enemy_ptr == ET->enemy_def[i]) {
      E->palette_index = ES->palette_index = (ET->vram_dst[i] & 0xF) << 9;
      E->vram_tiles_index = ES->vram_tiles_index = f;
      return;
    }
    f += enemy_def(ET->enemy_def[i])->tile_data_size >> 5;
  }
  E->vram_tiles_index = ES->vram_tiles_index = 0;
  E->palette_index = ES->palette_index = 2560;
}

static void RecordEnemySpawnData(uint16 j) {  // 0xA088D0
  EnemyData *v1 = gEnemyData(j);
  EnemySpawnData *v2 = gEnemySpawnData(j);
  v2->id = v1->enemy_ptr;
  v2->x_pos = v1->x_pos;
  v2->y_pos = v1->y_pos;
  v2->init_param = v1->current_instruction;
  v2->properties = v1->properties;
  v2->extra_properties = v1->extra_properties;
  v2->param_1 = v1->parameter_1;
  v2->param_2 = v1->parameter_2;
  uint16 name_ptr = enemy_def(v1->enemy_ptr)->name_ptr;
  for (int i = 0; i < 6; i++) {                 /* nombre (de depuración) en $B4: palabras 0-4 y 6 (así el original) */
    v2->name[i] = name_ptr ? BANKB_W(kBankB4B, name_ptr + 2 * (i == 5 ? 6 : i)) : 0;
  }
}

void InitializeEnemies(void) {  // 0xA08A9E
  memset(enemy_spawn_data, 0, sizeof enemy_spawn_data);     // memset 7E:7000, 0x2800
  memset(enemy_ram7800, 0, sizeof enemy_ram7800);
  num_enemies_in_room = 0;
  num_enemies_killed_in_room = 0;
  flag_process_all_enemies = 0;
  /* el original borra 144 palabras desde eproj_flags (7E:F380-F49F): eproj_flags, eproj_enemy_header_ptr,
     eproj_killed_enemy_index y el origen de la caída de objetos especiales (lo demás de ese tramo no se usa: los dos
     primeros tienen 18 entradas, docs/60) */
  for (int i = 0; i < 18; i++) {
    eproj_flags[i] = 0;
    eproj_enemy_header_ptr[i] = 0;
  }
  special_death_item_drop_x_origin_pos = 0;
  special_death_item_drop_y_origin_pos = 0;
  for (int j = 0; j < 18; j++)
    eproj_killed_enemy_index[j] = -1;
  const EnemyPopulationN *P = enemy_population(room_enemy_population_ptr);
  if (!P->n)
    return;
  uint16 v5 = 0;
  for (int n = 0; n < P->n; n++) {
    const EnemyPopEntryN *EP = &P->e[n];
    if (!viewer_keep_enemy(EP->enemy_ptr))       /* visor de salas: sin enemigos */
      continue;
    LoadEnemyGfxIndexes(EP, v5);
    const EnemyDefN *ED = enemy_def(EP->enemy_ptr);
    EnemyData *E = gEnemyData(v5);
    E->x_width = ED->x_radius;
    E->y_height = ED->y_radius;
    E->health = ED->health;
    E->layer = ED->layer;
    E->bank = ED->bank;
    E->field_2F = ED->hurt_ai_time;
    if (ED->boss_fight_value)
      boss_id = ED->boss_fight_value;
    E->enemy_ptr = EP->enemy_ptr;
    if (enemy_hw < v5 + 64) enemy_hw = v5 + 64;
    E->x_pos = EP->x_pos;
    E->y_pos = EP->y_pos;
    E->current_instruction = EP->init_param;
    E->properties = EP->properties;
    E->extra_properties = EP->extra_properties;
    E->parameter_1 = EP->parameter1;
    E->parameter_2 = EP->parameter2;
    E->frame_counter = 0;
    E->timer = 0;
    E->instruction_timer = 1;
    RecordEnemySpawnData(v5);
    cur_enemy_index = v5;
    CallEnemyAi(ED->bank, ED->ai_init);
    E->spritemap_pointer = 0;
    if (E->properties & 0x2000)
      E->spritemap_pointer = (E->extra_properties & 4) ? 0x804F : 0x804D;   // kSpritemap_Nothing_A4 / Extended
    v5 += 64;
  }
  first_free_enemy_index = v5;
  num_enemies_in_room = v5 >> 6;
  num_enemy_deaths_left_to_clear = P->kill_count;
}

uint16 SpawnEnemy(uint8 db, uint16 k) {  // 0xA09275: población de un solo enemigo en el banco db (16 bytes)
  uint16 varE20 = k;
  uint16 backup = cur_enemy_index;
  int16 v3 = enemy_def(BankW(db, k))->num_parts - 1;
  if (v3 < 0) v3 = 0;
  uint16 varE22 = v3, varE26 = v3;
  uint16 ni = 0;
  for (;;) {
    if (ni >= 2048)
      return 0xffff;
    uint16 v4 = ni;
    int found = 0;
    while (!gEnemyData(v4)->enemy_ptr) {
      if (!varE22) { found = 1; break; }
      --varE22;
      v4 += 64;
      if (v4 >= 2048)
        return 0xffff;
    }
    if (found) break;
    ni += 64;
  }
  for (;;) {
    EnemyData *E = gEnemyData(ni);
    uint16 ep = BankW(db, varE20);
    int v10;
    for (v10 = 0; v10 < 4 && ep != enemy_def_ptr[v10]; v10++) {}
    if (v10 < 4) {
      E->vram_tiles_index = enemy_gfxdata_tiles_index[v10];
      uint16 vp = enemy_gfxdata_vram_ptr[v10];
      E->palette_index = 2 * (uint16)(vp << 8 | vp >> 8);
    } else {
      E->vram_tiles_index = 0;
      E->palette_index = 0;
    }
    const EnemyDefN *ED = enemy_def(ep);
    E->x_width = ED->x_radius;
    E->y_height = ED->y_radius;
    E->health = ED->health;
    E->layer = ED->layer;
    E->bank = ED->bank;
    E->field_2F = ED->hurt_ai_time;
    E->enemy_ptr = ep;
    if (enemy_hw < ni + 64) enemy_hw = ni + 64;
    E->x_pos = BankW(db, varE20 + 2);
    E->y_pos = BankW(db, varE20 + 4);
    E->current_instruction = BankW(db, varE20 + 6);
    E->properties = BankW(db, varE20 + 8);
    E->extra_properties = BankW(db, varE20 + 10);
    E->parameter_1 = BankW(db, varE20 + 12);
    E->parameter_2 = BankW(db, varE20 + 14);
    E->frame_counter = 0;
    E->timer = 0;
    E->ai_var_A = E->ai_var_B = E->ai_var_C = E->ai_var_D = E->ai_var_E = 0;
    E->ai_preinstr = 0;
    E->instruction_timer = 1;
    RecordEnemySpawnData(ni);
    cur_enemy_index = ni;
    if (sign16(ED->ai_init))
      CallEnemyAi(ED->bank, ED->ai_init);
    if (E->properties & 0x2000)
      E->spritemap_pointer = 0x804D;              // kSpritemap_Nothing_A0
    if (!varE26 || !--varE26) {
      cur_enemy_index = backup;
      return ni;
    }
    ni += 64;
    varE20 += 16;
  }
}

/* tiles de los enemigos a la VRAM, de a 2 KB por cuadro (los sube la Genesis con la sala) y al final InitializeEnemies */
void TransferEnemyTilesToVramAndInit(void) {  // 0xA08CD7
  if (!enemy_tile_vram_src) {
    enemy_tile_vram_src = 0x7000;                             /* ADDR16_OF_RAM(*enemy_spawn_data) */
    enemy_tile_vram_dst = 0x6C00;
  }
  uint16 v0 = enemy_tile_vram_src;
  if (v0 == 0xFFFF)
    return;
  if (v0 == 0xFFFE) {
    InitializeEnemies();
    enemy_tile_vram_src = 0xFFFF;
  } else if (v0 == 0x9800) {
    enemy_tile_vram_src = 0xFFFE;
  } else {                                                    /* la cola de VRAM: la vacía el NMI (la Genesis) */
    enemy_tile_vram_src += 2048;
    enemy_tile_vram_dst += 1024;
  }
}

void LoadAndInitializeEnemies(void) {
  LoadEnemies();
  InitializeEnemies();
}

/* ------------------------------------------------------------------ instrucciones ($A0:C26A) */
uint16 EnemyInstrWord(uint8 bank, uint16 a);   /* palabra de una lista de instrucciones (ceres_door.c) */
const uint16 *CallEnemyInstr(uint8 bank, uint16 f, uint16 k, uint16 *pc);

static void ProcessEnemyInstructions(void) {  // 0xA0C26A
  EnemyData *E = gEnemyData(cur_enemy_index);
  if (E->ai_handler_bits & 4)
    return;
  if (E->instruction_timer-- == 1) {
    uint16 pc = E->current_instruction;
    uint16 w;
    while ((w = EnemyInstrWord(E->bank, pc)) & 0x8000) {
      if (!CallEnemyInstr(E->bank, w, cur_enemy_index, &pc))
        return;
    }
    E->instruction_timer = w;
    E->spritemap_pointer = EnemyInstrWord(E->bank, pc + 2);
    E->current_instruction = pc + 4;
    E->extra_properties |= 0x8000;
  } else {
    E->extra_properties &= ~0x8000;
  }
}

/* ------------------------------------------------------------------ colisiones ($A0:9758) */
static void EprojCollHandler(void) {  // 0xA0A143 (disparos de Samus contra el enemigo)
  EnemyData *E = gEnemyData(cur_enemy_index);
  enemy_processing_stage = 7;
  if (!projectile_counter)
    return;
  if (!E->spritemap_pointer || E->spritemap_pointer == 0x804D || (E->properties & 0x400)
      || E->enemy_ptr == 0xDAFF || E->invincibility_timer)
    return;
  for (int pidx = 0; pidx < 5; pidx++) {
    uint16 j = projectile_type[pidx];
    if (j && (j & 0xF00) != 768 && (j & 0xF00) != 1280 && sign16((j & 0xF00) - 1792)) {
      uint16 x = abs16(projectile_x_pos[pidx] - E->x_pos);
      uint16 y = abs16(projectile_y_pos[pidx] - E->y_pos);
      if (x - projectile_x_radius[pidx] < E->x_width && y - projectile_y_radius[pidx] < E->y_height) {   /* como el decomp: resta en int */
        if ((projectile_type[pidx] & 0xF00) == 512) {
          earthquake_timer = 30;
          earthquake_type = 18;
        }
        if ((E->properties & 0x1000) || !(projectile_type[pidx] & 8))
          projectile_dir[pidx] |= 0x10;
        collision_detection_index = pidx;
        CallEnemyAi(E->bank, enemy_def(E->enemy_ptr)->shot_ai);
        return;
      }
    }
  }
}

static void EnemyBombCollHandler(void) {  // 0xA0A236
  EnemyData *E = gEnemyData(cur_enemy_index);
  enemy_processing_stage = 8;
  if (!bomb_counter || !E->spritemap_pointer || E->invincibility_timer || E->enemy_ptr == 0xDAFF)
    return;
  for (int pidx = 5; pidx < 10; pidx++) {
    if (!projectile_type[pidx] || projectile_variables[pidx] ||
        ((projectile_type[pidx] & 0xF00) != 1280 && !(projectile_type[pidx] & 0x8000)))
      continue;
    if (abs16(projectile_x_pos[pidx] - E->x_pos) - projectile_x_radius[pidx] < E->x_width &&
        abs16(projectile_y_pos[pidx] - E->y_pos) - projectile_y_radius[pidx] < E->y_height) {
      collision_detection_index = pidx;
      projectile_dir[pidx] |= 0x10;
      CallEnemyAi(E->bank, enemy_def(E->enemy_ptr)->shot_ai);
      return;
    }
  }
}

static void EnemySamusCollHandler(void) {  // 0xA0A07A
  EnemyData *E = gEnemyData(cur_enemy_index);
  enemy_processing_stage = 9;
  if (!E->spritemap_pointer)
    return;
  if (samus_contact_damage_index) {
    samus_invincibility_timer = 0;
  } else if (samus_invincibility_timer) {
    if (E->enemy_ptr != 0xDAFF)
      return;
    uint16 some_flag = gEnemySpawnData(cur_enemy_index)->some_flag;
    if (some_flag == 0 || some_flag == 8)
      return;
  }
  const EnemyDefN *ED = enemy_def(E->enemy_ptr);
  if (ED->touch_ai == 0x804C || ED->touch_ai == 0x804B)     // nullsub_170 / nullsub_169
    return;
  if (abs16(samus_x_pos - E->x_pos) - samus_x_radius < E->x_width &&
      abs16(samus_y_pos - E->y_pos) - samus_y_radius < E->y_height) {
    if (E->enemy_ptr == 0xDAFF || !E->frozen_timer)
      CallEnemyAi(E->bank, ED->touch_ai);
  }
}

/* --- enemigos de varias cajas (spritemap extendido: cada pieza con su lista de cajas, $A0:9A5A-9E99).
   Spritemap extendido en el banco del enemigo: n, y n entradas {x, y, spritemap, cajas}; cajas: m, y m entradas
   {izq, arriba, der, abajo, función al tocar, función al recibir un disparo}. */

void NormalEnemyTouchAiSkipDeathAnim(void) {  // 0xA0A4A1
  EnemyData *E = gEnemyData(cur_enemy_index);
  const EnemyDefN *ED = enemy_def(E->enemy_ptr);
  if (samus_contact_damage_index == 0) {
    Samus_DealDamage(SuitDamageDivision(ED->damage));
    samus_invincibility_timer = 96;
    samus_knockback_timer = 5;
    knockback_x_dir = (int16)(samus_x_pos - E->x_pos) >= 0;
    return;
  }
  /* Samus daña al enemigo al tocarlo: Speed Booster (1), Shinespark (2), Screw Attack (3), pseudo Screw (4). La
     columna de la tabla de vulnerabilidad ($B4) es el índice + 15 (el pseudo Screw, + 16) */
  uint16 r20 = samus_contact_damage_index + 15, r22;
  if (samus_contact_damage_index == 1) {
    r22 = 500;
  } else if (samus_contact_damage_index == 2) {
    r22 = 300;
  } else if (samus_contact_damage_index == 3) {
    r22 = 2000;
  } else {
    ++r20;
    if (samus_contact_damage_index == 4)
      CallSomeSamusCode(4);
    r22 = 200;
  }
  const uint8 *vp = &kBankB4B[(uint16)((ED->vulnerability_ptr ? ED->vulnerability_ptr : 0xEC1C) + r20 - 0x8000)];
  last_enemy_power = (uint16)(vp[0] | vp[1] << 8);
  uint16 m = last_enemy_power & 0x7F;
  if (m) {
    uint16 dmg = (uint16)((r22 >> 1) * m);
    if (dmg) {
      E->flash_timer = ED->hurt_ai_time ? ED->hurt_ai_time : 4;
      E->ai_handler_bits |= 2;                      /* kEnemyAiBits_Hurt */
      samus_invincibility_timer = 0;
      samus_knockback_timer = 0;
      E->health = (int16)(E->health - dmg) < 0 ? 0 : (uint16)(E->health - dmg);
      QueueSfx2_Max1(0xB);
    }
  }
}

/* caja que envuelve todas las cajas de golpe de un spritemap extendido (relativa a la posición del enemigo), para
   descartar enseguida a Samus o a un disparo que no la toca: si tocara una caja, tocaría la envolvente (con las
   coordenadas de las salas no hay desbordes de 16 bits), así que el resultado es el mismo. Caché de las últimas 8
   (banco, spritemap); 0 si el spritemap no tiene piezas (el original con n = 0 hace otra cosa: sin atajo) */
static struct { uint32 key; int16 l, r, t, b; } hb_box[8];
static uint8 hb_rr;
static const int16 *HitboxBounds(const EnemyData *E, const uint8 *bb_) {
  uint32 key = (uint32)E->bank << 16 | E->spritemap_pointer;
  for (uint16 i = 0; i < 8; i++)
    if (hb_box[i].key == key) return &hb_box[i].l;
  uint16 n = (uint8)RW(E->spritemap_pointer);
  if (!n) return 0;
  int16 l = 0x7FFF, r = -0x8000, t = 0x7FFF, b = -0x8000;
  for (uint16 ep = E->spritemap_pointer + 2; n; n--, ep += 8) {
    int16 ox = (int16)RW(ep), oy = (int16)RW(ep + 2);
    uint16 hp = RW(ep + 6), m = RW(hp);
    for (uint16 hb = hp + 2; m; m--, hb += 12) {
      int16 v;
      if ((v = ox + (int16)RW(hb)) < l) l = v;
      if ((v = ox + (int16)RW(hb + 4)) > r) r = v;
      if ((v = oy + (int16)RW(hb + 2)) < t) t = v;
      if ((v = oy + (int16)RW(hb + 6)) > b) b = v;
    }
  }
  uint8 i = hb_rr++ & 7;
  hb_box[i].key = key; hb_box[i].l = l; hb_box[i].r = r; hb_box[i].t = t; hb_box[i].b = b;
  return &hb_box[i].l;
}

static void EnemySamusCollHandler_Multibox(void) {  // 0xA09A5A
  EnemyData *E = gEnemyData(cur_enemy_index);
  enemy_processing_stage = 6;
  if (!E->spritemap_pointer)
    return;
  uint16 touch_ai = enemy_def(E->enemy_ptr)->touch_ai;
  if (touch_ai == 0x804C || touch_ai == 0x804B)
    return;
  if (samus_contact_damage_index)
    samus_invincibility_timer = 0;
  else if (samus_invincibility_timer)
    return;
  if (!sign16(E->spritemap_pointer))
    return;
  uint16 sr = samus_x_radius + samus_x_pos, sl = samus_x_pos - samus_x_radius;
  uint16 sb = samus_y_radius + samus_y_pos, st = samus_y_pos - samus_y_radius;
  const uint8 *bb_ = BankBase(E->bank);   /* (las cajas: sin mirar el banco en cada palabra) */
  const int16 *bx = HitboxBounds(E, bb_);
  if (bx && !((int16)(bx[0] + E->x_pos - sr) < 0 && (int16)(bx[1] + E->x_pos - sl) >= 0 &&
              (int16)(bx[2] + E->y_pos - sb) < 0 && (int16)(bx[3] + E->y_pos - st) >= 0))
    return;                                        /* (no toca la envolvente: ninguna caja) */
  uint16 n = (uint8)RW(E->spritemap_pointer);       /* el original lee un byte */
  uint16 ep = E->spritemap_pointer + 2;
  do {
    uint16 cx = RW(ep) + E->x_pos, cy = RW(ep + 2) + E->y_pos;
    uint16 hp = RW(ep + 6);
    uint16 m = RW(hp);
    for (uint16 hb = hp + 2; m; m--, hb += 12) {
      if ((int16)(RW(hb) + cx - sr) < 0 && (int16)(RW(hb + 4) + cx - sl) >= 0 &&
          (int16)(RW(hb + 2) + cy - sb) < 0 && (int16)(RW(hb + 6) + cy - st) >= 0) {
        CallEnemyAi(E->bank, RW(hb + 8));             // CallHitboxTouch
        return;
      }
    }
    ep += 8;
  } while (--n);
}

static void EprojCollHandler_Multibox(void) {  // 0xA09B7F
  EnemyData *E = gEnemyData(cur_enemy_index);
  enemy_processing_stage = 3;
  if (!projectile_counter || !E->spritemap_pointer || E->spritemap_pointer == 0x804D)
    return;
  uint16 shot_ai = enemy_def(E->enemy_ptr)->shot_ai;
  if (shot_ai == 0x804C || shot_ai == 0x804B)
    return;
  if ((E->properties & 0x400) || E->invincibility_timer || E->enemy_ptr == 0xDAFF)
    return;
  for (int pidx = 0; pidx < 5; pidx++) {
    uint16 v4 = projectile_type[pidx];
    if (!(v4 && (v4 & 0xF00) != 768 && (v4 & 0xF00) != 1280 && sign16((v4 & 0xF00) - 1792)))
      continue;
    const uint8 *bb_ = BankBase(E->bank);   /* (las cajas: sin mirar el banco en cada palabra) */
    const int16 *bx = HitboxBounds(E, bb_);
    if (bx && ((int16)(projectile_x_radius[pidx] + projectile_x_pos[pidx] - (E->x_pos + bx[0])) < 0 ||
               (int16)(projectile_x_pos[pidx] - projectile_x_radius[pidx] - (E->x_pos + bx[1])) >= 0 ||
               (int16)(projectile_y_radius[pidx] + projectile_y_pos[pidx] - (E->y_pos + bx[2])) < 0 ||
               (int16)(projectile_y_pos[pidx] - projectile_y_radius[pidx] - (E->y_pos + bx[3])) >= 0))
      continue;                                    /* (este disparo no toca la envolvente) */
    uint16 n = (uint8)RW(E->spritemap_pointer);    /* aquí el original lee un byte */
    for (uint16 ep = E->spritemap_pointer + 2; n; n--, ep += 8) {
      uint16 cx = RW(ep) + E->x_pos, cy = RW(ep + 2) + E->y_pos;
      uint16 hp = RW(ep + 6);
      uint16 m = RW(hp);
      for (uint16 hb = hp + 2; m; m--, hb += 12) {
        if ((int16)(projectile_x_radius[pidx] + projectile_x_pos[pidx] - (cx + RW(hb))) >= 0 &&
            (int16)(projectile_x_pos[pidx] - projectile_x_radius[pidx] - (cx + RW(hb + 4))) < 0 &&
            (int16)(projectile_y_radius[pidx] + projectile_y_pos[pidx] - (cy + RW(hb + 2))) >= 0 &&
            (int16)(projectile_y_pos[pidx] - projectile_y_radius[pidx] - (cy + RW(hb + 6))) < 0) {
          if ((projectile_type[pidx] & 0xF00) == 512) {
            earthquake_timer = 30;
            earthquake_type = 18;
          }
          if ((E->properties & 0x1000) || !(projectile_type[pidx] & 8))
            projectile_dir[pidx] |= 0x10;
          collision_detection_index = pidx;
          CallEnemyAi(E->bank, RW(hb + 10));          // CallHitboxShot
          return;
        }
      }
    }
  }
}

static void EnemyBombCollHandler_Multibox(void) {  // 0xA09D23
  EnemyData *E = gEnemyData(cur_enemy_index);
  enemy_processing_stage = 4;
  if (!E->spritemap_pointer || (E->properties & 0x400) || E->invincibility_timer)
    return;
  uint16 shot_ai = enemy_def(E->enemy_ptr)->shot_ai;
  if (shot_ai == 0x804C || shot_ai == 0x804B || !bomb_counter)
    return;
  for (int pidx = 5; pidx != 10; pidx++) {
    if (!projectile_x_pos[pidx])
      continue;
    uint16 v4 = projectile_type[pidx];
    if (!(v4 && (v4 & 0xF00) == 1280 && !projectile_variables[pidx]))
      continue;
    if (!sign16(E->spritemap_pointer))
      nt_unimpl("EnemyBombCollHandler_Multibox (Unreachable)");
    const uint8 *bb_ = BankBase(E->bank);   /* (las cajas: sin mirar el banco en cada palabra) */
    uint16 n = RW(E->spritemap_pointer);          /* aquí el original lee una palabra (GET_WORD) */
    for (uint16 ep = E->spritemap_pointer + 2; n; n--, ep += 8) {
      uint16 cx = RW(ep) + E->x_pos, cy = RW(ep + 2) + E->y_pos;
      uint16 hp = RW(ep + 6);
      uint16 m = RW(hp);
      for (uint16 hb = hp + 2; m; m--, hb += 12) {
        if ((int16)(projectile_x_radius[pidx] + projectile_x_pos[pidx] - (cx + RW(hb))) >= 0 &&
            (int16)(projectile_x_pos[pidx] - projectile_x_radius[pidx] - (cx + RW(hb + 4))) < 0 &&
            (int16)(projectile_y_radius[pidx] + projectile_y_pos[pidx] - (cy + RW(hb + 2))) >= 0 &&
            (int16)(projectile_y_pos[pidx] - projectile_y_radius[pidx] - (cy + RW(hb + 6))) < 0) {
          projectile_dir[pidx] |= 0x10;
          collision_detection_index = pidx;
          CallEnemyAi(E->bank, RW(hb + 10));         // CallHitboxShot
          return;
        }
      }
    }
  }
}

static inline __attribute__((always_inline)) void EnemyCollisionHandler(void) {  // 0xA09758 (una sola llamada)
  if (gEnemyData(cur_enemy_index)->extra_properties & 4) {
    EprojCollHandler_Multibox();
    EnemyBombCollHandler_Multibox();
    EnemySamusCollHandler_Multibox();
    return;
  }
  EprojCollHandler();
  EnemyBombCollHandler();
  EnemySamusCollHandler();
}

void SamusProjectileInteractionHandler(void) {  // 0xA09785 (los disparos contra Samus: bombas que la empujan)
  enemy_processing_stage = 10;
  if (flag_disable_projectile_interaction)
    return;
  int num_colls_to_check = 5;
  if (bomb_counter)
    num_colls_to_check = 10;
  else if (!projectile_counter)
    return;
  if (projectile_invincibility_timer || samus_contact_damage_index)
    return;
  for (int pidx = 0; pidx != num_colls_to_check; pidx++) {
    collision_detection_index = pidx;
    if (!projectile_damage[pidx] || sign16(projectile_type[pidx]) || !sign16((projectile_type[pidx] & 0xF00) - 1792))
      continue;
    if (projectile_dir[pidx] & 0x10)
      continue;
    if (abs16(projectile_x_pos[pidx] - samus_x_pos) - projectile_x_radius[pidx] < samus_x_radius &&
        abs16(projectile_y_pos[pidx] - samus_y_pos) - projectile_y_radius[pidx] < samus_y_radius) {
      if ((projectile_type[pidx] & 0xFF00) != 768 && (projectile_type[pidx] & 0xFF00) != 1280) {
        nt_unimpl("SamusProjectileInteractionHandler (otro proyectil contra Samus: assert(0) en el decomp)");
        return;
      }
      if (projectile_variables[pidx] == 8) {
        bomb_jump_dir = (samus_x_pos == projectile_x_pos[pidx]) ? 2 :
            (int16)(samus_x_pos - projectile_x_pos[pidx]) < 0 ? 1 : 3;
      }
    }
  }
}

/* ------------------------------------------------------------------ cuadro de los enemigos ($A0:8FD4) */
static inline uint16 EnemyWithNormalSpritesIsOffScreen(const EnemyData *E) {  // 0xA0ADE7
  return (int16)(E->x_width + E->x_pos - layer1_x_pos) < 0 || (int16)(E->x_width + layer1_x_pos + 256 - E->x_pos) < 0 ||
         (int16)(E->y_pos + 8 - layer1_y_pos) < 0 || (int16)(layer1_y_pos + 248 - E->y_pos) < 0;
}

static inline void DrawOneEnemy(const EnemyData *E, uint16 ci) {  // 0xA09423
  uint16 l = E->layer & 7;
  enemy_drawing_queue[(uint16)(enemy_drawing_queue_sizes[l] + kEnemyLayerToQueuePtr[l] - kEnemyLayerToQueue_0) >> 1] = ci;
  enemy_drawing_queue_sizes[l] += 2;
}

/* ------------------------------------------------------------------ objetos de sprite ($B4:BC26) */
static inline uint16 B4W(uint16 a) { return kBankB4_Sprite[(uint16)(a - kBankB4_Sprite_LO)]; }
/* explosiones y polvo sueltos: una lista de instrucciones (temporizador, spritemap) por objeto.
   En la Genesis los recorridos de los 32 objetos se saltan mientras no haya ninguno (casi siempre): sprite_objs_live
   se pone al crear uno y se baja cuando el recorrido no encuentra ninguno. En el PC no (la comprobación copia la RAM
   del SNES en las cargas de sala). */
#ifdef NT_SSF2
static uint8 sprite_objs_live = 1;
#define SPRITE_OBJS_LIVE(v) (sprite_objs_live = (v))
#define SPRITE_OBJS_NONE() (!sprite_objs_live)
#else
#define SPRITE_OBJS_LIVE(v) ((void)0)
#define SPRITE_OBJS_NONE() 0
#endif
/* el lugar de objeto de sprite más bajo usado desde que se cargó la sala (docs/60): CreateSpriteAtPos busca libre
   desde el 31 hacia abajo, así que los vivos están arriba y los recorridos paran aquí. Lo bajan CreateSpriteAtPos y
   los Metroid (sprobj_note); ClearSpriteObjects lo sube (salvo que el lugar 0 quede vivo: el original no lo borra).
   Empieza en 0 (todos: un estado cargado de afuera). */
uint8 sprobj_lw = 0;
void sprobj_note(uint16 i) { if (i < sprobj_lw) sprobj_lw = (uint8)i; }
uint16 CreateSpriteAtPos(uint16 x, uint16 y, uint16 ilist, uint16 pal) {  // 0xB4BC26
  SPRITE_OBJS_LIVE(1);
  int i = 31;
  while (sprite_instr_list_ptrs[i])
    if (--i < 0)
      return 0xFFFF;
  if (i < sprobj_lw) sprobj_lw = (uint8)i;
  sprite_x_subpos[i] = 0;
  sprite_y_subpos[i] = 0;
  sprite_disable_flag[i] = 0;
  sprite_x_pos[i] = x;
  sprite_y_pos[i] = y;
  sprite_palettes[i] = pal;
  uint16 l = B4W(0xBDA8 + 2 * ilist);
  sprite_instr_list_ptrs[i] = l;
  sprite_instr_timer[i] = B4W(l);
  return 2 * i;
}

static void SpriteObjectInstr(int i, uint16 f) {
  switch (f) {
  case 0xBCF0:                                    // SpriteObject_Instr_RepeatLast
    sprite_instr_list_ptrs[i] -= 4;
    sprite_instr_timer[i] = 0x7FFF;
    break;
  case 0xBD07: sprite_instr_list_ptrs[i] = 0; break;   // SpriteObject_Instr_Terminate
  case 0xBD12: {                                  // SpriteObject_Instr_Goto
    uint16 l = B4W(sprite_instr_list_ptrs[i] + 2);
    sprite_instr_list_ptrs[i] = l;
    sprite_instr_timer[i] = B4W(l);
    break;
  }
  default: nt_unimpl_v("SpriteObjectInstr (instrucción desconocida)", f); break;
  }
}

static void HandleSpriteObjects(void) {  // 0xB4BC82
  if (debug_time_frozen_for_enemies | time_is_frozen_flag)
    return;
  if (SPRITE_OBJS_NONE()) {
    sprite_object_index = 0xFFFE;
    return;
  }
  uint8 live = 0;
  const uint16 *pl = &sprite_instr_list_ptrs[31];   /* (la mayoría de los 32 lugares, vacíos: con un puntero) */
  for (int i = 31; i >= sprobj_lw; i--, pl--) {   /* (sprobj_lw: los de abajo, vacíos) */
    if (!*pl)
      continue;
    sprite_object_index = 2 * i;                   /* (solo lo leen las instrucciones de un objeto vivo) */
    live = 1;
    if (sprite_disable_flag[i] & 1)
      continue;
    uint16 t = sprite_instr_timer[i];
    if (!sign16(t)) {
      sprite_instr_timer[i] = t - 1;
      if (t != 1)
        continue;
      uint16 l = sprite_instr_list_ptrs[i] + 4;
      sprite_instr_list_ptrs[i] = l;
      t = B4W(l);
      if (!sign16(t)) {
        sprite_instr_timer[i] = t;
        continue;
      }
    }
    SpriteObjectInstr(i, t);
  }
  sprite_object_index = 0xFFFE;
  if (!live) SPRITE_OBJS_LIVE(0);
}

void DrawSpriteObjSpritemap(uint16 spritemap, uint16 x, uint16 y, uint16 pal, uint16 tiles);   /* capa Genesis */

void DrawSpriteObjects(void) {  // 0xB4BD32
  if (SPRITE_OBJS_NONE())
    return;
  const uint16 *pl = &sprite_instr_list_ptrs[31];
  for (int i = 31; i >= sprobj_lw; i--, pl--) {
    if (!*pl)
      continue;
    uint16 x = sprite_x_pos[i] - layer1_x_pos;
    int16 y = sprite_y_pos[i] - layer1_y_pos;
    if ((int16)(x + 16) >= 0 && sign16(x - 272) && y >= 0 && sign16(y - 272))
      DrawSpriteObjSpritemap(B4W(sprite_instr_list_ptrs[i] + 2), x, y, sprite_palettes[i] & 0xE00,
                             sprite_palettes[i] & 0x1FF);
  }
}

typedef struct { uint16 ptr; uint8 bits, bank; PortFnV fn; } AiSlot;
static AiSlot ai_slot[ENEMY_COUNT];
void EnemyMain(void) {  // 0xA08FD4
  if (first_free_enemy_index) {
    if (enemy_index_to_shake != 0xFFFF) {
      gEnemyData(enemy_index_to_shake)->shake_timer = 64;
      enemy_index_to_shake = -1;
    }
    for (int ai = 0; ; ai++) {
      uint16 v1 = active_enemy_indexes[ai];
      if (v1 == 0xFFFF)
        break;
      cur_enemy_index = v1;
      EnemyData *E = gEnemyData(cur_enemy_index);
      bool skip_ai = false;
      if (!(E->properties & 0x400)) {
        if (E->invincibility_timer) {
          --E->invincibility_timer;
        } else if (!debug_disable_sprite_interact) {
          if (!(debug_time_frozen_for_enemies | time_is_frozen_flag)) {
            EnemyCollisionHandler();
            if (!E->enemy_ptr)
              goto LABEL_32;
          }
          if (E->extra_properties & 1)
            skip_ai = true;
        }
      }
      if (!skip_ai) {
        if (!(debug_time_frozen_for_enemies | time_is_frozen_flag)) {
          int v6 = 0;
          uint16 bits = E->ai_handler_bits;
          if (bits) {
            uint8 c;
            do { ++v6; c = bits & 1; bits >>= 1; } while (!c);
          }
          if (v6 > 4) nt_unimpl("EnemyMain (bit de IA fuera de tabla)");
          /* la IA de este lugar ya resuelta (docs/60: RAM del plan): mismo enemigo y mismo bit -> la misma función;
             si no, la definición y CallEnemyAi, y se guarda si es una traducida (no los casos del switch ni el
             gancho, que se deciden en cada llamada) */
#if __SIZEOF_POINTER__ == 4
          _Static_assert(sizeof(AiSlot) == 8, "AiSlot: 8 bytes");
          AiSlot *S = (AiSlot *)((uint8 *)ai_slot + ((v1 >> 3) & 0x1F8));   /* (la caché: cualquier lugar fijo sirve) */
#else
          AiSlot *S = &ai_slot[(v1 >> 6) & 0x3F];  /* (el PC: punteros de 8 bytes; el mismo lugar) */
#endif
          if (S->fn && S->ptr == E->enemy_ptr && S->bits == v6 && S->bank == E->bank) {
            if (S->fn != port_nop_v) S->fn();
          } else {
            uint8 bank = E->bank;
            uint16 ptr = E->enemy_ptr, f = enemy_def(ptr)->ai_bits[v6 > 4 ? 0 : v6];
            CallEnemyAi(bank, f);
            uint32 ea = (uint32)bank << 16 | f;
            uint16 h = (f ^ (f >> 4) ^ bank) & 14;
            S->fn = 0;
            if (!(f >= 0x8000 && f <= 0x801E) && cea[h] == ea) {
              S->fn = cfn[h]; S->ptr = ptr; S->bits = (uint8)v6; S->bank = bank;
            }
          }
          ++E->frame_counter;
          if (E->properties & 0x2000) {
            enemy_processing_stage = 2;
            ProcessEnemyInstructions();
          }
        } else if (enemy_def(E->enemy_ptr)->ai_bits[4]) {
          nt_unimpl("EnemyMain (IA con el tiempo congelado)");
        }
      }
      if ((E->extra_properties & 1) && (E->flash_timer == 1 || E->frozen_timer == 1))
        nt_unimpl("EnemyDeathAnimation");
      {
        uint16 ci = cur_enemy_index;                     /* (el original la vuelve a leer aquí: una vez) */
        EnemyData *Ec = gEnemyData(ci);
        if (((E->extra_properties & 4) || !EnemyWithNormalSpritesIsOffScreen(Ec)) && !(E->properties & 0x300))
          DrawOneEnemy(Ec, ci);
      }
LABEL_32:
      if (E->flash_timer && !(debug_time_frozen_for_enemies | time_is_frozen_flag)) {
        if (sign16(--E->flash_timer - 8))
          E->ai_handler_bits &= ~2;
      }
    }
  }
  HandleSpriteObjects();
  random_enemy_counter++;
  for (int i = 0; i < 4; i++)
    enemy_index_colliding_dirs[i] = -1;
}

/* ------------------------------------------------------------------ dibujo ($A0:944A) */
void DrawEnemySpritemap(uint8 bank, uint16 spritemap, uint16 x, uint16 y, uint16 palette, uint16 tiles); /* capa Genesis */
uint8 DrawEnemyExtSpritemap(uint8 bank, uint16 spritemap, uint16 x, uint16 y, uint16 palette, uint16 tiles);

static void WriteEnemyOams(void) {  // 0xA0944A
  EnemyData *E = gEnemyData(cur_enemy_index);
  EnemySpawnData *ES = gEnemySpawnData(cur_enemy_index);
  uint16 x2 = ES->xpos2 + E->x_pos - layer1_x_pos;
  uint16 y2 = ES->ypos2 + E->y_pos - layer1_y_pos;
  if (E->shake_timer) {
    x2 += (E->frame_counter & 2) ? -1 : 1;
    E->shake_timer--;
  }
  uint16 palette_index;
  if (E->flash_timer && (random_enemy_counter & 2))
    palette_index = 0;
  else if (E->frozen_timer && (E->frozen_timer >= 0x5A || (E->frozen_timer & 2)))
    palette_index = 3072;
  else
    palette_index = E->palette_index;
  if (E->extra_properties & 4) {
    /* capa de la Genesis: si tiene el spritemap extendido entero ya preparado (Ridley), lo dibuja de una vez */
    uint8 whole = DrawEnemyExtSpritemap(E->bank, E->spritemap_pointer, x2, y2, palette_index, E->vram_tiles_index);
    if (whole && !(E->extra_properties & 0x8000))   /* (dibujado entero; con 0x8000 quedan los trozos del BG2) */
      return;
    const uint8 *bb_ = BankBase(E->bank);
    uint16 n = (uint8)RW(E->spritemap_pointer);       /* el original lee un byte */
    uint16 ep = E->spritemap_pointer + 2;
    /* las piezas son de 8 bytes: si la primera cae en una dirección par de la copia del banco, todas; entonces cada
       palabra del SNES es una lectura de palabra y un giro de bytes (en vez de dos lecturas de byte; docs/44) */
    const uint8 *q = bb_ + (uint16)(ep - 0x8000);
    if (!((uintptr_t)q & 1)) {
      do {
        uint16 sm = nt_le16_al(q + 4);
        uint16 x = x2 + nt_le16_al(q), y = y2 + nt_le16_al(q + 2);
        if (RW(sm) == 0xFFFE) {
          if (E->extra_properties & 0x8000)
            ProcessExtendedTilemap(E->bank, sm);
        } else if (!whole && !((x + 128) & 0xFE00) && !((y + 128) & 0xFE00)) {
          DrawEnemySpritemap(E->bank, sm, x, y, palette_index, E->vram_tiles_index);
        }
        q += 8;
      } while (--n);
      return;
    }
#ifdef NT_SSF2
    {  /* (impar: las palabras en q - 1, q + 1, q + 3, q + 5 tienen los 6 bytes; cada valor, el byte bajo de una con el
          alto de la siguiente: cuatro lecturas de palabra por pieza) */
      const uint16 *w = (const uint16 *)(q - 1);
      do {
        uint16 A = w[0], B = w[1], C = w[2], D = w[3];
        uint16 sm = (uint16)((C & 0xFF) | (D & 0xFF00));
        uint16 x = x2 + (uint16)((A & 0xFF) | (B & 0xFF00)), y = y2 + (uint16)((B & 0xFF) | (C & 0xFF00));
        if (RW(sm) == 0xFFFE) {
          if (E->extra_properties & 0x8000)
            ProcessExtendedTilemap(E->bank, sm);
        } else if (!whole && !((x + 128) & 0xFE00) && !((y + 128) & 0xFE00)) {
          DrawEnemySpritemap(E->bank, sm, x, y, palette_index, E->vram_tiles_index);
        }
        w += 4;
      } while (--n);
      return;
    }
#endif
    do {
      uint16 sm = RW(ep + 4);
      uint16 x = x2 + RW(ep), y = y2 + RW(ep + 2);
      if (RW(sm) == 0xFFFE) {
        if (E->extra_properties & 0x8000)
          ProcessExtendedTilemap(E->bank, sm);
      } else if (!whole && !((x + 128) & 0xFE00) && !((y + 128) & 0xFE00)) {
        DrawEnemySpritemap(E->bank, sm, x, y, palette_index, E->vram_tiles_index);
      }
      ep += 8;
    } while (--n);
  } else {
    enemy_processing_stage = 1;
    DrawEnemySpritemap(E->bank, E->spritemap_pointer, x2, y2, palette_index, E->vram_tiles_index);
  }
}

void DrawEnemyQueue(uint16 phase) {   /* la parte de DrawSamusEnemiesAndProjectiles ($A0:884D) de cada capa */
  uint16 n = enemy_drawing_queue_sizes[phase];
  if (!n)
    return;
  uint16 base = (uint16)(kEnemyLayerToQueuePtr[phase] - kEnemyLayerToQueue_0) >> 1;
  enemy_drawing_queue_sizes[phase] = 0;
  for (uint16 v1 = 0; v1 != n; v1 += 2) {
    cur_enemy_index = enemy_drawing_queue[base + (v1 >> 1)];
    enemy_drawing_queue[base + (v1 >> 1)] = 0;
    WriteEnemyOams();
  }
}

/* ------------------------------------------------------------------ proyectiles enemigos contra Samus y sus disparos */
static void HandleEprojCollWithSamus(uint16 k) {  // 0xA09923
  samus_invincibility_timer = 96;
  samus_knockback_timer = 5;
  int v3 = k >> 1;
  uint16 v1 = B86W(eproj_id[v3] + 10);            /* EprojDef.hit_instruction_list */
  if (v1) {
    eproj_instr_list_ptr[v3] = v1;
    eproj_instr_timers[v3] = 1;
  }
  if (!(eproj_properties[v3] & 0x4000))
    eproj_id[v3] = 0;
  Samus_DealDamage(SuitDamageDivision(eproj_properties[v3] & 0xFFF));
  knockback_x_dir = (int16)(samus_x_pos - eproj_x_pos[v3]) >= 0;
}

void EprojSamusCollDetect(void) {  // 0xA09894
  enemy_processing_stage = 11;
  if (samus_invincibility_timer || samus_contact_damage_index)
    return;
  for (int i = 17; i >= 0; i--) {
    if (eproj_id[i] && !(eproj_properties[i] & 0x2000) && eproj_radius[i]) {
      if (abs16(samus_x_pos - eproj_x_pos[i]) - samus_x_radius < LO8(eproj_radius[i]) &&
          abs16(samus_y_pos - eproj_y_pos[i]) - samus_y_radius < HI8(eproj_radius[i])) {
        collision_detection_index = i * 2;
        HandleEprojCollWithSamus(i * 2);
      }
    }
  }
}

uint16 CreateSpriteAtPos(uint16 x, uint16 y, uint16 ilist, uint16 pal);
void QueueSfx1_Max6(uint16 a);
static void HandleEprojCollWithProj(uint16 k, uint16 j) {  // 0xA099F9
  int i = j >> 1;
  if ((projectile_type[i] & 8) == 0)
    projectile_dir[i] |= 0x10;
  if (eproj_flags[k >> 1] == 1) {
    /* el SNES lee la posición del disparo con el índice del proyectil enemigo (LDX k; LDA $0B64,X): con los índices
       altos (el cuerpo de Botwoon) se sale del arreglo de 10 y lee la RAM de después; aquí, por la dirección del SNES */
    uint16 nt_ram_w(uint16 a);
    CreateSpriteAtPos(nt_ram_w((uint16)(0x0B64 + k)), nt_ram_w((uint16)(0x0B78 + k)), 6, 0);
    QueueSfx1_Max6(0x3D);
  } else {
    int j2 = k >> 1;
    eproj_G[j2] = projectile_type[i];
    eproj_instr_list_ptr[j2] = B86W(eproj_id[j2] + 12);   /* EprojDef.shot_instruction_list */
    eproj_instr_timers[j2] = 1;
    eproj_pre_instr[j2] = FUNC16(EprojPreInstr_nullsub_83);
    eproj_properties[j2] &= 0xFFF;
  }
}

void EprojProjCollDet(void) {  // 0xA0996C
  enemy_processing_stage = 12;
  if (!projectile_counter)
    return;
  for (int i = 17; i >= 0; i--) {
    if (!eproj_id[i] || !(eproj_properties[i] & 0x8000))
      continue;
    for (int j = 0; j < 5; j++) {
      if (eproj_flags[i] == 2)
        break;
      uint16 v4 = projectile_type[j];
      if (v4 && (v4 & 0xF00) != 768 && (v4 & 0xF00) != 1280 && sign16((v4 & 0xF00) - 1792)) {
        if ((eproj_x_pos[i] & 0xFFE0) == (projectile_x_pos[j] & 0xFFE0) &&
            (eproj_y_pos[i] & 0xFFE0) == (projectile_y_pos[j] & 0xFFE0))
          HandleEprojCollWithProj(i * 2, j * 2);
      }
    }
  }
}

void ProcessEnemyPowerBombInteraction(void) {  // 0xA0A306
  enemy_processing_stage = 5;
  uint16 rx = HI8(power_bomb_explosion_radius);
  uint16 ry = (rx + (rx >> 1) + (rx & 1)) >> 1;   /* $A0:A31A: el acarreo del LSR entra en el ADC */
  if (!rx) return;
  for (int i = 0x7c0; i >= 0; i -= 0x40) {
    EnemyData *E = gEnemyData(i);
    if (E->invincibility_timer || !E->enemy_ptr || E->enemy_ptr == 0xDAFF)
      continue;
    const EnemyDefN *ED = enemy_def(E->enemy_ptr);
    if ((kBankB4B[(uint16)((ED->vulnerability_ptr ? ED->vulnerability_ptr : 0xEC1C) + 15 - 0x8000)] & 0x7F) == 0)   /* ->power_bomb ($B4) */
      continue;
    if (abs16(power_bomb_explosion_x_pos - E->x_pos) < rx && abs16(power_bomb_explosion_y_pos - E->y_pos) < ry) {
      cur_enemy_index = i;
      CallEnemyAi(E->bank, ED->powerbomb_reaction ? ED->powerbomb_reaction : 0x8037);   // Enemy_NormalPowerBombAI_XX
      /* el SNES relee $12, que la muerte del enemigo pisa (EnemyDeathAnimation/RinkasDeathAnimation, $A0:A3AF: el
         bit $4000 de las propiedades; el enemigo queda en 0 o en $DAFF): uno por cuadro. (Sin variable nueva: la
         RAM está llena) */
      if (!E->enemy_ptr)
        rx = 0;
      else if (E->enemy_ptr == 0xDAFF)
        rx = 0x4000;
      E->properties |= 0x800;
    }
  }
}
