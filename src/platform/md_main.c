/* MegaMetroid — ROM de la Genesis con el motor nativo (docs/32): la estación Ceres jugable.
 *
 * Secuencia: título y menú de partidas (front/, docs/36) -> el juego con el motor (src/core) y su capa de la
 * Genesis (md_engine.c). En el juego SGDK solo espera el vblank y lee el mando.
 *
 * Mando: los botones en el lugar de los del SNES (Edwin, 2026-10-21).
 *   6 botones:  X cancelar ítem (Y del SNES)  Y disparar (X)  Z apuntar arriba (R)
 *               A correr (B)                  B saltar (A)    C apuntar abajo (L)
 *               MODE elegir ítem (SELECT)     START pausa/mapa (START)
 *   3 botones:  A correr (B)  B disparar (X)  C saltar (A)
 *               START corto = elegir ítem (SELECT), START + abajo = cancelar ítem (Y),
 *               START mantenido = pausa/mapa (START); sin apuntar en diagonal quieto (sí caminando o corriendo)
 *               con una bomba de poder puesta: abajo + A + B + C = L + R + abajo + disparo (destello de cristal, docs/69)
 *               en la pausa (docs/53; no hay L ni R): A = L, B = R, C = A (equipar), START = START
 * Con MD_TEST_INPUT la entrada sale de la grabación del SNES (para comparar cuadro a cuadro). */
#include <genesis.h>
#include "title.h"
#include "menu.h"
/* md.h usa <stdint.h>, que choca con los tipos de SGDK: aquí van las declaraciones con tipos de SGDK */
void md_init(uint8_t intro);
void md_logic(u16 snes_joy);
void md_post(void);
void md_publish(void);
void md_cap_publish(void);
void md_wait_free(void);
void md_hint(void);
void md_vint(void);
#define SNES_B 0x8000
#define SNES_Y 0x4000
#define SNES_SELECT 0x2000
#define SNES_START 0x1000
#define SNES_UP 0x0800
#define SNES_DOWN 0x0400
#define SNES_LEFT 0x0200
#define SNES_RIGHT 0x0100
#define SNES_A 0x0080
#define SNES_X 0x0040
#define SNES_L 0x0020
#define SNES_R 0x0010

#ifdef MD_TEST_INPUT
extern const u16 kTestRle[];   /* por tramos: botones | largo (rle_test_input.py) */
#ifdef MD_TEST_PAGE
extern const u32 kTestInputLen;                 /* (el TAS: más de 65535 cuadros) */
static u32 test_pos;
#else
extern const u16 kTestInputLen;
static u16 test_pos;
#endif
#ifdef MD_TEST_PAGE
/* la entrada en otra página del SSF2 (TEST_PAGE de Makefile): se pone en la ventana 7 solo para leer una palabra
   (como map_page de md_zebes.c: la interrupción guarda y repone la suya) */
extern u8 md_cur_page; extern volatile u8 md_hw_page;
static u16 __attribute__((noinline)) test_rd(const u16 *p) {
  u8 sv = md_cur_page;
  __asm__ volatile("" ::: "memory");
  md_cur_page = md_hw_page = MD_TEST_PAGE; *(volatile u8 *)0xA130FF = MD_TEST_PAGE;
  __asm__ volatile("" ::: "memory");
  u16 v = *(volatile const u16 *)p;
  __asm__ volatile("" ::: "memory");
  md_cur_page = md_hw_page = sv; *(volatile u8 *)0xA130FF = sv;
  __asm__ volatile("" ::: "memory");
  return v;
}
#define TRD(x) test_rd(&(x))
#else
#define TRD(x) (x)
#endif
/* la entrada por tramos (tools/conv/rle_test_input.py): cuadros, botones; el largo en los 4 bits bajos, 0: en la
   palabra siguiente (bit 15 en test_rle_left: la cabeza está dos palabras atrás). Los botones se releen: la RAM de
   prueba va justa */
static u16 test_rle_i, test_rle_left;
#ifdef MD_TEST_POKE_TABLE
static u32 test_poke_ip;
#endif
static u16 test_rle_next(void) {
  if (!(test_rle_left & 0x7FFF)) {
    test_rle_left = TRD(kTestRle[test_rle_i++]) & 15;
    if (!test_rle_left) test_rle_left = TRD(kTestRle[test_rle_i++]) | 0x8000;
  }
  test_rle_left--;
  test_pos++;
  return TRD(kTestRle[test_rle_i - ((test_rle_left & 0x8000) ? 2 : 1)]) & 0xFFF0;
}
#ifdef MD_TEST_ANCHORS
/* TEST_ANCHORS (el TAS): las puertas de hl duran distinto (su SPC). Después de la lógica de cada cuadro: si la puerta
   n terminó en este cuadro (11 -> 8), su entrada (test_pos - 1) tiene que ser la del cuadro en que terminó la de hl
   (kTestAnchors[n]); si no, la entrada sigue desde ahí (si la puerta de la Genesis fue más larga, vuelve a la foto del
   principio de la puerta) y los pokes desde ese cuadro (el RNG del SNES al entrar a la sala) se aplican otra vez; el
   RNG queda como el de hl al terminar ese cuadro (avanza en cada cuadro de la puerta) */
static void __attribute__((cold, noinline)) md_test_anchor(void) {   /* (cold: chico; la parte fija de la ROM del TAS va justa) */
  extern u16 game_state;
  extern const u16 kTestAnchors[]; extern const u32 kTestAnchorN; extern u16 random_number;
  static u32 an, ck_pos; static u16 ck_i, ck_left, prev_st;
  if (game_state == 11 && prev_st != 11) { ck_pos = test_pos; ck_i = test_rle_i; ck_left = test_rle_left; }
  if (game_state == 8 && prev_st == 11 && an < kTestAnchorN) {
    u32 to = (((u32)TRD(kTestAnchors[3 * an]) << 16) | TRD(kTestAnchors[3 * an + 1])) + 1;
    random_number = TRD(kTestAnchors[3 * an + 2]);   /* (el RNG avanza en cada cuadro de la puerta: el de hl al terminarla) */
    an++;
    if (to < test_pos && to >= ck_pos) { test_pos = ck_pos; test_rle_i = ck_i; test_rle_left = ck_left; }
    while (test_pos < to && test_pos < kTestInputLen) test_rle_next();
#ifdef MD_TEST_POKE_TABLE
    { extern const u16 kTestPokes[];
      while (test_poke_ip && ((u32)TRD(kTestPokes[4 * (test_poke_ip - 1)]) << 16 | TRD(kTestPokes[4 * (test_poke_ip - 1) + 1])) >= to)
        test_poke_ip--; }
#endif
  }
  prev_st = game_state;
}
#endif
#ifdef MD_TEST_PAGE
volatile u32 md_test_done;                      /* (gen_cmp.py) */
volatile u16 md_test_snap[7];
volatile u32 md_test_halt_pos;
#endif
volatile u16 md_test_halt_at;                   /* (jefes.sh: cuadro del motor donde detenerse; 0: nunca) */
static void __attribute__((noinline, used)) md_test_halt(void) {
  __asm__ volatile("move.w #0x2700,%%sr\n1: bra.s 1b" ::: "memory");   /* (ni el vblank: el perfil queda limpio) */
}
#endif

extern u16 game_state;                          /* el motor (vars.c) */
static bool six;
#define START_HOLD 20                           /* mando de 3 botones: cuadros de START mantenido para la pausa */
static u16 start_frames;
static u8 start_used;                           /* mando de 3 botones: START ya sirvió con abajo (cancelar) */

/* El mando 1: lo lee el vblank sin parar el Z80 (md_pad, md_engine.c; docs/55, "El mando y el Z80"), en el formato
   de SGDK (tipo << 12 | botones). Ojo: la lógica del cuadro siguiente suele empezar antes del vblank (pipe_wait), así
   que md_pad tiene unas 200 líneas (13 ms) más que la lectura de JOY_update. EXPFL=-DMD_PAD_SGDK vuelve a JOY_update
   de SGDK, con el Z80 parado (HALT_Z80_ON_IO). */
extern volatile u16 md_pad;

static u16 read_joy(void) {
#ifdef MD_TEST_INPUT
#ifdef MD_TEST_WARP_AT
  /* pruebas (EXPFL="-DMD_TEST_WARP_AT=n -DMD_TEST_WARP_DOOR=0x8BC2 ..."): lo mismo que HL_WARP / HL_SETXY de hlref en
     el cuadro n de la entrada, para comparar la imagen con la del SNES cuadro a cuadro en cualquier sala */
  { extern uint16_t game_state, door_def_ptr, door_transition_function, samus_health, samus_max_health;
    static u8 warped;
    if (!warped && test_pos >= MD_TEST_WARP_AT && game_state == 8) {
      warped = 1;
      door_def_ptr = MD_TEST_WARP_DOOR;
      door_transition_function = 0xE17D;           /* DoorTransitionFunction_HandleElevator */
      game_state = 9;
      samus_health = samus_max_health;
#ifndef MD_TEST_GOD
      /* sin MD_TEST_GOD Samus recibe daño como en el SNES (Mother Brain: su rayo tiene que agotarla): fuera el visor,
         que la deja siempre con la energía llena */
#ifdef MD_VIEWER
      { extern uint8_t nt_viewer; nt_viewer = 0; }
#endif
#endif
#ifdef MD_TEST_ITEMS
      /* lo mismo que HL_ITEMS / HL_POKE (tools/rooms/: objetos, rayos y lo elegido en el HUD) */
      { extern uint16_t collected_items, equipped_items, collected_beams, equipped_beams, hud_item_index;
        collected_items |= MD_TEST_ITEMS; equipped_items |= MD_TEST_ITEMS;
#ifdef MD_TEST_BEAMS
        collected_beams = equipped_beams = MD_TEST_BEAMS;
#endif
#ifdef MD_TEST_HUD_ITEM
        hud_item_index = MD_TEST_HUD_ITEM;
#endif
#ifdef MD_TEST_AMMO
        /* misiles, supermisiles y bombas de poder (HL_POKE=9C6:n,9C8:n,9CA:n,9CC:n,9CE:n,9D0:n) */
        { extern uint16_t samus_missiles, samus_max_missiles, samus_super_missiles, samus_max_super_missiles,
                          samus_power_bombs, samus_max_power_bombs;
          samus_missiles = samus_max_missiles = samus_super_missiles = samus_max_super_missiles =
            samus_power_bombs = samus_max_power_bombs = MD_TEST_AMMO; }
#endif
      }
#endif
    }
#ifdef MD_TEST_SETXY_AT
    extern uint16_t samus_x_pos, samus_y_pos, samus_prev_x_pos, samus_prev_y_pos;
    static u8 placed;
    if (!placed && test_pos >= MD_TEST_SETXY_AT && game_state == 8) {
      placed = 1;
      samus_x_pos = MD_TEST_SETXY_X;
      samus_y_pos = MD_TEST_SETXY_Y;
#ifndef MD_TEST_SETXY_SCROLL                    /* (con MD_TEST_SETXY_SCROLL la cámara la sigue: como HL_SETXY_SCROLL) */
      samus_prev_x_pos = samus_x_pos;
      samus_prev_y_pos = samus_y_pos;
#endif
    }
#endif
#ifdef MD_TEST_POKES
    /* varias a la vez: -DMD_TEST_POKES="{13543,0xF7A,0x640},{13543,0xCD24,0x101}" (cuadro, dirección, valor), en orden */
    { static const uint16_t kPk[][3] = { MD_TEST_POKES }; static u8 ip;
      while (ip < sizeof kPk / sizeof kPk[0] && test_pos >= kPk[ip][0]) {
        extern uint16_t enemy_data[]; extern void nt_ram_set_w(uint16_t a, uint16_t x);
        if (kPk[ip][1] >= 0x0F78 && kPk[ip][1] < 0x0F78 + 0x800) enemy_data[(kPk[ip][1] - 0x0F78) >> 1] = kPk[ip][2];
        else nt_ram_set_w(kPk[ip][1], kPk[ip][2]);
        ip++;
      } }
#endif
#ifdef MD_TEST_POKE_AT
    /* como HL_POKE_AT de hlref (-DMD_TEST_POKE_AT=n -DMD_TEST_POKE_ADDR=0xF7A -DMD_TEST_POKE_VAL=0x640): una palabra
       de la RAM del SNES en el cuadro n de la entrada (enemy_data: la misma disposición; si no, nt_ram_set_w) */
    { static u8 poked;
      if (!poked && test_pos >= MD_TEST_POKE_AT) {
        extern uint16_t enemy_data[]; extern void nt_ram_set_w(uint16_t a, uint16_t x);
        poked = 1;
        if (MD_TEST_POKE_ADDR >= 0x0F78 && MD_TEST_POKE_ADDR < 0x0F78 + 0x800)
          enemy_data[(MD_TEST_POKE_ADDR - 0x0F78) >> 1] = MD_TEST_POKE_VAL;
        else
          nt_ram_set_w(MD_TEST_POKE_ADDR, MD_TEST_POKE_VAL);
      } }
#endif
#ifdef MD_TEST_GOD
    /* como HL_GOD de hlref: Samus no muere (allí solo desde el cuadro grabado: aquí desde el salto; antes cambiaba la
       pelea con Ridley de Ceres) */
    if (game_state == 8 && warped) samus_health = samus_max_health;
#endif
  }
#endif
#ifdef MD_TEST_POKE_TABLE
  /* TEST_POKES de Makefile (tabla en la página de la entrada): cuadro (dos palabras), dirección, valor; como
     MD_TEST_POKES (el TAS: el RNG y los contadores del SNES al entrar a cada sala) */
  { extern const u16 kTestPokes[]; extern const u32 kTestPokeN;
    while (test_poke_ip < kTestPokeN && test_pos >= ((u32)TRD(kTestPokes[4 * test_poke_ip]) << 16 | TRD(kTestPokes[4 * test_poke_ip + 1]))) {
      extern uint16_t enemy_data[]; extern void nt_ram_set_w(uint16_t a, uint16_t x);
      u16 a = TRD(kTestPokes[4 * test_poke_ip + 2]), v = TRD(kTestPokes[4 * test_poke_ip + 3]);
      if (a >= 0x0F78 && a < 0x0F78 + 0x800) enemy_data[(a - 0x0F78) >> 1] = v;
      else nt_ram_set_w(a, v);
      test_poke_ip++;
    } }
#endif
  if (test_pos < kTestInputLen)
    return test_rle_next();
#endif
  u16 s = 0;
#ifdef MD_PAD_SGDK
  u16 pad = JOY_readJoypad(JOY_1);
  six = JOY_getJoypadType(JOY_1) == JOY_TYPE_PAD6;   /* cada cuadro: el mando puede cambiar */
#else
  u16 pad = md_pad;
  six = pad >> 12 == JOY_TYPE_PAD6;               /* cada cuadro: el mando puede cambiar */
#endif
  if (pad & BUTTON_UP) s |= SNES_UP;
  if (pad & BUTTON_DOWN) s |= SNES_DOWN;
  if (pad & BUTTON_LEFT) s |= SNES_LEFT;
  if (pad & BUTTON_RIGHT) s |= SNES_RIGHT;
  { extern uint8_t nt_msgbox_active;
    /* pantallas de menú del juego (el mapa de la partida, el fin de juego y las cajas de mensaje): con los dos mandos,
       A o START aceptan (A y START del SNES), B vuelve o cancela (B del SNES) y C no hace nada */
    if (game_state == 5 || game_state == 26 || nt_msgbox_active) {
      if (pad & BUTTON_A) s |= SNES_A;
      if (pad & BUTTON_B) s |= SNES_B;
      if (pad & BUTTON_START) s |= SNES_START;
      if (six && (pad & BUTTON_MODE)) s |= SNES_SELECT;
      start_frames = (pad & BUTTON_START) ? START_HOLD : 0;   /* (al volver al juego, START todavía apretado: nada) */
      start_used = 0;
      return s;
    }
    /* pausa: A pone o quita (A del SNES), B al mapa y C al equipo (L y R del SNES), START sale */
    if (game_state >= 12 && game_state <= 16) {
      if (pad & BUTTON_A) s |= SNES_A;
      if (pad & BUTTON_B) s |= SNES_L;
      if (pad & BUTTON_C) s |= SNES_R;
      if (pad & BUTTON_START) s |= SNES_START;
      start_frames = (pad & BUTTON_START) ? START_HOLD : 0;
      start_used = 0;
      return s;
    }
  }
  if (six) {
    if (pad & BUTTON_B) s |= SNES_A;
    if (pad & BUTTON_A) s |= SNES_B;
    if (pad & BUTTON_Y) s |= SNES_X;
    if (pad & BUTTON_X) s |= SNES_Y;
    if (pad & BUTTON_C) s |= SNES_L;
    if (pad & BUTTON_Z) s |= SNES_R;
    if (pad & BUTTON_MODE) s |= SNES_SELECT;
    if (pad & BUTTON_START) s |= SNES_START;
    start_frames = 0;
    start_used = 0;
  } else {
    if (pad & BUTTON_C) s |= SNES_A;
    if (pad & BUTTON_A) s |= SNES_B;
    if (pad & BUTTON_B) s |= SNES_X;
    /* shinespark en diagonal: desde la preparación (poses C7/C8) el SNES pide R (apuntar en ángulo) + salto
       (kPoseTransitionTable $91:9EE2: arriba + salto vertical, adelante + salto horizontal, R + salto diagonal). Sin
       L ni R, arriba + adelante en la cruceta cuenta como R durante la preparación (el de 6 botones: Z) */
    { extern uint16_t samus_pose;
      if ((samus_pose == 0xC7 || samus_pose == 0xC8) && (pad & BUTTON_UP) && (pad & (BUTTON_LEFT | BUTTON_RIGHT)))
        s = (s & ~SNES_UP) | SNES_R; }
    /* destello de cristal (docs/69): sin L ni R, abajo + A + B + C cuenta como L + R + abajo + disparo, solo mientras
       hay una bomba de poder puesta (power_bomb_flag: desde que se pone hasta que termina la explosión o el
       destello). Fuera de eso los tres botones hacen lo de siempre */
    { extern uint16_t power_bomb_flag, button_config_shoot_x;
      const u16 abc = BUTTON_A | BUTTON_B | BUTTON_C | BUTTON_DOWN;
      if (power_bomb_flag && (pad & (abc | BUTTON_START)) == abc)
        s = (s & ~(SNES_A | SNES_B | SNES_X)) | SNES_L | SNES_R | button_config_shoot_x; }
    /* START: toque corto = SELECT (un cuadro, al soltar); mantenido START_HOLD cuadros = START; START + abajo antes
       de eso = Y (cancelar el ítem: un cuadro), y ese START ya no es SELECT ni la pausa. Mientras START está apretado,
       abajo no llega al juego */
    if (pad & BUTTON_START) {
      s &= ~SNES_DOWN;
      if (!start_used && (pad & BUTTON_DOWN) && start_frames < START_HOLD) { s |= SNES_Y; start_used = 1; }
      if (start_frames < 0xFFFF) start_frames++;
      if (start_frames >= START_HOLD && !start_used) s |= SNES_START;
    } else {
      if (start_frames && start_frames < START_HOLD && !start_used) s |= SNES_SELECT;
      start_frames = 0;
      start_used = 0;
    }
  }
  return s;
}

volatile u16 md_busy;
/* líneas desde el encendido (vtimer sube en la línea 224; el contador del VDP repite 0xE5-0xEA: se toma
   la segunda vuelta) */
u32 now_lines(void) {
  u16 sr;
  __asm__ volatile("move.w %%sr,%0\n\tmove.w #0x2700,%%sr" : "=d"(sr) : : "memory");
  u32 t = vtimer;
  u16 st = *(vu16 *)0xC00004;
  u16 vc = *(vu16 *)0xC00008 >> 8;
  __asm__ volatile("move.w %0,%%sr" : : "d"(sr) : "memory");
  u16 line = vc < 0xE0 ? vc + 262 : vc < 0xE5 ? vc : vc + 6;   /* 224..261, 262..485 */
  if (line < 262 && (st & 0x80)) t++;            /* la interrupción vertical todavía no se atendió */
  return t * 262 + line - 224;
}

/* Cuándo empieza la lógica del cuadro siguiente (docs/39). Si el cuadro anterior fue liviano, se espera a que el
   vblank lo tome (o a que falten PIPE_TS líneas para el vblank): la entrada se lee justo antes, como en el SNES
   (un cuadro de demora). Si fue pesado (más de PIPE_H líneas), la lógica empieza ya, con lo que le sobra al cuadro
   publicado: el cuadro siguiente tiene más tiempo y no se pierde la imagen (la entrada se lee un poco antes). */
#ifndef PIPE_H
#define PIPE_H 200
#endif
#ifndef PIPE_TS
#define PIPE_TS 40
#endif
static void pipe_wait(u16 cost) {
  extern volatile u8 md_pub;
  if (cost > PIPE_H) return;
  extern void md_cone_idle(void);
  while (md_pub) {
    md_cone_idle();                               /* lo que sobra del cuadro: el armado del haz (md_cone.c) */
    u16 vc = *(vu16 *)0xC00008 >> 8;
    if (vc < 0xE0 && vc >= 224 - PIPE_TS) break;
  }
  extern void md_snd_early(void);
  md_snd_early();                                 /* (el cuadro sigue publicado: la bandera del XGM2, md_engine.c) */
}

/* Las variables del juego como al encender (md_ssf2.ld): para empezar otra partida sin reiniciar la consola.
   Las de SGDK (mando, vtimer, interrupciones) y las de las pantallas de antes del juego no se tocan. */
extern u8 _game_data_start[], _game_data_end[], _game_bss_start[], _game_bss_end[];
extern const u8 _game_data_rom[];
static void map_normal_page(void) {             /* la ventana 7 del SSF2 con su página de siempre (las salas de Ceres;
                                                   la partida o el título dejan otra puesta) */
  __asm__ volatile("" ::: "memory");
  *(volatile u8 *)0xA130FF = 7;
  __asm__ volatile("" ::: "memory");
}
/* RAM de la partida (docs/60, paso 5: md_ssf2.ld .gamehi, NT_GAMEHI): reservada en el montón de SGDK mientras se
   juega, para que nada de SGDK la pida; a cero, como la de las variables */
extern u8 __gamehi_start[], __gamehi_end[];
static void *gamehi;
/* MEM_allocAt de libmd.a devuelve el puntero en d0 (m68k-elf); este compilador (m68k-linux) lo leería en a0: se
   declara con resultado entero */
extern u32 mem_alloc_at_d0(u32 addr, u16 size) __asm__("MEM_allocAt");
static void gamehi_take(void) {
  u16 n = (u16)(__gamehi_end - __gamehi_start);
  if (!n) return;
  gamehi = (void *)mem_alloc_at_d0((u32)__gamehi_start - 2, n);   /* (la cabecera del bloque va justo antes) */
  if (gamehi != __gamehi_start) {                   /* no pasa: el montón tiene algo pedido ahí (rojo y parada) */
    SYS_disableInts();
    PAL_setColor(0, 0x000E);
    for (;;) {}
  }
  memset(__gamehi_start, 0, n);
}
static void gamehi_give(void) {
  if (gamehi) { MEM_free(gamehi); gamehi = 0; }
}

static void reset_game_vars(void) {
  map_normal_page();
  memcpy(_game_data_start, _game_data_rom, _game_data_end - _game_data_start);
  memset(_game_bss_start, 0, _game_bss_end - _game_bss_start);
  { extern void md_snd_reset(void); md_snd_reset(); }   /* el sonido: el Z80 y la ventana 6 no volvieron a empezar */
}

/* Una partida: desde Ceres (PG_CERES), la intro (PG_INTRO) o la partida guardada de la ranura (PG_LOAD) hasta que el
   juego termina. Devuelve lo que sigue: PG_CERES (la intro terminó, o YES en Ceres), PG_LOAD (YES con la partida
   guardada: LoadFromSram y el estado 5, que el SNES sigue con el mapa de la partida) o PG_TITLE (NO). */
#define PG_TITLE 0
#define PG_CERES 1
#define PG_INTRO 2
#define PG_LOAD 3
#define PG_OPTIONS 4                            /* B en el planeta del mapa de la partida: a las opciones (estado 2) */
/* la ranura elegida: g_menu_slot (menu.c). No en una variable de aquí: el .bss de md_main.o está entre
   _game_bss_start y _game_bss_end, que reset_game_vars pone a cero al empezar cada partida, y la partida se guardaba
   siempre en la ranura A */
static u16 play_game(u16 mode) {
  u16 intro = mode == PG_INTRO;
  SYS_disableInts();
  /* primero las variables y después el bloque: el puntero gamehi es una variable de la partida (.bss del juego) y
     reset_game_vars lo pondría a cero; con el orden al revés gamehi_give no soltaba nada al terminar la intro y la
     partida en Ceres se paraba en rojo (el bloque seguía pedido) */
  reset_game_vars();
  gamehi_take();
  six = JOY_getJoypadType(JOY_1) == JOY_TYPE_PAD6;
  md_init(intro);
  { extern uint16_t selected_save_slot; selected_save_slot = g_menu_slot; }
  { extern void StartLoadedGame(uint16_t slot); if (mode == PG_LOAD) StartLoadedGame(g_menu_slot); }
#if defined(MD_TEST_INPUT) && defined(MD_VIEWER) && !defined(MD_TEST_PAGE)   /* (EXPFL=-DMD_VIEWER, viewer.h; el TAS de gen_cmp.py: sin visor, que rellena la energía) */
  { extern uint8_t nt_viewer, nt_viewer_place, nt_viewer_enemies; nt_viewer = 1; nt_viewer_place = 1; nt_viewer_enemies = 1; }   /* ROM de prueba: el visor de salas (src/viewer.c) */
#endif
  SYS_setHIntCallback(md_hint);
  SYS_setVIntCallback(md_vint);
  SYS_enableInts();
#ifndef MD_PAD_SGDK
  /* (md_pad está en la .bss de la partida: hasta el primer vblank con cuadro, lo último que leyó SGDK en el título o
     el menú. Sin JOY_update aquí: dos lecturas a menos de 1,5 ms confunden al mando de 6 botones) */
  md_pad = JOY_readJoypad(JOY_1) | JOY_getJoypadType(JOY_1) << 12;
#endif
  u16 cost = 0;
  for (;;) {
    pipe_wait(cost);
#ifdef MD_PAD_SGDK
    JOY_update();
#endif
#ifdef MD_Z80MEAS
    { extern volatile u16 md_z80_halts[4]; extern volatile u8 md_pub; if (md_pub) md_z80_halts[3]++; }
#endif
    md_busy = 1;
#ifdef MD_STATESUM
    { extern void md_state_sum(void); md_state_sum(); }
#endif
    u32 t0 = now_lines();                         /* líneas de la consola que usa el cuadro (sin las esperas) */
    md_logic(read_joy());
#ifdef MD_TEST_ANCHORS
    md_test_anchor();
#endif
#if defined(MD_TEST_INPUT) && defined(MD_TEST_PAGE)
    { extern uint16_t game_state, room_ptr, samus_pose, samus_x_pos, samus_y_pos, random_number, samus_health;
      md_test_snap[0] = game_state; md_test_snap[1] = room_ptr; md_test_snap[2] = samus_pose;
      md_test_snap[3] = samus_x_pos; md_test_snap[4] = samus_y_pos; md_test_snap[5] = random_number;
      md_test_snap[6] = samus_health;
      md_test_done = test_pos;                    /* (gen_cmp.py: el estado al terminar la lógica de la entrada test_pos - 1) */
      if (md_test_halt_pos && md_test_done >= md_test_halt_pos && game_state == 8) md_test_halt(); }   /* (gen_cmp.py ram: la RAM ahí) */
#endif
    u32 t1 = now_lines();
    { extern uint16_t game_state;                 /* fin de juego: 31 = YES en Ceres, 0xFFFF = NO; 2 = las opciones */
      if (game_state == 31 || game_state == 2 || game_state == 0xFFFF) {
        u16 again = game_state == 31 ? PG_CERES : game_state == 2 ? PG_OPTIONS : PG_TITLE;
        md_wait_free();
        SYS_disableInts();
        SYS_setVIntCallback(NULL);
        SYS_setHIntCallback(NULL);
        VDP_setHInterrupt(FALSE);
        SYS_enableInts();
        gamehi_give();                            /* (antes de VDP_init en el título: la fuente usa el montón) */
        return again;
      } }
    md_wait_free();                               /* el vblank tomó el cuadro anterior */
    u32 t2 = now_lines();
    md_post();
    u32 t3 = now_lines();
    cost = (u16)(t1 - t0 + t3 - t2);
#ifdef MD_BUSYLOG                                  /* medición: lógica y segunda parte de cada cuadro */
    { extern volatile u8 *const md_busy_log, *const md_post_log;
      extern volatile u16 md_frame_count;
      u16 k = (u16)(md_frame_count - 1 - MD_BUSYLOG);
      if (k < 304) { u16 a = t1 - t0, b = t3 - t2; md_busy_log[k] = a > 255 ? 255 : a; md_post_log[k] = b > 255 ? 255 : b; } }
#endif
    md_busy = 0;                                  /* para native_compare: fuera del cuadro las variables están completas */
    md_cap_publish();                             /* (md_publish; md_engine.c: lo que usó el jefe) */
#ifdef MD_STOP_AT
    { extern volatile u16 md_frame_count; if (md_frame_count == MD_STOP_AT) for (;;) SYS_doVBlankProcess(); }
#endif
#ifdef MD_TEST_INPUT
    /* medición (tools/perf/jefes/jefes.sh): la ROM de prueba se detiene al terminar el cuadro del motor que el
       emulador escribe en md_test_halt_at (poke), sin interrupciones: el perfil de una corrida hasta otro cuadro,
       restado, da justo esos cuadros del motor; los de la consola, del tiempo detenido en md_test_halt */
    { extern volatile u16 md_frame_count, md_test_halt_at;
      if (md_test_halt_at && md_frame_count == md_test_halt_at) md_test_halt(); }
#endif
  }
}

/* Título -> partidas y opciones (SALIR vuelve al título) -> juego. Con MD_TEST_INPUT (comparación cuadro a cuadro
   con la grabación del SNES) o MD_NO_TITLE se empieza directo en el juego. */
#define MD_TITLE_PAGE 22                        /* el título va al final de la página 22 (md_ssf2.ld, .bank22) */
#define MD_MENU_PAGE 23                         /* el código del menú (md_ssf2.ld; mkzebes.py lo cuenta) */
/* la ventana 7 con la página p, también en md_cur_page y md_hw_page: lo que pone y repone en el registro quien cambia
   de página un momento (cold_on/cold_off de md_zebes.c, vb_enter/vb_exit de md_engine.c). Sin ellas quedaba la 7 al
   volver y el título leía sus datos de otra página: basura amarilla en el logo, según dónde cayera el código */
static void front_page(u8 p) {
  extern u8 md_cur_page; extern volatile u8 md_hw_page;
  __asm__ volatile("" ::: "memory");
  md_cur_page = p; md_hw_page = p;
  *(volatile u8 *)0xA130FF = p;
  __asm__ volatile("" ::: "memory");
}
static void title_page(void) { front_page(MD_TITLE_PAGE); }
static u16 menu_at(u16 options) {                 /* el menú con su página en la ventana 7 (no lee la del título) */
  front_page(MD_MENU_PAGE);
  return menu_run_at(options);
}
static void front_screens(u16 options) {         /* options: B en el mapa de la partida (las opciones de esa ranura) */
  front_page(MD_TITLE_PAGE);                      /* la ventana 7 con la página del título (el menú no la lee) */
  VDP_init();                                     /* el juego deja el VDP a su manera: SGDK lo vuelve a armar */
  if (options && menu_at(1) == MENU_START) return;
  for (;;) {
    title_page();
    title_run();
    if (menu_at(0) == MENU_START) break;
  }
}

#ifdef MD_TEST_INPUT
/* (solo las pruebas: con su código, lo común pasaba de 0x300000 por un byte de más antes de las muestras, que van
   alineadas a 256; la ROM normal no cambia) */
__attribute__((optimize("Os")))
#endif
int main(bool hard) {
  (void)hard;
  /* el DMA de SGDK con lo mínimo (docs/60, paso 5): el juego no usa su cola y el título y el menú hacen su DMA
     directo. El búfer de datos (8 KB que pide DMA_init) se suelta: antes el montón no tenía lugar para él y quedaba
     en NULL, y así funcionó siempre. La cola, a 32 entradas (514 bytes al principio del montón). */
  if (dmaDataBuffer) { MEM_free(dmaDataBuffer); dmaDataBuffer = NULL; }
  DMA_setMaxQueueSize(DMA_QUEUE_SIZE_MIN);        /* (también vacía la cola: el puntero del búfer vuelve a NULL) */
  { extern void md_snd_init(void); md_snd_init(); }
  JOY_setSupport(PORT_2, JOY_SUPPORT_OFF);
  menu_load_options();                            /* el idioma y las opciones guardados */
  { extern void VerifySRAM(void); VerifySRAM(); }   /* (la firma del SNES al encender: save.c) */
#if (!defined(MD_TEST_INPUT) && !defined(MD_NO_TITLE)) || defined(MD_TEST_FRONT)
  front_screens(0);                               /* (MD_TEST_FRONT: la prueba pasa antes por el título y el menú) */
#endif
#if (!defined(MD_TEST_INPUT) && !defined(MD_NO_TITLE)) || defined(MD_TEST_INTRO)
  u16 mode = PG_INTRO;                            /* partida nueva: la intro y después Ceres */
#else
  u16 mode = PG_CERES;
#endif
#if !defined(MD_TEST_INPUT) && !defined(MD_NO_TITLE)
  if (g_menu_slot_used) mode = PG_LOAD;
#endif
  for (;;) {
    while ((mode = play_game(mode)) != PG_TITLE && mode != PG_OPTIONS) {}   /* fin de la intro o YES: Ceres */
    front_screens(mode == PG_OPTIONS);            /* NO: al título; B en el planeta: a las opciones */
    mode = g_menu_slot_used ? PG_LOAD : PG_INTRO;
  }
  return 0;
}
