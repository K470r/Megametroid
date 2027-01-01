/* MegaMetroid — sonido de la Genesis (docs/55).
 *
 * El motor pide el sonido como el SNES: la cola de música (HandleMusicQueue, src/core/door.c) llama a
 * music_upload(conjunto) y music_play(pista), y la de efectos (HandleSoundEffects, src/core/sfx.c) a
 * sfx_play(biblioteca, efecto). Aquí se tocan con el controlador XGM2 de SGDK (en el Z80):
 *   - música: las pistas convertidas en el PC (tools/snd/mksnd.py: N-SPC del decomp -> FM y PSG -> XGM2); las voces
 *     de la intro son pistas PCM en el canal 1;
 *   - efectos: PCM grabado del N-SPC, un canal por biblioteca (1, 2 y 3 del XGM2), con las reglas de prioridad del
 *     SPC (Sfx1/2/3_HandleCmdFromSnes, sm/src/spc_player.c) y su lazo si no terminan.
 * Dónde está (docs/55, docs/48): el Z80 lee la ROM sin saber qué página del SSF2 está puesta, así que el sonido va
 * donde no cambia mientras suena:
 *   - en lo fijo (debajo de 0x300000): los efectos que suenan en todas partes (Samus, rayos, HUD, puertas...), las
 *     pistas 1-4 del motor y kSndSetPage (la página de cada conjunto);
 *   - en la ventana 6 (0x300000-0x37FFFF): la página del conjunto cargado, con su música y los efectos que se piden
 *     mientras está cargado. Se cambia solo en music_upload (como el SNES sube un conjunto: APU_UploadBank $80:8F0C),
 *     con lo que suena de la página callado y el Z80 parado (snd_map_page). Cada página empieza con sus tablas.
 *
 * Mega CD (docs/48): si hay música en CD, music_play se la pasa a snd_cd_play (todavía no: devuelve 0). */
#include <genesis.h>

typedef struct {                                   /* kSndMusic (md_snd_data.s) */
  u8 song, track, kind, pcm;                       /* kind: 1 XGM2, 2 PCM (las voces), 3 la pista está en otra página
                                                      (pcm: cuál; music_play); pcm: la pista XGM2 toca golpes en el
                                                      canal PCM 1 (la batería de los estilos) */
  const u8 *data;
  u32 len;
} SndMusic;
typedef struct {                                   /* kSndSfx (md_snd_data.s) */
  const u8 *pcm;                                   /* la parte que suena una vez */
  u32 len;
  const u8 *loop;                                  /* el lazo (los efectos que no terminan solos) */
  u32 loop_len;
  u16 frames;                                      /* cuadros de la parte sin lazo */
  u8 lib, id, song, flags, pad0, pad1;             /* song: grabado con ese conjunto (0: los instrumentos de base) */
} SndSfx;
enum { SF_PRIO = 1, SF_SV2 = 2, SF_SV0 = 4, SF_ZEBES = 8, SF_HALF = 16 };   /* SF_ZEBES: los de Samus y puertas */

typedef struct {                                   /* al principio de cada página de sonido (0x300000) */
  const SndMusic *music;
  const SndSfx *sfx;
} SndPage;
#define SND_PAGE ((const SndPage *)0x300000)
#define SND_ANY 0xFF                               /* SndSfx.song: suena igual con cualquier conjunto */
#define IN_PAGE(p) ((u32)(p) >= 0x300000 && (u32)(p) < 0x380000)

extern const SndMusic kSndMusic[];                 /* lo fijo: las pistas 1-4 del motor */
extern const SndSfx kSndSfx[];                     /* lo fijo: los efectos globales */
extern const u8 kSndSetPage[256];                  /* la página de sonido de cada conjunto (0: ninguna) */

extern u16 music_data_index;                       /* el conjunto cargado en el SPC (variable del juego, 7E:07F3): una
                                                      partida que empieza de un estado guardado ya lo trae puesto */
static u8 snd_set = 0xFF;                          /* el conjunto que se vio (music_upload o music_data_index) */
static u8 snd_track;                               /* la pista que suena (port_to_snes[0]) */
static u8 snd_page = 6;                            /* la página que muestra la ventana 6 ($A130FD; 6 al encender) */
static u8 snd_page_ok;                             /* la página puesta es la del conjunto (su número, para SfxMemo: una
                                                      pista puede tener página propia; 0: no) */
static u8 snd_music_pcm;                           /* la pista que suena toca golpes en el canal PCM 1 (SndMusic.pcm) */

volatile u16 md_snd_frames;                        /* 1: el XGM2 está cargado (el vblank protege sus DMA) */
u8 md_snd_pending;                                 /* hay una página o un lazo de efecto pendientes (md_snd_frame) */

typedef struct {
  const SndSfx *cur;                               /* el que suena (cur_sound) */
  u32 end;                                         /* vtimer en que termina la parte sin lazo */
  u8 prio, looping, loop_wait;
  u8 ch;                                           /* el canal PCM en que suena (0-2: el de la biblioteca, salvo la 1
                                                      cuando la música toca golpes: sfx_ch) */
} SfxLib;
static SfxLib libs[3];
static u8 sv2;                                     /* biblioteca 3: some_value == 2 (solo el efecto 1 lo corta) */
extern volatile u32 vtimer;

/* el Mega CD (docs/48): devuelve 1 si la pista sale del CD */
static u8 snd_cd_play(u8 song, u8 track) { (void)song; (void)track; return 0; }

void md_snd_init(void) {
  XGM2_loadDriver(TRUE);
  md_snd_frames = 1;
}

#ifdef MD_Z80MEAS
/* (medición, docs/55 "El mando y el Z80": EXPFL=-DMD_Z80MEAS y LDFL="-Wl,--wrap=Z80_requestBus
   -Wl,--wrap=Z80_getAndRequestBus -Wl,--wrap=JOY_update") cuántas veces el 68000 para el Z80 (le pide el bus estando libre): md_z80_halts[0]
   todas, [1] las del mando (JOY_update de SGDK, con HALT_Z80_ON_IO), [2] las de md_snd_protect. La ROM normal no
   tiene nada de esto. */
volatile u16 md_z80_halts[3];
extern void __real_Z80_requestBus(bool wait);
extern bool __real_Z80_getAndRequestBus(bool wait);
extern void __real_JOY_update(void);
static u8 md_z80_in_joy;
void __wrap_JOY_update(void) { md_z80_in_joy = 1; __real_JOY_update(); md_z80_in_joy = 0; }
void __wrap_Z80_requestBus(bool wait) {
  if (*(volatile u16 *)0xA11100 & 0x0100) { md_z80_halts[0]++; if (md_z80_in_joy) md_z80_halts[1]++; }
  __real_Z80_requestBus(wait);
}
bool __wrap_Z80_getAndRequestBus(bool wait) {
  bool r = __real_Z80_getAndRequestBus(wait);
  if (!r) {
    md_z80_halts[0]++;
    if (md_z80_in_joy) md_z80_halts[1]++;
  }
  return r;
}
#define Z80MEAS_PROTECT() (md_z80_halts[0]++, md_z80_halts[2]++)
#else
#define Z80MEAS_PROTECT() ((void)0)
#endif

/* el vblank, antes y después de sus DMA: el Z80 no lee la ROM mientras tanto (como Z80_setBusProtection de SGDK,
   sin tocar las interrupciones: se llama desde la interrupción) */
void md_snd_protect(u8 on) {
  volatile u16 *bus = (volatile u16 *)0xA11100;
  if (!(*bus & 0x0100)) {                          /* (el bus ya lo tiene el 68000) */
    *(volatile u8 *)0xA00161 = on;                 /* XGM2_IN_DMA: Z80_DRV_VARS + 0x51 */
    return;
  }
  Z80MEAS_PROTECT();
  *bus = 0x0100;
  while (*bus & 0x0100);
  *(volatile u8 *)0xA00161 = on;
  *bus = 0x0000;
}

static const SndMusic *find_in(const SndMusic *m, u8 song, u8 track) {
  for (; m->kind; m++)
    if (m->song == song && (m->track == track || !track)) return m;
  return 0;
}

static const SndMusic *find_music(u8 song, u8 track) {
  if (track && track < 5) return find_in(kSndMusic, 0, track);   /* las del motor: con cualquier conjunto */
  return snd_page_ok ? find_in(SND_PAGE->music, song, track) : 0;
}

static void lib_stop(u16 j);
static void lib_stop_mpcm(u16 j);

/* La música calla como en el SNES (pista 0, o el SPC subiendo un conjunto): XGM2_stop. El controlador, al tomar el
   pedido, suelta las voces FM (SL y RR al máximo, key off) y calla el PSG: en Genesis Plus GX, 2 cuadros (el SNES, 4). */
static u8 psg_quiet;                               /* cuadros que faltan para callar el PSG desde el 68000 (0: nada) */
static void music_silence(void) {
  XGM2_stop();
  psg_quiet = 3;                                   /* (md_snd_frame; si antes empieza otra pista, no hace falta) */
  md_snd_pending = 1;
}

/* El PSG, callado por el 68000 (docs/55, "La nota que quedaba al final del diario"). El XGM2 calla el PSG en su
   interrupción, justo después de waitDMA: sin la bandera XGM2_IN_DMA esa escritura (el PSG está en el VDP, en el bus del
   68000) cae durante las DMA del vblank, y si se pierde la nota del PSG sigue sonando, suave, hasta la pista siguiente
   (en el diario de la intro, unos 5 s). Tres cuadros después del pedido el Z80 ya lo tomó y no toca más el PSG; el
   68000 escribe fuera del vblank, sin DMA: siempre llega. Como el SNES, que suelta todas sus voces. */
__attribute__((section(".late_text"), noinline, optimize("Os"))) static void psg_off(void) {
  volatile u8 *psg = (volatile u8 *)0xC00011;
  *psg = 0x9F; *psg = 0xBF; *psg = 0xDF; *psg = 0xFF;
}

/* La ventana 6 con la página del conjunto. Primero se calla lo que suena desde la página (la música, las voces y los
   efectos de la página; los efectos fijos siguen) y la página se cambia 2 cuadros después (md_snd_frame), cuando el Z80
   ya tomó esos pedidos (los toma en su vuelta de cada cuadro) y no lee la página vieja. Si antes llega un pedido que
   la necesita, se cambia ahí (snd_page_now). El vblank no lee la ventana 6. */
static u8 pend_page;                               /* la página que hay que poner (0: ninguna) */
static u32 pend_at;                                /* vtimer desde el que se puede poner */

#ifdef MD_TEST_INPUT                                /* ROM de prueba: el último pedido, para medir (tools/snd/salas.sh) */
volatile u16 md_snd_ev[2];                         /* [0] cuántos van, [1] tipo << 8 | número (1 subir, 2 pista, 3-5 efecto) */
#define SND_EV(k, v) (md_snd_ev[1] = (k) << 8 | (v), md_snd_ev[0]++)
#else
#define SND_EV(k, v) ((void)0)
#endif

__attribute__((section(".late_text"), noinline, optimize("Os"))) static void snd_page_now(void) {   /* (las dos, una sola vez y
                                                      cortas: la ROM fija está llena; docs/55 "Brinstar dormido, tercer") */
  if (!pend_page) return;
  while ((s32)(vtimer - pend_at) < 0);             /* (lo que falte de los 2 cuadros: el vblank cuenta vtimer) */
  SYS_disableInts();
  Z80_requestBus(TRUE);
  *(volatile u8 *)0xA130FD = pend_page;
  Z80_releaseBus();
  SYS_enableInts();
  snd_page_ok = snd_page = pend_page;
  pend_page = 0;
}

__attribute__((section(".late_text"), noinline, optimize("Os"))) static void snd_map_page(u8 pg) {
  if (!pg || pg == snd_page) {                     /* (la misma página: no hace falta callar nada) */
    pend_page = 0;
    snd_page_ok = pg;
    return;
  }
  music_silence();
  for (u16 j = 0; j < 3; j++)
    if (libs[j].cur && IN_PAGE(libs[j].cur)) lib_stop(j);
  lib_stop(0);                                     /* el canal 1: el de las voces (siempre en la página) y la biblioteca 1 */
  snd_page_ok = 0;
  pend_page = pg;
  pend_at = vtimer + 2;
  md_snd_pending = 1;
}

/* Al empezar una partida (md_main.c, después de reset_game_vars): las variables de aquí volvieron a ser las de
   encender (snd_page 6), pero el registro de la ventana 6 y el Z80 siguen como estaban (el título y el menú). Se calla
   todo y la página queda "no sé" (0): el primer conjunto la pone. */
void md_snd_reset(void) {
  music_silence();
  for (u16 j = 0; j < 3; j++) lib_stop(j);
  snd_page = 0;
  snd_page_ok = 0;
}

static void sync_set(void) {                       /* el conjunto del juego, si no pasó por music_upload */
  if ((u8)music_data_index == snd_set) return;
  snd_set = (u8)music_data_index;
  snd_map_page(kSndSetPage[snd_set]);
}

void music_upload(u16 i) {                         /* $80:8F0C: APU_UploadBank (el SPC calla) */
  SND_EV(1, (u8)i);
  snd_set = (u8)i;
  snd_track = 0;
  snd_music_pcm = 0;
  music_silence();
  XGM2_stopPCM(SOUND_PCM_CH1);
  snd_map_page(kSndSetPage[snd_set]);
}

void music_play(u8 t) {                            /* Music_HandleCmdFromSnes: la misma pista sigue sonando */
#ifdef MD_SND_MUTE
  return;
#endif
  SND_EV(2, t);
  sync_set();
  if (t == snd_track) return;
  snd_track = t;
  if (snd_cd_play(snd_set, t)) return;
  snd_page_now();
  const SndMusic *m = t ? find_music(snd_set, t) : 0;
  if (m && m->kind == 3) {                         /* una pista con página propia (docs/55, "Brinstar dormido, tercer */
    snd_map_page(m->pcm);                          /* intento: el coro"): las muestras de la música de un conjunto que */
    snd_page_now();                                /* no caben en su página. Se cambia como en music_upload; en cada */
    m = find_music(snd_set, t);                    /* página, las pistas de las otras tienen una fila kind 3 */
  }
  if (!m || m->kind == 2) XGM2_stopPCM(SOUND_PCM_CH1);
  if (!m || m->kind == 2) music_silence();
  snd_music_pcm = m && m->kind == 1 && m->pcm;
  if (!m) return;
  if (m->kind == 1) { psg_quiet = 0; XGM2_play(m->data); }   /* (la pista nueva escribe su PSG) */
  else XGM2_playPCMEx(m->data, m->len, SOUND_PCM_CH1, 15, FALSE, FALSE);
}

/* los últimos efectos buscados (el disparo suena cada pocos cuadros y la búsqueda recorre ~60 entradas): por
   biblioteca, efecto y conjunto, con la página puesta o no */
typedef struct { u8 lib, id, set, ok; const SndSfx *s; } SfxMemo;
static SfxMemo sfx_memo[4];
static const SndSfx *find_sfx_slow(u8 lib, u8 id);
static const SndSfx *find_sfx(u8 lib, u8 id) {
  SfxMemo *m = &sfx_memo[(id ^ (lib << 1)) & 3];
  if (m->lib == lib && m->id == id && m->set == snd_set && m->ok == snd_page_ok) return m->s;
  const SndSfx *s = find_sfx_slow(lib, id);
  m->lib = lib; m->id = id; m->set = snd_set; m->ok = snd_page_ok; m->s = s;
  return s;
}
static const SndSfx *find_sfx_slow(u8 lib, u8 id) {
  if (snd_page_ok) {                               /* la página del conjunto: la grabada con él, o la de cualquiera */
    const SndSfx *any = 0;
    for (const SndSfx *s = SND_PAGE->sfx; s->lib; s++)
      if (s->lib == lib && s->id == id) {
        if (s->song == snd_set) return s;
        if (s->song == SND_ANY) any = s;
      }
    if (any) return any;
  }
  for (const SndSfx *s = kSndSfx; s->lib; s++)     /* los globales */
    if (s->lib == lib && s->id == id) return s;
  return 0;
}

/* El canal de los efectos de la biblioteca 1 (docs/55, "La superbomba de la explosión de Ceres"). Las pistas con
   batería (los estilos) tocan sus golpes en el canal PCM 1, el de la biblioteca 1. El XGM2 solo mira la prioridad en
   el 68000 (XGM2_playPCMEx): el Z80, al tocar un golpe de la música, cambia la muestra sin mirarla, y el golpe siguiente
   corta el efecto (la superbomba de la explosión de Ceres, $2D/7, sonaba 0,1 s). En el SNES el efecto le quita la voz a
   la música. Así que, con una pista con golpes, el efecto de la biblioteca 1 va a un canal libre de las otras dos (el 2
   o el 3: su biblioteca no suena); si las dos suenan, al 1, como antes. Si después la biblioteca dueña de ese canal
   pide un efecto, se queda con su canal y el de la 1 se corta. */
static inline u8 lib_busy(u16 j) {
  const SfxLib *L = &libs[j];
  return L->cur && (L->looping || L->loop_wait || (s32)(vtimer - L->end) < 0);
}

__attribute__((section(".late_text"), noinline, optimize("Os"))) static u8 sfx_ch(u16 j) {
  if (j) {                                         /* el canal de la biblioteca 2 o 3: si lo tenía la 1, se corta */
    SfxLib *B = &libs[0];
    if (B->cur && B->ch == j) { B->cur = 0; B->prio = 0; B->looping = 0; B->loop_wait = 0; B->ch = 0; }
    return j;
  }
  if (snd_music_pcm) {
    if (!lib_busy(1)) return 1;
    if (!lib_busy(2)) return 2;
  }
  return 0;
}

__attribute__((section(".late_text"), noinline, optimize("Os"))) static void lib_stop(u16 j) {
  SfxLib *L = &libs[j];
  u8 ch = L->cur ? L->ch : j;
  L->cur = 0;
  L->prio = 0;
  L->looping = 0;
  L->loop_wait = 0;
  L->ch = j;
  if (ch != j) XGM2_stopPCM((SoundPCMChannel)ch);  /* (la 1 en un canal prestado) */
  if (j && libs[0].cur && libs[0].ch == j) return;   /* (el canal lo tiene la 1: su efecto sigue) */
  XGM2_stopPCM((SoundPCMChannel)j);
}

static void lib_play(u16 j, const u8 *p, u32 len, u8 half, u8 loop) {
  XGM2_playPCMEx(p, len, (SoundPCMChannel)libs[j].ch, 15, half, loop);
}

void sfx_play(u16 j, u8 id) {                      /* Sfx1/2/3_HandleCmdFromSnes */
#if defined(MD_SND_MUTE) || defined(MD_SND_NOSFX)   /* (MD_SND_NOSFX: solo la música, para medir: tools/snd/salas.sh) */
  return;
#endif
  if (!id || id == 0xFF || j > 2) return;
  SND_EV(3 + j, id);
  sync_set();
  snd_page_now();
  SfxLib *L = &libs[j];
  u8 lib = j + 1;
  u8 active = L->cur && (L->looping || (s32)(vtimer - L->end) < 0);
  if (lib == 1 && id != 1 && id != 2 && active && L->prio) return;
  if (lib == 2 && id != 0x71 && id != 0x7E && active && L->prio) return;
  if (lib == 3 && id != 1 && (sv2 || (id != 2 && active && L->prio))) return;
  const SndSfx *s = find_sfx(lib, id);
  if (lib == 3 && s) {
    if (s->flags & SF_SV2) sv2 = 1;
    if (s->flags & SF_SV0) sv2 = 0;
  }
  if (!s || (!s->len && !s->loop_len)) {           /* los de silencio (1/2, 0x71...): calla la biblioteca */
    if (snd_music_pcm) lib_stop_mpcm(j);
    else lib_stop(j);
    return;
  }
  u8 ch = sfx_ch(j);
  if (L->cur && L->ch != ch) XGM2_stopPCM((SoundPCMChannel)L->ch);   /* (el de antes, en otro canal) */
  L->ch = ch;
  L->cur = s;
  L->looping = 0;
  L->loop_wait = 0;
  L->prio = s->flags & SF_PRIO;
  u8 half = (s->flags & SF_HALF) != 0;
  L->end = vtimer + s->frames;
  if (s->len) lib_play(j, s->pcm, s->len, half, FALSE);
  if (s->loop_len) {
    if (!s->len) { lib_play(j, s->loop, s->loop_len, half, TRUE); L->looping = 1; }
    else { L->loop_wait = 1; md_snd_pending = 1; }
  }
}

/* una vez por cuadro de la lógica, solo si hay algo pendiente: la página de sonido por poner, o un lazo por empezar
   (la parte sin lazo terminó, sigue el lazo) */
void md_snd_frame(void) {
  md_snd_pending = 0;
  if (psg_quiet) {
    if (--psg_quiet) md_snd_pending = 1;
    else psg_off();
  }
  if (pend_page) {
    if ((s32)(vtimer - pend_at) >= 0) snd_page_now();
    else md_snd_pending = 1;
  }
  for (u16 j = 0; j < 3; j++) {
    SfxLib *L = &libs[j];
    if (!L->loop_wait) continue;
    if ((s32)(vtimer - L->end) < 0) { md_snd_pending = 1; continue; }
    L->loop_wait = 0;
    L->looping = 1;
    lib_play(j, L->cur->loop, L->cur->loop_len, (L->cur->flags & SF_HALF) != 0, TRUE);
  }
}

/* El silencio de una biblioteca con una pista que toca golpes PCM en el canal 1 (snd_music_pcm): como lib_stop, pero la
   biblioteca 1 sin un efecto suyo en el canal 1 no corta los golpes de la música (el ambiente PCM de Ceres se callaba
   1-2 s, hasta la vuelta siguiente; docs/55 "Ceres, repaso completo"). Aparte de lib_stop para que el sonido sin golpes
   PCM corra exactamente el mismo código que antes (la regresión de la imagen depende de los ciclos). */
__attribute__((section(".late_text"), noinline, optimize("Os"))) static void lib_stop_mpcm(u16 j) {
  SfxLib *L = &libs[j];
  u8 busy = lib_busy(j);
  u8 ch = L->cur ? L->ch : j;
  L->cur = 0;
  L->prio = 0;
  L->looping = 0;
  L->loop_wait = 0;
  L->ch = j;
  if (ch != j) {                                   /* (la 1 en un canal prestado: solo ese) */
    XGM2_stopPCM((SoundPCMChannel)ch);
    if (!j) return;
  }
  if (j && libs[0].cur && libs[0].ch == j) return;   /* (el canal lo tiene la 1: su efecto sigue) */
  if (!j && !busy) return;
  XGM2_stopPCM((SoundPCMChannel)j);
}
