/* MegaMetroid — capa de la Genesis del motor nativo (docs/32): lo que el SNES hacía en el NMI y en la PPU.
 *
 * Funciones de dibujo del motor -> lista de sprites de la Genesis (registros ya armados en el PC).
 * Fin de cuadro -> CRAM (64 colores tomados de palette_buffer con kCram555), celdas del HUD (kHudLut), tiles
 * de Samus (bloques ya intercalados), scroll de los planos. md_vblank() lo escribe en el VDP.
 * Sin SGDK aquí: acceso directo al VDP (md_vdp.h). */
#include "samus.h"
#include "game.h"
#include "enemies.h"
#include "room.h"
#include "viewer.h"
#include "md.h"
#include "md_vdp.h"
#ifdef MD_DKCOUNT
volatile uint16 md_dk_calls[16];
#endif
#ifdef MD_STATESUM
#include "init_state.h"
/* prueba: suma del estado del motor (las variables del estado inicial, en orden) en cada cuadro, para comparar con
   el mismo motor en el PC (host/simsum): así se comprueba el código propio de la Genesis */
volatile uint16_t md_state_log[256];
void md_state_sum(void) {
  extern volatile uint16 md_frame_count;
  uint16 k = (uint16)(md_frame_count - MD_STATESUM);
  if (k >= 256) return;
  uint16 s = 0;
  for (const InitEnt *e = kInitState; e->ptr; e++) {
    if (e->ptr == (void *)palette_buffer) continue;   /* fundidos: la Genesis solo funde los colores que se ven */
    const uint8 *p = (const uint8 *)e->ptr;
    for (uint16 i = 0; i < e->size; i++) s = (uint16)((s << 1) | (s >> 15)) ^ p[i];
  }
  md_state_log[k] = s;
}
#endif
#ifdef MD_BUSYLOG
/* medición: líneas de cada cuadro del motor (md_main.c). La RAM es justa: van en el texto de las cinemáticas, que
   no se usa en Zebes (desde el byte 1600 está el búfer del haz, md_cone.c) */
extern uint16 cinematic_text_tilemap[];
volatile uint8_t *const md_busy_log = (volatile uint8_t *)cinematic_text_tilemap;
volatile uint8_t *const md_post_log = (volatile uint8_t *)cinematic_text_tilemap + 304;
#endif
#include "md_data.h"
#include "md_zebes.h"
#include "md_getaway.h"
#include "md_m7.h"
#include "md_cine.h"                     /* página del SSF2 de cada bloque de las cinemáticas (mkzebes.py) */
#include "hdmaobj.h"
#include "init_state.h"

volatile uint16_t md_frame_count;
#ifndef MD_LAG_N
#define MD_LAG_N 4096                            /* cuadros del registro de retrasos (la RAM es justa) */
#endif
volatile uint8_t md_lag_log[MD_LAG_N];

volatile uint16_t md_vb_over, md_vb_late, md_vb_overlog[128];   /* MD_LAGLOG: línea del VDP al terminar el cuadro / el vblank */          /* MD_LAGLOG: cuadros de la consola que tomó cada cuadro del motor */
volatile uint16_t md_missing;
volatile uint16_t md_missing_key[4];
volatile uint16_t md_unimpl_count;
const char *volatile md_unimpl_msg;

/* ------------------------------------------------------------------ estado de la capa */
static const MdRoom *g_room;
static uint8 room_pending;                    /* la sala cambió: cargar tiles y planos en el próximo vblank */

#define MAX_SPR 64                            /* H32: 64 sprites */
typedef struct { int16 y; uint16 size_link; uint16 attr; int16 x; } GenSpr;
/* Cuadros en cadena (docs/39): la lógica del cuadro siguiente corre mientras el vblank todavía no mostró el
   anterior. Lo que el motor escribe durante su cuadro (sprites, colas de los ganchos) va a un lado "de la lógica";
   la segunda parte del cuadro (md_post) lo pasa al lado "del vblank" cuando el vblank ya tomó el cuadro anterior. */
/* RAM compartida: la usa uno solo de los modos a la vez (la intro, la capa del modo 7 de las cinemáticas, las salas
   de Zebes); cada uno la vuelve a armar al empezar */
NT_GAMEHI uint16 md_scratch[1440];
static GenSpr spr_bank[2][MAX_SPR];
GenSpr *spr = spr_bank[0], *spr_end = spr_bank[0] + MAX_SPR;   /* la lista que arma la lógica */
static GenSpr *spr_out = spr_bank[1];          /* la que toma el vblank */
static uint16 nspr, nspr_out, nspr_shown;
static uint16 ncone, ncone_out;                /* sprites del haz del ojo (md_cone.c): en los últimos lugares de la tabla */
uint8 md_spr_bank(const GenSpr *p) { return p != spr_bank[0]; }
volatile uint8 md_pub;                         /* 1: hay un cuadro listo que el vblank todavía no tomó */
static uint16 md_pub_frame;
volatile uint16 md_shown_frame;                /* el cuadro del motor que se ve (pruebas: tools/regress) */
static void md_sync(void) { while (md_pub); }  /* (ganchos que cambian lo del vblank: salas, cinemáticas) */

static uint16 cram[64];
static uint8 cine_stage;                        /* 0 juego, 1 Ceres explota, 2 Zebes, 3 menú de fin de juego (docs/35) */
static uint8 cram_dirty;
static uint16 cram_off[64];                   /* desplazamiento en bytes en palette_buffer de cada color (0xFFFF: negro) */
static uint8 cram_rev[256], cram_next[64];    /* índice de palette_buffer -> primer color de la CRAM que sale de él; siguiente */

static uint16 hud_shown[96];
#ifdef MD_HUD_VERIFY
uint8 hud_verify_miss;                          /* (comprobación) cambios del HUD sin marcar (la RAM no da para más) */
#endif
static uint8 hud_dirty_all;                    /* todo el HUD otra vez (sala nueva) */
static uint16 hud_vram[96];                    /* filas ya convertidas a celdas de la Genesis (en md_frame) */
static uint8 hud_rows, hud_black;              /* filas por escribir en el vblank; fila 0 negra por escribir */

static const uint8 *samus_dma_src[2];
static const uint8 *samus_vram_src[2];          /* lo que hay ahora en la VRAM de Samus */
static uint16 samus_vram_n[2];
static uint16 samus_dma_tiles[2];

static uint16 scroll_ax, scroll_ay, scroll_bx, scroll_by;
extern uint8 pz_on;                           /* la pausa (md_pause.c) */
extern uint8 g_lang;                          /* el idioma (src/front/menu.c): el plano A del fin de juego */
extern uint8 pz_dim;                          /* estados 12-18: md_post de la pausa (md_pause.c) */
void md_pause_frame(void);
/* pozo girado en la huida (modo 7 con B != 0): la Genesis no gira; se aproxima con scroll por línea (corrimiento
   horizontal que crece con la altura) y por columnas de 16 píxeles (corrimiento vertical que crece hacia los lados).
   Para giros chicos (en la huida, hasta ~8 grados) es casi lo mismo que girar. */
static uint8 rot_on, rot_shown;
/* pozo de modo 7 (g_room->wall): plano de 64x64; columnas 32-63 la pared, 0-31 el pozo en anillo (fila R del mapa
   del SNES en la fila R & 63). Quedan cargadas las filas ring_top..ring_top+63 alrededor de la cámara. */
#define RING_ABOVE 16
static int16 ring_top;
static int16 ring_q[64];
static uint16 ring_n;
/* la página de los tiles o planos de una sala de kMdRooms: las de Ceres en la 7; las de las cinemáticas y el fin de
   juego donde las puso mkzebes.py (md_cine.h) */
static uint8 room_blob_page(const MdRoom *R, uint8 plane) {   /* (por sala: en páginas distintas pueden tener la
                                                                 misma dirección de la ventana) */
  switch (R->room) {
    case 0xC001: return plane ? CINE_PAGE_kRoomPlaneA_C001 : CINE_PAGE_kRoomTiles_C001;
    case 0xC002: return plane ? CINE_PAGE_kRoomPlaneA_C002 : CINE_PAGE_kRoomTiles_C002;
    case 0xC0FF: return plane ? (g_lang ? CINE_PAGE_kRoomPlaneA_C0FE : CINE_PAGE_kRoomPlaneA_C0FF)
                              : CINE_PAGE_kRoomTiles_C0FF;   /* (C0FE: el plano A en español, mkgameover_es.py) */
  }
  return 7;
}
static void ring_row_write(int16 R) {          /* con el VDP libre (vblank o pantalla apagada) */
  vdp_dma_vram(g_room->planeA + (uint16)(R & 127) * 32, MD_VRAM_PLANE_A + (uint16)(R & 63) * 128, 32);
}
static void ring_follow(void) {                 /* md_frame: filas que entran en la ventana -> cola */
  int16 want = ((int16)scroll_ay >> 3) - RING_ABOVE;
  if (want - ring_top >= 64 || ring_top - want >= 64) {
    ring_top = want; ring_n = 0;
    for (int16 i = 0; i < 64; i++) ring_q[ring_n++] = want + i;
    return;
  }
  while (ring_top < want && ring_n < 64) { ring_q[ring_n++] = ring_top + 64; ring_top++; }
  while (ring_top > want && ring_n < 64) { ring_top--; ring_q[ring_n++] = ring_top; }
}
static uint16 rot_h[224 * 2];                  /* tabla de scroll horizontal: plano A y B por línea */
/* la tabla de Draygon casi no cambia entre cuadros (docs/44). rot_hf: RH_DG rot_h tiene una de Draygon (otro que
   escriba rot_h lo borra), RH_DIRTY cambió desde la última subida, RH_SHOWN la del VDP es la de Draygon (el vblank no
   la sube si no cambió). (La RAM de la partida está justa: un byte y la tabla misma como clave) */
#define RH_DG 1
#define RH_DIRTY 2
#define RH_SHOWN 4
#define RH_SEG 8                                 /* (la de rot_h tiene el tramo con el BG2) */
static uint8 rot_hf;
#define rot_h_dg_clear() (rot_hf &= ~RH_DG)
static uint16 rot_v[16 * 2];                   /* scroll vertical por columna de 16 píxeles: A y B */
/* brillo (INIDISP del SNES) al final de la huida: la Genesis escala los colores */
static uint8 md_bright = 15;
uint8 md_bright_l = 15;                        /* el brillo del cuadro que se arma (md_zebes.c: la línea 3) */
static uint8 md_bright_shown = 15;
static uint16 cram_out[64];
static uint8 cram_out_ok;                       /* cram_out ya tiene los colores de ahora con el brillo de ahora */
static uint16 cram_t[64];                      /* la CRAM con el tinte rojo de la huida (md_tint) */
static uint8 md_tint, cram_t_ok;
static uint8 m7_variant, m7_variant_shown;
static uint8 door_seen;                       /* este cuadro el motor dibujó la puerta que en la Genesis es fondo */
uint8 flash_seen; static uint8 flash_shown;
static uint8 rl_pal_dirty = 1;                  /* la paleta cambió: rehacer la línea de Ridley */         /* este cuadro Ridley se dibujó con la paleta de parpadeo */
static const DynTiles *dyn_q[4], *dyn_ql[4];  /* tiles dinámicos a copiar en el próximo vblank (y los de la lógica) */
static uint8 dyn_n, dyn_nl;

/* ------------------------------------------------------------------ haze de Ceres ($88:DDC7) */
/* En el SNES, un objeto de HDMA suma azul (COLDATA, color math) a toda la imagen por bandas de 8 líneas desde la
 * línea 56: nivel de la banda i = hdma_table_2[i] (0 a 15). La Genesis no tiene color math, y cambiar todos los
 * colores a mitad de pantalla deja puntos en la imagen (escrituras a la CRAM fuera del borrado horizontal). Lo que
 * se reemplaza: el degradado en el color de fondo (todo lo negro de la estación), un color por banda, escrito por
 * la interrupción horizontal cada 8 líneas (líneas 55, 63, ...: la escritura cae en el borrado horizontal). */
enum { HZ_OFF, HZ_FADED_IN };
static uint8 hz_state, hz_red;
static uint8 hz_tab[16];                       /* nivel (0-31) por banda (hdma_table_2) */
/* por búfer: pares (color de fondo, orden "registro 10 = intervalo siguiente") para cada interrupción horizontal;
   solo hay interrupción donde el color cambia (más una al principio, ver hz_build_backdrop) */
static uint16 hz_bd[2][2 * 32];
static uint8 hz_first[2], hz_cnt[2];
static uint8 hz_back;
static const uint16 *volatile hz_bdp;

static uint8 hz_bd_dirty, hz_bd_ready;
/* el motor lleva el objeto de HDMA del haze (src/hdmaobj.c): aquí se lee su tabla (hdma_table_2: un byte por banda,
   nivel en los 5 bits bajos y el color en los altos: 0x80 azul, 0x20 rojo cuando Ridley ya se fue) */
static void md_haze_read(void) {
  uint8 on = 0;
#ifndef MD_NO_HAZE
  for (uint16 k = 0; k < 6; k++) {
    uint16 f = hdma_object_pre_instructions[k];
    if ((hdma_object_channels_bitmask[k] & 0xFF) && (hdma_objects_enable_flag & 0x8000) &&
        (f == FUNC16(HdmaobjPreInstr_HazeColorMathSubscreen_CeresRidleyAlive) ||
         f == FUNC16(HdmaobjPreInstr_HazeColorMathSubscreen_CeresRidleyDead) ||
         f == FUNC16(HdmaobjPreInstr_HazeColorMathSubscreen_FadingIn) ||
         f == FUNC16(HdmaobjPreInstr_HazeColorMathSubscreen_FadedIn) ||
         f == FUNC16(HdmaobjPreInstr_HazeColorMathSubscreen_FadingOut)))
      on = 1;
  }
#endif
  if (cine_stage == 3) { on = 1; hz_red = 0; }  /* el degradado del menú de fin de juego usa la misma interrupción */
  uint8 st = on ? HZ_FADED_IN : HZ_OFF;
  if (st != hz_state) { hz_state = st; hz_bd_dirty = 1; }
  if (!on || cine_stage == 3) return;
  for (uint16 i = 0; i < 16; i++) {
    uint8 b = (uint8)(hdma_table_2[i >> 1] >> ((i & 1) * 8));
    if ((b & 31) != hz_tab[i]) { hz_tab[i] = b & 31; hz_bd_dirty = 1; }
    if (i == 0) {
      uint8 red = (b & 0xE0) == 0x20;
      if (red != hz_red) { hz_red = red; hz_bd_dirty = 1; }
    }
  }
}

/* El color de la banda k (desde la línea 8k+8) se escribe en una interrupción al final de la línea 8k+7, pero solo
 * en las bandas donde cambia (con 3 bits por canal, el degradado tiene pocos escalones). La interrupción i recarga
 * el contador con el registro 10 que hay en ese momento; el manejador i deja en el registro el intervalo de la
 * siguiente. La primera recarga usa el valor puesto en el vblank, que también fija la primera línea: por eso hay
 * una interrupción inicial en la línea D = (F0 - 1) / 2, con el mismo color de arriba. */
static uint16 hz_last_c = 0xFFFF;               /* color de fondo con el que se armó la tabla */
static void hz_build_backdrop(void) {
  uint16 c = palette_buffer[0];
  hz_last_c = c;
  uint16 *d = hz_bd[hz_back];
  uint16 fire[30], col[30], n = 0;
  uint16 prev = kCram555[c & 0x7FFF];
  for (uint16 k = 0; k < 29; k++) {
    int16 band = (int16)k - 6;
    uint16 L = band < 0 ? 0 : hz_tab[band > 15 ? 15 : band] & 31;
    uint16 v;
    if (cine_stage == 3) {                     /* menú de fin de juego: verde y azul sumados abajo (HDMA de $81:92A7) */
      static const uint8 kMenuTeal[29] = { 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 2, 2, 3, 4, 5, 6, 7, 9, 10, 11, 13 };
      uint16 t = kMenuTeal[k], g = ((c >> 5) & 31) + t, b = ((c >> 10) & 31) + t;
      v = (c & 31) | (g > 31 ? 31 : g) << 5 | (b > 31 ? 31 : b) << 10;
    } else if (hz_red) { uint16 r = (c & 31) + L; v = (c & ~31) | (r > 31 ? 31 : r); }
    else { uint16 b = ((c >> 10) & 31) + L; v = (c & 0x03FF) | ((b > 31 ? 31 : b) << 10); }
    v = kCram555[v & 0x7FFF];
    if (v != prev) { fire[n] = 8 * k + 7; col[n] = v; n++; prev = v; }
    /* la línea 3 de la sala debajo del HUD (src3): al final de la línea 31, antes de la primera banda (55) */
    if (k == 3 && g_room && g_room->src3 && !cine_stage) { fire[n] = 31; col[n] = 0xFFFF; n++; }
  }
  if (!n) { hz_cnt[hz_back] = 0; hz_bd_ready = 1; return; }
  uint16 D = (fire[0] - 1) >> 1;
  uint16 i = 0;
  /* interrupción inicial: color de arriba; intervalos: D, F0-D-1 (= D), F1-F0-1, ... */
  d[i++] = kCram555[c & 0x7FFF];
  d[i++] = 0x8A00 | (n > 1 ? fire[1] - fire[0] - 1 : 0xFF);
  for (uint16 j = 0; j < n; j++) {
    d[i++] = col[j];
    d[i++] = 0x8A00 | (j + 2 < n ? fire[j + 2] - fire[j + 1] - 1 : 0xFF);
  }
  hz_first[hz_back] = (uint8)D;
  hz_cnt[hz_back] = (uint8)(n + 1);
  hz_bd_ready = 1;
}

/* interrupción horizontal: el color de fondo de la banda siguiente y el intervalo hasta la próxima */
__asm__(
  "    .text\n"
  "    .global md_hint\n"
  "md_hint:\n"
  "    cmpi.b #0xE0,0xC00008\n"           /* aún en el vblank (interrupción pendiente de antes, al encenderlas): */
  "    bcc.s 1f\n"                         /* nada (si no, se comería la primera banda: docs/54) */
  "    move.l %a0,-(%sp)\n"
  "    movea.l hz_bdp,%a0\n"
  "    cmpi.w #-1,(%a0)\n"                /* 0xFFFF: la línea 3 debajo del HUD (hz_build_backdrop) */
  "    beq.s 2f\n"
  "    move.l #0xC0000000,0xC00004\n"
  "    move.w (%a0)+,0xC00000\n"
  "    move.w (%a0)+,0xC00004\n"
  "    move.l %a0,hz_bdp\n"
  "    movea.l (%sp)+,%a0\n"
  "1:  rte\n"
  "2:  addq.l #2,%a0\n"
  "    move.l %a1,-(%sp)\n"
  "    lea zobj_col,%a1\n"
  "    move.l #0xC0620000,0xC00004\n"
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  "    move.w (%a1)+,0xC00000\n"
  "    movea.l (%sp)+,%a1\n"
  "    move.w (%a0)+,0xC00004\n"
  "    move.l %a0,hz_bdp\n"
  "    movea.l (%sp)+,%a0\n"
  "    rte\n");

/* Zebes: debajo del HUD, los colores 1-15 de la línea 3 pasan a ser los de los enemigos de la sala y el rayo (en el
   vblank vuelven los del HUD). Una sola interrupción por cuadro: se apaga a sí misma. Escritos de a 4 en el borrado
   horizontal de las líneas 32-35 (en la consola, escribir la CRAM con la imagen en curso deja puntos: una raya entre
   el HUD y la sala; ver md_hint_msg) */
__asm__(
  "    .text\n"
  "    .global md_hint_obj\n"
  "md_hint_obj:\n"
  "    cmpi.b #0xE0,0xC00008\n"           /* aún en el vblank (interrupción pendiente de antes): nada */
  "    bcc 1f\n"
  "    cmpi.b #30,0xC00008\n"             /* antes de la línea 30 (la primera es la 31): la que salta al volver a */
  "    bcs 1f\n"                         /* activarlas si el vblank se pasó al HUD; nada (docs/60) */
  "    move.l %a0,-(%sp)\n"
  "    lea zobj_col,%a0\n"
  "    move.l #0xC0620000,0xC00004\n"      /* (de a 4 en el borrado horizontal: MB_HB_WAIT, más abajo) */
  "20: btst #2,0xC00005\n" "    bne 20b\n" "30: btst #2,0xC00005\n" "    beq 30b\n"
  "    move.l (%a0)+,0xC00000\n"
  "    move.l (%a0)+,0xC00000\n"
  "21: btst #2,0xC00005\n" "    bne 21b\n" "31: btst #2,0xC00005\n" "    beq 31b\n"
  "    move.l (%a0)+,0xC00000\n"
  "    move.l (%a0)+,0xC00000\n"
  "22: btst #2,0xC00005\n" "    bne 22b\n" "32: btst #2,0xC00005\n" "    beq 32b\n"
  "    move.l (%a0)+,0xC00000\n"
  "    move.l (%a0)+,0xC00000\n"
  "23: btst #2,0xC00005\n" "    bne 23b\n" "33: btst #2,0xC00005\n" "    beq 33b\n"
  "    move.l (%a0)+,0xC00000\n"
  "    move.w (%a0)+,0xC00000\n"
  "    move.w #0x8004,0xC00004\n"
  "    movea.l (%sp)+,%a0\n"
  "1:  rte\n");
void md_hint_obj(void);
static uint8 zobj_hint;

/* matemática de color del SNES que la Genesis no tiene: un color que se suma (o resta) a todos los de la sala (no al
   HUD, que en el SNES es el BG3): niebla (FX 0xC: el color medio de su BG3, kFogW) y las restas de color fijo
   (LayerBlendFunc_28/2A). La neblina del Bomb Torizo (LayerBlendFunc 0x2C) va por franjas: lq_prepare */
static int8 tint_r, tint_g, tint_b;
uint8 tint_on;                                /* (md_zebes.c lo lee: sin tinte, los colores de los objetos directos) */
/* el color con el tinte: al cambiar el tinte se arman tres tablas de 32 (cada canal sumado y recortado) y cada color
   son tres lecturas y la de kCram555: la bomba de poder cambia el tinte casi en cada cuadro de su explosión (docs/58) */
static uint8 tint_lr[32], tint_lg[32], tint_lb[32];   /* (bytes: la RAM es justa) */
static void tint_tables(void) {
  for (int16 v = 0; v < 32; v++) {
    int16 r = v + tint_r, g = v + tint_g, b = v + tint_b;
    r = r < 0 ? 0 : r > 31 ? 31 : r; g = g < 0 ? 0 : g > 31 ? 31 : g; b = b < 0 ? 0 : b > 31 ? 31 : b;
    tint_lr[v] = (uint8)r; tint_lg[v] = (uint8)g; tint_lb[v] = (uint8)b;
  }
}
/* (cada canal con el tinte y recortado; el color, el de kCram555: con los oscuros no es canal por canal, convert_rooms
   snes_to_genesis cuida el matiz) */
static inline uint16 tint_cram(uint16 c) {
  return kCram555[tint_lr[c & 31] | (uint16)tint_lg[(c >> 5) & 31] << 5 | (uint16)tint_lb[(c >> 10) & 31] << 10];
}
/* el cielo de la superficie (zg->skym, mkzebes.cram_fine_table): sus grises oscuros, que en el SNES van de 8 en 8,
   caen casi todos en el mismo nivel del DAC; kCramFine (página 7) dice cuánto sube o baja cada canal respecto del
   más cercano para que el brillo se parezca sin cambiar el matiz (grises, azulados, verdosos distintos). Después de
   convertir la paleta se rehacen esos lugares (con el tinte: la bruma de la lluvia) */
uint32 md_fine_mask;
extern const uint8 kCramFine[32768];
void map_page_ext(uint8 p);
static uint16 fine_c[32] = { 0xFFFF }, fine_v[32];   /* por lugar: el último color (con el tinte) y su resultado */
static void fine_fix(void) {
  extern uint8 md_cur_page;
  uint32 m = md_fine_mask;
  if (!m || !md_zebes) return;
  uint8 lp = md_cur_page, mapped = 0;
  const uint8 *pbb = (const uint8 *)palette_buffer;
  for (uint16 s = 0; m; s++, m >>= 1) {
    if (!(m & 1)) continue;
    uint16 o = cram_off[s];
    if (o >= 0xFFFE) continue;
    uint16 c = *(const uint16 *)(pbb + o) & 0x7FFF;
    if (tint_on) {
      int16 r = (int16)(c & 31) + tint_r, g = (int16)((c >> 5) & 31) + tint_g, b = (int16)((c >> 10) & 31) + tint_b;
      r = r < 0 ? 0 : r > 31 ? 31 : r; g = g < 0 ? 0 : g > 31 ? 31 : g; b = b < 0 ? 0 : b > 31 ? 31 : b;
      c = (uint16)(r | g << 5 | b << 10);
    }
    uint16 v;
    if (c == fine_c[s]) v = fine_v[s];          /* (lo de siempre: sin la tabla ni cambiar de página) */
    else {
      if (!mapped) { map_page_ext(7); mapped = 1; }
      uint8 d = kCramFine[c];
      v = kCram555[c];
      v = (uint16)(v + (((int16)(d & 3) - 1) << 1) + (((int16)((d >> 2) & 3) - 1) << 5) + (((int16)((d >> 4) & 3) - 1) << 9));
      fine_c[s] = c; fine_v[s] = v;
    }
    if (v != cram[s]) { cram[s] = v; cram_dirty = 1; }
  }
  if (mapped) map_page_ext(lp);
}
/* salas de luciérnagas (FX 0x24): HdmaobjPreInstr_FirefleaBG3XScroll ($88:B0BC, hdmaobj.c) pone en COLDATA la
   oscuridad (sube con cada luciérnaga muerta, Fireflea_Common $A3:8E8D) más el parpadeo, y LayerBlendFunc_C (CGADSUB
   0xA2) la resta solo al BG2 y al fondo: el nivel y los sprites quedan igual. En la Genesis se resta a los lugares de
   la CRAM que usa el BG2 y no el nivel (kZebesDark, mkzebes.py; md_zebes.c los deja en md_fine_mask, que en estas
   salas no tiene cielo): cada cuadro, después de la paleta (que no los escribe: fine_on). No se resta tal cual: el
   fondo azul del SNES (paleta 7, hasta 2.9.23) aquí va en lugares de colores más oscuros (0.1.6, 0.7.8: faltan
   lugares) y con la resta se apagaría antes; se escala, (23 - d) / 23, que deja la misma proporción (con 8, el nivel
   12, se ve; desde 23, los niveles 8 y 10, negro, como allá) */
uint16 md_tint_cram(uint16 c);
static __attribute__((noinline, optimize("Os"))) void ff_dark(void) {
  uint32 m = md_fine_mask;
  if (fx_type != 0x24 || !m) return;
  uint16 d = (uint8)fx_layer_blending_config_c == 0x0C ? reg_COLDATA[0] & 31 : 0;
  uint16 f = d < 23 ? (uint16)((23 - d) << 8) / 23 : 0;
  for (uint16 *cp = cram, *op = cram_off; m; cp++, op++, m >>= 1) {
    if (!(m & 1) || *op >= 0xFFFE) continue;
    uint16 c = *(const uint16 *)((const uint8 *)palette_buffer + *op), x = 0;
    for (uint16 sh = 0; sh < 15; sh += 5) x |= (((c >> sh) & 31) * f >> 8) << sh;
    x = md_tint_cram(x);
    if (*cp != x) { *cp = x; cram_dirty = 1; }
  }
}
uint16 md_tint_cram(uint16 c) { return tint_on ? tint_cram(c) : kCram555[c & 0x7FFF]; }   /* md_zebes.c */

/* líquido de la capa 3 (lava, ácido: docs/59). En el SNES el BG3 va solo en la pantalla principal y la sala en la
   subpantalla, sumados (LayerBlendFunc_18, CGADSUB 0x24): debajo de la superficie el color del líquido se suma a todo.
   Aquí: desde la línea de la superficie, la interrupción horizontal pone una paleta con el color medio del líquido
   sumado (lq_col: las 4 líneas, la 3 con los colores de los objetos); el vblank repone la normal. El color medio sale
   de palette_buffer con los pesos de los píxeles del tilemap del FX ($8A, kFxTypeTilemapPtrs) sobre los tiles del BG3
   ($9A:B200): lava 27/26/25 (46/51/3 %), ácido 3/2/1 (92/5/3 %), así sigue el brillo de su paleta (palfx). */
typedef struct __attribute__((packed)) { const uint16 *col; uint16 n; uint32 cmd; uint16 reg; } LqStep;
static const LqStep *volatile lq_hp;
extern uint16 cinematic_text_tilemap[];
#define LQ_MAXSTEP 10                             /* pasos de la interrupción: el líquido (hasta 5) y la onda de Crocomire */
#define lq_steps ((LqStep *)((uint8 *)cinematic_text_tilemap + 3968))  /* los que lee la interrupción (el vblank copia
                                                                         lq_next; md_hint_lq: la misma dirección) */
/* (la RAM es justa: en cinematic_text_tilemap + 3200, después de lo que usan en estas salas la caché de los jefes,
   md_zebes.c, y crocomire_bg2_scroll_hdma_data; la pausa y la caja de mensaje lo pisan: se rearma cada cuadro) */
#define lq_col ((uint16 *)((uint8 *)cinematic_text_tilemap + 3200))
#define lq_cols ((uint16 *)((uint8 *)cinematic_text_tilemap + 3328))    /* la franja de la superficie */
/* la interrupción horizontal que cambia la línea 3 de los colores del HUD a los de los objetos (registro 10). En la
   consola (el MiSTer, núcleo Nuked-MD: la VDP transistor por transistor) el cambio ya se ve en la parte derecha de la
   línea del registro: con 31, la última línea del HUD salía con los colores de los objetos (su negro es un color de
   la línea 3): una raya de color debajo del HUD en casi todas las salas de Zebes, no en Genesis Plus GX. Con 32, en
   la primera línea del juego (solo los sprites de esa línea). La siguiente, ZH_L0 + 1 líneas después (recarga) */
#define ZH_L0 32
#define ZH_L1 (ZH_L0 + ZH_L0 + 1)
#define LQ_SURF 8                                 /* líneas de la superficie (escribir 64 colores toma ~3) */
#define lq_next ((LqStep *)((uint8 *)cinematic_text_tilemap + 3520))   /* los que arma md_post (LQ_MAXSTEP) */
/* onda de Crocomire (HDMA $A4:943C: el BG2VOFS de cada línea desde crocomire_bg2_scroll_hdma_data): los valores de
   la VSRAM del plano B de sus pasos; [15]: el de arriba (md_vint_top), [14]: 1 si hay onda */
#define lq_wv_next ((uint16 *)((uint8 *)cinematic_text_tilemap + 3456))
#define lq_wv ((uint16 *)((uint8 *)cinematic_text_tilemap + 3488))
static uint8 lq_wn;                               /* pasos de la onda en lq_wv_next (md_post les suma scroll_by) */
static uint8 lq_on;                             /* este cuadro lleva líquido (lq_steps listos) */
static uint8 lq_haze;                           /* lq_on es la neblina del Bomb Torizo */
__asm__(
  "    .text\n"
  "    .global md_hint_lq\n"
  "md_hint_lq:\n"
  "    cmpi.b #0xE0,0xC00008\n"           /* aún en el vblank: nada */
  "    bcc 9f\n"
  "    cmpi.b #30,0xC00008\n"             /* antes de la línea 30 (la primera es la 31): la que salta al volver a */
  "    bcs 9f\n"                         /* activarlas si el vblank se pasó al HUD; nada (docs/60) */
  "    movem.l %d0-%d1/%a0-%a1,-(%sp)\n"
  "    movea.l lq_hp,%a0\n"
  "    cmpi.b #40,0xC00008\n"             /* arriba (la primera del cuadro, línea 31): desde el primer paso */
  "    bcc 3f\n"
  "    lea cinematic_text_tilemap+3968,%a0\n"   /* (lq_steps) */
  "3:  move.l (%a0)+,%a1\n"
  "    move.w (%a0)+,%d0\n"
  "    cmpa.w #0,%a1\n"
  "    beq 1f\n"
  "    move.l (%a0),0xC00004\n"
  "    subq.w #1,%d0\n"
  "    cmpi.w #15,%d0\n"                  /* hasta 16 colores (la línea 3 debajo del HUD): de a 4 en el borrado */
  "    bhi 2f\n"                         /* horizontal (los puntos de la CRAM en la consola, ver md_hint_msg) */
  "6:  moveq #3,%d1\n"
  "7:  btst #2,0xC00005\n"
  "    bne 7b\n"
  "8:  btst #2,0xC00005\n"
  "    beq 8b\n"
  "10: move.w (%a1)+,0xC00000\n"
  "    subq.w #1,%d0\n"
  "    bcs 5f\n"
  "    dbra %d1,10b\n"
  "    bra 6b\n"
  "2:  move.w (%a1)+,0xC00000\n"
  "    dbra %d0,2b\n"
  "    bra 5f\n"
  "1:  cmpi.w #0xFFFF,%d0\n"              /* paso final (sin colores, n 0xFFFF): se queda en él */
  "    bne 5f\n"
  "    move.w 4(%a0),0xC00004\n"
  "    bra 4f\n"
  "5:  addq.l #4,%a0\n"
  "    move.w (%a0)+,0xC00004\n"
  "    move.l %a0,lq_hp\n"
  "4:  movem.l (%sp)+,%d0-%d1/%a0-%a1\n"
  "9:  rte\n");
void md_hint_lq(void);
void zebes_obj_colors_add(int16 ar, int16 ag, int16 ab, uint16 *out);
/* tablas por canal (5 bits sumados y recortados, como tint_tables): cada color, tres lecturas y la de kCram555 */
#define lq_tab ((uint8 *)cinematic_text_tilemap + 3648)       /* 2 x 96: el cuerpo y la superficie */
void zebes_obj_colors_tab(const uint8 *t, uint16 *out);
static inline int16 lq_clip(int16 a) { return a < -128 ? -128 : a > 96 ? 96 : a; }
static void lq_tables(int16 ar, int16 ag, int16 ab, uint8 *t) {   /* (kLqExt: cada canal ya recortado, mkmd.py) */
  const uint8 *r = kLqExt + 128 + lq_clip(ar), *g = kLqExt + 384 + lq_clip(ag), *b = kLqExt + 640 + lq_clip(ab);
  for (uint16 v = 0; v < 32; v++) { t[v] = r[v]; t[32 + v] = g[v]; t[64 + v] = b[v]; }
}
static void lq_palette(const uint8 *t, uint16 *out) {   /* las 64: con el color sumado (tabla t) */
  const uint8 *pbb = (const uint8 *)palette_buffer;
  for (uint16 i = 0; i < 48; i++) {
    uint16 o = cram_off[i];
    if (o == 0xFFFE) { out[i] = cram[i]; continue; }
    uint16 c = o == 0xFFFF ? 0 : *(const uint16 *)(pbb + o);
    out[i] = kCram555[t[c & 31] | (uint16)t[32 + ((c >> 5) & 31)] << 5 | (uint16)t[64 + ((c >> 10) & 31)] << 10];
  }
  out[48] = cram[48];
  zebes_obj_colors_tab(t, out + 49);
}
/* el HDMA de Crocomire derritiéndose (Crocomire_950F $A4:950F: pre-instrucción $A4:943C, tabla indirecta
   {0xFF -> 7E:CAF0, 0xE1 -> 7E:CBEE}: una palabra por línea desde la 0) está activo */
uint8 md_croco_wave(void) {
  if (room_ptr != 0xA98D) return 0;
  for (uint16 i = 0; i < 6; i++)
    if (hdma_object_channels_bitmask[i] && hdma_object_pre_instructions[i] == 0x943C) return 1;
  return 0;
}
static uint8 lq_pal_dirty = 1;                  /* la paleta cambió (md_post) o se pisó el lugar de las tablas */
static uint8 lq_bits[32] __attribute__((aligned(4))), lq_any;                /* índices de palette_buffer que cambiaron (pocos) desde la última vez
                                                   (un bit por índice; lq_any: alguno) */
/* los colores del líquido que salen de los índices marcados (tablas t: el cuerpo, u: la superficie) */
static void lq_partial(const uint8 *t, const uint8 *u, uint16 *col, uint16 *cols) {
  const uint8 *pbb = (const uint8 *)palette_buffer;
  /* (todos los índices: los de los sprites del SNES, 128-255, también salen en lugares de las líneas 0-2 de la Genesis:
     la línea del jefe. Con solo 0-127, el Bomb Torizo bajo la neblina se quedaba con los colores de estatua y sin el
     blanco de Torizo_Hurt al recibir un disparo) */
  /* (de a 4 bytes: casi siempre hay pocos marcados, y en las salas de calor la paleta cambia en cada cuadro) */
  const uint32 *wq = (const uint32 *)lq_bits;
  uint32 spr = 0;
  for (uint16 q = 0; q < 8; q++) {
    uint32 m4 = wq[q];
    if (!m4) continue;
    if (q >= 4) spr |= m4;
    for (uint16 b = q * 4; b < q * 4 + 4; b++) {
      uint8 m = lq_bits[b];
      for (uint16 i = b * 8; m; i++, m >>= 1) {
        if (!(m & 1)) continue;
        for (uint8 sl = cram_rev[i]; sl != 0xFF; sl = cram_next[sl]) {
          if (sl >= 48) continue;
          uint16 c = *(const uint16 *)(pbb + cram_off[sl]);
          col[sl] = kCram555[t[c & 31] | (uint16)t[32 + ((c >> 5) & 31)] << 5 | (uint16)t[64 + ((c >> 10) & 31)] << 10];
          cols[sl] = kCram555[u[c & 31] | (uint16)u[32 + ((c >> 5) & 31)] << 5 | (uint16)u[64 + ((c >> 10) & 31)] << 10];
        }
      }
    }
  }
  if (spr) {                                       /* (índices de los sprites: los colores de los objetos) */
    zebes_obj_colors_tab(t, col + 49);
    zebes_obj_colors_tab(u, cols + 49);
  }
}
static int8 lq_last[3] = { 127, 0, 0 };
static void lq_prepare(void) {
  lq_on = 0;
#ifdef MD_NO_LQ
  return;
#endif
  uint8 water = fx_type == 6 || fx_type == 0x26;  /* (0x26: el agua de la estatua de Tourian, el mismo tilemap) */
  uint8 rain = fx_type == 0xA;                  /* lluvia: su bruma (línea 6 del BG3, como la lava) en toda la imagen */
  /* neblina del Bomb Torizo (SpawnBombTorizoHaze: el COLDATA crece hacia abajo desde la línea MD_TORIZO_HAZE_L1 del
     SNES, mkmd.py): nada arriba y dos franjas con su color medio (la primera en lq_cols, la segunda en lq_col) */
  uint8 haze = !water && !rain && fx_type != 2 && fx_type != 4 && (uint8)fx_layer_blending_config_c == 0x2C;
  if (!md_zebes || cine_stage || md_bright != 15 || (fx_type != 2 && fx_type != 4 && !water && !rain && !haze)) return;
  if (haze) {
    { extern uint8 nt_msgbox_active; if (nt_msgbox_active) { lq_pal_dirty = 1; return; } }   /* (su RAM es de la caja) */
    if (lq_pal_dirty || lq_last[0] != 127 - 1) {
      lq_pal_dirty = 0; lq_last[0] = 127 - 1;   /* (marca: las tablas son las de la neblina) */
      /* la primera franja (líneas 132-161 del SNES, el azul que sube antes) sin color: la neblina solo en el último
         cuarto de la pantalla, sin el escalón entre las dos franjas (pedido: docs/51) */
      lq_tables(0, 0, 0, lq_tab + 96);
      lq_tables(MD_TORIZO_HAZE2_R, MD_TORIZO_HAZE2_G, MD_TORIZO_HAZE2_B, lq_tab);
      lq_palette(lq_tab, lq_col);
      lq_palette(lq_tab + 96, lq_cols);
    } else if (lq_any)
      lq_partial(lq_tab, lq_tab + 96, lq_col, lq_cols);
    if (lq_any) { memset(lq_bits, 0, sizeof lq_bits); lq_any = 0; }
    static const LqStep kEndH = { 0, 0xFFFF, 0, 0x8A1F };
    /* líneas: 31 (los colores de los objetos), 63, y cada franja una línea antes de la suya en la Genesis (la imagen
       va 2 líneas más abajo que en el SNES; los colores tardan unas líneas en escribirse) */
    static const int16 kHzLn[4] = { ZH_L0, ZH_L1, MD_TORIZO_HAZE_L1 + 2 - 1, MD_TORIZO_HAZE_L2 + 2 - 1 };
    LqStep st[4] = { { zobj_col, 15, 0xC0620000u, 0 }, { 0, 0, 0, 0 }, { lq_cols, 64, 0xC0000000u, 0 },
                     { lq_col, 64, 0xC0000000u, 0 } };
    for (uint16 k = 0; k < 4; k++) {
      st[k].reg = k + 2 < 4 ? (uint16)(0x8A00 | (uint16)(kHzLn[k + 2] - kHzLn[k + 1] - 1)) : 0x8A1F;
      lq_next[k] = st[k];
    }
    lq_next[4] = kEndH;
    lq_wn = 0;
    lq_wv_next[14] = 0;
    lq_on = 1; lq_haze = 1;
    return;
  }
  lq_haze = 0;
  if (lq_last[0] == 127 - 1) lq_pal_dirty = 1;
  uint16 ly = rain ? layer1_y_pos : water ? fx_y_pos : lava_acid_y_pos;   /* superficie: el agua usa fx_y_pos */
  if (ly & 0x8000) return;
  int16 S = (int16)(ly - layer1_y_pos) - 2;     /* línea de la Genesis (medido contra el SNES: la interrupción y la escritura de colores llegan unas líneas tarde) */
  if (S >= 224) return;
  if (S < ZH_L1 + 3) S = ZH_L0 + 1;             /* (con una interrupción menos: desde la primera línea del juego; más cerca, el intervalo daría 0 o menos) */
  int16 ar, ag, ab;
  if (water) {                                  /* agua: 74 % el color 26, 26 % el 25 (su tilemap del FX) */
    const uint16 *pb = palette_buffer;
    /* (la de la estatua de Tourian, 0x26: 47 % el 26, 50 % el 25, 3 % el 24; medido en A66A sobre el negro) */
    uint16 w6 = fx_type == 0x26 ? 15 : 24, w5 = fx_type == 0x26 ? 16 : 8, w4 = fx_type == 0x26 ? 1 : 0;
    ar = (int16)((w6 * (pb[26] & 31) + w5 * (pb[25] & 31) + w4 * (pb[24] & 31)) >> 5);
    ag = (int16)((w6 * ((pb[26] >> 5) & 31) + w5 * ((pb[25] >> 5) & 31) + w4 * ((pb[24] >> 5) & 31)) >> 5);
    ab = (int16)((w6 * ((pb[26] >> 10) & 31) + w5 * ((pb[25] >> 10) & 31) + w4 * ((pb[24] >> 10) & 31)) >> 5);
    uint8 bl = (uint8)fx_layer_blending_config_c;   /* LayerBlendFunc_14/16: se resta (Maridia); 18: se suma */
    /* (restado: en el SNES va por píxel con la textura del agua y lo oscuro queda en varios tonos; aquí un solo color
       medio en 8 niveles: el fondo oscuro de Maridia caía al negro. Se resta 5/8 del medio: se ve el fondo) */
    if (bl == 0x14 || bl == 0x16) { ar = -((ar * 5) >> 3); ag = -((ag * 5) >> 3); ab = -((ab * 5) >> 3); }
  } else {
    const uint16 *pb = palette_buffer + (fx_type == 4 ? 0 : 24);   /* lava y lluvia: línea 6; ácido: 0 */
    uint16 w3, w2, w1;                          /* pesos sobre 32 (píxeles del BG3 del SNES) */
    if (fx_type == 2) {                         /* lava: 46 % el color 3, 51 % el 2, 3 % el 1 (medido en AF14; el color
                                                   3 lo anima la paleta de las salas calientes y a ratos está en negro:
                                                   con 92 % el 3, la lava casi no se veía) */
      w3 = 15; w2 = 16; w1 = 1;
    } else {                                    /* ácido y lluvia: 92 % el color 3, 5 % el 2, 3 % el 1 */
      w3 = 29; w2 = 2; w1 = 1;
    }
    ar = (int16)((w3 * (pb[3] & 31) + w2 * (pb[2] & 31) + w1 * (pb[1] & 31)) >> 5);
    ag = (int16)((w3 * ((pb[3] >> 5) & 31) + w2 * ((pb[2] >> 5) & 31) + w1 * ((pb[1] >> 5) & 31)) >> 5);
    ab = (int16)((w3 * ((pb[3] >> 10) & 31) + w2 * ((pb[2] >> 10) & 31) + w1 * ((pb[1] >> 10) & 31)) >> 5);
  }
  if (tint_on) { ar += tint_r; ag += tint_g; ab += tint_b; }
  { extern uint8 nt_msgbox_active; if (nt_msgbox_active) lq_pal_dirty = 1; }   /* (la caja de mensaje usa la misma RAM) */
  uint8 again = lq_pal_dirty || ar != lq_last[0] || ag != lq_last[1] || ab != lq_last[2];
  if (again && !lq_pal_dirty) {
    /* solo cambió el color del líquido (la lava lo cambia casi en cada cuadro con el ciclo de calor): con 8 niveles por
       canal, las tablas nuevas casi siempre son las mismas; si lo son, los colores ya están (solo los índices marcados) */
    uint8 nt[192] __attribute__((aligned(4)));
    lq_tables(ar, ag, ab, nt);
    lq_tables(ar + (ar >> 1), ag + (ag >> 1), ab + (ab >> 1), nt + 96);
    lq_last[0] = ar; lq_last[1] = ag; lq_last[2] = ab;
    const uint32 *a_ = (const uint32 *)nt, *b_ = (const uint32 *)lq_tab;
    uint16 q = 0;
    while (q < 48 && a_[q] == b_[q]) q++;
    if (q == 48) again = 0;
    else memcpy(lq_tab, nt, 192);
  }
  if (again) {                                  /* solo si cambió la paleta o el color del líquido */
    if (lq_pal_dirty) {
      lq_pal_dirty = 0; lq_last[0] = ar; lq_last[1] = ag; lq_last[2] = ab;
      lq_tables(ar, ag, ab, lq_tab);
      lq_tables(ar + (ar >> 1), ag + (ag >> 1), ab + (ab >> 1), lq_tab + 96);   /* superficie: ~1,5 veces (SNES) */
    }
    lq_palette(lq_tab, lq_col);
    lq_palette(lq_tab + 96, lq_cols);
  } else if (lq_any)                           /* solo los colores que salen de los índices que cambiaron */
    lq_partial(lq_tab, lq_tab + 96, lq_col, lq_cols);
  if (lq_any) { memset(lq_bits, 0, sizeof lq_bits); lq_any = 0; }
  /* sin apagar la interrupción: después del último paso salta cada 32 líneas sin hacer nada (paso final, n 0xFFFF)
     y en el cuadro siguiente vuelve a la línea 31, que empieza otra vez (md_hint_lq); así un cuadro atrasado en que
     el vblank no la reprograma (VDP ocupada) también lleva el líquido */
  static const LqStep kEnd = { 0, 0xFFFF, 0, 0x8A1F };
  /* los pasos con su línea: 31 (la primera), 63 (fija: el intervalo de la 31 lo da el vblank), la superficie (S - 1)
     y el cuerpo del líquido (+ LQ_SURF); el registro de cada paso es el intervalo entre los dos siguientes */
  LqStep st[LQ_MAXSTEP];
  int16 ln[LQ_MAXSTEP];
  uint16 n = 0;
  if (S == ZH_L0 + 1) {                         /* la primera interrupción: todo de una vez (sin franja) */
    st[n] = (LqStep){ lq_col, 64, 0xC0000000u, 0 }; ln[n++] = ZH_L0;
    st[n] = (LqStep){ 0, 0, 0, 0 }; ln[n++] = ZH_L1;
  } else {
    /* (escribir colores durante la imagen frena al 68000: lo justo. La línea 31 solo los objetos: las líneas 0-2 las
       repone md_vint_top; la franja, solo las líneas 0-2) */
    st[n] = (LqStep){ zobj_col, 15, 0xC0620000u, 0 }; ln[n++] = ZH_L0;
    st[n] = (LqStep){ 0, 0, 0, 0 }; ln[n++] = ZH_L1;
    st[n] = (LqStep){ lq_cols, 48, 0xC0000000u, 0 }; ln[n++] = S - 1;
    st[n] = (LqStep){ lq_col, 64, 0xC0000000u, 0 }; ln[n++] = S - 1 + LQ_SURF;
  }
  lq_wn = 0;
  lq_wv_next[14] = 0;
  { /* onda de Crocomire: las líneas en que cambia el BG2VOFS de la tabla (línea del SNES + 2 en la Genesis), las que
       quepan (repartidas); cada una escribe la VSRAM del plano B (md_post suma scroll_by) */
    extern uint8 md_croco_wave(void);
    if (md_croco_wave()) {
      const uint16 *t = crocomire_bg2_scroll_hdma_data;
      uint16 room = LQ_MAXSTEP - 1 - n;           /* (uno para el final) */
      uint8 ch[112]; uint16 nc = 0;
      for (uint16 i = 31; i < 222 && nc < sizeof ch; i++) if (t[i] != t[i - 1]) ch[nc++] = (uint8)i;
      lq_wv_next[14] = 1;
      for (uint16 j = 0; j < room && j < nc; j++) {
        uint16 k = nc <= room ? j : (uint16)((2 * j + 1) * nc / (2 * room));
        int16 L = ch[k] + 2;
        /* lugar en la lista (ordenada por línea), con aire: 4 líneas después de un paso de colores, 2 de los demás */
        uint16 p = n;
        while (p > 0 && ln[p - 1] >= L) p--;
        if (p > 0) { int16 g = ln[p - 1] + (st[p - 1].n > 1 ? 4 : 2); if (L < g) L = g; }
        if (p < n && ln[p] < L + (int16)2) continue;   /* (no cabe antes del siguiente: se salta) */
        if (L > 222) continue;
        for (uint16 q = n; q > p; q--) { st[q] = st[q - 1]; ln[q] = ln[q - 1]; }
        lq_wv_next[lq_wn] = (uint16)(t[ch[k]] - t[0]);
        st[p] = (LqStep){ &lq_wv[lq_wn], 1, 0x40020010u, 0 }; ln[p] = L;
        lq_wn++;
        n++;
      }
    }
  }
  for (uint16 k = 0; k < n; k++) {
    st[k].reg = k + 2 < n ? (uint16)(0x8A00 | (uint16)(ln[k + 2] - ln[k + 1] - 1)) : 0x8A1F;
    lq_next[k] = st[k];
  }
  lq_next[n] = kEnd;
  /* (la paleta normal la repone md_vint_top, líneas 0-2; y el primer paso, línea 31) */
  lq_on = 1;
}

/* caja de mensaje (src/msgbox.c): sprites con los tiles de sus celdas (kMsgTiles, mkmd.py) en la línea 3; en las
   líneas de la caja la línea 3 vuelve a tener los colores del HUD (interrupciones: 31 los de los enemigos, 63 nada,
   arriba de la caja los del HUD, abajo de la caja otra vez los de los enemigos) */
/* los pasos con colores (la línea 31, arriba y abajo de la caja): en la consola, cada escritura en la CRAM con la imagen en curso
   deja un punto del color escrito donde está el haz (las 15 seguidas eran una línea punteada debajo de la caja, en la
   mitad derecha; los emuladores no lo muestran). Se escriben de a 4 en el borrado horizontal de 4 líneas
   seguidas (MB_PACE: el de arriba salta antes y los colores del HUD ya están al empezar la caja; el de abajo, no: si
   no, las últimas líneas de la caja quedaban con colores mezclados; la sala debajo los tiene unas líneas después) */
typedef struct __attribute__((packed)) { const uint16 *col; uint16 reg; } MbStep;
#define MB_PACE 4
static MbStep mb_steps[4];
static const MbStep *volatile mb_hp;
#define MB_HB_WAIT(n) \
  "2" #n ": btst #2,0xC00005\n" "    bne.s 2" #n "b\n" \
  "3" #n ": btst #2,0xC00005\n" "    beq.s 3" #n "b\n"
__asm__(
  "    .text\n"
  "    .global md_hint_msg\n"
  "md_hint_msg:\n"
  "    cmpi.b #0xE0,0xC00008\n"           /* aún en el vblank: nada */
  "    bcc 9f\n"
  "    cmpi.b #30,0xC00008\n"             /* antes de la línea 30 (la primera es la 31): la que salta al volver a */
  "    bcs 9f\n"                         /* activarlas si el vblank se pasó al HUD; nada (docs/60) */
  "    movem.l %a0-%a1,-(%sp)\n"
  "    movea.l mb_hp,%a0\n"
  "    move.l (%a0)+,%a1\n"
  "    cmpa.w #0,%a1\n"
  "    beq 1f\n"
  "    move.l #0xC0620000,0xC00004\n"      /* (el bit 2 del estado del VDP: borrado horizontal) */
  MB_HB_WAIT(0)
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  MB_HB_WAIT(1)
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  MB_HB_WAIT(2)
  "    move.l (%a1)+,0xC00000\n"
  "    move.l (%a1)+,0xC00000\n"
  MB_HB_WAIT(3)
  "    move.l (%a1)+,0xC00000\n"
  "    move.w (%a1)+,0xC00000\n"
  "1:  move.w (%a0)+,0xC00004\n"
  "    move.l %a0,mb_hp\n"
  "    movem.l (%sp)+,%a0-%a1\n"
  "9:  rte\n");
void md_hint_msg(void);
extern uint8 nt_msgbox_active, nt_msgbox_row0, nt_msgbox_rows;
extern uint16 zobj_col[];
extern GenSpr *sp_ptr;
void md_cone_room(void);
extern uint16 nt_msgbox_serial;
extern uint16 cinematic_text_tilemap[];
static uint8 mb_shown;                          /* la caja estaba en pantalla el cuadro anterior */
static uint16 mb_serial = 0xFFFF;               /* mapa con el que se armaron los tiles */
static uint8 mb_nspr, mb_prev_n;                /* sprites de la caja (al principio de la lista) */
static uint8 mb_c0, mb_w;                       /* columnas de la caja */
typedef struct { uint16 tile; uint8 col, row, w, h; } MbSpr;
static MbSpr mb_spr[24];
static uint8 mb_cells[32 * 6];                  /* tile de kMsgTiles de cada celda de la caja */
static uint16 mb_up_spr, mb_up_n;               /* subida de tiles: sprite y tiles que faltan */
/* MB_PER sprites (hasta 4x2 tiles) por cuadro, armados en la cola de md_scratch (en Zebes solo meta_idx, las
   primeras 1024 palabras, se usa durante el juego). Con uno por cuadro la caja tardaba ~24 cuadros en llenarse (se
   veía un barrido de izquierda a derecha; en el SNES se abre en ~12 con el texto completo) */
#define MB_PER 3
#define mb_buf ((uint8 *)(md_scratch + 1024))
_Static_assert(1024 + MB_PER * 8 * 16 <= sizeof md_scratch / 2, "md_scratch");
static uint16 mb_dma_dst[MB_PER], mb_dma_n[MB_PER];   /* para el vblank */
static uint8 mb_lut[16], mb_lut_ok;             /* índices de la caja en la línea 3 (mb_map: una vez por caja, es lenta) */
static uint16 mb_top, mb_bot;                   /* líneas de la caja a la vista (para las interrupciones) */
static uint16 msg_tile_of(uint16 w) {           /* kMsgCells: búsqueda binaria */
  w &= 0x7FFF;
  uint16 lo = 0, hi = MSG_CELL_COUNT;
  while (lo < hi) {
    uint16 m = (lo + hi) >> 1;
    if (kMsgCells[2 * m] < w) lo = m + 1; else hi = m;
  }
  return (lo < MSG_CELL_COUNT && kMsgCells[2 * lo] == w) ? kMsgCells[2 * lo + 1] : 0;
}
static void mb_layout(void) {
  uint16 rows = nt_msgbox_rows > 6 ? 6 : nt_msgbox_rows;
  /* columnas: las que no están vacías en alguna fila */
  uint8 c0 = 32, c1 = 0;
  for (uint16 r = 0; r < rows; r++)
    for (uint16 c = 0; c < 32; c++) {
      uint16 w = cinematic_text_tilemap[256 + r * 32 + c];
      uint16 t = msg_tile_of(w);
      mb_cells[r * 32 + c] = (uint8)t;
      if (t) { if (c < c0) c0 = (uint8)c; if (c > c1) c1 = (uint8)c; }
    }
  mb_nspr = 0;
  if (c0 > c1) return;
  mb_c0 = c0; mb_w = (uint8)(c1 - c0 + 1);
  uint8 ch = (rows & 1) ? 1 : 2;                /* filas de 2 (6 filas) o de 1 (3 filas): se abren desde el medio */
  /* tiles: 0xF000-0xFFFF (128) y las filas de la ventana que no usa el HUD (5-31: 54) */
  /* (en las salas con lluvia, no los del final: 2027-2042 son los de la lluvia, que el plano A muestra en toda la
     sala: la caja los pisaba y la pantalla se llenaba de basura, que tapaba la nave al guardar) */
  uint16 r0 = 1920, r0n = (md_zebes && fx_type == 0xA) ? 2027 - 1920 : 128, r1 = 1802, r1n = 54;
  for (uint16 r = 0; r < rows; r += ch)
    for (uint16 c = 0; c < mb_w && mb_nspr < 24; c += 4) {
      uint8 w = (uint8)(mb_w - c > 4 ? 4 : mb_w - c);
      uint16 n = w * ch, t;
      if (r0n >= n) { t = r0; r0 += n; r0n -= n; }
      else if (r1n >= n) { t = r1; r1 += n; r1n -= n; }
      else continue;
      MbSpr *m = &mb_spr[mb_nspr++];
      m->tile = t; m->col = (uint8)(c0 + c); m->row = (uint8)r; m->w = w; m->h = ch;
    }
  mb_up_spr = 0;
  mb_up_n = 0;
  mb_lut_ok = 0;
}
static void mb_map(uint8 *lut, uint16 *col) __attribute__((noinline, optimize("Os")));
/* tiles de un sprite al búfer (columna por columna, como los lee el VDP) */
static void __attribute__((optimize("Os"))) mb_upload_step(uint16 k) {
  if (mb_up_spr >= mb_nspr) return;
  MbSpr *m = &mb_spr[mb_up_spr];
  uint16 n = 0;
  const uint8 *lut = mb_lut;
  for (uint16 x = 0; x < m->w; x++)
    for (uint16 y = 0; y < m->h; y++) {
      const uint8 *src = kMsgTiles + mb_cells[(m->row + y) * 32 + m->col + x] * 32;
      uint8 *d = mb_buf + k * 256 + n * 32;
      for (uint16 i = 0; i < 32; i++) { uint8 b = src[i]; d[i] = (uint8)(lut[b >> 4] << 4 | lut[b & 15]); }
      n++;
    }
  mb_dma_dst[k] = m->tile * 32;
  mb_dma_n[k] = n * 16;
  mb_up_spr++;
}
uint8 mb_ready(uint16 i) {                       /* sus tiles ya están en la VRAM */
  uint16 p = 0;
  for (uint16 k = 0; k < MB_PER; k++) if (mb_dma_n[k]) p++;
  return i + p < mb_up_spr;
}
/* InitializePpuForMessageBoxes: la CGRAM 25 = 0x0BB1 y 26 = 0x001F mientras está la caja: en las líneas de la caja,
   los colores del HUD con esos dos cambiados (MB_SLOT25/26, mkmd.py) */
static uint16 mb_col[16];
/* los índices de la caja en la línea 3 de la sala: en las líneas de la caja la línea 3 era la del HUD, y los enemigos
   que quedaban a los lados (la nave al guardar) salían con esos colores. Ahora cada color de la caja (MB_USED) toma
   el mismo color de los enemigos si está, si no un lugar libre de la línea 3 (ningún enemigo lo usa; 9-13 no: el
   rayo) y si no queda ninguno el más parecido. lut: índice de la caja -> índice de la línea 3; col: los 15 colores
   de las líneas de la caja (los de los enemigos, más los libres con los de la caja). Con el juego parado (la caja)
   la paleta no cambia: la subida de los tiles y los colores dan lo mismo. */
uint8 zebes_line3_free(uint16 c);
uint8 md_cone_sh(void);
static void mb_map(uint8 *lut, uint16 *col) {
  uint16 hud[15];
  for (uint16 i = 0; i < 15; i++) hud[i] = cram[49 + i];
  hud[MB_SLOT25 - 1] = kCram555[0x0BB1];
  hud[MB_SLOT26 - 1] = kCram555[0x001F];
  lut[0] = 0;
  /* sin enemigos, o con los enemigos de las líneas de la caja ocultos (md_msgbox_post: todas las salas menos la del
     aterrizaje, donde la nave está debajo de la caja de guardar): en las líneas de la caja, la del HUD (sus colores
     exactos) */
  if (!md_zebes || zebes_line3_free(0) || room_ptr != 0x91F8) {
    for (uint16 i = 0; i < 15; i++) { col[i] = hud[i]; lut[i + 1] = (uint8)(i + 1); }
    return;
  }
  /* con sombra/realce (salas del ojo, la bomba de poder) los colores 14 y 15 de la línea 3 en un sprite no son
     colores: 14 realza y 15 oscurece lo de abajo. La caja no los usa (su fondo negro salía gris y el texto oscuro) */
  uint8 jmax = md_cone_sh() ? 13 : 15;
  uint16 freem = 0;
  for (uint16 i = 0; i < 15; i++) {
    col[i] = zobj_col[i];
    lut[i + 1] = (uint8)(i + 1);
    if ((i + 1 < 9 || (i + 1 > 13 && i + 1 <= jmax)) && zebes_line3_free(i + 1)) freem |= (uint16)(1 << (i + 1));
  }
  for (uint16 k = 1; k < 16; k++) {
    if (!(MB_USED & (1 << k))) continue;
    uint16 want = hud[k - 1], best = 0xFFFF, bj = 1;
    for (uint16 j = 1; j <= jmax; j++) {
      if (freem & (1 << j)) continue;             /* (libre: todavía sin color) */
      uint16 v = col[j - 1];
      int16 dr = (int16)(v & 0xE) - (int16)(want & 0xE), dg = (int16)((v >> 4) & 0xE) - (int16)((want >> 4) & 0xE);
      int16 db = (int16)((v >> 8) & 0xE) - (int16)((want >> 8) & 0xE);
      uint16 d = (uint16)(dr * dr + dg * dg + db * db);
      if (d < best) { best = d; bj = j; }
    }
    if (best && freem) {                          /* un lugar libre con el color de la caja */
      uint16 j = 1;
      while (!(freem & (1 << j))) j++;
      freem &= (uint16)~(1 << j);
      col[j - 1] = want;
      bj = j;
    }
    lut[k] = (uint8)bj;
  }
}
static void mb_cram_override(void) {
  if (!nt_msgbox_active || mb_lut_ok) return;
  mb_map(mb_lut, mb_col);                       /* (con el juego parado la paleta no cambia: una vez por caja) */
  mb_lut_ok = 1;
}
/* md_post: los sprites de la caja delante de los de la lista */
static void md_msgbox_post(void) {
  extern uint16 message_box_animation_y_radius;
  if (!nt_msgbox_active) {
    if (mb_shown) {
      mb_shown = 0;
      md_cone_room();                             /* los tiles de 0xF000 eran del haz: se vuelven a cargar */
      { void zebes_boss_tiles_again(void); zebes_boss_tiles_again(); }   /* (o del cuerpo del jefe, docs/59) */
      if (md_zebes) zebes_frz_reset();            /* y los de los congelados (filas del Window) */
      lq_pal_dirty = 1;                           /* (la caja pisó las paletas del líquido o de la neblina) */
    }
    mb_prev_n = 0;
    mb_top = mb_bot = 0;
    mb_lut_ok = 0;
    return;
  }
  mb_shown = 1;
  if (nt_msgbox_serial != mb_serial) { mb_serial = nt_msgbox_serial; mb_layout(); }
  mb_cram_override();
  if (!mb_dma_n[0]) for (uint16 k = 0; k < MB_PER; k++) mb_upload_step(k);   /* (el vblank los copia) */
  uint16 rows = nt_msgbox_rows > 6 ? 6 : nt_msgbox_rows;
  int16 R = (int16)(message_box_animation_y_radius >> 8);
  int16 y0 = nt_msgbox_row0 * 8, mid = y0 + rows * 4;
  GenSpr box[24];
  uint16 nb = 0;
  mb_top = 0xFFFF; mb_bot = 0;
  for (uint16 i = 0; i < mb_nspr; i++) {
    MbSpr *m = &mb_spr[i];
    if (!mb_ready(i)) continue;
    int16 ya = y0 + m->row * 8, yb = ya + m->h * 8;
    if (!(ya < mid + R && yb > mid - R)) continue;   /* todavía cerrada en esas filas */
    GenSpr *g = &box[nb++];
    g->y = ya + 128;
    g->size_link = (uint16)(((m->w - 1) << 10) | ((m->h - 1) << 8));
    g->attr = (uint16)(0x8000 | (3 << 13) | m->tile);
    g->x = m->col * 8 + 128;
    if ((uint16)ya < mb_top) mb_top = ya;
    if ((uint16)yb > mb_bot) mb_bot = yb;
  }
  /* la lista: la caja, luego la del juego (en los cuadros sin actualización, la anterior sin su caja) */
  uint16 ng = (uint16)(sp_ptr - spr);
  /* los sprites de la línea 3 (enemigos, sus disparos, los de Samus) que tocan las líneas de la caja se ocultan
     mientras está (el juego está parado): la línea 3 es de la caja en esas líneas. Menos en la sala del aterrizaje
     (la nave: mb_map le reparte los colores) */
  if (room_ptr != 0x91F8 && mb_bot > mb_top) {
    uint16 k = 0;
    for (uint16 i = 0; i < ng; i++) {
      int16 y = (int16)spr[i].y - 128, h = (int16)((((spr[i].size_link >> 8) & 3) + 1) * 8);
      if ((spr[i].attr & 0x6000) == 0x6000 && y < (int16)mb_bot + 1 && y + h > (int16)mb_top - 1) continue;
      spr[k++] = spr[i];
    }
    ng = k;
  }
  /* el límite de la VDP: 256 píxeles de sprites por línea (H32). La caja ya usa ~150-200: lo que viene después en la
     lista se pierde en sus líneas (en el aterrizaje, las alas de la nave a los lados de la caja de guardar). Los que
     quedan debajo de la caja (no se ven) van al final, y antes los que asoman a medias: se pierden esos */
  if (mb_bot > mb_top && mb_nspr) {
    int16 x0 = mb_c0 * 8, x1 = (mb_c0 + mb_w) * 8;
    for (uint16 key = 1; key <= 2; key++)
      for (uint16 i = 0, done = 0; done < ng; done++) {
        GenSpr t = spr[i];
        int16 y = t.y - 128, h = (int16)((((t.size_link >> 8) & 3) + 1) * 8);
        int16 x = t.x - 128, w = (int16)((((t.size_link >> 10) & 3) + 1) * 8);
        uint16 kk = 0;
        if (y < (int16)mb_bot && y + h > (int16)mb_top && x < x1 && x + w > x0) kk = (x >= x0 && x + w <= x1) ? 2 : 1;
        if (kk != key) { i++; continue; }
        for (uint16 j = i; j + 1 < ng; j++) spr[j] = spr[j + 1];
        spr[ng - 1] = t;
      }
  }
  if (ng + nb > MAX_SPR) ng = MAX_SPR - nb;
  for (int16 i = ng - 1; i >= 0; i--) spr[i + nb] = spr[i];
  for (uint16 i = 0; i < nb; i++) spr[i] = box[i];
  sp_ptr = spr + ng + nb;
  for (uint16 i = 0; i < ng + nb; i++) spr[i].size_link = (spr[i].size_link & 0x0F00) | (uint16)(i + 1);
  mb_prev_n = (uint8)nb;
  if (mb_bot <= mb_top) mb_top = mb_bot = 0;
}

/* círculo de la explosión de Ceres (ver "cinemáticas y menús") */
#define CIRC_T0 1               /* 2 tiles: lleno y triángulo (los del HUD: no se ve en las cinemáticas) */
static uint8 cv_line;           /* el círculo se ve este cuadro (scroll por línea e interrupción horizontal) */
static uint8 cv_build, cv_cur;  /* tabla que se arma / la que se muestra */
static uint16 cv_tab[2][232];   /* scroll vertical del plano B por línea (el de g + 1 lo escribe la interrupción de g) */
static uint16 cv_ha = 0xFFFF;
static uint16 cv_key[3];        /* radio, x y centro con que se armó la tabla */
static uint8 cv_new;            /* tabla nueva en este cuadro */   /* scroll horizontal del plano A ya puesto en la tabla por línea */
static uint16 cv_code[9];       /* la interrupción, en RAM: copia una palabra de la tabla y avanza la dirección */
static uint8 cv_active;         /* interrupción del círculo encendida */

void md_hint(void);
void SYS_setHIntCallback(void (*cb)(void));
static void cv_point(uint16 line) {   /* la interrupción de la línea "line" escribe cv_tab[cv_cur][line] */
  uint32 a = (uint32)&cv_tab[cv_cur][line < 224 ? line + 1 : 1];
  cv_code[1] = (uint16)(a >> 16);
  cv_code[2] = (uint16)a;
}

/* inicio del vblank (interrupción vertical de SGDK): el color de fondo vuelve al de arriba */
static volatile uint8 md_vdp_busy;
#ifdef MD_HUDLOG
volatile uint8 md_hud_vl, md_hud_tl, md_hud_pub, md_hud_el;   /* (medición) línea de entrada al vblank, de la reposición; md_pub */
#endif
static void md_vint_top(void) {
  if (zobj_hint == 2) mb_hp = mb_steps;
  if (zobj_hint && !md_vdp_busy) {             /* Zebes: aunque el cuadro se atrase, el HUD con sus colores arriba */
    if (zobj_hint == 3) {                       /* líquido: los pasos desde el principio y arriba la paleta sin él */
      lq_hp = lq_steps;
      VDP_CTRL32 = VDP_CMD_CRAM_W(0);
      for (uint16 i = 0; i < 48; i++) VDP_DATA = cram[i];
      if (lq_wv[14]) { VDP_CTRL32 = 0x40020010u; VDP_DATA = lq_wv[15]; }   /* onda: arriba, el scroll sin ella */
    }
    { /* (con el fundido del despegue, el HUD también: la pausa oscurece la CRAM ella misma, md_pause.c) */
      const uint16 *h = (game_state == 38 || game_state == 39) && md_bright != 15 && cram_out_ok ? cram_out : cram;
      VDP_CTRL32 = VDP_CMD_CRAM_W(0x62);
      for (uint16 i = 0; i < 15; i++) VDP_DATA = h[49 + i];
    }
    vdp_reg(0x0A, ZH_L0);   /* cambio de colores: no en el HUD (ZH_L0) */
    vdp_reg(0x00, 0x14);
#ifdef MD_HUDLOG
    md_hud_tl = VDP_VCOUNT >> 8;
#endif
  }
  if (cv_active && !md_vdp_busy) {           /* círculo: si el cuadro se atrasa, la misma tabla desde arriba */
    cv_point(0);
    *(volatile uint32_t *)0xC00004 = 0x40020010u;
    *(volatile uint16_t *)0xC00000 = cv_tab[cv_cur][0];
    return;
  }
  if (!md_vdp_busy && !md_zebes && g_room && g_room->src3) {   /* Ceres: arriba la línea 3 del HUD (src3) */
    const uint16 *h = md_bright == 15 ? cram : cram_out;
    VDP_CTRL32 = VDP_CMD_CRAM_W(0x62);
    for (uint16 i = 0; i < 15; i++) VDP_DATA = h[49 + i];
  }
  if (md_vdp_busy || hz_state == HZ_OFF || md_bright != 15) return;
  *(volatile uint32_t *)0xC00004 = 0xC0000000u;
  *(volatile uint16_t *)0xC00000 = cram[0];
  hz_bdp = hz_bd[hz_back ^ 1];
  /* y la primera interrupción: la última del cuadro dejó el registro 10 en 0xFF (sin más interrupciones), así que un
     cuadro que se ve dos veces salía la segunda vez sin el degradado (docs/54) */
  if (hz_cnt[hz_back ^ 1]) vdp_reg(0x0A, hz_first[hz_back ^ 1]);
}

/* el vblank del cuadro publicado: con la página del nivel puesta (la lógica puede estar en medio de otra) */
void md_vblank(uint16_t late);
#ifdef MD_LAGLOG
#ifndef LAG_BASE
#define LAG_BASE 0
#endif
static uint32 lag_last;
#endif
extern volatile uint32 vtimer;                 /* SGDK: sube al empezar cada vblank */
static uint32 md_vb_tick = 0xFFFFFFFF;          /* vblank en el que se tomó el último cuadro */
extern volatile uint16 md_snd_frames;          /* md_snd.c: el XGM2 está cargado (el Z80 lee la ROM) */
void md_snd_protect(uint8 on);
extern volatile uint8 md_snd_prot;             /* md_snd.c: cómo está la bandera del XGM2 (XGM2_IN_DMA) */
#ifdef MD_M7LOG
volatile uint16 md_m7_start;                   /* (medición) cómo empezó el último vblank: tarde << 8 | línea */
#endif
/* el trabajo del vblank, con la página del nivel puesta y, con el XGM2 cargado, el Z80 avisado de que no lea la ROM
   (lee la música y las muestras por el bus del 68000) mientras duran las DMA (md_snd_protect, docs/55). Devuelve lo
   que vb_exit repone. */
static uint16 vb_enter(uint8 snd) {
  uint8 z80 = 0;
  if (snd) {
    md_snd_protect(1);                          /* (si ya la puso md_publish, no hace nada) */
    z80 = 1;
  }
  uint16 sv = (uint16)md_cur_page << 8 | md_hw_page | (z80 ? 0x8000 : 0);
  md_cur_page = md_level_page;
  md_hw_page = md_level_page;
  *(volatile uint8 *)0xA130FF = md_level_page;
  __asm__ volatile("" ::: "memory");
  return sv;
}
static void vb_exit(uint16 sv) {
  __asm__ volatile("" ::: "memory");
  md_cur_page = (sv >> 8) & 0x7F;
  md_hw_page = (uint8)sv;
  *(volatile uint8 *)0xA130FF = md_hw_page;
  if (sv & 0x8000) md_snd_protect(0);
}
/* El mando 1, leído en el vblank sin pararle el Z80 (docs/55, "El mando y el Z80"). JOY_update de SGDK le pide el
   bus al Z80 en cada lectura (HALT_Z80_ON_IO, config.h): según SGDK, algunas MD2 corrompen el Z80 si este usa el bus
   del 68000 mientras el 68000 toca los puertos del mando. Esa parada le costaba al XGM2 media muestra PCM por cuadro
   (unas 33 por segundo: el PCM sonaba más lento y con un hueco en cada cuadro).
   Aquí se lee al final del trabajo del vblank. El XGM2 mira su bandera de DMA (XGM2_IN_DMA, md_snd_protect) una vez
   por cuadro, en su interrupción del vblank, y hasta ese punto (y mientras espera) solo usa su RAM y el YM: si la
   bandera estaba puesta antes del vblank (md_snd_early) y nadie la soltó después (md_snd_protect(0) borra
   md_pad_safe), el Z80 no toca el bus y no hace falta pararlo. Si no (el cuadro se publicó con el vblank empezado, o
   una carga de Zebes soltó la bandera), se lee como SGDK, con el Z80 parado.
   Es el protocolo de 6 botones de read6Btn (joy.c), que también sirve para el de 3, y el resultado va en el formato
   de SGDK: tipo << 12 | botones (md_main.c, read_joy). Una sola lectura por vblank: el mando de 6 botones cuenta los
   pulsos de TH y vuelve a empezar 1,5 ms después del último. */
volatile uint16 md_pad;
volatile uint8 md_pad_safe;                    /* este vblank empezó con la bandera puesta y sigue puesta */
/* Una fase: TH abajo, 2 nop, leer; TH arriba, leer (TH_CONTROL_PHASE de joy.c). En ensamblador con la dirección en un
   registro, como SGDK: en C cada escritura iba con la dirección absoluta y la lectura costaba 1,1 líneas del vblank
   (2 cuadros perdidos más en la intro). */
#define PAD_PHASE(r) "move.b %%d2,(%%a0)\n\tnop\n\tnop\n\tmove.b (%%a0)," r "\n\tmove.b %%d1,(%%a0)\n\t" \
                     "lsl.w #8," r "\n\tmove.b (%%a0)," r "\n\t"
NT_LATE __attribute__((noinline, optimize("Os"))) static void md_pad_read(void) {
  volatile uint16 *bus = (volatile uint16 *)0xA11100;
  uint8 halt = !md_pad_safe && (*bus & 0x0100);  /* (sin la espera segura: como SGDK, con el Z80 parado) */
  if (halt) {
#ifdef MD_Z80MEAS
    { extern volatile uint16 md_z80_halts[4]; md_z80_halts[0]++; md_z80_halts[1]++; }
#endif
    *bus = 0x0100;
    while (*bus & 0x0100);
  }
  uint16 v1, v2, v;
  __asm__ volatile("lea 0xA10003,%%a0\n\tmoveq #0x40,%%d1\n\tmoveq #0,%%d2\n\t"
                   PAD_PHASE("%0")            /* - 0 s a 0 0 d u - 1 c b r l d u */
                   PAD_PHASE("%2")            /* (la segunda: el mismo dato) */
                   PAD_PHASE("%1")            /* - 0 s a 0 0 0 0 - 1 c b m x y z */
                   PAD_PHASE("%2")            /* - 0 s a 1 1 x x - 1 c b r l d u */
                   : "=&d"(v1), "=&d"(v2), "=&d"(v) : : "a0", "d1", "d2", "memory", "cc");
  if (halt) *bus = 0x0000;
  /* (como read6Btn: el de 6 botones da 0000 en la parte alta de la tercera y no 00 en los bits 10-11 de la cuarta) */
  if ((v2 & 0x0F00) || !(v & 0x0C00)) v2 = 0x0F00;                     /* 3 botones (tipo 0) */
  else v2 = 0x1000 | (v2 & 0x000F) << 8;                                /* 6 botones (tipo 1) */
  v = ((v1 & 0x3000) >> 6) | (v1 & 0x003F) | v2;
  md_pad = v ^ 0x0FFF;
}
static void md_vblank_lag(void);
static int16 vb_lines_left(void);
/* líneas que necesita el vblank de un cuadro (lo que tardaron los últimos, con margen): un cuadro que llega con el
   vblank empezado se toma solo si quedan tantas; si no, en el vblank siguiente (docs/54). Si el vblank se pasara a
   la imagen, sus DMA irían a la velocidad de la imagen y las interrupciones horizontales empezarían tarde. */
static int16 md_vb_need = 20;
static uint8 vb_display_pend;                  /* la pantalla, apagada por la carga de una sala de Zebes (este vblank) */
static uint8 vb_display_next;                  /* encenderla al empezar el vblank del cuadro siguiente (md_vblank_run) */
static uint8 md_vb_room;                       /* este vblank cargó una sala (con la pantalla apagada: no cuenta) */
static void md_vblank_run(uint16 late) {
  md_vb_tick = vtimer;
  /* (después de cargar una sala de Zebes: con el cuadro siguiente del motor, no en la interrupción siguiente. Si la
     carga se pasaba de un cuadro, el cuadro de la carga se veía con el HUD encendido; si no, negro: dependía de lo que
     tardara la descompresión. Así el cuadro de la carga siempre sale negro) */
  if (vb_display_next) { vb_display_next = 0; vdp_display(1); }
  int16 l0 = vb_lines_left();
#ifdef MD_M7LOG
  md_m7_start = late << 8 | VDP_VCOUNT >> 8;
#endif
  uint16 sv = vb_enter(md_snd_frames != 0);
  md_vb_room = 0;
  md_vblank(late);
#ifdef MD_HUDLOG
  md_hud_el = VDP_VCOUNT >> 8;
#endif
  md_pad_read();                                /* (el Z80 espera el fin de la DMA: no usa el bus) */
  vb_exit(sv);
  if (!md_vb_room) {
    int16 l1 = vb_lines_left();
    int16 used = l1 > 0 ? l0 - l1 + 2 : l0 + 4;     /* (si se pasó a la imagen, más de lo que había) */
    md_vb_need = used > md_vb_need - 1 ? used : md_vb_need - 1;
    if (md_vb_need < 8) md_vb_need = 8;
    if (md_vb_need > 36) md_vb_need = 36;
  }
#ifdef MD_LAGLOG
  { uint16 k = (uint16)(md_pub_frame - 1 - LAG_BASE); md_lag_log[k < MD_LAG_N ? k : MD_LAG_N - 1] = (uint8)(vtimer - lag_last); lag_last = vtimer; }
#endif
  md_shown_frame = md_pub_frame;
  md_pub = 0;
}

/* interrupción vertical: si hay un cuadro listo, su vblank; si no, lo que se puede adelantar (md_vblank_lag) */
void md_vint(void) {
  md_pad_safe = md_snd_prot;                    /* (puesta antes del vblank: el XGM2 la ve y espera) */
#ifdef MD_HUDLOG
  md_hud_vl = VDP_VCOUNT >> 8; md_hud_pub = md_pub; md_hud_tl = 0xFF;
#endif
  if (!md_pub) md_vblank_lag();
  md_vint_top();
  if (md_pub) md_vblank_run(0);
}

#ifndef LATE_MAX
#define LATE_MAX 0xEA
#endif
/* La bandera del XGM2 (XGM2_IN_DMA) puesta antes del vblank que va a tomar el cuadro publicado (docs/55, "El mando y el
   Z80"): el XGM2 la mira al llegar a su espera de la DMA, al principio de su cuadro, y la ve aunque el vblank empiece
   con poco trabajo. No antes de la línea SND_EARLY: el Z80 todavía podría estar en el principio de su cuadro
   anterior (se quedaría esperando hasta el vblank y perdería una interrupción). Ni en las dos últimas líneas antes del
   vblank ni ya en él: el Z80 podría haber pasado su espera. Desde md_publish y desde pipe_wait (md_main.c), al empezar
   la lógica del cuadro siguiente con el cuadro todavía publicado. */
#ifndef SND_EARLY
#define SND_EARLY 160
#endif
NT_LATE __attribute__((noinline, optimize("Os"))) void md_snd_early(void) {
  uint16 sr;
  __asm__ volatile("move.w %%sr,%0\n\tmove.w #0x2700,%%sr" : "=d"(sr) : : "memory");
  uint16 vc = VDP_VCOUNT >> 8;
  if (md_snd_frames && md_pub && !(*(volatile uint16 *)0xC00004 & 8) && vc >= SND_EARLY && vc <= 0xDD)
    md_snd_protect(1);
  __asm__ volatile("move.w %0,%%sr" : : "d"(sr) : "memory");
}

/* (fuera de las interrupciones) el cuadro está listo: lo toma el próximo vblank. Si el vblank ya empezó sin cuadro
   (el anterior tardó) y todavía queda lo que necesita (md_vb_need), se escribe ya */
static int16 ga_job_lines;      /* huida: líneas de vblank que pide su cambio en este cuadro (ga_post) */
void md_publish(void) {
  spr_out = spr; nspr_out = nspr; ncone_out = ncone;
  spr = spr == spr_bank[0] ? spr_bank[1] : spr_bank[0];
  spr_end = spr + MAX_SPR;
  md_pub_frame = md_frame_count;
  uint16 sr;
  __asm__ volatile("move.w %%sr,%0\n\tmove.w #0x2700,%%sr" : "=d"(sr) : : "memory");
  md_pub = 1;
  md_snd_early();
  uint16 vc = VDP_VCOUNT >> 8;
  if ((*(volatile uint16 *)0xC00004 & 8) && vc >= 0xE0 && vc <= LATE_MAX && vtimer != md_vb_tick &&
      vb_lines_left() >= md_vb_need + ga_job_lines)
    md_vblank_run(1);                           /* (y si este vblank todavía no tomó un cuadro y alcanza) */
  __asm__ volatile("move.w %0,%%sr" : : "d"(sr) : "memory");
}
uint8 md_published(void) { return md_pub; }
void md_cone_idle(void);
void md_wait_free(void) { while (md_pub) md_cone_idle(); }   /* lo que sobra del cuadro: el armado del haz (md_cone.c) */

/* ------------------------------------------------------------------ motor: avisos */
volatile uint32 md_unimpl_val;                 /* el valor del último aviso (dirección de la función que falta) */
void nt_unimpl(const char *what) {
  extern uint32 nt_unimpl_val;
  md_unimpl_count++;
  md_unimpl_msg = what;
  md_unimpl_val = nt_unimpl_val;
}

void hud_minimap_update(uint16 a, uint16 b, uint16 c) { (void)a; (void)b; (void)c; }
void samus_tiles_changed(void) {}
/* pendientes en la Genesis (Zebes): tiles animados y efectos de ambiente (pisadas, polvo) */
void DrawAtmosphericGfx(uint16 type, uint16 frame, int16 x, int16 y) { (void)type; (void)frame; (void)x; (void)y; }

/* ------------------------------------------------------------------ sprites */
GenSpr *sp_ptr = spr_bank[0];                       /* próximo sprite libre */

#ifdef MD_SPRSUM                                /* prueba: suma de la lista de sprites de 256 cuadros desde MD_SPRSUM */
volatile uint16 md_spr_sum[256];
#endif
static void put_recs(const uint16 *r, int16 x, int16 y, uint8 clip_y) {
  uint16 n = *r++;
  GenSpr *s = sp_ptr;
  int16 ylo = clip_y ? 0 : -31;
  /* todo en pantalla y con lugar en la lista: se copia sin mirar cada sprite */
  if (y + (int16)r[0] >= ylo && y + (int16)r[1] < 224 && x + (int16)r[2] >= -31 && x + (int16)r[3] < 256 &&
      s + n <= spr + MAX_SPR) {
    r += 4;
    uint16 yb = y + 129, xb = x + 128;        /* 2 líneas más abajo que el SNES, como los planos */
    uint16 link = (uint16)(s - spr + 1);
    for (; n; n--, r += 4, s++) {
      s->y = yb + r[0];
      s->size_link = r[1] | link++;
      s->attr = r[2];
      s->x = xb + r[3];
    }
    sp_ptr = s;
    return;
  }
  r += 4;
  uint16 yrange = clip_y ? 224 : 224 + 31, yoff = clip_y ? 0 : 31;   /* y válida: [0,224) o (-32,224) */
  for (; n; n--, r += 4) {
    int16 sy = y + (int16)r[0];
    if ((uint16)(sy + yoff) >= yrange) continue;
    int16 sx = x + (int16)r[3];
    if ((uint16)(sx + 31) >= 256 + 31) continue;
    if (s == spr + MAX_SPR) break;
    s->y = sy + 129;
    s->size_link = r[1] | (uint16)(s - spr + 1);   /* enlace al siguiente (el último se corrige en el vblank) */
    s->attr = r[2];
    s->x = sx + 128;
    s++;
  }
  sp_ptr = s;
}


/* Dibujo de un spritemap por su clave, a mano en el 68000: la búsqueda en la tabla de dispersión y la copia a la
   lista de sprites en una sola rutina con todo en registros (en C cada dibujo costaba ~1800 ciclos, 30 líneas
   por cuadro en la pelea con Ridley). Entrada: d0 = a<<16|b, d1 = c<<16|tipo, a0 = x, a1 = y (en pantalla).
   Salida: d0 = 1 si la clave existe. Solo cambia d0, d1, a0, a1. El tipo 3 recorta arriba en la línea 0. */
const SprKey *md_keys; const uint16 *md_khash; uint16 md_kmask;
uint32_t md_kcache[64][4];                     /* clave (2 largos), registros, parpadeo */
static const uint16 kKindMul[16] __attribute__((used)) = { 0, 0x9E, 0x13C, 0x1DA, 0x278, 0x316, 0x3B4, 0x452, 0x4F0,
  0x58E, 0x62C, 0x6CA, 0x768, 0x806, 0x8A4, 0x942 };
__asm__(
  "    .text\n"
  "    .global md_drawkey\n"
  "md_drawkey:\n"
  "    movem.l %d2-%d7/%a2-%a4,-(%sp)\n"
  "    move.w %a0,%d6\n"                      /* x */
  "    move.w %a1,%d7\n"                      /* y */
  "    move.w %d1,%d3\n"                      /* tipo (también para el recorte) */
  /* memoria de 64 claves recientes (la cola de Ridley repite las mismas): sin buscar en la tabla */
  "    move.l %d0,%d5\n"
  "    swap %d5\n"                          /* a */
  "    eor.w %d0,%d5\n"                     /* ^ b */
  "    eor.w %d1,%d5\n"                     /* ^ tipo */
  "    move.w %d5,%d4\n"
  "    lsr.w #6,%d4\n"
  "    eor.w %d4,%d5\n"
  "    and.w #63,%d5\n"
  "    lsl.w #4,%d5\n"
  "    lea md_kcache,%a1\n"
  "    add.w %d5,%a1\n"
#ifdef MD_NOKCACHE
  "    bra 20f\n"
#endif
  "    cmp.l (%a1),%d0\n"
  "    bne 20f\n"
  "    cmp.l 4(%a1),%d1\n"
  "    bne 20f\n"
  "    movea.l 8(%a1),%a0\n"
  "    cmpa.w #0,%a0\n"
  "    beq 9f\n"
  "    tst.b 12(%a1)\n"                      /* el tipo de la clave: bit 7 = parpadeo */
  "    bpl 5f\n"
  "    move.b #1,flash_seen\n"
  "    bra 5f\n"
  "20: move.l %d0,(%a1)\n"                   /* se anota la clave; el resto si se encuentra */
  "    move.l %d1,4(%a1)\n"
  "    clr.l 8(%a1)\n"
  "    move.w %d0,%d2\n"                      /* b */
  "    swap %d0\n"                            /* a */
  "    swap %d1\n"                            /* c */
  "    move.w %d0,%d4\n"
  "    lsr.w #5,%d4\n"
  "    eor.w %d0,%d4\n"
  "    move.w %d2,%d5\n"
  "    lsr.w #8,%d5\n"
  "    eor.w %d5,%d4\n"
  "    eor.w %d2,%d4\n"
  "    eor.w %d1,%d4\n"
  "    move.w %d3,%d5\n"
  "    add.w %d5,%d5\n"
  "    lea kKindMul,%a2\n"
  "    move.w (%a2,%d5.w),%d5\n"
  "    eor.w %d5,%d4\n"
  "    movea.l md_keys,%a3\n"
  "    movea.l md_khash,%a4\n"
  "1:  and.w md_kmask,%d4\n"
  "    moveq #0,%d5\n"
  "    move.w %d4,%d5\n"
  "    add.l %d5,%d5\n"
  "    move.w (%a4,%d5.l),%d5\n"             /* índice de la clave (0xFFFF: no está) */
  "    bmi 9f\n"
  "    move.l %d5,%a2\n"
  "    add.l %d5,%d5\n"
  "    add.l %d5,%d5\n"
  "    add.l %a2,%d5\n"
  "    add.l %d5,%d5\n"                       /* *10 */
  "    lea (%a3,%d5.l),%a2\n"
  "    cmp.w 2(%a2),%d0\n"
  "    bne 2f\n"
  "    cmp.w 4(%a2),%d2\n"
  "    bne 2f\n"
  "    cmp.w 6(%a2),%d1\n"
  "    bne 2f\n"
  "    move.b (%a2),%d5\n"
  "    bclr #7,%d5\n"
  "    cmp.b %d3,%d5\n"
  "    beq 3f\n"
  "2:  addq.w #1,%d4\n"
  "    bra 1b\n"
  "9:  moveq #0,%d0\n"
  "    movem.l (%sp)+,%d2-%d7/%a2-%a4\n"
  "    rts\n"
  /* encontrada */
  "3:  move.b (%a2),12(%a1)\n"                /* bit 7: parpadeo */
  "    tst.b (%a2)\n"
  "    bpl 4f\n"
  "    move.b #1,flash_seen\n"
  "4:  moveq #0,%d5\n"
  "    move.w 8(%a2),%d5\n"
  "    add.l %d5,%d5\n"
  "    lea kObjRecs,%a0\n"
  "    add.l %d5,%a0\n"
  "    move.l %a0,8(%a1)\n"
  "5:  move.w (%a0)+,%d5\n"                   /* n */
  "    beq 8f\n"
  "    movea.l sp_ptr,%a1\n"
  "    moveq #-31,%d4\n"                      /* y mínima */
  "    cmp.b #3,%d3\n"
  "    bne 5f\n"
  "    moveq #0,%d4\n"
  "5:  move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    cmp.w %d4,%d0\n"
  "    blt 20f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    cmp.w #224,%d0\n"
  "    bge 21f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    cmp.w #-31,%d0\n"
  "    blt 22f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    cmp.w #256,%d0\n"
  "    bge 23f\n"
  "    move.w %d5,%d0\n"
  "    lsl.w #3,%d0\n"
  "    lea (%a1,%d0.w),%a2\n"
  "    cmpa.l spr_end,%a2\n"                 /* MAX_SPR * 8 */
  "    bhi 23f\n"
  /* todo en pantalla: copia directa */
  "    add.w #129,%d7\n"
  "    add.w #128,%d6\n"
  "    move.l %a1,%d2\n"
  "    sub.l spr,%d2\n"
  "    lsr.w #3,%d2\n"
  "    addq.w #1,%d2\n"                       /* enlace al siguiente */
  "    subq.w #1,%d5\n"
  "6:  move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w (%a0)+,%d0\n"
  "    or.w %d2,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    addq.w #1,%d2\n"
  "    move.w (%a0)+,(%a1)+\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    dbra %d5,6b\n"
  "    move.l %a1,sp_ptr\n"
  "8:  moveq #1,%d0\n"
  "    movem.l (%sp)+,%d2-%d7/%a2-%a4\n"
  "    rts\n"
  /* recorte sprite a sprite (a0 en el primer registro) */
  "20: addq.l #2,%a0\n"
  "21: addq.l #2,%a0\n"
  "22: addq.l #2,%a0\n"
  "23: move.l spr_end,%a3\n"
  "    neg.w %d4\n"                           /* 0 o 31 */
  "    move.w #224,%d3\n"
  "    add.w %d4,%d3\n"                       /* rango de y válida */
  "    move.l %a1,%d2\n"
  "    sub.l spr,%d2\n"
  "    lsr.w #3,%d2\n"
  "    addq.w #1,%d2\n"
  "    subq.w #1,%d5\n"
  "10: move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    move.w %d0,%d1\n"
  "    add.w %d4,%d1\n"
  "    cmp.w %d3,%d1\n"
  "    bcc 11f\n"
  "    move.w 4(%a0),%d1\n"
  "    add.w %d6,%d1\n"
  "    move.w %d1,%a2\n"
  "    add.w #31,%d1\n"
  "    cmp.w #287,%d1\n"
  "    bcc 11f\n"
  "    cmpa.l %a3,%a1\n"
  "    beq 12f\n"
  "    add.w #129,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w (%a0),%d0\n"
  "    or.w %d2,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    addq.w #1,%d2\n"
  "    move.w 2(%a0),(%a1)+\n"
  "    move.w %a2,%d0\n"
  "    add.w #128,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "11: addq.l #6,%a0\n"
  "    dbra %d5,10b\n"
  "12: move.l %a1,sp_ptr\n"
  "    moveq #1,%d0\n"
  "    movem.l (%sp)+,%d2-%d7/%a2-%a4\n"
  "    rts\n");

static inline __attribute__((always_inline)) const uint16 *find_key_q(uint8 kind, uint16 a, uint16 b, uint16 c);
static void put_recs(const uint16 *r, int16 x, int16 y, uint8 clip_y);
static inline __attribute__((always_inline)) uint16 drawkey(uint16 kind, uint16 a, uint16 b, uint16 c, int16 x, int16 y) {
#ifdef MD_DKCOUNT
  { extern volatile uint16 md_dk_calls[16]; md_dk_calls[kind & 15]++; }
#endif
#ifdef MD_C_SPR
  const uint16 *r = find_key_q(kind, a, b, c);
  if (!r) return 0;
  put_recs(r, x, y, kind == 3);
  return 1;
#endif
  register uint32_t r0 __asm__("d0") = ((uint32_t)a << 16) | b;
  register uint32_t r1 __asm__("d1") = ((uint32_t)c << 16) | kind;
  register int32_t r8 __asm__("a0") = x;
  register int32_t r9 __asm__("a1") = y;
  __asm__ volatile("jsr md_drawkey" : "+d"(r0), "+d"(r1), "+a"(r8), "+a"(r9) : : "cc", "memory");
  return (uint16)r0;
}

uint16 md_missing_ring[8][4];                   /* pruebas: las últimas claves que faltaron (distintas; 8: la RAM es justa) */
uint8 md_missing_rpos;
__attribute__((noinline)) static void missing(uint16 kind, uint16 a, uint16 b, uint16 c) {
  if (!md_missing) { md_missing_key[0] = kind; md_missing_key[1] = a; md_missing_key[2] = b; md_missing_key[3] = c; }
  md_missing++;
  for (uint8 i = 0; i < 8; i++)
    if (md_missing_ring[i][0] == kind && md_missing_ring[i][1] == a && md_missing_ring[i][2] == b && md_missing_ring[i][3] == c) return;
  uint16 *r = md_missing_ring[md_missing_rpos++ & 7];
  r[0] = kind; r[1] = a; r[2] = b; r[3] = c;
}

/* claves en una tabla de dispersión armada en el PC (key_hash de mkmd.py) */
static inline __attribute__((always_inline)) const uint16 *find_key_q(uint8 kind, uint16 a, uint16 b, uint16 c) {
  const SprKey *keys = g_room->keys;
  const uint16 *ht = g_room->khash;
  uint16 mask = g_room->khash_mask;
  uint16 h = (a ^ (a >> 5) ^ (b >> 8) ^ b ^ c ^ (uint16)(kind * 0x9E)) & mask;
  for (;;) {
    uint16 i = ht[h];
    if (i == 0xFFFF) break;
    const SprKey *k = &keys[i];
    if (k->a == a && k->b == b && k->c == c && (k->kind & 0x7F) == kind) {
      if (k->kind & 0x80) flash_seen = 1;      /* Ridley con la paleta 0: misma imagen, la línea cambia de colores */
      return kObjRecs + k->rec;
    }
    h = (h + 1) & mask;
  }
  return 0;
}

static inline __attribute__((always_inline)) const uint16 *find_key(uint8 kind, uint16 a, uint16 b, uint16 c) {
  const uint16 *r = find_key_q(kind, a, b, c);
  if (!r) missing(kind, a, b, c);
  return r;
}

uint16 md_ovl[MD_OVL_BYTES / 2];                  /* (md.h: la intro y Zebes, docs/60) */
NT_GAMEHI uint16 md_boss_zone[MD_BOSS_BYTES / 2];   /* (md.h: la sala del jefe, docs/60) */
#include "md_intro.c"                         /* la intro (docs/38): usa la lista de sprites y la CRAM */

void DrawSamusSpritemap(uint16 idx, uint16 x, uint16 y) {  // 0x8189AE
  /* Al aterrizar ($90:8CC3) el SNES lee una palabra de una tabla de bytes y la y queda con basura en el byte alto;
     allí no importa porque la y del sprite es de 8 bits. Aquí se toma igual solo el byte bajo cuando la y es absurda
     (si no, Samus desaparecía un cuadro al tocar el suelo). */
  if ((int16)y < -128 || (int16)y > 384) y &= 0xFF;
  if ((uint16)(idx - 2076) <= 2093 - 2076) { extern void dh_samus_spr_(uint16, uint16, uint16); dh_samus_spr_(idx, x, y); return; }
  if (idx >= SAMUS_SPRITEMAP_COUNT) { missing(9, idx, 0, 0); return; }
  uint16 o = kSamusSprIndex[idx];
  if (o == 0xFFFF) { missing(6, idx, 0, 0); return; }
  put_recs(kSamusSprRecs + o, (int16)x, (int16)y, 0);
}

/* Samus de frente con el traje normal ($90:868D): un sprite más de 8x8, el tile 0x21 de los sprites comunes ($9A:D200)
   con la paleta 4 (la de Samus) y prioridad 3. En Ceres es una clave de la sala; en Zebes va en FRONT_TILE, el último
   de la mitad de arriba de Samus (en esa pose usa 8 de sus 16), con la línea de Samus (sus colores 1-15 son los
   192-207, los mismos índices: samus_line_src) y se copia en el vblank mientras Samus está así (md_vblank) */
#define FRONT_TILE (SAMUS_BASE + 15)
void DrawSamusFrontExtra(void) {  // 0x90868D: un sprite más con Samus de frente
  int16 x = (int16)(samus_x_pos - 7 - layer1_x_pos), y = (int16)(samus_y_pos - 17 - layer1_y_pos);
  if (drawkey(5, 0, 0, 0, x, y)) return;
  if (!md_zebes || samus_vram_n[0] >= 16) { missing(5, 0, 0, 0); return; }
  if (x < -8 || x >= 256 || y < -8 || y >= 224 || sp_ptr == spr + MAX_SPR) return;
  GenSpr *s = sp_ptr++;
  s->y = y + 129;
  s->size_link = (uint16)(s - spr + 1);
  s->attr = (uint16)(0x8000 | (SAMUS_PAL << 13) | FRONT_TILE);
  s->x = x + 128;
}

void md_put_recs(const uint16 *r, int16 x, int16 y) {   /* md_putrecs (asm, más abajo) */
  register int32_t d0 __asm__("d0") = x;
  register int32_t d1 __asm__("d1") = y;
  register const uint16 *a0 __asm__("a0") = r;
  __asm__ volatile("jsr md_putrecs" : "+d"(d0), "+d"(d1), "+a"(a0) : : "a1", "cc", "memory");
}

/* destello de un enemigo herido (WriteEnemyOams: paleta 0 del SNES, casi blanca): en Zebes la misma imagen con la
   línea de colores más clara de la Genesis (la línea 3 es la de todos los objetos). Cuentan solo los lugares de los
   objetos (1-8, 14 y 15, mkzobj.OBJ_SLOT_LIST): primero cuántos son claros y después la suma. Con la suma de los 15
   colores, en 9E9F ganaba la 0 por el 9-13 y el sidehopper herido quedaba en el contorno naranja */
static uint8 fl_line = 0xFF;                   /* la de la sala (se calcula al primer destello) */
NT_LATE __attribute__((noinline, optimize("Os"))) static uint8 flash_line_calc(void) {
  uint16 best = 0, bl = 0;
  for (uint16 l = 0; l < 3; l++) {
    uint16 sum = 0;
    for (uint16 c = 1; c < 16; c++) {
      if (c == 9) c = 14;
      uint16 v = cram[l * 16 + c], b = (v & 0xE) + ((v >> 4) & 0xE) + ((v >> 8) & 0xE);
      sum += b + (b >= 18 ? 64 : 0);
    }
    if (sum > best) { best = sum; bl = l; }
  }
  return (uint8)bl;
}
static uint8 flash_line(void) {
  if (fl_line != 0xFF) return fl_line;
  return fl_line = flash_line_calc();
}

/* destello de los jefes (docs/59): el SNES los dibuja con la paleta 0 en los cuadros alternos de flash_timer
   ($A0:9929); aquí se dibujan con su paleta y ese cuadro sus colores son los de la paleta 0 (boss_flash_post): toda
   la línea 1 si el jefe la tiene; en la línea 3, solo los de su paleta (los Rinkas no). Antes iban a blanco: Mother
   Brain era una mancha blanca sin sombras y los Rinkas también destellaban. boss_flash_req: 0x80 | paleta del jefe */
static uint8 boss_flash_req, boss_flash_was;
static uint8 room_is_boss(void) {
  switch (room_ptr) {
  case 0x9DC7: case 0xA59F: case 0xA98D: case 0xB283: case 0xB32E: case 0xCD13: case 0xD95E: case 0xDA60: case 0xDD58:
    return 1;
  }
  return 0;
}
NT_LATE void md_boss_flash(void) { boss_flash_req = 0x81; }   /* (bosses.c: la cabeza de Mother Brain, paleta 1) */
void zebes_obj_flash(uint8 p);
uint8 zebes_boss_line(void);
/* (al final de lo fijo y chico: el bucle desenrollado dentro de boss_flash_post corría la ROM) */
NT_LATE __attribute__((optimize("Os"))) static void boss_flash_cols(uint8 p) {
  if (!zebes_boss_line()) { zebes_obj_flash(p); return; }
  for (uint16 c = 17; c < 32; c++) {
    uint16 v = kCram555[palette_buffer[128 + c - 16] & 0x7FFF];
    if (cram[c] != v) { cram[c] = v; cram_dirty = 1; }
  }
}
/* MotherBrain_Phase3_Death_3 ($A9:AF54) copia la paleta 1 de sprites a la 7 y la cabeza se dibuja con la 7
   (mbn_var_0D = 0x0E00) mientras la 1 se apaga: la línea 1 de la Genesis (hecha de la 1) quedaba negra. bosses.c lo
   avisa al dibujar la cabeza; la línea 1 toma entonces sus colores de la 7 */
uint8 md_mb_pal7;
/* la línea 1 con sus colores ya en este cuadro (como el volcado de la paleta, de cram_off): con nt_pal_all solo, volvían
   en el cuadro siguiente, y si el jefe destellaba de nuevo (el SNES alterna cada cuadro) el destello los pisaba antes:
   Mother Brain se veía blanca todo el rato en vez de parpadear */
NT_LATE __attribute__((noinline, optimize("Os"))) static void boss_flash_restore(void) {
  for (uint16 c = 16; c < 32; c++) {
    uint16 o = cram_off[c];
    if (o == 0xFFFE) continue;
    uint16 v = o == 0xFFFF ? 0 : tint_on ? tint_cram(palette_buffer[o >> 1]) : kCram555[palette_buffer[o >> 1] & 0x7FFF];
    if (v != cram[c]) { cram[c] = v; cram_dirty = 1; }
  }
}
static void boss_flash_post(void) {              /* (después de zebes_obj_colors) */
  if (boss_flash_req) {
    boss_flash_cols(boss_flash_req & 7);
    boss_flash_was = 1;
  } else if (boss_flash_was) {                   /* la línea 1 vuelve a sus colores */
    boss_flash_was = 0;
    if (zebes_boss_line()) boss_flash_restore();
    nt_pal_all();
  }
  boss_flash_req = 0;
}

extern uint16 fbc_en, fbc_lf, frz_lf;
extern uint8 fbc_part, frz_stream;
/* (md_zebes.c, fb_slot: cada spritemap del enemigo es una pieza del respaldo, también los que se dibujan sin pasar
   por la búsqueda y los que se prueban con varias paletas; solo en las salas por cuadro, frz_stream, las únicas con
   respaldos) */
#define FB_TICK() do { if (cur_enemy_index != fbc_en || frz_lf != fbc_lf) { fbc_en = cur_enemy_index; fbc_lf = frz_lf; \
                         fbc_part = 0; } else fbc_part++; } while (0)
void DrawEnemySpritemap(uint8 bank, uint16 sm, uint16 x, uint16 y, uint16 pal, uint16 tiles) {  // 0x818AB8
  (void)bank;
  if (frz_stream && md_zebes) FB_TICK();
  if (md_zebes && !pal && room_is_boss()) {
    uint16 base = gEnemyData(cur_enemy_index)->palette_index;
    if (base && zebes_obj_draw(sm, base, tiles, (int16)x, (int16)y)) { boss_flash_req = 0x80 | (base >> 9); return; }
  }
  if (md_zebes && !pal) {
    uint16 base = gEnemyData(cur_enemy_index)->palette_index;
    GenSpr *s0 = sp_ptr;
    if (base && zebes_obj_draw(sm, base, tiles, (int16)x, (int16)y)) {
      uint16 a = (uint16)flash_line() << 13;
      for (GenSpr *q = s0; q < sp_ptr; q++) q->attr = (q->attr & 0x9FFF) | a;
      return;
    }
  }
  if (md_zebes && zebes_obj_draw(sm, pal, tiles, (int16)x, (int16)y)) return;   /* enemigos de Zebes */
  /* congelado (WriteEnemyOams: paleta 0x0C00) sin lugar en la VRAM (md_zebes.c, docs/58): con su paleta */
  if (md_zebes && pal == 0x0C00 &&
      zebes_obj_draw(sm, gEnemyData(cur_enemy_index)->palette_index, tiles, (int16)x, (int16)y)) return;
  if (!drawkey(1, sm, pal, tiles, (int16)x, (int16)y)) missing(1, sm, pal, tiles);
}

/* WriteEnemyOams ($A0:944A) con un spritemap extendido: si la sala lo tiene preparado entero (Ridley: sus piezas
   ya juntadas en sprites grandes), se dibuja de una vez; si no, el motor dibuja cada spritemap */
uint8 DrawEnemyExtSpritemap(uint8 bank, uint16 sm, uint16 x, uint16 y, uint16 pal, uint16 tiles) {
  (void)bank;
  /* Zebes (mkzobj.py, docs/44 punto B): el cuerpo entero si la sala lo tiene; el destello (paleta 0) y el congelado
     (0x0C00) van pieza por pieza, como hasta ahora (DrawEnemySpritemap los resuelve). Clave con tiles | 0x2000
     (mkzobj.py: no choca con un spritemap normal de la misma dirección) */
  if (md_zebes) {
    if (!(zebes_has_whole && pal && pal != 0x0C00)) return 0;
    if (frz_stream) FB_TICK();
    return zebes_obj_draw(sm, pal, tiles | 0x2000, (int16)x, (int16)y);
  }
  return drawkey(7, sm, pal, tiles, (int16)x, (int16)y);
}

/* objetos de sprite ($B4:BD32): explosiones sueltas; tipo 10 de las claves de sprites */
void DrawSpriteObjSpritemap(uint16 sm, uint16 x, uint16 y, uint16 pal, uint16 tiles) {
  if (md_zebes && zebes_obj_draw(sm, pal, tiles | 0x4000, (int16)x, (int16)y)) return;   /* Zebes (mkzobj.py) */
  if (!drawkey(10, sm, pal, tiles, (int16)x, (int16)y)) missing(10, sm, pal, tiles);
}

void DrawEprojSpritemap(uint16 sm, uint16 x, uint16 y, uint16 g) {  // 0x818C0A
  if (md_zebes && zebes_obj_draw(sm, g, 0x8000, (int16)x, (int16)y)) return;
  if (!drawkey(2, sm, g, 0, (int16)x, (int16)y)) missing(2, sm, g, 0);
}

/* DrawLowPriorityEprojs / DrawHighPriorityEprojs ($86:8390/83B2) enteros en la Genesis: el recorrido de los 18
   proyectiles, la prueba de pantalla del SNES y el dibujo con los registros de cada uno recordados por lugar (el
   spritemap de un proyectil cambia poco): sin búsqueda en la tabla ni llamadas por proyectil. bx/by = temblor -
   cámara. La lista de sprites que sale es la misma que con DrawEprojSpritemap. */
struct EpCache { uint16 sm, g; const uint16 *rec; };
struct EpCache ep_cache[18] __attribute__((used));
/* proyectil v (índice*2) sin registros recordados: se buscan en la tabla de la sala (0: no está) */
const uint16 *zebes_obj_find(uint16 sm, uint16 pal, uint16 tiles);
const uint16 *zebes_obj_find_cached(uint16 sm, uint16 pal, uint16 tiles);
uint8 zebes_obj_page(void);
static uint8 ep_zebes;                          /* md_draw_eprojs en Zebes: claves de los objetos de la sala */
static const uint16 kNoRecs[1] = { 0 };          /* (lista vacía: md_putrecs no dibuja nada) */
uint32 ep_lookup(uint16 v2, uint16 sm, uint16 g, int16 x, int16 y) {
  if (sm == 0x8000) return 0;                   /* $8D:8000: spritemap vacío (el proyectil aún sin instrucción) */
  struct EpCache *c = &ep_cache[v2 >> 1];
  /* clave por cuadro (Kraid: las rocas): ep_cache la recuerda con el bit 31 (número de la entrada); se dibuja aquí,
     desde la página del depósito, con el lugar sumado (md_zebes.c, zebes_ep_draw), sin copiar sus registros */
  extern void zebes_ep_draw(uint16 n, int16 x, int16 y);
  extern uint16 ep_cur_idx;
  ep_cur_idx = v2;
  if (ep_zebes && ((uint32)c->rec & 0x80000000u) && c->sm == sm && c->g == g) {
    zebes_ep_draw((uint16)(uint32)c->rec, x, y);
    return (uint32)kNoRecs;
  }
  const uint16 *r = ep_zebes ? zebes_obj_find_cached(sm, g, 0x8000) : find_key_q(2, sm, g, 0);
  if (!r) { missing(2, sm, g, 0); return 0; }
  if (ep_zebes) {
    extern int16 zebes_ep_frozen(const uint16 *r);
    int16 n = zebes_ep_frozen(r);
    if (n == -2) return 0;
    if (n >= 0) {
      c->sm = sm; c->g = g; c->rec = (const uint16 *)(0x80000000u | (uint16)n);
      zebes_ep_draw((uint16)n, x, y);
      return (uint32)kNoRecs;
    }
  }
  c->sm = sm; c->g = g; c->rec = r;
  return (uint32)r;
}
/* md_putrecs: los registros de sprites de a0 en x = d0, y = d1 (en pantalla), como el final de md_drawkey.
   Conserva todo menos d0, d1, a0, a1. */
__asm__(
  "    .text\n"
  "    .global md_putrecs\n"
  "md_putrecs:\n"
  "    movem.l %d2/%d4-%d7/%a2,-(%sp)\n"
  "    bsr md_putrecs_ns\n"
  "    movem.l (%sp)+,%d2/%d4-%d7/%a2\n"
  "    rts\n"
  /* md_putrecs_ns: lo mismo sin guardar d2/d4-d7/a2 (los guarda quien llama: zfrz_put, md_zebes.c) */
  "    .global md_putrecs_ns\n"
  "md_putrecs_ns:\n"
  "    move.w %d0,%d6\n"
  "    move.w %d1,%d7\n"
  "    move.w (%a0)+,%d5\n"                   /* n */
  "    beq 8f\n"
  "    movea.l sp_ptr,%a1\n"
  "    moveq #-31,%d4\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    cmp.w %d4,%d0\n"
  "    blt 20f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    cmp.w #224,%d0\n"
  "    bge 21f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    cmp.w #-31,%d0\n"
  "    blt 22f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    cmp.w #256,%d0\n"
  "    bge 23f\n"
  "    move.w %d5,%d0\n"
  "    lsl.w #3,%d0\n"
  "    lea (%a1,%d0.w),%a2\n"
  "    cmpa.l spr_end,%a2\n"
  "    bhi 23f\n"
  "    add.w #129,%d7\n"
  "    add.w #128,%d6\n"
  "    move.l %a1,%d2\n"
  "    sub.l spr,%d2\n"
  "    lsr.w #3,%d2\n"
  "    addq.w #1,%d2\n"
  "    subq.w #1,%d5\n"
  "6:  move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w (%a0)+,%d0\n"
  "    or.w %d2,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    addq.w #1,%d2\n"
  "    move.w (%a0)+,(%a1)+\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    dbra %d5,6b\n"
  "    move.l %a1,sp_ptr\n"
  "8:  rts\n"
  "20: addq.l #2,%a0\n"
  "21: addq.l #2,%a0\n"
  "22: addq.l #2,%a0\n"
  "23: movem.l %d3/%a3,-(%sp)\n"
  "    move.l spr_end,%a3\n"
  "    move.w #224+31,%d3\n"
  "    move.l %a1,%d2\n"
  "    sub.l spr,%d2\n"
  "    lsr.w #3,%d2\n"
  "    addq.w #1,%d2\n"
  "    subq.w #1,%d5\n"
  "10: move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    move.w %d0,%d1\n"
  "    add.w #31,%d1\n"
  "    cmp.w %d3,%d1\n"
  "    bcc 11f\n"
  "    move.w 4(%a0),%d1\n"
  "    add.w %d6,%d1\n"
  "    move.w %d1,%a2\n"
  "    add.w #31,%d1\n"
  "    cmp.w #287,%d1\n"
  "    bcc 11f\n"
  "    cmpa.l %a3,%a1\n"
  "    beq 12f\n"
  "    add.w #129,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w (%a0),%d0\n"
  "    or.w %d2,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    addq.w #1,%d2\n"
  "    move.w 2(%a0),(%a1)+\n"
  "    move.w %a2,%d0\n"
  "    add.w #128,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "11: addq.l #6,%a0\n"
  "    dbra %d5,10b\n"
  "12: move.l %a1,sp_ptr\n"
  "    movem.l (%sp)+,%d3/%a3\n"
  "    rts\n");

/* md_putrecs_t: lo mismo, con d4 sumado al atributo de cada sprite (el tile de un lugar del depósito por cuadro,
   md_zebes.c: sin una segunda pasada por los sprites ya escritos) */
__asm__(
  "    .text\n"
  "    .global md_putrecs_t\n"
  "md_putrecs_t:\n"
  "    movem.l %d2/%d5-%d7/%a2,-(%sp)\n"
  "    move.w %d0,%d6\n"
  "    move.w %d1,%d7\n"
  "    move.w (%a0)+,%d5\n"                   /* n */
  "    beq 8f\n"
  "    movea.l sp_ptr,%a1\n"
    "    move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    cmp.w #-31,%d0\n"
  "    blt 20f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    cmp.w #224,%d0\n"
  "    bge 21f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    cmp.w #-31,%d0\n"
  "    blt 22f\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    cmp.w #256,%d0\n"
  "    bge 23f\n"
  "    move.w %d5,%d0\n"
  "    lsl.w #3,%d0\n"
  "    lea (%a1,%d0.w),%a2\n"
  "    cmpa.l spr_end,%a2\n"
  "    bhi 23f\n"
  "    add.w #129,%d7\n"
  "    add.w #128,%d6\n"
  "    move.l %a1,%d2\n"
  "    sub.l spr,%d2\n"
  "    lsr.w #3,%d2\n"
  "    addq.w #1,%d2\n"
  "    subq.w #1,%d5\n"
  "6:  move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w (%a0)+,%d0\n"
  "    or.w %d2,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    addq.w #1,%d2\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d4,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w (%a0)+,%d0\n"
  "    add.w %d6,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    dbra %d5,6b\n"
  "    move.l %a1,sp_ptr\n"
  "8:  movem.l (%sp)+,%d2/%d5-%d7/%a2\n"
  "    rts\n"
  "20: addq.l #2,%a0\n"
  "21: addq.l #2,%a0\n"
  "22: addq.l #2,%a0\n"
  "23: movem.l %d3/%a3,-(%sp)\n"
  "    move.l spr_end,%a3\n"
  "    move.w #224+31,%d3\n"
  "    move.l %a1,%d2\n"
  "    sub.l spr,%d2\n"
  "    lsr.w #3,%d2\n"
  "    addq.w #1,%d2\n"
  "    subq.w #1,%d5\n"
  "10: move.w (%a0)+,%d0\n"
  "    add.w %d7,%d0\n"
  "    move.w %d0,%d1\n"
  "    add.w #31,%d1\n"
  "    cmp.w %d3,%d1\n"
  "    bcc 11f\n"
  "    move.w 4(%a0),%d1\n"
  "    add.w %d6,%d1\n"
  "    move.w %d1,%a2\n"
  "    add.w #31,%d1\n"
  "    cmp.w #287,%d1\n"
  "    bcc 11f\n"
  "    cmpa.l %a3,%a1\n"
  "    beq 12f\n"
  "    add.w #129,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w (%a0),%d0\n"
  "    or.w %d2,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    addq.w #1,%d2\n"
  "    move.w 2(%a0),%d0\n"
  "    add.w %d4,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "    move.w %a2,%d0\n"
  "    add.w #128,%d0\n"
  "    move.w %d0,(%a1)+\n"
  "11: addq.l #6,%a0\n"
  "    dbra %d5,10b\n"
  "12: move.l %a1,sp_ptr\n"
  "    movem.l (%sp)+,%d3/%a3\n"
  "    movem.l (%sp)+,%d2/%d5-%d7/%a2\n"
  "    rts\n");

/* DrawLowPriorityEprojs / DrawHighPriorityEprojs ($86:8390/83B2) enteros en la Genesis, a mano: el recorrido de los
   18 proyectiles, la prueba de pantalla del SNES y el dibujo con los registros de cada uno recordados por lugar (el
   spritemap de un proyectil cambia poco). bx/by = temblor - cámara. La lista de sprites que sale es la misma que con
   DrawEprojSpritemap (comprobado con MD_SPRSUM). C: md_draw_eprojs(prio, bx, by). */
__asm__(
  "    .text\n"
  "    .global md_draw_eprojs_asm\n"
  "md_draw_eprojs_asm:\n"
  "    movem.l %d2-%d7/%a2-%a6,-(%sp)\n"   /* 44 bytes: argumentos en 48, 52, 56 (palabra baja +2) */
  "    move.w 50(%sp),%d2\n"                /* prio */
  "    move.w 54(%sp),%d3\n"                /* bx */
  "    move.w 58(%sp),%d4\n"                /* by */
  "    lea eproj_id,%a2\n"                    /* (bases: un solo índice, d5) */
  "    lea eproj_properties,%a3\n"
  "    lea eproj_x_pos,%a4\n"
  "    lea eproj_y_pos,%a5\n"
  "    lea ep_cache,%a6\n"
  "    moveq #34,%d5\n"
  "1:  tst.w (%a2,%d5.w)\n"
  "    beq 9f\n"
  "    move.w (%a3,%d5.w),%d0\n"
  "    and.w #0x1000,%d0\n"
  "    cmp.w %d2,%d0\n"
  "    bne 9f\n"
  "    move.w (%a4,%d5.w),%d6\n"
  "    add.w %d3,%d6\n"                     /* x */
  "    move.w %d6,%d0\n"
  "    add.w #128,%d0\n"
  "    and.w #0xFE00,%d0\n"
  "    bne 9f\n"
  "    move.w (%a5,%d5.w),%d1\n"
  "    add.w %d4,%d1\n"                     /* y */
  "    move.w %d1,%d0\n"
  "    and.w #0xFF00,%d0\n"
  "    beq 2f\n"
  "    move.w %d1,%d0\n"
  "    add.w #128,%d0\n"
  "    and.w #0xFE00,%d0\n"
  "    bne 9f\n"
  "2:  lea eproj_spritemap_ptr,%a0\n"
  "    move.w (%a0,%d5.w),%d0\n"            /* spritemap */
  "    lea eproj_gfx_idx,%a0\n"
  "    move.w (%a0,%d5.w),%d7\n"            /* tiles y paleta */
  "    move.w %d5,%d1\n"
  "    add.w %d1,%d1\n"
  "    add.w %d1,%d1\n"
  "    lea (%a6,%d1.w),%a0\n"              /* su entrada de ep_cache (8 bytes) */
  "    move.l 4(%a0),%d1\n"
  "    beq 5f\n"
  "    cmp.w (%a0),%d0\n"
  "    bne 5f\n"
  "    cmp.w 2(%a0),%d7\n"
  "    bne 5f\n"
  "    tst.l %d1\n"
  "    bmi 6f\n"                            /* (por cuadro: zebes_ep_draw, sin ep_lookup) */
  "    movea.l %d1,%a0\n"
  "4:  move.w (%a5,%d5.w),%d1\n"
  "    add.w %d4,%d1\n"
  "    move.w %d6,%d0\n"
  "    jsr md_putrecs\n"
  "9:  subq.w #2,%d5\n"
  "    bpl 1b\n"
  "    movem.l (%sp)+,%d2-%d7/%a2-%a6\n"
  "    rts\n"
  "6:  move.w %d1,%d7\n"                   /* n (la entrada de la caché) */
  "    move.w %d1,%d0\n"
  /* (zfrz_put lee frz_hc, frz_pend y los registros de la zona del jefe, que solo se llevan en las salas por cuadro:
     en las demás, como el polvo del despegue en el juego común, dibujaba lo que quedara ahí: sprites basura) */
  "    tst.b frz_stream\n"
  "    beq 7f\n"
  "    move.w (%a5,%d5.w),%d1\n"
  "    add.w %d4,%d1\n"
  "    movea.w %d1,%a1\n"                    /* y */
  "    move.w %d6,%d1\n"                     /* x */
  "    jsr zfrz_put\n"                       /* (md_zebes.c: con el lugar ya puesto) */
  "    tst.w %d0\n"
  "    bne 9b\n"
  "7:  move.w (%a5,%d5.w),%d0\n"                   /* si no: zebes_ep_draw(n, x, y) */
  "    add.w %d4,%d0\n"
  "    ext.l %d0\n"
  "    move.l %d0,-(%sp)\n"
  "    move.w %d6,%d0\n"
  "    ext.l %d0\n"
  "    move.l %d0,-(%sp)\n"
  "    moveq #0,%d1\n"
  "    move.w %d7,%d1\n"
  "    move.l %d1,-(%sp)\n"
  "    move.w %d5,ep_cur_idx\n"                /* (el proyectil: su respaldo, md_zebes.c) */
  "    jsr zebes_ep_draw\n"
  "    lea 12(%sp),%sp\n"
  "    bra 9b\n"
  "5:  move.w (%a5,%d5.w),%d1\n"                 /* ep_lookup(v2, sm, g, x, y) */
  "    add.w %d4,%d1\n"
  "    ext.l %d1\n"
  "    move.l %d1,-(%sp)\n"
  "    move.w %d6,%d1\n"
  "    ext.l %d1\n"
  "    move.l %d1,-(%sp)\n"
  "    move.l %d7,-(%sp)\n"
  "    move.l %d0,-(%sp)\n"
  "    move.l %d5,-(%sp)\n"
  "    jsr ep_lookup\n"
  "    lea 20(%sp),%sp\n"
  "    tst.l %d0\n"
  "    beq 9b\n"
  "    movea.l %d0,%a0\n"
  "    bra 4b\n");
void md_draw_eprojs_asm(uint16 prio, uint16 bx, uint16 by);
void map_page_ext(uint8 p);
void md_draw_eprojs_body(uint16 prio, uint16 bx, uint16 by);
/* Mother Brain muere con el hiperrayo: hasta 12 explosiones (CB13, 4 sprites cada una) en la pasada de los
   proyectiles de arriba. El SNES tiene 128 sprites; en la Genesis (64) al rayo le quedaban 10-20 y salía a trozos
   (en la huida, sin explosiones, entero). Como en los juegos de la Genesis, parpadean: en cada cuadro se dibuja la
   mitad (las pares o las impares, alternando). Solo el dibujo: las que no tocan llevan el bit de la otra pasada
   (0x1000) mientras se dibuja y después vuelven como estaban. on: 1 marca, 0 restaura. */
NT_LATE __attribute__((noinline, optimize("Os"))) static uint8 ep_flicker(uint8 on) {
  static uint8 ph;
  static uint32 marked;
  if (!on) {
    for (uint16 i = 0; i < 18; i++) if (marked & (1UL << i)) eproj_properties[i] &= ~0x1000;
    marked = 0;
    return 0;
  }
  if (boss_id != 10 || !hyper_beam_flag) return 0;
  uint16 n = 0;
  for (uint16 i = 0; i < 18; i++) if (eproj_id[i] && !(eproj_properties[i] & 0x1000)) n++;
  if (n < 6) return 0;
  ph ^= 1;
  for (uint16 i = 0, k = 0; i < 18; i++)
    if (eproj_id[i] && !(eproj_properties[i] & 0x1000) && ((k++ ^ ph) & 1)) {
      eproj_properties[i] |= 0x1000; marked |= 1UL << i;
    }
  return 1;
}
void md_draw_eprojs(uint16 prio, uint16 bx, uint16 by) {
  if (!prio && boss_id == 10 && ep_flicker(1)) {
    md_draw_eprojs_body(prio, bx, by);
    ep_flicker(0);
    return;
  }
  md_draw_eprojs_body(prio, bx, by);
}
NT_LATE __attribute__((noinline, optimize("Os"))) void md_draw_eprojs_body(uint16 prio, uint16 bx, uint16 by) {
  uint8 zp = md_zebes ? zebes_obj_page() : 0xFF;
  if (zp == 0xFF) { ep_zebes = 0; md_draw_eprojs_asm(prio, bx, by); return; }
  extern uint8 md_cur_page;
  uint8 lp = md_cur_page;
  ep_zebes = 1;
  map_page_ext(zp);
  md_draw_eprojs_asm(prio, bx, by);
  map_page_ext(lp);
}

void DrawA6Spritemap(uint16 sm, uint16 x, uint16 y, uint16 a) {  // 0xA6DC13: posición en la sala
  /* Zebes (Ridley de Norfair): las claves de los objetos de la sala (mkzkeys.py: enemy A6 sm paleta 0000) */
  if (md_zebes && zebes_obj_draw(sm, a, 0, (int16)(x - layer1_x_pos), (int16)(y - layer1_y_pos))) return;
  if (md_zebes && !a && room_is_boss() &&                       /* destello: con su paleta (la 7: 0x0E00) y la 0 */
      zebes_obj_draw(sm, 0x0E00, 0, (int16)(x - layer1_x_pos), (int16)(y - layer1_y_pos))) { boss_flash_req = 0x87; return; }
  if (!drawkey(3, sm, a, 0, (int16)(x - layer1_x_pos), (int16)(y - layer1_y_pos))) missing(3, sm, a, 0);
}

void DrawA6SpritemapScreen(uint16 sm, uint16 x, uint16 y, uint16 chr) {  // DrawSpritemap ($81:879F): ya en pantalla
  if (sm == g_room->door_sm) { door_seen = 1; return; }   /* la puerta cerrada de la sala de Ridley: fondo */
  if (!drawkey(6, sm, chr, 0, (int16)x, (int16)y)) missing(6, sm, chr, 0);
}

uint8 zebes_obj_draw(uint16 sm, uint16 pal, uint16 tiles, int16 x, int16 y);
/* contador de la huida: DrawSpritemap($80, sm, x, y, 0x0A00) */
void DrawTimerSpritemap(uint16 sm, uint16 x, uint16 y) {  // 0x809FB3
  /* (Zebes: en las claves de los objetos de la sala, mkzobj.TIMER_KEYS) */
  if (md_zebes && zebes_obj_draw(sm, 0x0A00, 0xC002, (int16)x, (int16)y)) return;
  if (!drawkey(8, sm, 0x0A00, 0, (int16)x, (int16)y)) missing(8, sm, 0x0A00, 0);
}

/* texto de la huida (EMERGENCY...): celdas del BG3 del SNES (tilemap en 0x5000, 32 de ancho) que la Genesis pone en
   el plano A de la sala de Ridley, donde no hay nada, con las letras del HUD */
#define TEXT_MAX 128
static uint16 text_q[TEXT_MAX][2], text_ql[TEXT_MAX][2];   /* del vblank, de la lógica */
static uint8 text_n, text_nl;
/* en español (kEscEsCeres / kEscEsZebes, mkhuida_es.py): la letra inglesa de la celda dst se cambia por las letras
   españolas que le tocan (out: celda y palabra; 0xFFFF: dst no es de ninguna línea inglesa, se deja como está) */
uint16 esc_es(const uint16 *t, uint16 dst, uint16 (*out)[2], uint16 max) {
  uint16 n = 0, hit = 0;
  for (; t[0]; t += 4 + t[1] + t[3]) {
    uint16 i = dst - t[0];
    if (i >= t[1]) continue;
    hit = 1;
    uint16 m = t[4 + i];
    for (uint16 j = m >> 8; j < (m & 0xFF) && n < max; j++)
      if (t[4 + t[1] + j]) { out[n][0] = t[2] + j; out[n][1] = t[4 + t[1] + j]; n++; }
  }
  return hit ? n : 0xFFFF;
}

static void esc_cell(uint16 dst, uint16 word);
void EscapeTextCell(uint16 dst, uint16 word) {
  if (g_lang) {
    uint16 o[8][2], n = esc_es(kEscEsCeres, dst, o, 8);
    if (n != 0xFFFF) {
      for (uint16 i = 0; i < n; i++) esc_cell(o[i][0], o[i][1]);
      return;
    }
  }
  esc_cell(dst, word);
}
static void esc_cell(uint16 dst, uint16 word) {
  if (text_nl < TEXT_MAX) {
    uint16 row = (dst - 0x5000) >> 5, col = dst & 31;
    text_ql[text_nl][0] = MD_VRAM_PLANE_A + (row * g_room->plane_w + col) * 2;
    int lo = 0, hi = ESC_TEXT_N - 1;               /* kEscText: pares ordenados por palabra */
    while (lo <= hi) {
      int mid = (lo + hi) >> 1;
      uint16 w = kEscText[mid * 2];
      if (w == word) {
        text_ql[text_nl][1] = kEscText[mid * 2 + 1];
        text_nl++;
        return;
      }
      if (w < word) lo = mid + 1; else hi = mid - 1;
    }
  }
}

uint8 zebes_obj_draw(uint16 sm, uint16 pal, uint16 tiles, int16 x, int16 y);
void DrawGrappleOrProjectileSpritemap(uint16 sm, uint16 x, uint16 y);
void DrawProjectileSpritemap(uint16 k, uint16 x, uint16 y) {  // 0x818A4B
  DrawGrappleOrProjectileSpritemap(projectile_spritemap_pointers[k >> 1], x, y);
}

/* rayos (docs/57): un juego de claves común a todas las salas de Zebes (mkmd.beam_common, en la parte fija) para
   los spritemaps hechos solo con los 8 tiles del rayo (todas las combinaciones, cargados o no, SBA, ecos). Esos tiles
   van en BEAM_TILE (VRAM 0xEA00) y son los de la combinación equipada: el juego los cambia en
   UpdateBeamTilesAndPalette ($90:AC8D: kBeamTilePtrs -> VRAM $6300), aquí ya convertidos (kBeamTiles); sus colores
   son los 9-13 de la línea 3 (palette_buffer[225-229]). */
static const uint8 *beam_dma, *beam_dmal;
static uint8 hyper_vram;
/* las copias de los tiles del rayo para sprites grandes (mkmd.beam_copies, docs/57): la combinación que subió el
   vblank a BEAMC_TILE (0xFF: ninguna) y la que va a subir */
static uint8 beamc_on = 0xFF, beamc_l = 0xFF, beamc_v = 0xFF;
static uint16 beam_km;                            /* (la clave que encontró beam_find: beamc_put) */
void BeamTiles(uint16 combo) {
  if (combo < BEAM_COMBOS) { beam_dmal = kBeamTiles + combo * 256; beamc_l = intro_on || cine_stage ? 0xFF : (uint8)combo; }
  hyper_vram = 0;                                 /* (beam_put: las copias del hiperrayo, con la subida) */
}
/* (el vblank, con los tiles del rayo) los tiles 185-222 (entre el HUD y el cañón) no los usa nadie en las salas de
   Zebes; la intro, Ceres y las cinemáticas sí: ahí no se suben y lo que haya se da por perdido */
NT_LATE __attribute__((noinline, optimize("Os"))) static void beamc_upload(void) {
  uint8 c = beamc_v;
  beamc_v = 0xFF;
  beamc_on = 0xFF;
  if (c >= BEAM_COMBOS || !md_zebes || cine_stage || intro_on) return;
  uint8 lp = md_cur_page;                         /* (en la página BEAMC_PAGE) */
  map_page_ext(BEAMC_PAGE);
  if (kBeamCN[c]) {
    vdp_dma_vram(kBeamCTiles + (uint32)kBeamCOff[c] * 32, BEAMC_TILE * 32, kBeamCN[c] * 16);
    beamc_on = c;
  }
  map_page_ext(lp);
}
/* la clave de beam_find (beam_km) con las copias de la combinación que está en la VRAM: la dibuja (con la página
   BEAMC_PAGE puesta) y devuelve cuántos sprites, o 0 si no tiene */
void md_put_recs(const uint16 *r, int16 x, int16 y);
NT_LATE __attribute__((noinline, optimize("Os"))) static uint16 beamc_put(int16 x, int16 y) {
  if (beamc_on >= BEAM_COMBOS || !(kBeamCHas[beamc_on * BEAMC_HASW + (beam_km >> 4)] >> (beam_km & 15) & 1)) return 0;
  uint8 lp = md_cur_page;
  map_page_ext(BEAMC_PAGE);
  uint16 o = kBeamCMap[beamc_on * BEAM_KEYS + beam_km], n = 0;
  if (o) {
    const uint16 *r = kBeamCRecs + o - 1;
    n = r[0];
    md_put_recs(r, x, y);
  }
  map_page_ext(lp);
  return n;
}
NT_LATE __attribute__((noinline, optimize("Os"))) static void hyper_upload(const uint8 *t) {
  if (t == kBeamTiles + HYPER_COMBO * 256 && room_ptr == 0xDD58) {
    vdp_dma_vram(kHyperTiles, HYPER_TILE * 32, HYPER_TILES * 16); hyper_vram = 1;
  }
}
static const uint16 *beam_find(uint16 sm) {
  int lo = 0, hi = BEAM_KEYS - 1;
  while (lo <= hi) {
    int m = (lo + hi) >> 1;
    if (kBeamKeySm[m] == sm) { beam_km = (uint16)m; return kBeamRecs + kBeamKeyRec[m]; }
    if (kBeamKeySm[m] < sm) lo = m + 1; else hi = m - 1;
  }
  return 0;
}

/* lugar para el jefe: el SNES tiene 128 sprites y la Genesis 64. El orden del SNES (DrawSamusEnemiesAndProjectiles)
   pone los objetos, las explosiones y los disparos de Samus antes que los enemigos de las capas 4-7; con los Torizos
   (boss_id 2), Ridley (5), Botwoon (9) y Mother Brain (10) los disparos llenaban la lista y lo último del jefe no
   salía (la cabeza y el cuello de Mother Brain, parte del torso del Golden Torizo). Ahí los disparos de Samus
   (DrawPlayerExplosions2, con las estelas) dejan libres los lugares que usó en el cuadro anterior lo que va después
   (boss_need: Mother Brain y el Golden Torizo, 26-40 sprites) y lo de antes de Samus (objetos, explosiones,
   proyectiles de abajo; no con Botwoon: su cuerpo son proyectiles), 12 más (Samus, 10): pierden sprites ellos, el
   jefe no. Con 40 fijos el rayo de Samus salía a trozos aunque sobraran lugares. Los llaman game.c y samus_move.c en lugar de los originales: así lo de antes
   no cambia de tamaño y lo nuevo queda al final de lo fijo (NT_LATE: las direcciones de lo que se copia por DMA no
   se corren, y con ellas los tiempos) */
void DrawSpriteObjects(void);
void DrawLowPriorityEprojs(void);
static uint8 beam_ph;                /* (beam_put, más abajo) */
static uint8 boss_need, proj_end;   /* lo que usó el jefe en el cuadro anterior; dónde terminaron los disparos */
/* el hiperrayo en la pelea final: los sprites que pidieron sus disparos en el cuadro anterior (beam_put). Antes de
   Samus van los objetos de sprite (el destello del cañón al disparar: 10 sprites de 8x8) y los proyectiles de abajo
   (la baba de Mother Brain); con Samus (13) y lo del jefe (34) llenaban los 64 y el rayo, que va después de Samus,
   no salía nada en 1 de cada 3 cuadros disparando. Con el hiperrayo esos lugares quedan para el rayo: pierde
   sprites el destello, que dura unos cuadros, y no el disparo */
static uint8 hyper_want, hyper_acc;
NT_LATE __attribute__((optimize("Os"))) static void boss_cap(uint16 mask, uint8 more) {   /* (solo con boss_id: fuera de los jefes, una comparación) */
  if (boss_id >= 16 || !((mask >> boss_id) & 1)) return;   /* (2, 5, 9 y 10 solo en Zebes) */
  GenSpr *lim = spr + MAX_SPR - (boss_need ? boss_need : 40) - more;
  spr_end = sp_ptr > lim ? sp_ptr : lim;
}
NT_LATE __attribute__((optimize("Os"))) void md_cap_DrawSpriteObjects(void) {
  if (boss_id) boss_cap(0x0424, 12 + (boss_id == 10 && hyper_beam_flag ? hyper_want : 0));
  DrawSpriteObjects();
}
/* el destello del cañón (HandleChargingBeamGfxAudio, antes de Samus): con el hiperrayo, hasta donde deja lugar a
   Samus (13) y a los disparos del cuadro anterior (hyper_want); después, como siempre */
void HandleChargingBeamGfxAudio(void);
NT_LATE __attribute__((optimize("Os"))) void md_cap_HandleChargingBeamGfxAudio(void) {
  if (boss_id == 10 && hyper_beam_flag) {
    GenSpr *lim = spr + MAX_SPR - boss_need - hyper_want - 13;
    spr_end = sp_ptr > lim ? sp_ptr : lim;
  }
  HandleChargingBeamGfxAudio();
  spr_end = spr + MAX_SPR;
}
NT_LATE __attribute__((optimize("Os"))) void md_cap_DrawLowPriorityEprojs(void) {
  DrawLowPriorityEprojs();
  spr_end = spr + MAX_SPR;
}
NT_LATE __attribute__((optimize("Os"))) void md_cap_DrawPlayerExplosions2(void) {
  if (boss_id) boss_cap(0x0624, 0);
  DrawPlayerExplosions2();
  spr_end = spr + MAX_SPR;
  proj_end = (uint8)(sp_ptr - spr);
}
/* (md_main.c, en lugar de md_publish) lo que vino después de los disparos (el jefe, los demás enemigos, los proyectiles
   de arriba) más 4 de margen; si la lista se llenó, quizá faltó algo del jefe: 4 más en el cuadro siguiente */
NT_LATE __attribute__((optimize("Os"))) void md_cap_publish(void) {
  beam_ph ^= 1;
  hyper_want = hyper_acc; hyper_acc = 0;
  if (boss_id) {
    if (nspr >= MAX_SPR) { if (boss_need < 48) boss_need += 4; }
    /* (con el hiperrayo, la pelea final: el jefe varía poco de un cuadro a otro y los 3 de margen eran los que le
       faltaban al rayo, que salía cortado) */
    else boss_need = (uint8)(nspr - proj_end + (boss_id == 10 && hyper_beam_flag ? 1 : 4));
  }
  md_publish();
}

/* un spritemap de $93 (proyectiles de Samus y el destello de la carga, DrawBeamGrappleSpritemap $81:8A37) */
/* el hiperrayo en la pelea final (boss_cap): si sus piezas no entran todas en la lista, un cuadro sí y otro no van
   al revés, así las que faltan no son siempre las mismas: el rayo parpadea en lugar de salir cortado (el SNES tiene
   128 sprites; con 64, la diagonal de 10 piezas no entra con Mother Brain entera en pantalla) */
/* el hiperrayo con sus copias de tiles (mkmd.HYPER_BLOCKS: en la sala de Mother Brain, desde HYPER_TILE): cada
   tramo recto o en escalera del disparo es un solo sprite grande, volteado entero para las otras direcciones. Con las
   piezas de 8x8 un disparo en diagonal eran 5-10 sprites y con Mother Brain no entraban en los 64; así son 2-3.
   hyper_vram: las copias están en la VRAM (las sube el vblank con los tiles del rayo, mientras sea el de la
   combinación del hiperrayo en esa sala; cualquier otra subida del rayo las da por perdidas) */
NT_LATE __attribute__((noinline, optimize("Os"))) static const uint16 *hyper_find(uint16 sm) {
  int lo = 0, hi = HYPER_KEYS - 1;
  while (lo <= hi) {
    int m = (lo + hi) >> 1;
    if (kHyperKeySm[m] == sm) return kBeamRecs + kHyperKeyRec[m];
    if (kHyperKeySm[m] < sm) lo = m + 1; else hi = m - 1;
  }
  return 0;
}
NT_LATE __attribute__((noinline, optimize("Os"))) static void beam_put(uint16 sm, const uint16 *r, int16 x, int16 y) {
  /* (todos los rayos: los tramos rectos, verticales y en escalera en sprites grandes volteados enteros; en la pelea
     final, el hiperrayo con sus copias manda) */
  if (!(boss_id == 10 && hyper_beam_flag) && beamc_put(x, y)) return;
  if (boss_id == 10 && hyper_beam_flag) {
    if (hyper_vram) { const uint16 *h = hyper_find(sm); if (h) r = h; }
    if (hyper_acc < 24) hyper_acc += (uint8)r[0];   /* (md_cap_HandleChargingBeamGfxAudio, el cuadro siguiente) */
  }
  uint16 n = r[0];
  if (beam_ph && boss_id == 10 && hyper_beam_flag && sp_ptr + n > spr_end) {
    uint16 one[9] = { 1, r[1], r[2], r[3], r[4] };    /* (de a una pieza, de la última a la primera) */
    for (uint16 i = n; i--; ) {
      for (uint16 j = 0; j < 4; j++) one[5 + j] = r[5 + 4 * i + j];
      md_put_recs(one, x, y);
    }
    return;
  }
  md_put_recs(r, x, y);
}
void DrawGrappleOrProjectileSpritemap(uint16 sm, uint16 x, uint16 y) {  // 0x818A5F
  if (intro_on) { it_draw(INTRO_KIND_PROJ, sm, 0, (int16)x, (int16)y); return; }
  if (md_zebes) {
    const uint16 *r = beam_find(sm);
    if (r) { beam_put(sm, r, (int16)x, (int16)y); return; }
    /* misiles, bombas y explosiones con los colores de la sala (mkzobj.py: clave sm, 0, 0xC000) */
    if (zebes_obj_draw(sm, 0, 0xC000, (int16)x, (int16)y)) return;
  }
  GenSpr *s0 = sp_ptr;
  if (!drawkey(4, sm, 0, 0, (int16)x, (int16)y)) missing(4, sm, 0, 0);
  if (md_zebes)                                   /* Zebes: el rayo usa la línea 3 (debajo del HUD: sus colores) */
    for (GenSpr *s = s0; s < sp_ptr; s++)
      if ((s->attr & 0x6000) == 0x2000) s->attr |= 0x6000;
}

/* cañón del brazo abierto ($90:C663): un sprite de 8x8 con un tile que el juego copia de $9A según la dirección y el
   cuadro; aquí ese tile va en ARM_TILE (justo antes de los de Samus) y se copia en el vblank si cambió */
#define ARM_TILE (SAMUS_BASE - 1)
static uint16 arm_src_shown = 0xFFFF;
static const uint8 *arm_dma, *arm_dmal;
void DrawArmCannon(int16 x, int16 y, uint16 attr, uint16 src) {
  if (src != arm_src_shown) {
    int lo = 0, hi = ARM_CANNON_TILES - 1;
    while (lo <= hi) {
      int m = (lo + hi) >> 1;
      if (kArmCannonSrc[m] == src) { arm_dmal = kArmCannonTiles + m * 32; arm_src_shown = src; break; }
      if (kArmCannonSrc[m] < src) lo = m + 1; else hi = m - 1;
    }
  }
  if (x < 0 || y >= 224 || sp_ptr == spr + MAX_SPR) return;
  GenSpr *s = sp_ptr++;
  s->y = y + 129;
  s->size_link = (uint16)(s - spr + 1);
  s->attr = (uint16)((((attr >> 12) & 3) == 3 ? 0x8000 : 0) | (2 << 13) | (((attr >> 15) & 1) << 12) |
                     (((attr >> 14) & 1) << 11) | ARM_TILE);
  s->x = x + 128;
}

/* rayo gancho (grapple.c, docs/56): los segmentos y la punta son sprites de 8x8 con tiles que el SNES copia de $9A
   cada cuadro (UpdateGrappleBeamTiles $9B:BFBD: el punto, 4 cuadros, y 4 tiles de segmento según el ángulo) a los
   tiles 0x20-0x24 de los sprites. Esos tiles solo usan el color 15 de la paleta 5 (palette_buffer[223], que el gancho
   pone en 0x7F91): aquí son una máscara (kGrappleSnesTiles, mkdata) que se pinta con el lugar de la CRAM que sale de
   ese color (o, si la sala no lo usa, el color de la CRAM más parecido) y va a GRAPPLE_TILE (5 tiles al final de 0xF000; son del haz
   del ojo: en esas salas no se dibuja). */
#define GRAPPLE_TILE 2043
uint8 zebes_eye_room(void);
static uint16 gr_point = 0xFFFF, gr_beam = 0xFFFF;
static uint8 gr_slot = 0xFF;
static uint8 gr_tiles[5][32] __attribute__((aligned(2)));
static volatile uint8 gr_dirty, gr_dirty_l;

static void gr_conv(uint8 *dst, const uint8 *b, uint8 nib) {   /* tile del SNES (4 bits por planos) -> Genesis */
  for (int y = 0; y < 8; y++) {
    uint8 m = b[2 * y] | b[2 * y + 1] | b[16 + 2 * y] | b[17 + 2 * y];   /* (todos los píxeles usados son el 15) */
    for (int x = 0; x < 8; x += 2) {
      uint8 v = 0;
      if (m & (0x80 >> x)) v |= nib << 4;
      if (m & (0x40 >> x)) v |= nib;
      dst[4 * y + (x >> 1)] = v;
    }
  }
}

static uint8 gr_nearest(uint16 snes) {               /* el lugar de la CRAM (no transparente) más parecido a ese color */
  uint16 want = kCram555[snes & 0x7FFF], best = 0xFFFF;
  uint8 slot = 0xFF;
  for (uint8 i = 0; i < 64; i++) {
    if (!(i & 15)) continue;
    uint16 c = cram[i], d = 0;
    for (uint8 k = 1; k < 12; k += 4) {
      int16 a = (c >> k) & 7, b = (want >> k) & 7;
      d += (a > b) ? a - b : b - a;
    }
    if (d < best) { best = d; slot = i; }
  }
  return slot;
}

void GrappleTiles(uint16 point_src, uint16 beam_src) {
  uint8 slot = cram_rev[223] != 0xFF ? cram_rev[223] : gr_nearest(palette_buffer[223]);
  if (point_src == gr_point && beam_src == gr_beam && slot == gr_slot)
    return;
  gr_point = point_src; gr_beam = beam_src; gr_slot = slot;
  uint8 nib = (slot == 0xFF) ? 15 : (slot & 15);
  gr_conv(gr_tiles[0], kGrappleSnesTiles + (uint16)(point_src - 0x8200), nib);
  for (int t = 0; t < 4; t++)
    gr_conv(gr_tiles[1 + t], kGrappleSnesTiles + (uint16)(beam_src - 0x8200) + 32 * t, nib);
  gr_dirty_l = 1;
}

void DrawGrappleOam(int16 x, int16 y, uint16 chr) {
  if (!md_zebes || zebes_eye_room() || x < -8 || x >= 256 || y < -8 || y >= 224 || sp_ptr == spr + MAX_SPR)
    return;
  uint16 t = (chr & 0x1FF) - 0x20;
  if (t > 4)
    return;
  uint8 line = (gr_slot == 0xFF) ? 2 : (gr_slot >> 4);
  GenSpr *s = sp_ptr++;
  s->y = y + 129;                                 /* (el SNES dibuja los sprites una línea más abajo: DrawArmCannon) */
  s->size_link = (uint16)(s - spr + 1);
  s->attr = (uint16)((((chr >> 12) & 3) == 3 ? 0x8000 : 0) | (line << 13) | (((chr >> 15) & 1) << 12) |
                     (((chr >> 14) & 1) << 11) | (GRAPPLE_TILE + t));
  s->x = x + 128;
}

void DrawProjectileTrailSprite(uint16 x, uint16 y, uint16 t) {
  if (intro_on) { it_draw(INTRO_KIND_TRAIL, t, 0, (int16)x, (int16)y); return; }
  /* Zebes: con los colores de la sala (mkzobj.py: clave tile, 0, 0xC001); en Ceres no hay misiles */
  if (md_zebes && zebes_obj_draw(t, 0, 0xC001, (int16)x, (int16)y)) return;
  missing(7, t, 0, 0);
}

static uint8 m7_variant_l;
void CeresDoor_QueueMode7Transfers(uint16 w) { m7_variant_l = (uint8)w; }  // 0xA6F8F1

/* Ridley_Func_118/119: el juego copia tiles nuevos de Ridley a la VRAM; la Genesis tiene esas versiones listas */
void RidleyQueueTiles(uint16 src1, uint16 src2, uint16 dst1, uint16 dst2, uint16 size) {
  (void)src2; (void)dst2; (void)size;
  for (uint16 i = 0; i < DYN_COUNT; i++)
    if (kDyn[i].dst == dst1 && kDyn[i].src == src1 && dyn_nl < 4)
      dyn_ql[dyn_nl++] = &kDyn[i];
}

/* ------------------------------------------------------------------ huida de Ridley (modo 7 en el SNES)
 * Cada cuadro ya está armado en el PC (mkgetaway.py): paleta de la línea 1, tiles y el rectángulo de celdas del
 * plano B. La Genesis carga los tiles del cuadro pedido en la mitad libre de la zona de tiles de Ridley (doble búfer,
 * hasta GA_BUDGET tiles por vblank, con lo que sobra del vblank: no se ven) y después cambia las celdas y la paleta.
 * Cuándo se cambia y qué filas van en cada cuadro lo decide la lógica (ga_post), no lo que sobra del vblank: los
 * tiles de cada cuadro de la huida cuestan 16 palabras cada uno y cada cuadro del motor después del pedido cuenta
 * GA_STEP (los GA_BUDGET tiles que entraban en un vblank); sin tiles, se cambia en el mismo cuadro. Las filas de un
 * cambio grande van de a GA_FULL_VBLANK líneas por cuadro del motor. Así la imagen de cada cuadro del motor es
 * siempre la misma (como el modo 7 y la nave, docs/54; docs/55: con sonido el Z80 le roba ciclos al 68000 y la carga
 * terminaba un cuadro antes o después). */
#define GA_BUDGET 120
#define GA_WORDS_LINE 70                        /* DMA en el vblank (H32): 167 bytes por línea, con margen */
#define GA_ROW_COST 12                          /* lo que cuesta armar la DMA de cada fila, en palabras */
#define GA_FULL_VBLANK 26                       /* líneas para la huida en un vblank sin retraso */
#ifndef GA_STEP
#define GA_STEP 1920                            /* presupuesto de cada cuadro del motor, en palabras (GA_BUDGET tiles) */
#endif
static const uint16 ga_budget = GA_BUDGET;
static int16 ga_want = -1, ga_shown = -1, ga_loading = -1;
static uint8 ga_called;
static int16 ga_want_l;                          /* el cuadro que pidió la lógica (md_post lo pasa a ga_want) */
static uint16 ga_done;
static uint8 ga_reg, ga_shown_reg;
/* lo que decide la lógica (ga_post) para el vblank de este cuadro del motor */
static int16 ga_sched = -1;                      /* el cuadro que se prepara (sus tiles se cargan) */
static uint8 ga_sched_reg;                       /* en qué mitad de la zona de tiles */
static uint16 ga_left;                           /* presupuesto que le falta */
static int16 ga_sw = -1;                         /* el cuadro que se está cambiando (filas) */
static int16 ga_job_y0, ga_job_y1;               /* filas de este cuadro del motor ([y0, y1); y0 == y1: ninguna) */
static uint8 ga_job_last;                        /* con estas filas termina el cambio (paleta) */
#ifdef MD_GAWAIT
volatile uint16 md_ga_wait;                      /* (medición) cambios que tuvieron que terminar de cargar tiles */
#endif

void RidleyGetawayMode7Queue(uint16 list) { (void)list; }   /* el aleteo ya está en los cuadros preparados */
void RidleyGetawayFrame(void) {
  if (g_room->room != 0xE0B5) return;
  int16 f = (int16)(ERAM(0x8026) >> 1) - 1;                 /* ridley_var_33: (cuadro + 1) * 2 */
  if (f < 0) f = 0;
  if (f >= GETAWAY_FRAMES) f = GETAWAY_FRAMES - 1;
  ga_want_l = f;
  ga_called = 1;
}



/* DMA de un rectángulo de celdas al plano B: h filas de w palabras (fuente: una fila cada stride bytes; destino:
   cada 128 bytes).
   A mano: ~60 ciclos por fila más la transferencia (en C cada DMA costaba ~500). Si una fila cruzara un límite de
   128 KB de la fuente, esa fila va por el 68000. */
void md_dma_rows(const uint16 *src, uint16 dst, uint16 w, uint16 h, uint16 stride);
static volatile uint16 md_dma_trig;
__asm__(
  "    .text\n"
  "    .global md_dma_rows\n"
  "md_dma_rows:\n"
  "    movem.l %d2-%d7/%a2,-(%sp)\n"
  "    move.l 32(%sp),%a0\n"                  /* src */
  "    move.w 38(%sp),%d0\n"                  /* dst */
  "    move.w 42(%sp),%d1\n"                  /* w */
  "    move.w 46(%sp),%d2\n"                  /* h */
  "    beq 9f\n"
  "    tst.w %d1\n"
  "    beq 9f\n"
  "    lea 0xC00004,%a1\n"
  "    lea md_dma_trig,%a2\n"
  "    move.w %d1,%d4\n"                      /* registros 0x93/0x94: el largo */
  "    lsr.w #8,%d4\n"
  "    or.w #0x9400,%d4\n"
  "    swap %d4\n"
  "    move.b %d1,%d4\n"
  "    and.w #0xFF,%d4\n"
  "    or.w #0x9300,%d4\n"
  "    swap %d4\n"                            /* d4 = 9300ll 9400hh */
  "    move.w 50(%sp),%d7\n"                  /* stride */
  "    subq.w #1,%d2\n"
  "1:  move.l %a0,%d3\n"
  "    lsr.l #1,%d3\n"
  "    move.w %d3,%d5\n"
  "    add.w %d1,%d5\n"
  "    bcs 5f\n"                              /* cruza 128 KB: por el 68000 */
  "    move.l %d4,(%a1)\n"
  "    moveq #0,%d5\n"
  "    move.b %d3,%d5\n"
  "    or.w #0x9500,%d5\n"
  "    swap %d5\n"
  "    move.w %d3,%d6\n"
  "    lsr.w #8,%d6\n"
  "    or.w #0x9600,%d6\n"
  "    move.w %d6,%d5\n"
  "    move.l %d5,(%a1)\n"
  "    swap %d3\n"
  "    and.w #0x7F,%d3\n"
  "    or.w #0x9700,%d3\n"
  "    move.w %d3,(%a1)\n"
  "    move.w %d0,%d6\n"
  "    and.w #0x3FFF,%d6\n"
  "    or.w #0x4000,%d6\n"
  "    move.w %d6,(%a1)\n"
  "    move.w %d0,%d6\n"
  "    rol.w #2,%d6\n"
  "    and.w #3,%d6\n"
  "    or.w #0x80,%d6\n"
  "    move.w %d6,(%a2)\n"
  "    move.w (%a2),(%a1)\n"                  /* la palabra que arranca la DMA, leída de la RAM */
  "    add.w %d7,%a0\n"
  "4:  add.w #128,%d0\n"
  "    dbra %d2,1b\n"
  "9:  movem.l (%sp)+,%d2-%d7/%a2\n"
  "    rts\n"
  "5:  move.l %a0,-(%sp)\n"                   /* fila por el 68000 */
  "    move.w %d0,%d6\n"
  "    and.w #0x3FFF,%d6\n"
  "    or.w #0x4000,%d6\n"
  "    move.w %d6,(%a1)\n"
  "    move.w %d0,%d6\n"
  "    rol.w #2,%d6\n"
  "    and.w #3,%d6\n"
  "    move.w %d6,(%a1)\n"
  "    move.w %d1,%d6\n"
  "    subq.w #1,%d6\n"
  "6:  move.w (%a0)+,0xC00000\n"
  "    dbra %d6,6b\n"
  "    move.l (%sp)+,%a0\n"
  "    add.w %d7,%a0\n"
  "    bra 4b\n");

/* Cambio de celdas de la huida, fila por fila del plano B: lo que el rectángulo anterior P tapaba fuera del nuevo F
   vuelve al plano B de la sala y se escribe la fila de F. Costo en palabras (más ~40 por cada DMA). */
static int16 ga_sy = -1, ga_sy1;               /* cambio a medias (cuadros grandes): próxima fila y fin */
static int16 ga_ux0, ga_uy0, ga_uw, ga_uh;        /* rectángulo del cambio en curso */
static void ga_union(const GetawayFrame *P, const GetawayFrame *F) {
  int16 x0 = 64, y0 = 64, x1 = 0, y1 = 0;
  if (F->w) { x0 = F->x0; y0 = F->y0; x1 = F->x0 + F->w; y1 = F->y0 + F->h; }
  if (P) {
    if (P->x0 < x0) x0 = P->x0;
    if (P->y0 < y0) y0 = P->y0;
    if (P->x0 + P->w > x1) x1 = P->x0 + P->w;
    if (P->y0 + P->h > y1) y1 = P->y0 + P->h;
  }
  if (x1 <= x0) { ga_ux0 = ga_uy0 = 0; ga_uw = ga_uh = 0; return; }
  ga_ux0 = x0; ga_uy0 = y0; ga_uw = x1 - x0; ga_uh = y1 - y0;
}

/* filas [y0, y1) del plano B dentro de U: arriba y abajo de F, el plano B de la sala; en las filas de F, la sala a los
   costados y las celdas de F en el medio */
static void ga_union_rows(const GetawayFrame *F, int16 y0, int16 y1) {
  const uint16 *pb = g_room->planeB;
  int16 fy0 = F->w ? F->y0 : y1, fy1 = F->w ? F->y0 + F->h : y1;
  if (fy0 < y0) fy0 = y0;
  if (fy0 > y1) fy0 = y1;
  if (fy1 > y1) fy1 = y1;
  if (fy1 < fy0) fy1 = fy0;
  if (fy0 > y0)                                   /* arriba de F */
    md_dma_rows(pb + y0 * 64 + ga_ux0, MD_VRAM_PLANE_B + (y0 * 64 + ga_ux0) * 2, ga_uw, fy0 - y0, 128);
  if (fy1 > fy0) {                                /* filas de F */
    uint16 n = fy1 - fy0;
    if (F->x0 > ga_ux0)
      md_dma_rows(pb + fy0 * 64 + ga_ux0, MD_VRAM_PLANE_B + (fy0 * 64 + ga_ux0) * 2, F->x0 - ga_ux0, n, 128);
    const uint16 *fm = kGetawayMaps + F->moff + (ga_reg ? F->w * F->h : 0) + (fy0 - F->y0) * F->w;
    uint8 lp = md_cur_page;
    map_page_ext(CINE_PAGE_kGetawayMaps);
    md_dma_rows(fm, MD_VRAM_PLANE_B + (fy0 * 64 + F->x0) * 2, F->w, n, F->w * 2);
    map_page_ext(lp);
    int16 fx1 = F->x0 + F->w, ux1 = ga_ux0 + ga_uw;
    if (ux1 > fx1)
      md_dma_rows(pb + fy0 * 64 + fx1, MD_VRAM_PLANE_B + (fy0 * 64 + fx1) * 2, ux1 - fx1, n, 128);
  }
  int16 b0 = fy1;
  if (y1 > b0)                                    /* abajo de F */
    md_dma_rows(pb + b0 * 64 + ga_ux0, MD_VRAM_PLANE_B + (b0 * 64 + ga_ux0) * 2, ga_uw, y1 - b0, 128);
}

/* líneas que quedan hasta el final del vblank (NTSC: el contador va 0-0xEA y luego 0xE5-0xFF; 0xE5-0xEA se toma
   como la segunda vuelta, lo más tarde posible) */
static int16 vb_lines_left(void) {
  /* (con la pantalla apagada por la carga de una sala: se enciende al final de este vblank, todo el tiempo sirve) */
  if (vb_display_pend) return 200;
  uint16 vc = VDP_VCOUNT >> 8;
  uint16 line = vc < 0xE0 ? 262 : vc < 0xE5 ? vc : vc + 6;
  return (int16)(262 - line);
}
int16 md_vb_lines_left(void) { return vb_lines_left(); }   /* md_cone.c */

/* rectángulo de celdas que cambia y cuántas filas entran en un cuadro del motor */
static uint16 ga_per_row(const GetawayFrame *F) { return ga_uw + GA_ROW_COST + (F->w ? 2 * GA_ROW_COST : 0); }
/* (lógica, md_post) qué hace el vblank de este cuadro con la huida */
static void ga_post(void) {
  ga_job_y0 = ga_job_y1 = 0;
  ga_job_last = 0;
  ga_job_lines = 0;
  uint8 fresh = 0;
  if (ga_sw < 0 && ga_sched < 0 && ga_want >= 0 && ga_want != ga_shown) {   /* el siguiente: el que pide el motor */
    ga_sched = ga_want;
    ga_sched_reg = ga_shown >= 0 ? ga_shown_reg ^ 1 : 0;
    ga_left = kGetaway[ga_sched].ntiles * 16;
    fresh = 1;
  }
  if (ga_sw < 0 && ga_sched >= 0) {               /* preparando: el presupuesto (desde el cuadro siguiente; sin tiles, ya) */
    if (!fresh) ga_left = ga_left > GA_STEP ? ga_left - GA_STEP : 0;
    if (!ga_left) {                               /* empieza el cambio de celdas (en el vblank de este cuadro) */
      const GetawayFrame *P = ga_shown >= 0 && kGetaway[ga_shown].w ? &kGetaway[ga_shown] : 0;
      ga_union(P, &kGetaway[ga_sched]);
      ga_sw = ga_sched;
      ga_sy = ga_uy0;
      ga_sy1 = ga_uy0 + ga_uh;
    }
  }
  if (ga_sw < 0) return;
  const GetawayFrame *F = &kGetaway[ga_sw];       /* filas de este cuadro */
  /* entero si cabe en un vblank (las filas más la paleta, como antes); si no, por partes de arriba abajo */
  uint16 cost = ga_uh * (ga_uw + GA_ROW_COST) + (F->w ? F->h * 2 * GA_ROW_COST : 0);
  uint16 k = cost <= GA_FULL_VBLANK * GA_WORDS_LINE ? ga_sy1 - ga_sy : (GA_FULL_VBLANK * GA_WORDS_LINE) / ga_per_row(F);
  if (!k) k = 1;
  if (k > (uint16)(ga_sy1 - ga_sy)) k = ga_sy1 - ga_sy;
  ga_job_y0 = ga_sy;
  ga_job_y1 = ga_sy + k;
  ga_job_lines = (int16)((k * ga_per_row(F)) / GA_WORDS_LINE) + 1;
  ga_sy += k;
  if (ga_sy >= ga_sy1) {                          /* termina en este cuadro: se ve el nuevo */
    ga_job_last = 1;
    ga_shown = ga_sw;
    ga_shown_reg = ga_sched_reg;
    ga_sw = ga_sched = -1;
    ga_sy = -1;
  }
}

/* (vblank) los tiles del cuadro que se prepara con lo que sobra; las filas que decidió ga_post */
static void ga_vblank(void) {
  int16 t = ga_job_last ? ga_shown : ga_sched;    /* (al terminar, ga_post ya lo pasó a ga_shown) */
  if (t >= 0 && t != ga_loading) {                /* otro cuadro: sus tiles desde el principio */
    ga_loading = t;
    ga_done = 0;
    ga_reg = ga_job_last ? ga_shown_reg : ga_sched_reg;
  }
  if (ga_loading < 0) return;
  const GetawayFrame *F = &kGetaway[ga_loading];
  uint8 sw = ga_job_y1 > ga_job_y0;
  uint16 n = F->ntiles - ga_done;
  if (n) {
    int16 b = ((vb_lines_left() - 12) * GA_WORDS_LINE) >> 4;   /* tiles de 16 palabras: lo que sobra del vblank */
    if (sw) {                                     /* hay que cambiar ya: todos (no debería pasar) */
      b = n;
#ifdef MD_GAWAIT
      md_ga_wait++;
#endif
    }
    if (b > 0) {
      if (n > (uint16)b) n = b;
      if (!sw && n > ga_budget) n = ga_budget;
      uint8 lp = md_cur_page;
      map_page_ext(CINE_PAGE_kGetawayTiles);
      vdp_dma_vram(kGetawayTiles + F->toff + ga_done * 32, (GETAWAY_TILE0 + ga_reg * GETAWAY_REGION + ga_done) * 32, n * 16);
      map_page_ext(lp);
      ga_done += n;
    }
  }
  if (!sw) return;
  ga_union_rows(F, ga_job_y0, ga_job_y1);         /* (ga_union: el rectángulo que dejó ga_post) */
  if (!ga_job_last) return;
  if (F->w) {
    VDP_CTRL32 = VDP_CMD_CRAM_W(34);
    for (uint16 c = 0; c < 15; c++) { cram[17 + c] = F->pal[c]; VDP_DATA = F->pal[c]; }
  }
  if (!F->w) flash_shown = 0xFF;                  /* sin Ridley: la línea 1 vuelve a sus colores (md_frame) */
  ga_loading = -1;
}

/* ------------------------------------------------------------------ salas */
static const MdRoom *find_room(void) {
  for (uint16 i = 0; i < MD_ROOM_COUNT; i++)
    if (kMdRooms[i].room == room_ptr && kMdRooms[i].state == roomdefroomstate_ptr)
      return &kMdRooms[i];
  for (uint16 i = 0; i < MD_ROOM_COUNT; i++)
    if (kMdRooms[i].room == room_ptr)
      return &kMdRooms[i];
  return &kMdRooms[0];
}

static void md_use_room(const MdRoom *R);
static void md_room_gfx(void) {   /* g_hooks.room_gfx: la sala nueva ya está en las variables del motor */
  md_sync();                                   /* lo del vblank cambia: que antes tome el cuadro anterior */
  { extern uint8 dh_on; dh_on = 0; }           /* (la muerte terminó: md_death.c) */
  memset(ep_cache, 0, sizeof ep_cache);        /* las claves de sprites son de la sala */
  cine_stage = 0;
  pz_on = 0;                                   /* (al salir de la pausa: ResumeGameplay) */
  { extern uint8 fm_on, pz_fsel; fm_on = 0; pz_fsel = 0; }   /* (o del mapa de la partida: md_filemap.c) */
  if (area_index != 6) {                       /* Zebes: se dibuja desde el nivel (md_zebes.c) */
    const MdRoom *z = zebes_use();
    if (z) { md_use_room(z); return; }
  }
  md_zebes = 0;
  md_use_room(find_room());
}

static uint8 samus_src = 192;                 /* de dónde salen los colores de la línea de Samus (192 o 224) */
static void cram_relink(void) {
  for (uint16 i = 0; i < 256; i++) cram_rev[i] = 0xFF;
  for (int16 i = 63; i >= 0; i--) {
    uint16 o = cram_off[i];
    cram_next[i] = 0xFF;
    if (o < 0xFFFE) { cram_next[i] = cram_rev[o >> 1]; cram_rev[o >> 1] = (uint8)i; }
  }
}
static void samus_line_src(uint8 b) {
  if (b == samus_src) return;
  samus_src = b;
  for (uint8 k = 1; k < 16; k++) {
    uint16 *o = &cram_off[SAMUS_PAL * 16 + k];
    if (*o < 0xFFFE) *o = (uint16)(b + k) * 2;
  }
  cram_relink();
  lq_pal_dirty = 1;
  nt_pal_all();
}

static void md_use_room(const MdRoom *R) {
  g_room = R;
  samus_src = 192;
  fl_line = 0xFF;
  md_keys = g_room->keys; md_khash = g_room->khash; md_kmask = g_room->khash_mask;
  memset(md_kcache, 0, sizeof md_kcache);
  for (uint16 i = 0; i < 256; i++) cram_rev[i] = 0xFF;
  for (int16 i = 63; i >= 0; i--) {
    uint8 s = g_room->src[i];
    uint8 own = R->free_line < 4 && (i >> 4) == R->free_line && (i & 15);   /* color que pone la Genesis */
    cram_off[i] = own ? 0xFFFE : s == 0xFF ? 0xFFFF : s * 2;
    cram_next[i] = 0xFF;
    if (!own && s != 0xFF) { cram_next[i] = cram_rev[s]; cram_rev[s] = (uint8)i; }
  }
  nt_fade_list = g_room->fade;
  nt_fade_count = g_room->nfade;
  nt_pal_all();
  room_pending = 1;
  m7_variant = m7_variant_shown = m7_variant_l = 0;
  door_seen = 0;
  flash_seen = flash_shown = 0;
  dyn_n = dyn_nl = 0;
  text_n = text_nl = 0;
  arm_dma = arm_dmal = 0;
  arm_src_shown = 0xFFFF;                      /* los tiles de la sala pueden pisar el del cañón */
  ga_want = ga_want_l = ga_shown = ga_loading = -1;
  ga_sy = -1;
  ga_sched = ga_sw = -1;
  ga_job_y0 = ga_job_y1 = 0;
  ga_job_last = 0;
}


/* ------------------------------------------------------------------ cinemáticas y menús (docs/35) */
/* Las escenas de Ceres explotando y del viaje a Zebes, y el menú de fin de juego, usan "salas" propias preparadas en
 * el PC (C001, C002, C0FF: sus sprites). Lo que en el SNES es la capa del modo 7 (la estación, la nave, Zebes con
 * mosaico) son imágenes ya dibujadas (mkm7.py): se elige la de la matriz del motor y va al plano A.
 *
 * Capa del modo 7, con doble búfer: el plano A (64x64 celdas) tiene dos mitades de 32 filas. La imagen que se ve
 * está en una y la siguiente se arma en la otra en varios vblanks (sus tiles en la otra mitad de la zona de tiles,
 * después sus celdas). Cuando está lista se cambia de mitad con el scroll vertical (+256) y los colores, en el
 * mismo vblank. La fila lógica Y (V/8 del SNES) de la mitad b es la fila física (Y + 32 b) & 63.
 *
 * Círculo de la explosión (plano B): en cada línea, un tramo [izquierda, derecha] de las tablas del motor. El plano
 * B tiene un dibujo fijo: el píxel (X, Y) es del color 15 si X <= Y (un triángulo de 512x512). Con el scroll
 * horizontal por línea, la línea muestra la fila Y desde la columna "izquierda"; la fila elige el ancho
 * (Y = derecha - izquierda). La fila de cada línea se elige con el scroll vertical, que cambia una interrupción
 * horizontal en cada línea (cv_*). Así los bordes son exactos, sin tiles por cuadro. */
static uint8 cine_var;          /* etapa 1: 1 estación, 2 nave al explotar, 3 Ceres explota con Samus */

/* --- capa del modo 7 */
static int16 m7_want = -1;      /* imagen que pide el motor (-1: ninguna) */
static int16 m7_shown = -1;     /* la que se ve (en la mitad m7_buf del plano, sus tiles en la mitad m7_half) */
static int16 m7_bx0, m7_by0;    /* lo que quedó dibujado en la otra mitad (hay que borrarlo): rectángulo de celdas */
static uint16 m7_bw, m7_bh;     /* (la anterior, o también una que se dejó a medio armar) */
static uint8 m7_buf, m7_half;
static uint8 m7_busy;           /* armando m7_load en la otra mitad */
static volatile uint8 m7_lock;  /* cine_frame o cine_start cambian lo de arriba */
static int16 m7_load;
static uint8 m7_load_half, m7_step;   /* pasos: 0 tiles, 1 borrar la anterior, 2 celdas, 3 lista */
static uint16 m7_loaded, m7_row;
/* Cuándo se cambia de imagen no depende de cuánto vblank sobra (así la imagen de cada cuadro del motor es siempre la
   misma): cada imagen cuesta palabras de DMA (m7_cost_of) y cada vblank cuenta M7_BUDGET. Se cambia cuando ese
   presupuesto alcanza y la imagen está armada; el armado de verdad (cine_vblank) usa todo lo que sobra del vblank
   y casi siempre va adelante (docs/54). */
#ifndef M7_BUDGET
#define M7_BUDGET 650
#endif
#ifndef M7_BUDGET_CIRC
#define M7_BUDGET_CIRC 400      /* con el círculo de la explosión (su tabla de scroll va en el mismo vblank) */
#endif
static uint16 m7_cost;          /* presupuesto que le falta a la imagen que se arma */
#ifdef MD_M7LOG
volatile uint16 md_m7_wait;     /* cuadros en que el presupuesto alcanzaba y el armado no (el cambio se atrasa) */
#endif
/* scroll de la imagen que se ve: el del motor, salvo cuando el motor ya cambió de modo (llegada a Zebes: del mosaico
   al modo 7) y todavía se ve la imagen del modo anterior: esa sigue con el scroll de su modo hasta el cambio */
static uint16 m7_show_h, m7_show_v, m7_load_h, m7_load_v;
static uint8 m7_show_m7, m7_load_m7;            /* la imagen es del modo 7 (si no, la del mosaico de la llegada a Zebes) */

#define M7_MAXW 40
#define M7_MAXH 36
_Static_assert(M7_MAXW * M7_MAXH <= sizeof md_scratch / 2, "md_scratch");
#define m7_cells md_scratch   /* celdas de la imagen nueva (con la base de su mitad de tiles) */
static const uint16 kZeros[64];

/* la imagen i es del modo 7 (sus claves no son las del mosaico, var 0x1x) */
static uint8 m7_is_mode7(int16 i) {
  if (i < 0) return 0;
  for (uint16 k = 0; k < M7_KEYS; k++)
    if (kM7Keys[k].img == (uint16)i) return (kM7Keys[k].var & 0xF0) != 0x10;
  return 1;
}
static uint16 m7_tile0(void) { return cine_stage == 2 ? M7_TILE0_2 : M7_TILE0_1; }
static uint16 m7_region(void) { return cine_stage == 2 ? M7_REGION_2 : M7_REGION_1; }

static int16 m7_lookup(uint8 var, uint16 a, uint16 b, uint16 c, uint16 d) {
  int lo = 0, hi = M7_KEYS - 1;
  while (lo <= hi) {
    int m = (lo + hi) >> 1;
    const M7Key *k = &kM7Keys[m];
    int cmp = k->var != var ? (k->var < var ? -1 : 1) : k->a != a ? (k->a < a ? -1 : 1) : k->b != b ? (k->b < b ? -1 : 1)
            : k->c != c ? (k->c < c ? -1 : 1) : k->d != d ? (k->d < d ? -1 : 1) : 0;
    if (!cmp) return (int16)k->img;
    if (cmp < 0) lo = m + 1; else hi = m - 1;
  }
  return -1;
}

/* ---------------- círculo */
static void circ_vram(void) {   /* (pantalla apagada) tiles y el dibujo del plano B: celda (cx, R) llena si cx < R */
  static const uint32 kTri[8] = { 0xF0000000, 0xFF000000, 0xFFF00000, 0xFFFF0000, 0xFFFFF000, 0xFFFFFF00, 0xFFFFFFF0, 0xFFFFFFFF };
  vdp_set_vram_write(CIRC_T0 * 32);
  for (uint16 i = 0; i < 16; i++) VDP_DATA = 0xFFFF;                       /* lleno */
  for (uint16 i = 0; i < 8; i++) { VDP_DATA = kTri[i] >> 16; VDP_DATA = (uint16)kTri[i]; }   /* X <= Y */
  vdp_set_vram_write(MD_VRAM_PLANE_B);
  for (uint16 R = 0; R < 64; R++)
    for (uint16 cx = 0; cx < 64; cx++) VDP_DATA = cx < R ? CIRC_T0 : cx == R ? CIRC_T0 + 1 : 0;
}

/* líneas g0..g1-1: vacías (columnas 256 en adelante y una fila < 256: la g, sin scroll) o con el tramo de la tabla del SNES desde idx
   (paso d): columna "izquierda" y fila Y = derecha - izquierda (si llega al borde derecho, 255 - izquierda alcanza
   igual). La fila de la línea g sale con el scroll vertical Y - g. */
static void cv_empty(int16 g0, int16 g1, uint16 *hb, uint16 *vt) {
  for (int16 g = g0; g < g1; g++) { hb[2 * g] = 256; vt[g] = 0; }
}
static void cv_spans(int16 g0, int16 g1, int16 idx, int16 d, uint16 *hb, uint16 *vt) {
  const uint8 *pa = power_bomb_explosion_left_hdma + idx, *pb = power_bomb_explosion_right_hdma + idx;
  uint16 *h = hb + 2 * g0, *v = vt + g0;
  for (int16 g = g0; g < g1; g++) {
    uint16 a = *pa, b = *pb;
    pa += d; pb += d;
    if (a <= b) { *h = a; *v = (uint16)(b - a - g) & 511; }
    else { *h = 256; *v = 0; }
    h += 2; v++;
  }
}

static void circ_frame(void) {
  uint8 on = cine_stage == 1 && (power_bomb_explosion_status & 0x8000) && power_bomb_explosion_y_pos_rsub_0x1ff;
  cv_line = on;
  if (!on) {                    /* el dibujo fuera de la pantalla: columnas 256-511 de las filas 0-223 (vacías) */
    scroll_bx = 256;
    scroll_by = 0;
    cv_key[2] = 0x8000;                         /* al volver, se arma de nuevo */
    cv_new = 0;
    return;
  }
  uint16 c = kCram555[(reg_COLDATA[2] & 31) << 10 | (reg_COLDATA[1] & 31) << 5 | (reg_COLDATA[0] & 31)];
  if (cram[15] != c) { cram[15] = c; cram_dirty = 1; }    /* color 15 de la línea 0: COLDATA (5 bits por canal) */
  int16 cy = (int16)(power_bomb_explosion_y_pos - layer1_y_pos);
  uint16 *vt = cv_tab[cv_build], *hb = rot_h + 1;
  uint16 ha = (uint16)-scroll_ax;
  /* las tablas del motor salen del radio, la posición y el scroll: si son los mismos, el círculo es el mismo */
  if (cv_key[0] == power_bomb_explosion_radius && cv_key[1] == power_bomb_explosion_x_pos_plus_0x100 &&
      cv_key[2] == (uint16)cy && ha == cv_ha) {
    cv_new = 0;
    return;
  }
  cv_key[0] = power_bomb_explosion_radius; cv_key[1] = power_bomb_explosion_x_pos_plus_0x100; cv_key[2] = (uint16)cy;
  cv_new = 1;
  rot_h_dg_clear();
  if (ha != cv_ha) { cv_ha = ha; for (uint16 g = 0; g < 224; g++) rot_h[2 * g] = ha; }
  /* línea g de la Genesis = línea g + 1 del SNES (el scroll de 2). La tabla del SNES va por distancia al centro:
     arriba (g < cy) idx = cy - 1 - g, abajo idx = g - cy; solo hay 192 */
  int16 ext = 191;                              /* idx más lejano con tramo (más allá, la tabla está vacía) */
  while (ext >= 0 && power_bomb_explosion_left_hdma[ext] > power_bomb_explosion_right_hdma[ext]) ext--;
  int16 gu = cy < 0 ? 0 : cy > 224 ? 224 : cy;
  int16 e = cy - 1 - ext < 0 ? 0 : cy - 1 - ext > gu ? gu : cy - 1 - ext;   /* arriba, más lejos que el círculo */
  cv_empty(0, e, hb, vt);
  cv_spans(e, gu, cy - 1 - e, -1, hb, vt);
  int16 f = cy + ext + 1 > 224 ? 224 : cy + ext + 1 < gu ? gu : cy + ext + 1;   /* abajo, hasta el borde del círculo */
  cv_spans(gu, f, gu - cy, 1, hb, vt);
  cv_empty(f, 224, hb, vt);
  /* las 2 líneas vacías de arriba y de abajo del círculo toman la fila del borde (sin pasarse de la 255): si una
     línea del círculo llegara a tomar el valor de su vecina (un cuadro o una línea de diferencia entre el scroll
     horizontal y el vertical), no se vería una raya hasta el borde de la pantalla */
  int16 gt = 0, gb = 223;                       /* primera y última línea con círculo */
  while (gt < 224 && hb[2 * gt] == 256) gt++;
  while (gb > gt && hb[2 * gb] == 256) gb--;
  if (gt < 224) {
    for (int16 d = gt - 1; d >= 0 && d >= gt - 2; d--)
      if (((vt[gt] + d) & 511) <= 255) vt[d] = vt[gt];
    for (int16 d = gb + 1; d < 224 && d <= gb + 2; d++)
      if (((vt[gb] + d) & 511) <= 255) vt[d] = vt[gb];
  }
  for (uint16 i = 224; i < 232; i++) vt[i] = vt[223];
}

static void cv_setup_code(void) {   /* move.w (tabla).l,($C00000).l ; addq.w #2,(dirección de la tabla) ; rte */
  uint32 data = 0xC00000, src_lo = (uint32)&cv_code[2];
  cv_code[0] = 0x33F9;
  cv_code[3] = (uint16)(data >> 16); cv_code[4] = (uint16)data;
  cv_code[5] = 0x5479;
  cv_code[6] = (uint16)(src_lo >> 16); cv_code[7] = (uint16)src_lo;
  cv_code[8] = 0x4E73;
}
/* ---------------- capa del modo 7 */
#define M7_ROW_COST 48          /* lo que cuesta cada fila aparte de sus celdas (CPU de las DMA, medido), en palabras */
#ifndef M7_ROW_UNITS
#define M7_ROW_UNITS 128        /* (presupuesto) cada fila, aparte de sus celdas: medido, una fila tarda como ~150 palabras de tiles */
#endif
/* presupuesto para armar la imagen i (-1: ninguna) en la otra mitad: sus tiles, borrar lo que había y sus celdas */
static uint16 m7_cost_of(int16 i) {
  uint16 c = m7_bh * (m7_bw + M7_ROW_UNITS);
  if (i >= 0) { const M7Image *I = &kM7Images[i]; c += I->ntiles * 16 + I->h * (I->w + M7_ROW_UNITS); }
  return c;
}
static void m7_back_set(int16 i) {
  if (i < 0) { m7_bh = 0; return; }
  const M7Image *I = &kM7Images[i];
  m7_bx0 = I->x0; m7_by0 = I->y0; m7_bw = I->w; m7_bh = I->h;
}
/* lo que hay que borrar pasa a incluir también la imagen i (el rectángulo que cubre los dos; como mucho la mitad) */
static void m7_back_add(int16 i) {
  if (i < 0) return;
  if (!m7_bh) { m7_back_set(i); return; }
  const M7Image *I = &kM7Images[i];
  int16 x0 = I->x0 < m7_bx0 ? I->x0 : m7_bx0, y0 = I->y0 < m7_by0 ? I->y0 : m7_by0;
  int16 x1 = I->x0 + I->w > m7_bx0 + m7_bw ? I->x0 + I->w : m7_bx0 + m7_bw;
  int16 y1 = I->y0 + I->h > m7_by0 + m7_bh ? I->y0 + I->h : m7_by0 + m7_bh;
  m7_bx0 = x0; m7_by0 = y0;
  m7_bw = x1 - x0 > 64 ? 64 : x1 - x0;
  m7_bh = y1 - y0 > 32 ? 32 : y1 - y0;
}
static void cine_frame_(void);
static void cine_frame(void) {   /* md_frame: qué imagen del modo 7 se quiere, el cambio de mitad y el círculo */
  m7_lock = 1;                   /* (que un vblank sin cuadro no arme mientras tanto) */
  cine_frame_();
  m7_lock = 0;
}
static void cine_frame_(void) {
  int16 want = m7_want;
  if (cine_stage == 3 || !(reg_TM & 1)) {
    want = -1;
  } else {
    uint8 var;
    uint16 a = reg_M7A, b = reg_M7B, c = reg_M7C, d = reg_M7D;
    if (cine_stage == 1) var = cine_var;
    else if (reg_BGMODE == 7) var = 4;
    else { var = 0x10 | (reg_MOSAIC >> 4); a = b = c = d = 0; }
    int16 i = m7_lookup(var, a, b, c, d);
    if (i >= 0) want = i;
  }
  m7_want = want;
  /* el scroll del motor vale para la imagen que se ve salvo si el motor ya cambió de modo (llegada a Zebes: del
     mosaico al modo 7, el scroll significa otra cosa): entonces la que se ve sigue con el suyo hasta el cambio */
  uint8 now_m7 = (reg_BGMODE & 7) == 7;
  if (m7_busy) {                                 /* lo que contó el vblank anterior (cv_line: el del cuadro anterior) */
    uint16 b = cv_line ? M7_BUDGET_CIRC : M7_BUDGET;
    m7_cost = m7_cost > b ? m7_cost - b : 0;
  }
  if (m7_busy && !m7_cost) {                     /* lista (por el presupuesto) */
    /* se cambia de mitad en este vblank (scroll y colores) si el motor ya no pide la que se ve: la armada es esa o
       una más nueva en la cinemática. Si todavía pide la que se ve, la adelantada espera. */
#ifdef MD_M7LOG
    if (m7_want != m7_shown && m7_step != 3) md_m7_wait++;
#endif
    if (m7_want != m7_shown && m7_step == 3) {   /* (si el armado de verdad no llegó, espera: no debería pasar) */
      m7_buf ^= 1;
      m7_back_set(m7_shown);
      m7_shown = m7_load;
      m7_show_h = m7_load_h; m7_show_v = m7_load_v; m7_show_m7 = m7_load_m7;
      m7_half = m7_load_half;
      m7_busy = 0;
    }
  }
  if (m7_shown >= 0) {                           /* sus colores: los de palette_buffer de este cuadro */
    const M7Image *I = &kM7Images[m7_shown];
    for (uint16 i = 0; i < 14; i++) {
      uint16 c = kCram555[palette_buffer[I->col[i]] & 0x7FFF];
      if (cram[1 + i] != c) { cram[1 + i] = c; cram_dirty = 1; }
    }
  }
  /* la siguiente: la que pide el motor o, si ya se ve esa, la que sigue en la cinemática (se adelanta). La que
     esté a medio armar se termina primero. */
  int16 target = m7_want != m7_shown ? m7_want : m7_shown >= 0 && !cv_line ? kM7Images[m7_shown].next : m7_shown;
  /* (con el círculo de la explosión no se adelanta: el vblank libre le hace falta al cuadro siguiente) */
  /* el motor ya pide otra y armarla cuesta menos de lo que le falta a la que se arma (la nave al explotar crece en
     cada cuadro y después desaparece): se deja la que se armaba y se empieza la pedida. Lo que la otra ya escribió
     en la mitad oculta se borra con lo de antes. */
  if (m7_busy && m7_load != m7_want && m7_want != m7_shown) {
    int16 sx0 = m7_bx0, sy0 = m7_by0; uint16 sw = m7_bw, sh = m7_bh;
    if (m7_step >= 2) m7_back_add(m7_load);
    if (m7_cost_of(m7_want) < m7_cost) m7_busy = 0;
    else { m7_bx0 = sx0; m7_by0 = sy0; m7_bw = sw; m7_bh = sh; }
  }
  if (!m7_busy && target != m7_shown && (target >= 0 || m7_want != m7_shown)) {
    m7_busy = 1;
    m7_load = target;
    m7_load_h = reg_BG1HOFS;
    m7_load_v = reg_BG1VOFS;
    m7_load_m7 = m7_is_mode7(target);
    m7_load_half = m7_shown >= 0 ? m7_half ^ 1 : 0;
    m7_step = 0; m7_loaded = 0; m7_row = 0;
    m7_cost = m7_cost_of(target);
    if (m7_load >= 0) {                          /* sus celdas, con la base de la mitad de tiles */
      const M7Image *I = &kM7Images[m7_load];
      uint16 base = m7_tile0() + m7_load_half * m7_region() - 1;
      const uint16 *src = kM7Maps + I->moff;
      uint16 n = I->w * I->h;
      uint8 lp = md_cur_page;
      map_page_ext(CINE_PAGE_kM7Maps);
      for (uint16 i = 0; i < n; i++) {
        uint16 w = src[i];
        m7_cells[i] = w ? (uint16)(0x8000 | ((w & 0xF800) + base + (w & 0x7FF))) : 0;   /* prioridad: encima de los sprites de prioridad 0 */
      }
      map_page_ext(lp);
    }
  }
  /* sin la ventana del HUD no hacen falta las 2 líneas de más del juego (medido contra el SNES) */
  if (m7_shown < 0 || cine_stage != 2 || now_m7 == m7_show_m7) { m7_show_h = reg_BG1HOFS; m7_show_v = reg_BG1VOFS; }
  scroll_ax = m7_shown >= 0 ? m7_show_h : (uint16)reg_BG1HOFS;
  scroll_ay = (m7_shown >= 0 ? m7_show_v : (uint16)reg_BG1VOFS) + 2 + (m7_buf ? 256 : 0);
  circ_frame();
}

/* fila lógica y de la mitad b del plano A, columnas x0..x0+w-1 (con la vuelta en 64): celdas o ceros */
static void m7_row_dma(uint8 b, int16 y, int16 x0, uint16 w, const uint16 *cells) {
  uint16 py = (uint16)(y + 32 * b) & 63, px = (uint16)x0 & 63;
  uint16 n1 = w, n2 = 0;
  if (px + w > 64) { n1 = 64 - px; n2 = w - n1; }
  vdp_dma_lean(cells ? cells : kZeros, MD_VRAM_PLANE_A + (py * 64 + px) * 2, n1);
  if (n2) vdp_dma_lean(cells ? cells + n1 : kZeros, MD_VRAM_PLANE_A + py * 128, n2);
}

/* filas lógicas que se pueden tocar en la otra mitad sin pisar la imagen que se ve: la fila Y de una mitad es la
   Y + 32 de la otra, así que se evitan las filas de la imagen mostrada + 32 */
static uint8 m7_row_ok(int16 y) {
  if (m7_shown < 0) return 1;
  const M7Image *F = &kM7Images[m7_shown];
  int16 d = (int16)((y - (F->y0 + 32)) & 63);
  if (d < (int16)F->h) return 0;
  return 1;
}

/* ¿cabe todavía una DMA de n palabras en lo que queda del vblank? Se mira el contador de líneas en cada paso (el
   68000 queda parado durante cada DMA, así que el contador ya incluye lo hecho), con 4 líneas de margen. */
static int16 m7_keep;          /* líneas que se dejan además (vblank sin cuadro: las de un cuadro que llegue tarde) */
static uint8 m7_fits(uint16 n) { return vb_lines_left() - 4 - m7_keep > (int16)(n / GA_WORDS_LINE) + 1; }

static void m7_build(void) {   /* armar la imagen siguiente en la otra mitad, con lo que queda del vblank */
  if (!m7_busy || m7_step == 3) return;
  uint8 bb = m7_buf ^ 1;
  const M7Image *I = m7_load >= 0 ? &kM7Images[m7_load] : 0;
  if (m7_step == 0) {                                  /* tiles, de a 16 */
    uint16 nt = I ? I->ntiles : 0;
    while (m7_loaded < nt) {
      uint16 n = nt - m7_loaded;
      if (n > 16) n = 16;
      if (!m7_fits(n * 16)) return;
      uint8 lp = md_cur_page;
      map_page_ext(CINE_PAGE_kM7Tiles);
      vdp_dma_vram(kM7Tiles + I->toff + (uint32)m7_loaded * 32,
                   (m7_tile0() + m7_load_half * m7_region() + m7_loaded) * 32, n * 16);
      map_page_ext(lp);
      m7_loaded += n;
    }
    m7_step = 1; m7_row = 0;
  }
  if (m7_step == 1) {                                  /* borrar lo de la anterior que la nueva no tapa */
    if (m7_bh) {
      int16 nx0 = I ? I->x0 : 0, nx1 = I ? I->x0 + I->w : 0, ny0 = I ? I->y0 : 0, ny1 = I ? I->y0 + I->h : 0;
      while (m7_row < m7_bh) {
        int16 y = m7_by0 + m7_row;
        if (!m7_fits(m7_bw + M7_ROW_COST)) return;
        if (!m7_row_ok(y)) {                           /* es una fila de la que se ve: fuera de sus columnas va vacía */
          const M7Image *F = &kM7Images[m7_shown];
          if (m7_bx0 < F->x0) m7_row_dma(bb, y, m7_bx0, (uint16)((F->x0 < m7_bx0 + m7_bw ? F->x0 : m7_bx0 + m7_bw) - m7_bx0), 0);
          if (m7_bx0 + m7_bw > F->x0 + F->w) {
            int16 x = F->x0 + F->w > m7_bx0 ? F->x0 + F->w : m7_bx0;
            m7_row_dma(bb, y, x, (uint16)(m7_bx0 + m7_bw - x), 0);
          }
        } else {
          if (y >= ny0 && y < ny1) {
            if (m7_bx0 < nx0) m7_row_dma(bb, y, m7_bx0, (uint16)((nx0 < m7_bx0 + m7_bw ? nx0 : m7_bx0 + m7_bw) - m7_bx0), 0);
            if (m7_bx0 + m7_bw > nx1) {
              int16 x = nx1 > m7_bx0 ? nx1 : m7_bx0;
              m7_row_dma(bb, y, x, (uint16)(m7_bx0 + m7_bw - x), 0);
            }
          } else {
            m7_row_dma(bb, y, m7_bx0, m7_bw, 0);
          }
        }
        m7_row++;
      }
    }
    m7_step = 2; m7_row = 0;
  }
  if (m7_step == 2) {                                  /* celdas de la nueva */
    if (I) {
      while (m7_row < I->h) {
        int16 y = I->y0 + m7_row;
        if (!m7_fits(I->w + M7_ROW_COST)) return;
        if (m7_row_ok(y)) m7_row_dma(bb, y, I->x0, I->w, m7_cells + m7_row * I->w);
        m7_row++;
      }
    }
    m7_step = 3;
  }
}

#ifdef MD_M7LOG
volatile int16 md_m7_in, md_m7_out;   /* líneas del vblank al entrar y al salir de cine_vblank (medición) */
static void cine_vblank(void) { md_m7_in = vb_lines_left(); m7_build(); md_m7_out = vb_lines_left(); }
#else
static void cine_vblank(void) { m7_build(); }
#endif
/* vblank sin cuadro nuevo (el motor se atrasó): en las cinemáticas se sigue armando la imagen del modo 7 con lo que
   sobra. Cuándo se muestra lo decide el presupuesto (m7_cost), así que esto solo hace que el armado llegue antes. */
static void md_vblank_lag(void) {
  if ((cine_stage != 1 && cine_stage != 2) || m7_lock || room_pending || md_vdp_busy || !m7_busy || m7_step == 3)
    return;
  uint16 sv = vb_enter(md_snd_frames != 0);
  md_vdp_busy = 1;
  vdp_reg(0x0F, 0x02);                         /* (el círculo la deja en 0) */
  m7_keep = md_vb_need;
  m7_build();
  m7_keep = 0;
  if (cv_active) vdp_reg(0x0F, 0x00);          /* la dirección del VDP para el círculo la repone md_vint_top */
  md_vdp_busy = 0;
  vb_exit(sv);
}

static const MdRoom *find_room_id(uint16 id) {
  for (uint16 i = 0; i < MD_ROOM_COUNT; i++)
    if (kMdRooms[i].room == id) return &kMdRooms[i];
  return &kMdRooms[0];
}
static void cine_start(uint8 stage, uint16 id) {
  md_sync();
  m7_lock = 1;
  md_use_room(find_room_id(id));
  cine_stage = stage;
  cine_var = 1;
  m7_want = m7_shown = -1;
  m7_bh = 0;
  m7_cost = 0;
  m7_buf = m7_half = 0;
  m7_busy = 0;
  cv_line = 0;
  m7_lock = 0;
}
void CinematicGfx(uint16 which) { cine_start((uint8)which, 0xC000 | which); }
void MenuGfx(void) { extern uint8 dh_on; dh_on = 0; cine_start(3, 0xC0FF); }
void Mode7Transfers(uint16 list) {
  if (list == addr_kCinematicFunction_Intro_Func76_M7_0) cine_var = 2;
  else if (list == addr_kCinematicFunction_Intro_Func76_M7_2) cine_var = 3;
}
static void ed_spr(uint16 sm, uint16 x, uint16 y, uint16 chr);   /* el final (md_ending.c) */
extern uint8 ed_on;
void DrawCinematicSpritemap(uint16 sm, uint16 x, uint16 y, uint16 chr, uint8 off) {   /* $81:879F con banco $8C */
  if (ed_on) { ed_spr(sm, x, y, chr); return; }
  if (intro_on) { if (!it_skip_cursor(sm, x, y)) it_draw(INTRO_KIND_SPR8C, sm, chr, it_x9(x), (uint8)y); return; }
  if (g_lang && drawkey(9, sm, chr | 1, 0, (int16)x, (int16)y - 2)) return;   /* el letrero en español (mkhuida_es) */
  if (!drawkey(9, sm, chr, 0, (int16)x, (int16)y - 2)) missing(9, sm, chr, 0);   /* sin HUD: sin las 2 líneas del juego */
}
#include "nmath.h"
#include "md_pause.c"                         /* la pausa: mapa y equipo (docs/53) */
extern uint8 fm_on;
void fm_spr(uint16 idx, uint16 x, uint16 y, uint16 chr);   /* md_filemap.c */
void DrawMenuSpritemap(uint16 idx, uint16 x, uint16 y, uint16 chr) {   /* $81:891F */
  if (pz_on) { pz_spr(idx, x, y, chr); return; }
  if (fm_on) { fm_spr(idx, x, y, chr); return; }
  if (!drawkey(10, idx, chr, 0, (int16)x, (int16)y - 2)) missing(10, idx, chr, 0);
}

/* nivel de la sala en otra página del SSF2 (room.h): la ventana 7 (0x380000) muestra esa página; 0 = la normal */
void nt_map_level_page(uint8 page) {
  __asm__ volatile("" ::: "memory");
  md_cur_page = md_level_page = md_hw_page = page ? page : 7;
  *(volatile uint8 *)0xA130FF = md_cur_page;
  __asm__ volatile("" ::: "memory");
}

/* ------------------------------------------------------------------ inicio */
extern const uint8 kInitBlob[], kInitBlobIntro[];

void md_init(uint8 intro) {
  const uint8 *p = intro ? kInitBlobIntro : kInitBlob;   /* la intro: la RAM del SNES al elegir partida nueva */
  for (const InitEnt *e = kInitState; e->ptr; e++) {
    memcpy(e->ptr, p, e->size);
    p += (e->size + 1) & ~1;
  }
  irq_reset();
  lvl_attach();                              /* el nivel de la sala del estado inicial (room.h) */
  cv_setup_code();
  memset(&g_hooks, 0, sizeof(g_hooks));
  g_hooks.room_gfx = md_room_gfx;
  hz_state = HZ_OFF;                         /* el estado inicial trae el objeto del haze: md_haze_read lo toma */
  md_haze_read();

  vdp_setup();
  vdp_dma_vram(kHudTiles, HUD_BASE * 32, HUD_TILE_COUNT * 16);
  vdp_fill_vram(0, 0, 16);                                   /* tile 0 vacío */
  hud_dirty_all = 1;
  md_room_gfx();
}

/* ------------------------------------------------------------------ cuadro */
static const SamusTileDef *find_tiledef_bs(uint16 addr);
static const SamusTileDef *find_tiledef(uint16 addr) {
  static uint16 last_addr[2]; static const SamusTileDef *last_def[2];   /* Samus repite las mismas mitades */
  if (last_def[0] && last_addr[0] == addr) return last_def[0];
  if (last_def[1] && last_addr[1] == addr) return last_def[1];
  const SamusTileDef *d = find_tiledef_bs(addr);
  last_addr[1] = last_addr[0]; last_def[1] = last_def[0];
  last_addr[0] = addr; last_def[0] = d;
  return d;
}
static const SamusTileDef *find_tiledef_bs(uint16 addr) {
  int lo = 0, hi = SAMUS_TILEDEF_COUNT - 1;
  while (lo <= hi) {
    int m = (lo + hi) >> 1;
    uint16 a = kSamusTileDefs[m].addr;
    if (a == addr) return &kSamusTileDefs[m];
    if (a < addr) lo = m + 1; else hi = m - 1;
  }
  return 0;
}

/* HUD: las filas de hud_tilemap que cambiaron pasan a celdas de la Genesis aquí, fuera del vblank */
static void hud_prepare(void) {
  uint8 all = hud_dirty_all;
  if (!all) {
    /* lo normal: nadie escribió en hud_tilemap (hud_tm_dirty lo marca cada escritura) y no hay nada que mirar. Cada 16
       cuadros se compara igual, por las dudas (red de seguridad: un cambio que no se marcara tarda a lo sumo 16 cuadros) */
#ifdef MD_HUD_VERIFY
    if (!hud_tm_dirty) {                         /* comprobación (sin la red): un cambio sin marcar cuenta en hud_verify_miss */
      for (uint16 i = 0; i < 96; i++)
        if (hud_tilemap[i] != hud_shown[i]) { if (hud_verify_miss < 255) hud_verify_miss++; break; }
      return;
    }
#else
    if (!hud_tm_dirty && ((uint8)md_frame_count & 15)) return;   /* (sin contador propio: la RAM está justa) */
#endif
    hud_tm_dirty = 0;
    const uint16 *a = hud_tilemap, *b = hud_shown;
    uint16 n = 47, r;
    __asm__ volatile("1: cmpm.l (%1)+,(%2)+\n\tdbne %3,1b\n\tseq %0" : "=d"(r), "+a"(a), "+a"(b), "+d"(n) : : "cc", "memory");
    if (r & 1) return;
  }
  if (all) { hud_dirty_all = 0; hud_black = 1; }
  uint8 rows = 0;
  for (uint16 r = 0; r < 3; r++) {               /* solo las celdas que cambiaron (casi siempre una o dos) */
    const uint16 *w = &hud_tilemap[r * 32];
    uint16 *b = &hud_shown[r * 32];
    uint16 *o = &hud_vram[r * 32];
    uint8 ch = 0;
    for (uint16 i = 0; i < 32; i++) {
      uint16 v = w[i];
      if (v == b[i] && !all) continue;
      b[i] = v;
      o[i] = kHudLut[v & 0x1FFF] | ((v >> 3) & 0x1800);
      ch = 1;
    }
    if (ch) rows |= 1 << r;
  }
  hud_rows |= rows;
}

/* la onda de Phantoon (HDMA $88:E4A8, pre-instrucción E567): HDMA indirecto al BG2HOFS (modo 2) con la tabla de
   7E:9000 en la RAM extra de los enemigos: entradas (cuenta, puntero) con la cuenta 0xC0 o 0xA0 (64 o 32 líneas, una
   palabra por línea) a las tablas de 7E:9100/9140/9180 que llena la pre-instrucción. Aquí: el scroll del plano B por
   línea (como el cielo); la línea g de la Genesis es la g - 2 del SNES */
static uint8 pw_on;
static inline uint8 eram_b(uint16 a) { return (uint8)(ERAM(a & ~1) >> ((a & 1) << 3)); }
static uint8 phantoon_wave(uint16 *h, uint16 ax) {
  if (!md_zebes || cine_stage || room_ptr != 0xCD13 || !enemy_data[1].parameter_1) return 0;
  uint16 k = 0;
  while (k < 6 && !((hdma_object_channels_bitmask[k] & 0xFF) && hdma_object_pre_instructions[k] == 0xE567)) k++;
  if (k == 6) return 0;
  uint16 sl[224];                               /* BG2HOFS de cada línea del SNES */
  uint16 line = 0, e = 0x9000, v = reg_BG2HOFS;
  while (line < 224 && e < 0x9030) {
    uint8 cnt = eram_b(e);
    if (!cnt) break;
    uint16 ptr = (uint16)(eram_b((uint16)(e + 1)) | eram_b((uint16)(e + 2)) << 8);
    e += 3;
    for (uint16 i = 0, n = cnt & 0x7F; i < n && line < 224; i++)
      sl[line++] = v = (cnt & 0x80) ? ERAM((uint16)(ptr + 2 * i)) : ERAM(ptr);
  }
  while (line < 224) sl[line++] = v;
  uint16 a = (uint16)-ax;
  for (uint16 g = 0; g < 224; g++) { *h++ = a; *h++ = (uint16)-sl[g < 2 ? 0 : g - 2]; }
  return 1;
}

/* el agua de Draygon (sub_88DF34: HDMA con HdmaobjPreInstr_DF94 $88:DF94): según dónde esté Draygon respecto de la
   cámara elige una tabla que escribe TM por línea y esconde el BG2 (su cuerpo) en parte de la pantalla, o en toda si
   está afuera ($88:E01A). La Genesis dibujaba siempre el plano B y se veía el cuerpo donde el SNES no lo muestra. Aquí,
   en las líneas sin BG2 el plano B muestra la mitad derecha de su mapa de 64x32 (x 256-511), vacía: el cuerpo está fijo
   en las columnas de la izquierda y se mueve con el scroll. (Correrlo 256 desde el scroll no sirve: si el cuerpo ya
   estaba fuera de la vista, lo traía a la pantalla) */
static uint8 dg_on;
static uint8 draygon_bg2(uint16 *h, uint16 ax, uint16 bx) {
  if (!md_zebes || cine_stage || room_ptr != 0xDA60) return 0;
  uint16 k = 0;
  while (k < 6 && !((hdma_object_channels_bitmask[k] & 0xFF) && hdma_object_pre_instructions[k] == 0xDF94)) k++;
  if (k == 6) return 0;
  int16 a0, a1;                                  /* líneas del SNES con el BG2 (TM & 2) en cada tabla ($88:E007-E01A) */
  switch (hdma_object_table_pointers[k]) {
  case 0xE007: a0 = 32; a1 = 224; break;
  case 0xE00C: a0 = 128; a1 = 224; break;
  case 0xE013: a0 = 32; a1 = 96; break;
  case 0xE01A: a0 = 0; a1 = 0; break;
  default: return 0;
  }
  uint16 a = (uint16)-ax, b = (uint16)-bx, bh = (uint16)-256;
  /* (la imagen de la Genesis va 2 líneas más abajo, como phantoon_wave: la línea g muestra la l = max(g - 2, 0)) Las
     líneas con el BG2 son un solo tramo [g0, g1): se llena de a tramos, una palabra larga (plano A, plano B) por
     línea, en vez de elegir línea por línea (~110 ciclos cada una: 25 mil por cuadro; docs/44) */
  int16 g0 = 224, g1 = 224;
  if (a1 > a0 && a0 < 222) { g0 = a0 ? a0 + 2 : 0; g1 = a1 + 2 > 224 ? 224 : a1 + 2; }
  uint32 *p = (uint32 *)h, vb = ((uint32)a << 16) | b, vh = ((uint32)a << 16) | bh;
  /* la misma que ya está: una tabla de Draygon es vh, vb en [g0, g1), vh. Sin tramo (o vb == vh) es toda vh; con
     tramo (vb != vh) los dos bordes del tramo dicen dónde está */
  uint8 seg = g0 < g1 && vb != vh;
  if ((rot_hf & RH_DG) && seg == !!(rot_hf & RH_SEG) && p[0] == (g0 ? vh : vb) &&
      (!seg || (p[g0] == vb && p[g1 - 1] == vb && (!g0 || p[g0 - 1] == vh) && (g1 >= 224 || p[g1] == vh))))
    return 1;
  int16 g = 0;
  for (; g < g0; g++) *p++ = vh;
  for (; g < g1; g++) *p++ = vb;
  for (; g < 224; g++) *p++ = vh;
  rot_hf = (uint8)((rot_hf & ~RH_SEG) | RH_DG | RH_DIRTY | (seg ? RH_SEG : 0));
  /* (después de llenarla: si el vblank la corta, la sube entera después) */
  return 1;
}

/* primera parte del cuadro: la lógica del motor (puede correr antes de que el vblank tome el cuadro anterior) */
uint8 zebes_eye_room(void);
uint8 md_spr_reserved;
uint8 md_cone_pb_prio(void);
void md_logic(uint16_t joy) {
  sp_ptr = spr;
  md_spr_reserved = zebes_eye_room() || md_cone_pb_prio();   /* (la luz de la bomba de poder: md_cone.c) */
  if (md_spr_reserved) sp_ptr = spr + 2;       /* salas con el ojo: dos sprites que tapan el HUD (md_cone.c) */
  /* en el SNES el HUD (BG3 con prioridad, BGMODE bit 3) tapa todos los sprites de las líneas 0-31; en la Genesis la
     Window no tapa a los sprites: los dos primeros de la lista los enmascaran (como en las salas del ojo, md_cone.c:
     8 x 32 en las líneas del HUD, el primero con x = 1, fuera de la pantalla, y el segundo con x = 0) */
  else if ((uint16)(game_state - 7) <= 4) {
    spr[0].y = 128; spr[0].size_link = (3 << 8) | 1; spr[0].attr = 0x8000; spr[0].x = 1;
    spr[1].y = 128; spr[1].size_link = (3 << 8) | 2; spr[1].attr = 0x8000; spr[1].x = 0;
    sp_ptr = spr + 2;
  }
  door_seen = 0;
  flash_seen = 0;
  game_frame(viewer_input(joy));
  { extern uint8 md_snd_pending; if (md_snd_pending) { extern void md_snd_frame(void); md_snd_frame(); } }
  { extern uint8 nt_frame_noupdate;              /* cuadro sin NMI con actualización (caja de mensaje): el SNES deja
                                                    la OAM como estaba: la lista anterior, sin su caja */
    if (nt_frame_noupdate) {
      sp_ptr = spr;
      for (uint16 i = mb_prev_n; i < nspr_out && i < MAX_SPR; i++) *sp_ptr++ = spr_out[i];
    } }
}

/* lo que la lógica dejó en sus colas pasa a las del vblank (el vblank ya tomó el cuadro anterior: las suyas están
   vacías) */
static void pipe_take(void) {
  for (uint16 i = 0; i < text_nl; i++) { text_q[i][0] = text_ql[i][0]; text_q[i][1] = text_ql[i][1]; }
  text_n = text_nl; text_nl = 0;
  for (uint16 i = 0; i < dyn_nl; i++) dyn_q[i] = dyn_ql[i];
  dyn_n = dyn_nl; dyn_nl = 0;
  if (arm_dmal) { arm_dma = arm_dmal; arm_dmal = 0; }
  if (gr_dirty_l) { gr_dirty = 1; gr_dirty_l = 0; }
  if (beam_dmal) { beam_dma = beam_dmal; beam_dmal = 0; beamc_v = beamc_l; }
  if (ga_called) ga_want = ga_want_l;
  m7_variant = m7_variant_l;
  if (md_zebes) zebes_take();
}

/* fundido a negro: cram_out = los colores con cada componente (3 bits) por brillo/15. Se arma al preparar el cuadro
   (md_post), no en el vblank: son ~25 líneas que se comían el vblank de la cinemática (docs/54) */
static const uint8 kBright[16][8] = {   /* (v * brillo + 7) / 15 (sin divisiones: el 68000 no tiene de 32 bits) */
  { 0, 0, 0, 0, 0, 0, 0, 0 },
  { 0, 0, 0, 0, 0, 0, 0, 0 },
  { 0, 0, 0, 0, 1, 1, 1, 1 },
  { 0, 0, 0, 1, 1, 1, 1, 1 },
  { 0, 0, 1, 1, 1, 1, 2, 2 },
  { 0, 0, 1, 1, 1, 2, 2, 2 },
  { 0, 0, 1, 1, 2, 2, 2, 3 },
  { 0, 0, 1, 1, 2, 2, 3, 3 },
  { 0, 1, 1, 2, 2, 3, 3, 4 },
  { 0, 1, 1, 2, 2, 3, 4, 4 },
  { 0, 1, 1, 2, 3, 3, 4, 5 },
  { 0, 1, 1, 2, 3, 4, 4, 5 },
  { 0, 1, 2, 2, 3, 4, 5, 6 },
  { 0, 1, 2, 3, 3, 4, 5, 6 },
  { 0, 1, 2, 3, 4, 5, 6, 7 },
  { 0, 1, 2, 3, 4, 5, 6, 7 } };
NT_LATE __attribute__((noinline, optimize("Os"))) uint16 md_bright_cram(uint16 c) {   /* md_zebes.c: un color con el brillo */
  const uint8 *bt = kBright[md_bright_l & 15];
  return (uint16)(bt[(c >> 1) & 7] << 1 | bt[(c >> 5) & 7] << 5 | bt[(c >> 9) & 7] << 9);
}
static void cram_bright(void) {
  const uint16 *src = (md_tint && cram_t_ok) ? cram_t : cram;
  const uint8 *bt = kBright[md_bright & 15];
  for (uint16 i = 0; i < 64; i++) {
    uint16 c = src[i];
    cram_out[i] = (uint16)(bt[(c >> 1) & 7] << 1 | bt[(c >> 5) & 7] << 5 | bt[(c >> 9) & 7] << 9);
  }
  cram_out_ok = 1;
}

/* segunda parte: con el vblank libre (md_sync), se arma lo que va al VDP */
uint16 md_cone_frame(void);
uint16 md_rbeam_post(void);
uint8 zebes_esc_text_on(void);                 /* md_zebes.c: el texto de la huida de Mother Brain */                    /* md_rbeam.c: el rayo arco iris de Mother Brain */
void md_rbeam_color(void), md_rbeam_vblank(void), md_rbeam_room(void);
uint8 md_cone_pb_tint(int16 *r, int16 *g, int16 *b);
const void *md_cone_sat(uint8 bank);
void md_cone_color(void);
void md_cone_vblank(void);
void md_cone_room(void);
/* lluvia (FX 0x0A, la sala de aterrizaje: docs/59). En el SNES (FxTypeFunc_A_Rain $88:D950) el BG3 lleva una bruma (el
   tinte) y motas: su tilemap ($8A:A100, 32x32) tiene ~70 % de celdas sin motas y el resto con uno de 5 tiles de
   motas (0x50-0x54, colores 1-2), y la capa entera se mueve (HdmaobjPreInstr_RainBg3Scroll $88:D9A1): 6 píxeles
   hacia abajo por cuadro y de lado lo que eligió $88:D981 al entrar (g_word_88D992: 6 o 4 a la izquierda o a la
   derecha), fija a la pantalla; queda en bg3_xpos y bg3_ypos. Aquí, en el plano A: las celdas vacías de la sala
   llevan uno de 16 tiles que juntos son un trozo de 32x32 de esa imagen (rain_cell, md_zebes.c), y cada cuadro esos
   tiles se rehacen corridos (bg3 menos la cámara, mod 32) y se suben en el vblank (512 bytes). El trozo tiene que ser
   de más del doble de lo que se mueve en un cuadro: con tiles de 8 que se repetían cada uno, 6 hacia abajo se veía
   como 2 hacia arriba. Para que no se vea la cuadrícula, cada bloque de 4x4 celdas lo muestra empezando en otro lugar
   (en los bordes de los bloques las motas se cortan). Antes eran 32 sprites de 4 tiles en fila o en columna: se
   veían bloques y rayas, ~40 % de las motas, y en la prueba de regresión se perdían 35 cuadros en el aterrizaje. Los
   tiles van al final de 0xF000, antes del gancho (la luz de la bomba de poder llega hasta el 2004; mientras dura no se
   rehacen: su RAM es la misma) */
#define RAIN_T0 2027                            /* RAIN_NT tiles (md_zebes.c: rain_cell) */
#define RAIN_NT 16                              /* 4x4: un trozo de 32x32 de la imagen del BG3 */
static uint8 rain_slot, rain_up, rain_slot_k = 0xFF, rain_pal_dirty = 1, rain_fixed;   /* color de las motas (línea 3) */
/* 512 bytes en la RAM de la sala del rayo arco iris (md_rbeam.c, cinematic_text_tilemap 2528-3199), que aquí no se usa */
#define rain_tiles ((uint32 *)((uint8 *)cinematic_text_tilemap + 2528))
extern volatile uint16 md_frame_count;
uint8 zebes_cone_slot(uint16 c);
/* el color de las motas: en el SNES el BG3 se suma a la sala (LayerBlendFunc): cada mota es su color (palette_buffer
   25 o 26) más el cielo de atrás, casi siempre el oscuro (5.5.6: las motas se ven 15.14.16 y 11.10.12). Aquí uno
   solo: el medio de los dos más la mitad del gris del medio del cielo (el índice 85); con el gris entero (antes)
   salían casi blancas */
static __attribute__((noinline, optimize("Os"))) uint16 rain_col(void) {
  uint16 a = palette_buffer[25], c = palette_buffer[26], b = md_fine_mask ? palette_buffer[85] : 0, o = 0;
  for (uint16 sh = 0; sh < 15; sh += 5) {
    uint16 k = (((a >> sh) & 31) + ((c >> sh) & 31) + ((b >> sh) & 31)) >> 1;
    o |= (k > 31 ? 31 : k) << sh;
  }
  return o;
}
static __attribute__((noinline, optimize("Os"))) void rain_post(void) {
  rain_slot = 0;
  if (!md_zebes || cine_stage || fx_type != 0xA) return;
  if (nt_msgbox_active) {                       /* como en el SNES (la caja es el BG3, que era la lluvia): sin lluvia
                                                   mientras está la caja (sus motas quedaban con otro color) */
    memset(rain_tiles, 0, RAIN_NT * 32);
    rain_up = 1;
    return;
  }
  if (rain_pal_dirty && (rain_slot_k == 0xFF || !(md_frame_count & 15))) {   /* el color de las motas: si cambió la
                                                   paleta, como mucho cada 16 cuadros (en la sala de aterrizaje cambia casi siempre) */
    rain_pal_dirty = 0;
    /* primero el 8: la primera línea de la sala (ZH_L0) tiene todavía los colores del HUD, y su 8 (0x668) es casi el
       gris de las motas (con el 15, negro, salían puntos en esa línea) */
    static const uint8 kTry[5] = { 8, 15, 14, 7, 6 };
    uint8 sl = 0, fx = 0;
    for (uint16 i = 0; i < 5 && !sl; i++) if (zebes_cone_slot(kTry[i])) sl = kTry[i];
    if (!sl) {                                  /* sin lugar libre: el color más parecido de la línea 3 (las celdas
                                                   la tienen fija) */
      uint16 want = kCram555[rain_col()], best = 0xFFFF;
      for (uint16 i = 1; i < 16; i++) {
        uint16 v = zobj_col[i - 1];
        int16 dr = (int16)(v & 0xE) - (int16)(want & 0xE), dg = (int16)((v >> 4) & 0xE) - (int16)((want >> 4) & 0xE);
        int16 db = (int16)((v >> 8) & 0xE) - (int16)((want >> 8) & 0xE);
        uint16 d = (uint16)(dr * dr + dg * dg + db * db);
        if (d < best) { best = d; sl = (uint8)i; }
      }
      fx = 1;                                   /* (no se pinta: se usa como está) */
    }
    rain_slot_k = sl; rain_fixed = fx;
  }
  rain_slot = rain_slot_k == 0xFF ? 0 : rain_slot_k;
  if (!rain_slot || ncone || (power_bomb_explosion_status & 0x8000)) return;   /* (la luz de la bomba y el cono de los
                                                   rayos X usan la misma RAM: se quedan los tiles de antes) */
  /* los 16 tiles (4x4: el trozo de 32x32, kRainPat de mkdata.py) corridos: el píxel px, fila py del tile (i, j) es el
     (8 i + px + ox, 8 j + py + oy) del trozo, mod 32; corrido de a tiles enteros (q) y dentro del tile (rr, ya hecho
     en la tabla). Los tiles van por columnas (el de la columna i, fila j es el 4 i + j: md_zebes.c, rain_cell), así
     cada columna son 32 filas seguidas: dos tramos de copia con un AND (con índices por fila se perdían 62 cuadros
     en la prueba del aterrizaje) */
  uint16 ox = (uint16)(bg3_xpos - layer1_x_pos) & 31, oy = (uint16)(bg3_ypos - layer1_y_pos) & 31;
  uint16 q = ox >> 3, rr = ox & 7;
  uint32 col = rain_slot * 0x11111111u;
  uint32 *o = rain_tiles;
  for (uint16 i = 0; i < 4; i++) {
    const uint32 *src = kRainPat + ((((i + q) & 3) << 3) + rr) * 32, *sp = src + oy;
    if (rain_slot == 15) {                      /* color 15: la tabla ya tiene el valor final (0xF por mota) */
      memcpy(o, sp, (32 - oy) * 4); o += 32 - oy;
      memcpy(o, src, oy * 4); o += oy;
      continue;
    }
    for (int16 n = 31 - oy; n >= 0; n--) *o++ = *sp++ & col;
    for (int16 n = (int16)oy - 1; n >= 0; n--) *o++ = *src++ & col;
  }
  rain_up = 1;
}
static void rain_vblank(void) {                 /* los tiles (rain_post los armó) */
  rain_up = 0;
  vdp_dma_vram(rain_tiles, RAIN_T0 * 32, RAIN_NT * 16);
}

void md_ending_frame(void);
void ed_vblank(void);
void md_death_frame(void);
extern uint8 dh_on;
uint8 md_filemap_frame_(void);
void md_post(void) {
  if (fm_on && md_filemap_frame_()) return; /* el mapa de la partida (estado 5): md_filemap.c */
  if (ed_on) { md_ending_frame(); return; }   /* el final (estado 39): md_ending.c */
  if (dh_on) { md_death_frame(); return; }    /* la muerte de Samus: md_death.c */
  if (pz_dim) { rain_slot_k = 0xFF; rain_pal_dirty = 1; md_pause_frame(); return; }   /* pausa (estados 12-18): md_pause.c (pisa la RAM de los tiles de la lluvia) */
  pipe_take();
  md_haze_read();
  ncone = (md_zebes && !cine_stage && !nt_msgbox_active && !mb_shown) ? md_cone_frame() : 0;
  if (md_zebes && !cine_stage && !nt_msgbox_active && !mb_shown) md_rbeam_post();   /* el rayo arco iris (md_rbeam.c) */
  if (md_zebes) md_msgbox_post();
  /* conos de luz (md_cone.c): al final de la lista de sprites */
  rain_post();
  nspr = (uint16)(sp_ptr - spr);
#ifdef MD_SPRSUM
  { uint16 sum = nspr; const uint16 *w = (const uint16 *)spr; for (uint16 i = 0; i < nspr * 4; i++) sum = (sum << 1 | sum >> 15) ^ w[i];
    if ((uint16)(md_frame_count - MD_SPRSUM) < 256) md_spr_sum[(uint16)(md_frame_count - MD_SPRSUM)] = sum; }
#endif
  if (g_room->door_sm) m7_variant = door_seen;    /* celdas de la puerta en el plano A mientras Ridley la dibuja */
  /* fin de la huida: si el motor deja de pedir cuadros con Ridley todavía en el plano B, se pasa al último cuadro
     (vacío): su cambio repone el plano B de la sala */
  if (!ga_called && ga_shown >= 0 && kGetaway[ga_shown].w) ga_want = GETAWAY_FRAMES - 1;
  ga_called = 0;
  ga_post();
  md_frame_count++;
  /* tiles de Samus (NMI: NmiTransferSamusToVram) */
  if (nmi_copy_samus_halves & 0xFF) {
    const SamusTileDef *d = find_tiledef(nmi_copy_samus_top_half_src);
    if (d) { samus_dma_src[0] = kSamusTileBlob + d->first * 32; samus_dma_tiles[0] = d->count; }
    else missing(8, nmi_copy_samus_top_half_src, 0, 0);
  }
  if (nmi_copy_samus_halves & 0xFF00) {
    const SamusTileDef *d = find_tiledef(nmi_copy_samus_bottom_half_src);
    if (d) { samus_dma_src[1] = kSamusTileBlob + d->first * 32; samus_dma_tiles[1] = d->count; }
    else missing(8, nmi_copy_samus_bottom_half_src, 1, 0);
  }
  if (intro_on) {                               /* la intro: su propio dibujo (md_intro.c) */
    if (game_state == 30) { intro_frame(); return; }
    intro_on = 0;
  }
  /* el tinte de la matemática de color (ver tint_cram) */
  {
    int16 r = 0, g = 0, b = 0;
    if (md_zebes && !cine_stage && hz_state == HZ_OFF) {
      uint8 cfg = (uint8)fx_layer_blending_config_c;
      if (cfg == 0x2A) { r = -6; g = -2; }                      /* LayerBlendFunc_2A: COLDATA 38/66/0x80, resta */
      else if (cfg == 0x28) { r = -5; }                         /* LayerBlendFunc_28: COLDATA 37/64/0x80, resta */
      /* (0x2C, la neblina del Bomb Torizo: por franjas, lq_prepare) */
      if (fx_type == 0x0C) {                                    /* niebla: su BG3 sumado */
        uint32 sr = 0, sg = 0, sb = 0;
        for (uint16 i = 0; i < 32; i++) {
          uint16 w = kFogW[i], c = palette_buffer[i];
          if (!w) continue;
          sr += (uint32)w * (c & 31); sg += (uint32)w * ((c >> 5) & 31); sb += (uint32)w * ((c >> 10) & 31);
        }
        r += (int16)((sr + 32768) >> 16); g += (int16)((sg + 32768) >> 16); b += (int16)((sb + 32768) >> 16);
      }
      if (fx_type == 0x0A) {                                    /* lluvia: su BG3 sumado (como el líquido, lq_prepare:
                                                                   92 % el color 3 de la línea 6, 5 % el 2, 3 % el 1),
                                                                   en la sala de aterrizaje G+1 B+2 de 5 bits (medido
                                                                   en el SNES), lo que separa las franjas del cielo */
        const uint16 *pl = palette_buffer + 24;
        r += (int16)((29 * (pl[3] & 31) + 2 * (pl[2] & 31) + (pl[1] & 31)) >> 5);
        g += (int16)((29 * ((pl[3] >> 5) & 31) + 2 * ((pl[2] >> 5) & 31) + ((pl[1] >> 5) & 31)) >> 5);
        b += (int16)((29 * ((pl[3] >> 10) & 31) + 2 * ((pl[2] >> 10) & 31) + ((pl[1] >> 10) & 31)) >> 5);
      }
      /* bomba de poder cubriendo toda el área de juego (md_cone.c, docs/58): solo su color fijo, sumado (en el SNES
         su matemática de color reemplaza la de la sala: HandleLayerBlendingPowerBomb, $88:81FE) */
      int16 pr = 0, pg = 0, pbl = 0;
      if (md_cone_pb_tint(&pr, &pg, &pbl)) { r = pr; g = pg; b = pbl; }
#ifndef XRAY_TINT
#define XRAY_TINT 3
#endif
      /* rayos X (hdmaobj.c): el SNES suma COLDATA (7, 7, 7) a medias dentro del cono (CGADSUB 0x73) y fuera queda más
         oscuro; la Genesis oscurece fuera con el modo sombra/luz (md_cone.c) y aclara un poco todo: el cono se
         distingue más (más tinte aclara también lo de afuera: con 6 quedaba como sin rayos X) */
      if (xray_on && (fx_layer_blending_config_c & 0x6000)) { r += XRAY_TINT; g += XRAY_TINT; b += XRAY_TINT; }
    }
    uint8 on = r || g || b;
    if (on != tint_on || r != tint_r || g != tint_g || b != tint_b) {
      tint_on = on; tint_r = (int8)r; tint_g = (int8)g; tint_b = (int8)b;
      if (on) tint_tables();
      nt_pal_all();
    }
  }
  /* destello de cristal (poses D3/D4): Samus y la burbuja usan la paleta 6 del SNES (palette_buffer 224-239, la que
     va cambiando Samus_HandleCrystalFlashPals); la línea de Samus sale de esos índices mientras dura */
  samus_line_src(samus_pose == kPose_D3_FaceR_CrystalFlash || samus_pose == kPose_D4_FaceL_CrystalFlash ? 224 : 192);
  /* colores: cada uno sale de un índice de palette_buffer (tabla de la sala), solo si la paleta cambió */
  if (nt_palette_changed) {
    nt_palette_changed = 0;
    rain_pal_dirty = 1;
    /* (los índices que cambiaron, uno por uno: Mother Brain cambia colores lejos entre sí y el rango entero era casi
       toda la paleta) */
    uint8 narrow = nt_palette_hi - nt_palette_lo < 32, few = narrow;
    uint8 p7 = md_mb_pal7 && boss_id == 10;     /* (la cabeza muerta de Mother Brain: la línea 1 desde la paleta 7) */
    if (!few) {                                 /* (rango grande: ¿pocos grupos de 8 sueltos? hasta 6) */
      uint16 nb = 0;
      for (uint16 b = nt_palette_lo >> 3; b <= (uint16)(nt_palette_hi >> 3) && nb <= 6; b++) if (nt_pal_bits[b]) nb++;
      few = nb <= 6;
    }
    if (p7) few = 0;                            /* (la línea 1 sale de otros índices que los de cram_rev) */
    if (!md_zebes) ;                            /* (el líquido es solo de Zebes) */
    else {
      /* el líquido rehace solo los colores que salen de los índices marcados (lq_partial), salvo que haya cambiado casi
         toda la paleta: el ciclo de calor de Norfair cambia colores repartidos en muchos grupos de 8 y con el límite de
         "few" (6 grupos) rehacía las 2 x 63 cada vez */
      uint16 ng = 0;
      for (uint16 b = nt_palette_lo >> 3; b <= (uint16)(nt_palette_hi >> 3); b++)
        if (nt_pal_bits[b]) { lq_bits[b] |= nt_pal_bits[b]; ng++; }
      if (ng > 20) lq_pal_dirty = 1; else lq_any = 1;
    }
    const uint8 *pb = (const uint8 *)palette_buffer;
    const uint8 *lut = (const uint8 *)kCram555;
    /* (los lugares del cielo los pone fine_fix: escritos aquí y después allí, la CRAM se subía en cada cambio) */
    uint32 fine_on = md_zebes ? md_fine_mask : 0;
    if (few) {
      /* pocos índices (ciclo de color de la puerta, paleta de Samus): solo los colores que salen de ellos */
      for (uint16 i = nt_palette_lo; i <= nt_palette_hi; i++) {
        if (!narrow) {                           /* (rango grande con pocos: los grupos de 8 sin cambio se saltan) */
          if (!(i & 7) && !nt_pal_bits[i >> 3] && i + 7 <= nt_palette_hi) { i += 7; continue; }
          if (!(nt_pal_bits[i >> 3] & (1 << (i & 7)))) continue;
        }
        uint8 slot = cram_rev[i];
        if (slot == 0xFF) continue;
        do {
          uint16 v = *(const uint16 *)(lut + (uint16)(*(const uint16 *)(pb + i * 2) << 1));
          if (tint_on && slot < 48) v = tint_cram(palette_buffer[i]);
          if (v != cram[slot] && !(slot < 32 && (fine_on >> slot) & 1)) { cram[slot] = v; cram_dirty = 1; }
          slot = cram_next[slot];
        } while (slot != 0xFF);
      }
    } else {
      const uint16 *off = cram_off;
      uint16 *c = cram;
      for (uint16 i = 64; i; i--) {
        uint16 o = *off++;
        if (o == 0xFFFE) { c++; continue; }
        if (p7 && o >= 290 && o < 320 && c >= cram + 16 && c < cram + 32) o += 192;
        uint16 v = o == 0xFFFF ? 0 : *(const uint16 *)(lut + (uint16)(*(const uint16 *)(pb + o) << 1));
        if (tint_on && c < cram + 48 && o != 0xFFFF) v = tint_cram(*(const uint16 *)(pb + o));
        if (v != *c && !(i > 32 && (fine_on >> (64 - i)) & 1)) { *c = v; cram_dirty = 1; }
        c++;
      }
    }
    { uint32 *w = (uint32 *)nt_pal_bits; w[0] = w[1] = w[2] = w[3] = w[4] = w[5] = w[6] = w[7] = 0; }
    fine_fix();
    if (palette_buffer[0] != hz_last_c) hz_bd_dirty = 1;   /* el degradado sale solo del color de fondo */
    rl_pal_dirty = 1;
  }
  /* brillo: al final de Ceres, en las cinemáticas, en el fin de juego y al despegar de Zebes (GameState_38 $82:84BD:
     HandleFadeOut hasta INIDISP 0x80, y el primer cuadro del 39, aún en negro); en el resto el juego no usa INIDISP
     para fundir. Aquí el de este cuadro para los colores de la línea 3 de Zebes (zebes_obj_colors los arma ya con el
     brillo); md_bright cambia más abajo, junto a cram_out (el vblank puede caer en medio) */
  md_bright_l = 15;
  if ((game_state >= 32 && game_state <= 39) || game_state == 25 || game_state == 26 || game_state == 6)
    md_bright_l = (reg_INIDISP & 0x80) ? 0 : (reg_INIDISP & 0xF);
  if (md_zebes) { zebes_obj_colors(); boss_flash_post(); md_cone_color(); ff_dark(); }
  if (md_zebes && (fx_type == 2 || fx_type == 4 || fx_type == 6 || fx_type == 0x26 || (uint8)fx_layer_blending_config_c == 0x2C))
    lq_prepare();
  else lq_on = 0;
  /* (la bruma de la lluvia, FX 0x0A, no va por aquí: en la sala de aterrizaje la paleta cambia casi cada cuadro y
     rehacer las tablas del líquido atrasaba el juego; va en el tinte, arriba: suma G+1 B+2 de 5 bits) */
  if (rain_slot && !rain_fixed) {               /* el color de las motas de la lluvia (rain_post) */
    uint16 c = kCram555[rain_col()];
    zobj_col[rain_slot - 1] = c;
    if (lq_on) lq_col[48 + rain_slot] = c;
  }
  mb_cram_override();   /* colores de los enemigos (debajo del HUD) y del cono */
  if (md_zebes) md_rbeam_color();
  if (md_zebes && zebes_esc_text_on()) {        /* texto de la huida (md_zebes.c): colores 1 y 3 de la paleta 1 del SNES */
    uint16 a = kCram555[palette_buffer[17] & 0x7FFF], b = kCram555[palette_buffer[19] & 0x7FFF];
    if (cram[17] != a || cram[19] != b) { cram[17] = a; cram[19] = b; cram_dirty = 1; }
  }
  /* La línea de Ridley (paleta 7 de los sprites del SNES), cada cuadro:
     - parpadeo: toma los colores de la paleta 0 del SNES (allí: los mismos tiles con otra paleta);
     - haze: en el SNES el color math suma el degradado también a los sprites de las paletas 4-7, así que Ridley
       oscuro antes de la pelea no se ve contra el fondo. Aquí se suma a sus colores el nivel de la banda donde
       está (un solo nivel para todo Ridley; en el SNES cambia cada 8 líneas). */
  if (g_room->flash_line) {
    const uint8 *pb = (const uint8 *)palette_buffer;
    const uint16 *lut = kCram555;
    uint16 L = g_room->flash_line * 16, add = 0;
    if (hz_state != HZ_OFF) {
      int16 band = (int16)((int16)(enemy_data[0].y_pos - layer1_y_pos) >> 3) - 6;
      add = band < 0 ? 0 : hz_tab[band > 15 ? 15 : band] & 31;
    }
    static uint16 rl_add = 0xFFFF, rl_lit;
    if (rl_pal_dirty || add != rl_add || flash_shown != flash_seen || flash_seen) {   /* solo si algo cambió */
    rl_pal_dirty = 0;
    rl_add = add;
    uint16 lit = 0;
    for (uint16 c = 1; c < 16; c++) {
      uint16 o = flash_seen ? (uint16)((g_room->flash_base + c) * 2) : cram_off[L + c];
      uint16 v = 0;
      if (o != 0xFFFF) {
        uint16 sc = *(const uint16 *)(pb + o) & 0x7FFF;
        lit |= sc;
        if (add) {
          if (hz_red) { uint16 r = (sc & 31) + add; sc = (sc & ~31) | (r > 31 ? 31 : r); }
          else { uint16 bl = ((sc >> 10) & 31) + add; sc = (sc & 0x03FF) | ((bl > 31 ? 31 : bl) << 10); }
        }
        v = lut[sc];
      }
      if (v != cram[L + c]) { cram[L + c] = v; cram_dirty = 1; }
    }
    flash_shown = flash_seen;
    rl_lit = lit;
    }
    uint16 lit = rl_lit;
    /* toda negra (antes de la pelea): en el SNES, negro + haze = el fondo de cada banda, no se ve. Con un solo
       nivel para todo Ridley quedaría una silueta: sus sprites se sacan de la lista. */
    if (!lit && add) {
      GenSpr *d = spr;
      for (GenSpr *q = spr; q < sp_ptr; q++)
        if (((q->attr >> 13) & 3) != g_room->flash_line) *d++ = *q;
      for (GenSpr *q = spr; q < d; q++) q->size_link = (q->size_link & 0x0F00) | (uint16)(q - spr + 1);
      sp_ptr = d;
      nspr = (uint16)(d - spr);
    }
  }
  if (ga_shown >= 0 && kGetaway[ga_shown].w) {     /* huida: la línea 1 tiene los colores del cuadro mostrado */
    for (uint16 c = 0; c < 15; c++)
      if (cram[17 + c] != kGetaway[ga_shown].pal[c]) { cram[17 + c] = kGetaway[ga_shown].pal[c]; cram_dirty = 1; }
  }
  if (hz_state != HZ_OFF && hz_bd_dirty) { hz_bd_dirty = 0; hz_build_backdrop(); }
  /* scroll: el plano A es la sala entera (o el plano de modo 7); el B, la capa 2 o el fondo de biblioteca */
  scroll_ax = layer1_x_pos + nt_shake_bg1x;      /* temblor (HandleRoomShaking): lo que el SNES suma a BG1HOFS */
  /* Medido contra el SNES: allí el HUD ocupa las líneas 0-29 y el juego empieza en la 30; aquí la ventana del HUD
     ocupa 32 líneas (4 filas). Toda la imagen va 2 líneas más abajo que en el SNES: el HUD queda igual respecto
     del juego, y el juego empieza justo debajo de la ventana. */
  scroll_ay = layer1_y_pos + nt_shake_bg1y;
  if (g_room->b_mode == 1) { scroll_bx = reg_BG2HOFS; scroll_by = reg_BG2VOFS; }
  else { scroll_bx = layer2_x_pos + nt_shake_bg2x; scroll_by = layer2_y_pos + nt_shake_bg2y; }
  if (md_zebes && room_ptr == 0xA66A) {
    /* las estatuas de Tourian (FxTypeFunc_26, $88:DB8A): el BG2 del SNES es de 32x64 (BG2SC 0x4A: con el BG2HOFS de
       256 da la vuelta y se ve la pantalla de la izquierda, la de las estatuas) y el HDMA $88:DCFA le da el BG2VOFS
       desde statue_bg2_ypos (las estatuas que se hunden al vencer a los cuatro jefes) */
    scroll_bx &= 0xFF;
    scroll_by = statue_bg2_ypos;
    /* el plano B de la Genesis da la vuelta a las 32 filas y el BG2 del SNES a las 64 (las de abajo, vacías): cuando
       la figura (filas 12-22 del mapa) ya bajó fuera de la pantalla, el plano B muestra su mitad derecha, vacía */
    int16 t = (int16)(((96 - scroll_by) + 256) & 0x1FF) - 256;
    if (t >= 224 || t <= -88) scroll_bx = 256;
  }
  if (lq_on && lq_wv_next[14]) {               /* onda de Crocomire: el HDMA reemplaza al BG2VOFS en todas las líneas */
    scroll_by += (uint16)(crocomire_bg2_scroll_hdma_data[0] - reg_BG2VOFS);
    for (uint16 k = 0; k < lq_wn; k++) lq_wv_next[k] += scroll_by;
  }
  lq_wv_next[15] = scroll_by;
  if (cine_stage) cine_frame(); else hud_prepare();
  if (md_zebes && !cine_stage) {
    /* la ventana dibujada sigue a la cámara sin el temblor (unos píxeles: entra en su margen); con él se volvían a
       dibujar columnas y filas en cada cuadro del temblor (Kraid hundiéndose) */
    zebes_frame(scroll_ax - nt_shake_bg1x, scroll_ay - nt_shake_bg1y,
                g_room->b_mode == 1 ? scroll_bx : scroll_bx - nt_shake_bg2x,
                g_room->b_mode == 1 ? scroll_by : scroll_by - nt_shake_bg2y);
    pw_on = 0; dg_on = 0;
    if (zebes_sky_on()) { rot_h_dg_clear(); zebes_sky_lines(rot_h, scroll_ax, scroll_ay); }
    else if (!(pw_on = phantoon_wave(rot_h, scroll_ax))) pw_on = dg_on = draygon_bg2(rot_h, scroll_ax, scroll_bx);
    else rot_h_dg_clear();
  } else pw_on = dg_on = 0;
  /* modo 7 girado (pozo en la huida) */
  if (g_room->wall) ring_follow();
  rot_on = g_room->wall && reg_M7B != 0;
  if (rot_on) {
    rot_h_dg_clear();
    int16 hofs = scroll_ax, vofs = scroll_ay;
    int16 B = (int16)reg_M7B, C = (int16)reg_M7C;
    int32 h = -((int32)hofs << 8) - (int32)B * ((int16)(vofs - 2) - (int16)reg_M7Y);   /* línea 0 de la Genesis = línea -2 del SNES */
    /* por línea: la parte entera de h/256 para los dos planos, h -= B. En 16.16 (h << 8) la parte entera es la
       palabra alta (swap): ~37 ciclos por línea en lugar de ~80 con el desplazamiento de 32 bits */
    {
      register uint32 H __asm__("d0") = (uint32)h << 8;
      register int32 S __asm__("d1") = -((int32)B << 8);
      register uint16 *d __asm__("a0") = rot_h;
      register uint16 n __asm__("d4") = 224 / 2 - 1;
      __asm__ volatile(
        "1: move.l %0,%%d2\n"
        "   swap %%d2\n"
        "   move.w %%d2,(%2)+\n"
        "   move.w %%d2,(%2)+\n"
        "   add.l %1,%0\n"
        "   move.l %0,%%d2\n"
        "   swap %%d2\n"
        "   move.w %%d2,(%2)+\n"
        "   move.w %%d2,(%2)+\n"
        "   add.l %1,%0\n"
        "   dbra %3,1b\n"
        : "+d"(H), "+d"(S), "+a"(d), "+d"(n) : : "d2", "memory", "cc");
    }
    int32 vv = ((int32)vofs << 8) + (int32)C * ((int16)(8 + hofs) - (int16)reg_M7X);
    for (uint16 c = 0; c < 16; c++) {
      uint16 v = (uint16)(vv >> 8);
      rot_v[2 * c] = v;
      rot_v[2 * c + 1] = v;
      vv += (int32)C * 16;
    }
  }
  if (md_bright_l != md_bright) { md_bright = md_bright_l; cram_dirty = 1; }
  /* huida: en el SNES el haze rojo (Ridley ya se fue) suma un degradado de rojo a todo con el color math (de 0 arriba
     a 15/31 abajo). La Genesis no puede cambiar todos los colores línea a línea: suma un rojo fijo (el del medio de
     la pantalla) a los colores de la sala y de los sprites, menos el HUD; el degradado queda en el color de fondo. */
  uint8 t = (!cine_stage && hz_state != HZ_OFF && hz_red) ? 2 : 0;
  if (t != md_tint) { md_tint = t; cram_dirty = 1; cram_t_ok = 0; }
  if (md_tint && (cram_dirty || !cram_t_ok)) {
    for (uint16 i = 0; i < 64; i++) {
      uint16 c = cram[i];
      if ((i & 15) == 0 || (i >= 48 && i <= 48 + HUD_NSLOTS)) { cram_t[i] = c; continue; }
      uint16 r = ((c >> 1) & 7) + md_tint;
      cram_t[i] = (c & ~0xE) | ((r > 7 ? 7 : r) << 1);
    }
    cram_t_ok = 1;
    cram_dirty = 1;
  }
  if (cram_dirty && md_bright != 15) cram_bright();
  /* la línea 3 de la sala debajo del HUD (src3, Ceres): sus colores con el rojo de la huida y el brillo, para la
     interrupción de la línea 31 (md_hint / md_hint_obj) */
  if (!md_zebes && g_room && g_room->src3) {
    const uint8 *bt = kBright[md_bright & 15];
    for (uint16 i = 0; i < 15; i++) {
      uint8 sx = g_room->src3[i];
      uint16 c = sx == 0xFF ? 0 : kCram555[palette_buffer[sx] & 0x7FFF];
      if (md_tint && c) { uint16 r = ((c >> 1) & 7) + md_tint; c = (c & ~0xE) | ((r > 7 ? 7 : r) << 1); }
      if (md_bright != 15) c = (uint16)(bt[(c >> 1) & 7] << 1 | bt[(c >> 5) & 7] << 5 | bt[(c >> 9) & 7] << 9);
      zobj_col[i] = c;
    }
  }
}

/* ------------------------------------------------------------------ vblank */
static uint8 hud_tiles_lost;                   /* las cinemáticas usaron los tiles del HUD (CINE_BG_BASE, círculo) */
static void load_room_vram(void) {
  const MdRoom *R = g_room;
  samus_vram_src[0] = samus_vram_src[1] = 0;   /* VRAM nueva: los tiles de Samus se copian otra vez */
  vdp_display(0);
  if (cine_stage) hud_tiles_lost = 1;
  else if (hud_tiles_lost) {                    /* de vuelta al juego: el HUD otra vez con sus tiles */
    hud_tiles_lost = 0;
    vdp_dma_vram(kHudTiles, HUD_BASE * 32, HUD_TILE_COUNT * 16);
  }
  if (md_zebes && !cine_stage) {
    zebes_load_vram(scroll_ax, scroll_ay, scroll_bx, scroll_by);
    vdp_reg(0x12, 0x04);
    /* la pantalla se enciende al empezar el vblank siguiente (md_vint): la carga descomprime los tiles (docs/48) y puede
       pasarse a la imagen; encendida aquí, el resto del vblank (HUD, colores) se escribía con la imagen empezada */
    vb_display_pend = 1;
    return;
  }
  vdp_reg(0x10, R->plane_w == 32 && !R->wall ? 0x30 : 0x11);             /* 32x128 o 64x64 */
  /* (los tiles y planos de estas salas van en la página 7, mkmd.py: el fin de juego puede venir con la ventana 7 en
     la página de un nivel de Zebes) */
  extern uint8 md_cur_page;
  uint8 lp7 = md_cur_page;
  map_page_ext(room_blob_page(R, 0));
  vdp_dma_vram(R->tiles, (cine_stage ? CINE_BG_BASE : BG_BASE) * 32, R->tiles_total * 16);
  map_page_ext(room_blob_page(R, 1));
  if (R->wall) {                                /* pozo de modo 7: pared a la derecha, el pozo alrededor de la cámara */
    for (uint16 r = 0; r < 64; r++) {
      vdp_set_vram_write(MD_VRAM_PLANE_A + r * 128 + 64);
      for (uint16 c = 0; c < 32; c++) VDP_DATA = R->wall[(r & 1) * 2 + (c & 1)];
    }
    ring_top = ((int16)scroll_ay >> 3) - RING_ABOVE;
    for (int16 i = 0; i < 64; i++) ring_row_write(ring_top + i);
    ring_n = 0;
  } else
    vdp_dma_vram(R->room == 0xC0FF && g_lang ? kRoomPlaneA_C0FE : R->planeA, MD_VRAM_PLANE_A, R->plane_w * R->plane_h);
  if (R->planeB) vdp_dma_vram(R->planeB, MD_VRAM_PLANE_B, R->plane_w * R->plane_h);
  else vdp_fill_vram(MD_VRAM_PLANE_B, 0, 0x1000);
  map_page_ext(lp7);
  vdp_reg(0x12, cine_stage ? 0x00 : 0x04);     /* ventana del HUD: no en las cinemáticas ni en los menús */
  if (cine_stage == 1) {                        /* tiles del círculo de la explosión (donde va el HUD) */
    circ_vram();
  }
  vdp_display(1);
}

#if defined(MD_LAGLOG) || defined(MD_M7LOG)
volatile uint8 md_vbs[8];
#define VBS(i) md_vbs[i] = VDP_VCOUNT >> 8
#else
#define VBS(i)
#endif
void md_vblank(uint16_t late) {
  VBS(0);
  uint16 sr;
  __asm__ volatile("move.w %%sr,%0\n\tmove.w #0x2700,%%sr" : "=d"(sr) : : "memory");   /* sin interrupciones mientras se escribe el VDP */
  md_vdp_busy = 1;
  vdp_reg(0x00, 0x04);                        /* sin interrupción horizontal mientras se escribe el VDP */
  vdp_reg(0x0F, 0x02);                        /* (la del círculo la deja en 0) */
  if (room_pending) {
    room_pending = 0;
    md_vb_room = 1;
    load_room_vram();
    md_cone_room();
    md_rbeam_room();
    hud_dirty_all = 1;
    cram_dirty = 1;
    cram_t_ok = 0;
    cram_out_ok = 0;
  }
  VBS(1);
  /* huida: primero, con todo el vblank (sus cambios de celdas grandes no caben después del resto); el DMA que
     haga se mide con lo que queda del vblank */
  ga_vblank();
  /* sprites */
  GenSpr *so = spr_out;
  uint16 n = nspr_out;
  if (n == 0) { so[0].y = 0; so[0].size_link = 0; so[0].attr = 0; so[0].x = 0; n = 1; }
  so[n - 1].size_link &= 0x0F00;             /* los enlaces se escriben al armar la lista; el último termina */
  uint16 c = ncone_out;                      /* el haz: el último de la lista enlaza con su primero */
  if (c) so[n - 1].size_link |= MAX_SPR - c;
  vdp_dma_vram(so, MD_VRAM_SPRITES, n * 4);
  if (nspr_shown > n) vdp_fill_vram(MD_VRAM_SPRITES + n * 8, 0, (nspr_shown - n) * 4);
  nspr_shown = n;
  if (c) vdp_dma_vram(md_cone_sat(md_spr_bank(so)), MD_VRAM_SPRITES + (MAX_SPR - c) * 8, c * 4);
  /* tiles de Samus: antes que los de los enemigos de Zebes (frz_vblank, que mide lo que queda y deja para el cuadro
     siguiente lo que no entra, y tiene respaldo) y los del cuerpo de Mother Brain. Iban después: en la pelea final el
     vblank se acababa antes en 1 de cada 25 cuadros y Samus se dibujaba con la pose nueva sobre los tiles de la vieja
     (piernas y brazos sueltos junto al torso) */
  if (vb_lines_left() >= 14) {                 /* si la huida se llevó el vblank, los de Samus esperan al siguiente */
    /* los que ya están en la VRAM no se vuelven a copiar (el SNES los copia cada cuadro; aquí la DMA para al 68000) */
    if (samus_dma_src[0] && (samus_dma_src[0] != samus_vram_src[0] || samus_dma_tiles[0] != samus_vram_n[0])) {
      vdp_dma_vram(samus_dma_src[0], SAMUS_BASE * 32, samus_dma_tiles[0] * 16);
      samus_vram_src[0] = samus_dma_src[0]; samus_vram_n[0] = samus_dma_tiles[0];
    }
    if (samus_dma_src[1] && (samus_dma_src[1] != samus_vram_src[1] || samus_dma_tiles[1] != samus_vram_n[1])) {
      vdp_dma_vram(samus_dma_src[1], (SAMUS_BASE + 16) * 32, samus_dma_tiles[1] * 16);
      samus_vram_src[1] = samus_dma_src[1]; samus_vram_n[1] = samus_dma_tiles[1];
    }
    /* Samus de frente (DrawSamusFrontExtra): su tile después de los de la mitad de arriba (que no llegan a él) */
    if (md_zebes && samus_pose == kPose_00_FaceF_Powersuit && samus_vram_n[0] < 16)
      vdp_dma_vram(kFrontTile, FRONT_TILE * 32, 16);
    samus_dma_src[0] = samus_dma_src[1] = 0;
    if (intro_on || cine_stage) samus_vram_src[0] = samus_vram_src[1] = 0;   /* ahí se usa la VRAM para otras cosas */
  }
  { void zebes_frz_vblank(void); if (md_zebes && !cine_stage && !room_pending) zebes_frz_vblank(); }   /* (md_zebes.c) */
  { void zebes_corpse_vblank(void); if (md_zebes && !cine_stage && !room_pending) zebes_corpse_vblank(); }   /* (cadáveres) */
  VBS(2);
  for (uint16 k = 0; k < MB_PER; k++)
    if (mb_dma_n[k]) { vdp_dma_vram(mb_buf + k * 256, mb_dma_dst[k], mb_dma_n[k]); mb_dma_n[k] = 0; }
  if (!mb_shown) md_cone_vblank();
  /* tiles dinámicos de Ridley */
  for (uint16 i = 0; i < dyn_n; i++)
    vdp_dma_vram(kDynTiles + dyn_q[i]->off, dyn_q[i]->tile * 32, 64);
  dyn_n = 0;
  if (arm_dma) { vdp_dma_vram(arm_dma, ARM_TILE * 32, 16); arm_dma = 0; }
  if (gr_dirty) { vdp_dma_vram(&gr_tiles[0][0], GRAPPLE_TILE * 32, 80); gr_dirty = 0; }
  if (beam_dma) {                    /* (y los 6 de la explosión del rayo, fijos: mkmd.beam_common) */
    vdp_dma_vram(beam_dma, BEAM_TILE * 32, 128); vdp_dma_vram(kBeamExplTiles, BEAM_EXPL_TILE * 32, 96);
    hyper_upload(beam_dma); beam_dma = 0;
    if (beamc_v != 0xFF) beamc_upload();
  }
  if (intro_on) {
    intro_vblank();
    md_vdp_busy = 0;
    __asm__ volatile("move.w %0,%%sr" : : "d"(sr) : "memory");
    return;
  }
  VBS(3);
  /* colores (con haze, la CRAM se rehace en cada vblank: las interrupciones la cambian a mitad de pantalla) */
  if (cram_dirty) {
    cram_dirty = 0;
    const uint16 *src = (md_tint && cram_t_ok) ? cram_t : cram;
    if (md_bright == 15) {
      vdp_write_cram(src, 64);
    } else {                                  /* fundido a negro: cada componente (3 bits) por brillo/15 */
      if (!cram_out_ok) cram_bright();
      vdp_write_cram(cram_out, 64);
    }
    md_bright_shown = md_bright;
  }
  if (hz_bd_ready) {                          /* lo armado en este cuadro pasa a la pantalla */
    hz_bd_ready = 0;
    hz_back ^= 1;
  }
  hz_bdp = hz_bd[hz_back ^ 1];
  VBS(4);
  /* HUD: filas 1-3 del plano Window (convertidas en md_frame); la fila 0 es negra */
  if (hud_black) {
    hud_black = 0;
    vdp_set_vram_write(MD_VRAM_WINDOW);
    for (uint16 i = 0; i < 32; i++) VDP_DATA = HUD_BLACK_CELL;
  }
  for (uint16 r = 0; hud_rows; r++, hud_rows >>= 1)
    if (hud_rows & 1) vdp_dma_vram(&hud_vram[r * 32], MD_VRAM_WINDOW + 64 + r * 64, 32);
  for (uint16 i = 0; i < text_n; i++) {        /* texto de la huida */
    vdp_set_vram_write(text_q[i][0]);
    VDP_DATA = text_q[i][1];
  }
  text_n = 0;
  if (md_zebes && !cine_stage && !room_pending) zebes_vblank();
  if (md_zebes && !cine_stage && !room_pending && !mb_shown) md_rbeam_vblank();   /* (después: el cuerpo ya escribió sus filas) */
  if (rain_up && md_zebes && !room_pending) rain_vblank();
  /* puerta del pozo (modo 7): dos versiones de unas celdas */
  uint8 repatch = 0;
  if (ring_n) {                                 /* pozo de modo 7: filas nuevas del anillo (desde la ROM: versión 0) */
    if (g_room->wall)
      for (uint16 i = 0; i < ring_n; i++) ring_row_write(ring_q[i]);
    ring_n = 0;
    repatch = m7_variant_shown != 0;
  }
  if (g_room->npatch && (m7_variant != m7_variant_shown || repatch)) {
    m7_variant_shown = m7_variant;
    const uint16 *p = g_room->patch;
    for (uint16 i = 0; i < g_room->npatch; i++, p += 3) {
      uint16 a = p[0];
      if (g_room->wall) {                       /* plano de 64 columnas en anillo: solo si la fila está cargada */
        int16 y = (int16)(a >> 5);
        if (y < ring_top || y >= ring_top + 64) continue;
        a = (uint16)(y & 63) * 64 + (a & 31);
      }
      vdp_set_vram_write(MD_VRAM_PLANE_A + a * 2);
      VDP_DATA = p[1 + m7_variant];
    }
  }
  VBS(5);
  /* scroll */
  uint8 zsky = !cine_stage && (zebes_sky_on() || pw_on);   /* (o la onda de Phantoon: también por línea) */
  uint8 smode = rot_on ? 0x07 : (cv_line || zsky) ? 0x03 : 0x00;   /* por línea y por columna, por línea, o la pantalla entera */
  uint8 smode_changed = smode != rot_shown;
  if (smode_changed) {
    rot_shown = smode;
    vdp_reg(0x0B, smode);
  }
  uint8 dgs = rot_hf & RH_SHOWN;
  rot_hf &= ~RH_SHOWN;                        /* (cualquier otro uso de la tabla del VDP: Draygon la sube otra vez) */
  if (cv_line) {                              /* círculo: el scroll horizontal por línea y la tabla nueva */
    if (cv_new || smode_changed) {
      cv_new = 0;
      cv_cur = cv_build;
      cv_build ^= 1;
      vdp_dma_vram(rot_h, MD_VRAM_HSCROLL, 224 * 2);
    }
    vdp_set_vsram_write(0);
    VDP_DATA = scroll_ay;
    VDP_DATA = cv_tab[cv_cur][0];
  } else if (zsky) {                          /* cielo de Zebes: el plano B por franjas */
    /* (Draygon: solo si su tabla cambió desde la última subida) */
    if (!(dg_on && (rot_hf & RH_DG) && dgs && !(rot_hf & RH_DIRTY)) || smode_changed) {
      rot_hf &= ~RH_DIRTY;
      vdp_dma_vram(rot_h, MD_VRAM_HSCROLL, 224 * 2);
    }
    if (dg_on && (rot_hf & RH_DG)) rot_hf |= RH_SHOWN;
    vdp_set_vsram_write(0);
    VDP_DATA = scroll_ay;
    VDP_DATA = pw_on ? scroll_by : scroll_ay;   /* (la onda de Phantoon y Draygon: el plano B con su scroll; el cielo,
                                                   el de A. Phantoon con el de A subía a la parte de arriba) */
  } else if (rot_on) {
    vdp_dma_vram(rot_h, MD_VRAM_HSCROLL, 224 * 2);
    vdp_set_vsram_write(0);
    for (uint16 i = 0; i < 32; i++) VDP_DATA = rot_v[i];
  } else {
    vdp_set_vram_write(MD_VRAM_HSCROLL);
    VDP_DATA = (uint16)-scroll_ax;
    VDP_DATA = (uint16)-scroll_bx;
    vdp_set_vsram_write(0);
    VDP_DATA = scroll_ay;
    VDP_DATA = scroll_by;
  }
  /* La interrupción horizontal del haze escribe en la CRAM y cambia la dirección del VDP: se vuelve a activar
     recién aquí, cuando ya no queda nada por escribir. Si se activara antes y este trabajo se alargara hasta la
     imagen (cuadro con retraso), los datos siguientes (HUD, scroll) caerían en la CRAM y cambiarían los colores. */
  /* cinemáticas: la capa del modo 7 y el círculo, con lo que queda del vblank (colores y scroll ya están) */
  if (cine_stage == 1 || cine_stage == 2) cine_vblank();
  else if (ed_on) ed_vblank();                 /* el final: las celdas del modo 7 (md_ending.c) */
  if (cv_line) {                              /* círculo: una interrupción por línea (la dirección del VDP, la última) */
    if (!cv_active) { SYS_setHIntCallback((void (*)(void))(void *)cv_code); cv_active = 1; }
    uint16 vc = VDP_VCOUNT >> 8;
    cv_point(vc < 224 ? vc : 0);
    vdp_reg(0x0F, 0x00);
    vdp_reg(0x0A, 0x00);
    vdp_reg(0x00, 0x14);
    vdp_set_vsram_write(2);
  } else if (md_zebes && !cine_stage && zebes_obj_on()) {
    /* enemigos de Zebes: la línea 3 con los colores del HUD hasta la línea 31 */
    if (cv_active) cv_active = 0;
    uint8 want = mb_bot > mb_top && mb_top >= ZH_L1 + 3 ? 2 : 1;   /* caja de mensaje: más interrupciones */
    if (want == 2) {
      /* (MB_PACE: el paso 2 salta antes; los colores entran en el borrado de las líneas que siguen) */
      int16 pc = mb_top - 1 - ZH_L1 - 1;
      pc = pc > MB_PACE ? MB_PACE : pc;
      mb_steps[0].col = zobj_col; mb_steps[0].reg = 0x8A00 | (uint16)(mb_top - 1 - ZH_L1 - 1 - pc);
      mb_steps[1].col = 0;        mb_steps[1].reg = 0x8A00 | (uint16)(mb_bot - mb_top + pc - 1);   /* (abajo, no antes) */
      mb_steps[2].col = mb_col;    mb_steps[2].reg = 0x8AFF;
      mb_steps[3].col = zobj_col; mb_steps[3].reg = 0x8004;
      mb_hp = mb_steps;
    }
    /* (con la caja de mensaje la neblina no: sus paletas comparten la RAM con la caja y el juego está parado) */
    if (want == 1 && lq_on && !(lq_haze && nt_msgbox_active)) {   /* líquido (md_hint_lq) y la onda de Crocomire */
      want = 3; memcpy(lq_steps, lq_next, LQ_MAXSTEP * sizeof(LqStep)); memcpy(lq_wv, lq_wv_next, 32); lq_hp = lq_steps;
    }   /* líquido (md_hint_lq) */
    if (zobj_hint != want) { SYS_setHIntCallback(want == 2 ? md_hint_msg : want == 3 ? md_hint_lq : md_hint_obj); zobj_hint = want; }
    {
      const uint16 *h = (game_state == 38 || game_state == 39) && md_bright != 15 && cram_out_ok ? cram_out : cram;
      VDP_CTRL32 = VDP_CMD_CRAM_W(0x62);
      for (uint16 i = 0; i < 15; i++) VDP_DATA = h[49 + i];
    }
    vdp_reg(0x0A, ZH_L0);   /* cambio de colores: no en el HUD (ZH_L0) */
    vdp_reg(0x00, 0x14);
    /* el vblank se pasó de la línea 30 (la DMA de un cuadro pesado, como el cuerpo de Crocomire al abrir la boca): la
       interrupción de la línea 31 ya no salta en este cuadro y la línea 3 se quedaba con los colores del HUD hasta el
       vblank siguiente (las garras verdes y magenta, docs/59). Sus colores ya, y sin las interrupciones de línea hasta
       el vblank (el resto de la cadena del líquido: la franja de la superficie, en este cuadro no) */
    uint8 vc = VDP_VCOUNT >> 8;
    if (vc >= ZH_L0 - 1 && vc < 0xE0 && want != 2) {
      vdp_reg(0x00, 0x04);
      if (want == 3) {
        const LqStep *p = lq_steps;
        if (p->col) { VDP_CTRL32 = p->cmd; for (uint16 i = 0; i < p->n; i++) VDP_DATA = p->col[i]; }
      } else {
        VDP_CTRL32 = VDP_CMD_CRAM_W(0x62);
        for (uint16 i = 0; i < 15; i++) VDP_DATA = zobj_col[i];
      }
    }
  } else {
    if (cv_active) { SYS_setHIntCallback(md_hint); cv_active = 0; }
    uint8 hz = hz_state != HZ_OFF && hz_cnt[hz_back ^ 1] && md_bright == 15;
    uint8 sw = !cine_stage && g_room && g_room->src3;    /* Ceres: la línea 3 de la sala debajo del HUD (src3) */
    if (sw) {                                  /* arriba, la del HUD (la interrupción la cambió en el cuadro anterior) */
      const uint16 *h = md_bright == 15 ? cram : cram_out;
      VDP_CTRL32 = VDP_CMD_CRAM_W(0x62);
      for (uint16 i = 0; i < 15; i++) VDP_DATA = h[49 + i];
    }
    if (sw && !hz) {                           /* sin el degradado: una sola interrupción, la de Zebes */
      if (zobj_hint != 1) { SYS_setHIntCallback(md_hint_obj); zobj_hint = 1; }
      vdp_reg(0x0A, ZH_L0);
      vdp_reg(0x00, 0x14);
      uint8 vc = VDP_VCOUNT >> 8;              /* (vblank pasado de la línea 30: los colores ya, como en Zebes) */
      if (vc >= ZH_L0 - 1 && vc < 0xE0) {
        vdp_reg(0x00, 0x04);
        VDP_CTRL32 = VDP_CMD_CRAM_W(0x62);
        for (uint16 i = 0; i < 15; i++) VDP_DATA = zobj_col[i];
      }
    } else {
      if (zobj_hint) { SYS_setHIntCallback(md_hint); zobj_hint = 0; vdp_reg(0x00, 0x04); }
      if (hz) {
        vdp_reg(0x0A, hz_first[hz_back ^ 1]);   /* primera interrupción; las demás las programa el manejador */
        vdp_reg(0x00, 0x14);
      }
    }
  }
  if (vb_display_pend) {                      /* (se enciende al empezar el vblank del cuadro siguiente: md_vblank_run.
                                                 Siempre igual, haya terminado la carga en el vblank o en la imagen) */
    vb_display_pend = 0;
    vb_display_next = 1;
  }
  md_vdp_busy = 0;
  VBS(6);
  __asm__ volatile("move.w %0,%%sr" : : "d"(sr) : "memory");
}

#include "md_ending.c"                        /* el final: escenas en modo 1 (docs/63) */
#include "md_death.c"                         /* la muerte de Samus (docs/64) */
#include "md_filemap.c"                       /* el mapa de la partida (docs/67) */
