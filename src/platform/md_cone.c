/* MegaMetroid — capa de la Genesis: el haz de luz del ojo (MorphBallEye; después, los rayos X).
 *
 * Lo que hace el SNES (decomp, docs/46):
 *  - MorphBallEye_Func_2 ($A8:912E) crea el HDMA $88:E8EC (SpawnMorphBallEyeBeamHdma): una tabla por línea con los
 *    bordes de la ventana 1 (7E:9100: izquierda en el byte bajo, derecha en el alto; CalculateXrayHdmaTableInner,
 *    hdmaobj.c la calcula igual).
 *  - fx_layer_blending_config_c = 16 -> LayerBlendFunc_10 ($88:80B8): dentro de la ventana el BG3 (un tile negro
 *    opaco, 0x184E) se quita de la subpantalla, y ahí se suma el color fijo COLDATA a BG1, BG2, sprites (paletas 4-7)
 *    y fondo (CGADSUB 0x33). COLDATA: R = G = 16 bajando a 8 y volviendo en 16 cuadros (tabla $88:EA8B), B = 0.
 *  - Al encenderse, el ancho del haz crece (HdmaobjPreInstr_E9E6); al apagarse, COLDATA baja hasta 0 ($88:EACB).
 *
 * En la Genesis: no hay ventanas por línea ni sumas de color. Lo más parecido es el modo sombra/luz del VDP: un
 * sprite con el color 14 de la línea 3 no se dibuja y aclara lo que tiene debajo (planos y fondo). La forma del haz
 * es la tabla del SNES, línea por línea: cada banda de 8 líneas se cubre con sprites de 8 de alto; las columnas
 * donde el borde pasa dentro de la banda llevan un tile armado en el cuadro (cada fila, el tramo exacto de esa
 * línea), las del medio tiles llenos fijos.
 *
 * Lo que cambia con el modo sombra/luz y cómo se resuelve (solo en las salas con el ojo: zebes_eye_room):
 *  - el VDP oscurece todo píxel que no tenga prioridad alta en ningún plano: las celdas de esas salas vienen con
 *    prioridad alta (mkzebes.py) y los sprites se pasan a prioridad alta aquí (si no, quedarían detrás de todo);
 *  - con prioridad alta los sprites pasarían por encima del HUD (plano ventana): dos sprites al principio de la lista
 *    en las líneas del HUD los enmascaran (el VDP no dibuja los sprites que siguen a uno con x = 0 en esa línea si
 *    antes hubo uno con x distinta);
 *  - en los sprites, los colores 14 y 15 de la línea 3 son "aclarar" y "oscurecer": en esas salas los enemigos no
 *    los usan (mkzobj.py, CONE_SLOTS).
 * Diferencias que quedan con el SNES: "aclarar" lleva hacia el blanco (el SNES suma amarillo), no aclara a los
 * sprites, y no tiene intensidad: mientras COLDATA está entre 8 y 16 se aclara siempre; por debajo de 8 (al
 * apagarse), un cuadro sí y otro no; por debajo de 4, nada. */
#pragma GCC optimize("O2", "no-unroll-loops")
#include "samus.h"
#include "game.h"
#include "enemies.h"
#include "md.h"
#include "md_vdp.h"
#include "md_pbomb_data.h"

typedef struct { int16 y; uint16 size_link; uint16 attr; int16 x; } GenSpr;
extern GenSpr *sp_ptr, *spr;
uint8 zebes_cone_slot(uint16 c);   /* el color c de la línea 3 está libre en la sala (md_zebes.c) */
uint8 zebes_eye_room(void);        /* sala con el ojo: celdas con prioridad alta (md_zebes.c) */

#define CONE_TILE0 1920                 /* VRAM 0xF000-0xFFFF: 128 tiles */
#define CONE_FULL CONE_TILE0            /* 4 tiles llenos (sprites de hasta 4 de ancho) */
#define CONE_EDGE (CONE_TILE0 + 4)      /* bordes rectos fijos: 92 tiles (cone_edge_tiles) */
#define CONE_NEDGE 92
#define CONE_DYN (CONE_EDGE + CONE_NEDGE)   /* tiles armados (bandas que no son dos bordes rectos): 32 aquí */
#define CONE_WIN 1802                   /* y 54 en las filas 5-31 del plano Window (no se ven: la ventana solo muestra
                                           el HUD; también las usa la caja de mensaje, después se recarga el haz) */
#define CONE_DYN_BUF 85                 /* tiles de un banco como mucho (cone_buf) */
#define CONE_UP_MAX 24                  /* tiles armados que sube como mucho cada vblank */
#define CONE_SPR_MAX 44
/* el armado del haz se hace de a pasos cortos (md_cone_idle y md_cone_frame): cuánto hace cada paso. Con tiempo
   libre: líneas de la tabla, líneas de bandas, tiles armados; sin tiempo libre (uno por cuadro): lo mismo, menos */
#ifndef CONE_TAB_STEP
#define CONE_TAB_STEP 32
#endif
#ifndef CONE_BAND_STEP
#define CONE_BAND_STEP 24
#endif
#ifndef CONE_DYN_STEP
#define CONE_DYN_STEP 6
#endif
#ifndef CONE_TAB_SMALL
#define CONE_TAB_SMALL 24
#endif
#ifndef CONE_BAND_SMALL
#define CONE_BAND_SMALL 16
#endif
#ifndef CONE_DYN_SMALL
#define CONE_DYN_SMALL 3
#endif
#ifndef CONE_THROTTLE
#define CONE_THROTTLE 1                 /* sin tiempo libre, el paso corto solo uno de cada dos cuadros */
#endif
#define CONE_TOP 32                     /* debajo del HUD */
#define CONE_COLOR 14                   /* modo sombra/luz: aclarar */
#define MAX_SPR 64

static uint8 cone_on, cone_on_shown, cone_fixed_ok, sh_on;
/* Los tiles armados del haz nuevo van al banco que no se muestra (pend) y los sube el vblank de a poco, con lo que le
   sobra (md_cone_vblank): el haz nuevo se muestra cuando están todos. Así ningún vblank sube más de CONE_UP_MAX. */
static volatile uint8 up_on;            /* hay tiles del banco pend para subir */
static volatile uint16 up_n;            /* los que ya subió (desde el principio del banco) */
static uint8 pend;                      /* el banco que se arma (0 o 1) */
/* Lugares de los tiles armados: tres tramos de la VRAM, uno detrás del otro: los tiles libres después de los objetos
   de la sala (hasta el 1279; en 9A90, 68), los 32 de CONE_DYN y los 54 de CONE_WIN. Se parten en dos bancos iguales
   (el del haz que se muestra y el del que se arma); cada banco toca como mucho dos tramos (cone_build: split). */
static uint16 seg_s[4], seg_t[3];       /* primer lugar de cada tramo y su tile (seg_s[3]: el total) */
static uint16 bank_s[3];                /* banco b: lugares bank_s[b] .. bank_s[b + 1] - 1 */
static uint8 layout_ok;
uint16 zebes_obj_end(void);             /* md_zebes.c: primer tile después de los objetos de la sala */
static void dyn_layout(void) {
  uint16 f = 1280 - zebes_obj_end();
  if (f < 22) f = 0;                      /* (pocos: un banco tocaría los tres tramos) */
  if (f > 2 * CONE_DYN_BUF - 86) f = 2 * CONE_DYN_BUF - 86;
  seg_s[0] = 0; seg_t[0] = 1280 - f;
  seg_s[1] = f; seg_t[1] = CONE_DYN;
  seg_s[2] = f + 32; seg_t[2] = CONE_WIN;
  seg_s[3] = f + 86;
  bank_s[0] = 0; bank_s[1] = (f + 86) >> 1; bank_s[2] = f + 86;
  layout_ok = 1;
}
static uint16 seg_of(uint16 s) { return s >= seg_s[2] ? 2 : s >= seg_s[1] ? 1 : 0; }
extern uint16 beam_tab_version;
void beam_job_start(void);           /* hdmaobj.c: la tabla del haz, por partes */
uint8 xray_job_run(uint16 budget);
int16 md_vb_lines_left(void);           /* md_engine.c: líneas del vblank que quedan */
static uint32 cache_a[2 * CONE_SPR_MAX];
static uint32 *cache = cache_a;         /* los sprites del haz que se muestran */
/* el que se arma (el otro): en el texto de las cinemáticas (la intro), que no se usa en Zebes (la RAM es justa) */
/* en Zebes, del texto de las cinemáticas solo usa la caja de mensaje los bytes 512-1003 */
#define CACHE_B ((uint32 *)((uint8 *)cinematic_text_tilemap + 1024))   /* 352 bytes */
#define cone_buf ((uint32 *)((uint8 *)cinematic_text_tilemap + 1376))  /* hasta el final (4 KB): 85 tiles */
static uint32 *cache_b;
static uint16 cache_n, cpar[4];         /* sprites que se muestran; con qué valores del haz se armaron */
/* El haz nuevo se arma en el tiempo que le sobra a los cuadros (md_cone_idle, mientras la consola espera): primero
   la tabla del SNES (hdmaobj.c, de a unas líneas), después los sprites (de a unas bandas), en el otro búfer; cuando
   está, md_cone_frame lo cambia por el que se muestra. Si un cuadro no deja tiempo, el haz anterior sigue (corrido
   con la cámara) un poco más: el juego nunca espera al haz. */
static uint8 job;                       /* 0 nada, 1 la tabla, 2 los sprites, 3 listo */
static uint16 jpar[4], jn;
static volatile uint16 jndyn;           /* lugar del próximo tile armado (desde 0, con el banco) */
typedef struct { const uint8 *tp; uint32 *o, *omax; uint16 *fb; uint16 link, y; } ConeArgs;
static ConeArgs jca;
static uint16 jfby[2];
static uint32 *jtb;
static int16 jcol = -1;                 /* banda armada a medias: desde qué columna sigue */
typedef struct { uint16 serial; int16 dx, dy; uint16 n; } BankSig;
static GenSpr cone_sat[2][CONE_SPR_MAX];  /* los sprites del haz de cada lista */
static BankSig bank_sig[2];             /* qué haz tiene cada una de las dos listas de sprites */
static uint16 cache_serial = 1;
void beam_params(uint16 *p);            /* hdmaobj.c */
static uint8 cache_ok;

/* fila de un tile (8 píxeles de 4 bits): el color del cono en los píxeles a..b; a de 0 a 8, b de -1 a 7 */
/* (tablas fijas en la ROM; antes se calculaban al empezar en la RAM, que está justa) */
const uint32 kRow[9][9] __attribute__((used)) = {   /* kRow[a][b + 1]: el color 14 en los píxeles a..b */
  { 0x00000000, 0xE0000000, 0xEE000000, 0xEEE00000, 0xEEEE0000, 0xEEEEE000, 0xEEEEEE00, 0xEEEEEEE0, 0xEEEEEEEE },
  { 0x00000000, 0x00000000, 0x0E000000, 0x0EE00000, 0x0EEE0000, 0x0EEEE000, 0x0EEEEE00, 0x0EEEEEE0, 0x0EEEEEEE },
  { 0x00000000, 0x00000000, 0x00000000, 0x00E00000, 0x00EE0000, 0x00EEE000, 0x00EEEE00, 0x00EEEEE0, 0x00EEEEEE },
  { 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x000E0000, 0x000EE000, 0x000EEE00, 0x000EEEE0, 0x000EEEEE },
  { 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x0000E000, 0x0000EE00, 0x0000EEE0, 0x0000EEEE },
  { 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000E00, 0x00000EE0, 0x00000EEE },
  { 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x000000E0, 0x000000EE },
  { 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x0000000E },
  { 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000, 0x00000000 },
};
int16 cone_lr[16] __attribute__((used));   /* cone_build: izquierda y derecha de las 8 líneas */
const uint8 kEdgeTile[8][8] __attribute__((used)) = {   /* índice desde CONE_EDGE de cada borde (a, d) */
  { 0, 1, 2, 3, 4, 5, 6, 7 },
  { 8, 9, 10, 11, 12, 13, 14, 15 },
  { 17, 18, 19, 20, 21, 22, 23, 25 },
  { 27, 28, 29, 30, 31, 32, 34, 36 },
  { 38, 39, 40, 41, 42, 44, 46, 48 },
  { 50, 51, 52, 53, 55, 57, 59, 61 },
  { 63, 64, 65, 67, 69, 71, 73, 75 },
  { 77, 78, 80, 82, 84, 86, 88, 90 },
};

/* Bordes rectos (los del haz lo son: dos rayos desde el ojo). Un borde izquierdo (lleno a su derecha) que en una
   banda de 8 líneas empieza en el píxel a de su columna y baja d píxeles a la derecha (0 <= d <= 7): fila i en el
   píxel e = a + (d * i + 3) / 7. Ocupa una columna, o dos si a + d > 7 (la segunda, consecutiva en la VRAM). Con el
   volteo vertical sirve para d < 0; con el horizontal, para los bordes derechos. */
static void edge_rows(uint16 a, uint16 d, uint16 col, uint32 *t) {
  for (uint16 i = 0; i < 8; i++) {
    int16 e = a + (d * i + 3) / 7 - 8 * col;
    if (e < 0) e = 0;
    t[i] = kRow[e > 8 ? 8 : e][8];
  }
}

/* las salas con el ojo: los sprites con prioridad alta y, delante de todos, los dos que tapan el HUD */
extern uint8 md_spr_reserved;
static void eye_room_sprites(void) {
  if (!md_spr_reserved) {                  /* el cuadro en que se entra a la sala: correr la lista dos lugares */
    uint16 n = (uint16)(sp_ptr - spr);
    if (n > MAX_SPR - 2) n = MAX_SPR - 2;
    for (int16 i = n - 1; i >= 0; i--) {
      spr[i + 2] = spr[i];
      spr[i + 2].size_link = (spr[i + 2].size_link & 0x0F00) | (uint16)(i + 3);
    }
    sp_ptr = spr + n + 2;
  }
  /* md_logic dejó libres los dos primeros (sp_ptr empieza en spr + 2) */
  for (GenSpr *q = spr + 2; q < sp_ptr; q++) q->attr |= 0x8000;
  /* 1 x 4 celdas (8 x 32) en las líneas del HUD: el primero con x = 1 (fuera de la pantalla), el segundo con x = 0
     enmascara a todos los que siguen en esas líneas */
  spr[0].y = 128; spr[0].size_link = (3 << 8) | 1; spr[0].attr = 0x8000; spr[0].x = 1;
  spr[1].y = 128; spr[1].size_link = (3 << 8) | 2; spr[1].attr = 0x8000; spr[1].x = 0;
  if (sp_ptr < spr + 2) sp_ptr = spr + 2;
}

/* cone_bands(&args): desde la banda args.y (con su tabla en args.tp), las bandas de 8 líneas con dos bordes rectos,
   como sprites (fijos: bordes y llenos), hasta la primera que no lo sea (líneas sin haz, bordes muy inclinados o
   que se tocan): deja su y en args.fb y vuelve (la arma C y sigue). Las bandas vacías se saltan. Así se dibuja de
   arriba (el ojo) hacia abajo hasta acabar los sprites. Escrito en ensamblador: en C costaba un tercio de cuadro. */
uint16 cone_ymax __attribute__((used)) = 352;    /* cone_bands: hasta qué banda (y + 128) */
void cone_bands(ConeArgs *a);
__asm__(
  "    .text\n"
  "    .global cone_bands\n"
  "cone_bands:\n"
  "    movem.l %d2-%d7/%a2-%a6,-(%sp)\n"
  "    move.l 48(%sp),%a6\n"
  "    move.l (%a6),%a0\n"                    /* tabla (bytes: derecha, izquierda por línea) */
  "    move.l 4(%a6),%a1\n"                   /* salida */
  "    move.l 8(%a6),%a2\n"                   /* límite */
  "    move.l 12(%a6),%a4\n"                  /* bandas para C */
  "    move.w 16(%a6),%d6\n"                  /* enlace */
  "    lea kEdgeTile,%a3\n"
  "    move.w 18(%a6),%d7\n"                  /* y de la banda */
  "1:  cmpa.l %a2,%a1\n"
  "    bcc 90f\n"
  "    movea.l %a1,%a5\n"                     /* comienzo de la banda (para deshacer) */
  "    moveq #0,%d0\n"
  "    move.b (%a0),%d0\n"                    /* r0 */
  "    moveq #0,%d1\n"
  "    move.b 1(%a0),%d1\n"                   /* l0 */
  "    moveq #0,%d2\n"
  "    move.b 14(%a0),%d2\n"                  /* r7 */
  "    moveq #0,%d3\n"
  "    move.b 15(%a0),%d3\n"                  /* l7 */
  "    cmp.w %d0,%d1\n"
  "    bhi 80f\n"
  "    cmp.w %d2,%d3\n"
  "    bhi 80f\n"
  /* borde izquierdo */
  "    move.w %d3,%d4\n"
  "    sub.w %d1,%d4\n"                       /* dl */
  "    bpl 2f\n"
  "    neg.w %d4\n"
  "    move.w %d3,%d1\n"
  "    move.w #0x1000,%d5\n"
  "    bra 3f\n"
  "2:  moveq #0,%d5\n"
  "3:  cmp.w #7,%d4\n"
  "    bhi 85f\n"
  "    move.w %d1,%d3\n"
  "    lsr.w #3,%d3\n"                        /* columna */
  "    and.w #7,%d1\n"                        /* a */
  "    movea.w %d1,%a6\n"
  "    adda.w %d4,%a6\n"                      /* a + d */
  "    lsl.w #3,%d1\n"
  "    add.w %d4,%d1\n"
  "    moveq #0,%d4\n"
  "    move.b (%a3,%d1.w),%d4\n"
  "    add.w #0xE784,%d4\n"                   /* 0xE000 | CONE_EDGE (1924) */
  "    or.w %d5,%d4\n"
  "    moveq #0,%d1\n"
  "    cmpa.w #7,%a6\n"
  "    ble 4f\n"
  "    moveq #1,%d1\n"
  "4:  move.w %d7,(%a1)+\n"
  "    move.w %d1,%d5\n"
  "    lsl.w #8,%d5\n"
  "    lsl.w #2,%d5\n"
  "    or.w %d6,%d5\n"
  "    move.w %d5,(%a1)+\n"
  "    addq.w #1,%d6\n"
  "    move.w %d4,(%a1)+\n"
  "    move.w %d3,%d5\n"
  "    lsl.w #3,%d5\n"
  "    add.w #128,%d5\n"
  "    move.w %d5,(%a1)+\n"
  "    movea.w %d3,%a6\n"
  "    adda.w %d1,%a6\n"
  "    addq.w #1,%a6\n"                       /* primera llena */
  /* borde derecho: el izquierdo del mundo reflejado (x -> 255 - x), con volteo horizontal */
  "    move.w #255,%d1\n"
  "    sub.w %d0,%d1\n"                       /* m0 */
  "    move.w #255,%d3\n"
  "    sub.w %d2,%d3\n"                       /* m7 */
  "    move.w %d3,%d4\n"
  "    sub.w %d1,%d4\n"
  "    bpl 5f\n"
  "    neg.w %d4\n"
  "    move.w %d3,%d1\n"
  "    move.w #0x1800,%d5\n"
  "    bra 6f\n"
  "5:  move.w #0x0800,%d5\n"
  "6:  cmp.w #7,%d4\n"
  "    bhi 85f\n"
  "    move.w %d1,%d3\n"
  "    lsr.w #3,%d3\n"
  "    and.w #7,%d1\n"
  "    move.w %d1,%d0\n"
  "    add.w %d4,%d0\n"                       /* a + d */
  "    lsl.w #3,%d1\n"
  "    add.w %d4,%d1\n"
  "    moveq #0,%d4\n"
  "    move.b (%a3,%d1.w),%d4\n"
  "    add.w #0xE784,%d4\n"
  "    or.w %d5,%d4\n"
  "    moveq #0,%d1\n"
  "    cmp.w #7,%d0\n"
  "    ble 7f\n"
  "    moveq #1,%d1\n"
  "7:  moveq #31,%d2\n"
  "    sub.w %d3,%d2\n"
  "    sub.w %d1,%d2\n"                       /* columna del derecho */
  "    cmpa.w %d2,%a6\n"
  "    bgt 85f\n"                             /* los bordes se tocan */
  "    move.w %d7,(%a1)+\n"
  "    move.w %d1,%d5\n"
  "    lsl.w #8,%d5\n"
  "    lsl.w #2,%d5\n"
  "    or.w %d6,%d5\n"
  "    move.w %d5,(%a1)+\n"
  "    addq.w #1,%d6\n"
  "    move.w %d4,(%a1)+\n"
  "    move.w %d2,%d5\n"
  "    lsl.w #3,%d5\n"
  "    add.w #128,%d5\n"
  "    move.w %d5,(%a1)+\n"
  /* llenas: desde la primera hasta la anterior al derecho, de a 4 */
  "    move.w %a6,%d0\n"
  "    move.w %d2,%d3\n"
  "    sub.w %d0,%d3\n"
  "8:  tst.w %d3\n"
  "    ble 95f\n"
  "    cmpa.l %a2,%a1\n"
  "    bcc 95f\n"
  "    moveq #4,%d5\n"
  "    cmp.w %d5,%d3\n"
  "    bge 9f\n"
  "    move.w %d3,%d5\n"
  "9:  move.w %d7,(%a1)+\n"
  "    move.w %d5,%d4\n"
  "    subq.w #1,%d4\n"
  "    lsl.w #8,%d4\n"
  "    lsl.w #2,%d4\n"
  "    or.w %d6,%d4\n"
  "    move.w %d4,(%a1)+\n"
  "    addq.w #1,%d6\n"
  "    move.w #0xE780,(%a1)+\n"               /* 0xE000 | CONE_FULL (1920) */
  "    move.w %d0,%d4\n"
  "    lsl.w #3,%d4\n"
  "    add.w #128,%d4\n"
  "    move.w %d4,(%a1)+\n"
  "    add.w %d5,%d0\n"
  "    sub.w %d5,%d3\n"
  "    bra 8b\n"
  /* banda con líneas sin haz: si están todas vacías, nada; si no, a C */
  "80: moveq #7,%d4\n"
  "    movea.l %a0,%a6\n"
  "81: move.b (%a6)+,%d0\n"
  "    cmp.b (%a6)+,%d0\n"
  "    bcc 82f\n"                             /* izquierda <= derecha: hay haz en esta línea */
  "    dbra %d4,81b\n"
  "    bra 95f\n"
  "82: move.w %d7,(%a4)+\n"
  "    bra 96f\n"
  /* deshacer lo de la banda y mandarla a C */
  "85: move.l %a1,%d0\n"
  "    sub.l %a5,%d0\n"
  "    lsr.l #3,%d0\n"
  "    sub.w %d0,%d6\n"
  "    movea.l %a5,%a1\n"
  "    move.w %d7,(%a4)+\n"
  "96: lea 16(%a0),%a0\n"                   /* banda para C: vuelve con la siguiente */
  "    addq.w #8,%d7\n"
  "    bra 90f\n"
  "95: lea 16(%a0),%a0\n"
  "    addq.w #8,%d7\n"
  "    cmp.w cone_ymax,%d7\n"
  "    blt 1b\n"
  "90: move.l 48(%sp),%a6\n"
  "    move.l %a0,(%a6)\n"
  "    move.w %d7,18(%a6)\n"
  "    move.l %a1,4(%a6)\n"
  "    move.l %a4,12(%a6)\n"
  "    move.w %d6,16(%a6)\n"
  "    movem.l (%sp)+,%d2-%d7/%a2-%a6\n"
  "    rts\n");

/* cone_build(&args): una banda que no son dos bordes rectos, línea por línea: un tile por columna (las filas de
   kRow con el tramo de cada línea) y sprites de hasta 4 de ancho; las columnas llenas en las 8 líneas (el medio de
   un haz ancho) van con los tiles llenos fijos, sin armar. En ensamblador por lo mismo que cone_bands. */
/* cone_build: con 2 * (izquierda - x0) da 36 * a (a = izquierda - x0 recortada a 0..8) y con 2 * (derecha - x0) + 1536
   da 4 * (b + 1) (b = derecha - x0 recortada a -1..7): sumados, el desplazamiento en kRow de la fila del tile */
const int16 kBuildIdx[1279] __attribute__((used)) = {
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 36, 72, 108, 144, 180, 216, 252, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288, 288,
  288, 288, 288, 288, 288, 288, 288, 288, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
  0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 4, 8, 12, 16, 20, 24, 28, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32, 32,
  32, 32, 32, 32, 32, 32, 32,
};
int16 cone_fc0 __attribute__((used)), cone_fc1 __attribute__((used));   /* columnas llenas de la banda */
/* ndyn: lugar del próximo tile armado; su tile es base_lo + ndyn antes de split y base_hi + ndyn después (dos tramos
   de la VRAM: un sprite no cruza el corte) */
typedef struct { const uint8 *tp; uint32 *tb, *o, *omax; uint16 ndyn, ndyn_max, link, y; int16 col0; uint16 cap;
                 uint16 split, base_lo, base_hi; } BuildArgs;
void cone_build(BuildArgs *a);
__asm__(
  "    .text\n"
  "    .global cone_build\n"
  "cone_build:\n"
  "    movem.l %d2-%d7/%a2-%a6,-(%sp)\n"
  "    move.l 48(%sp),%a6\n"
  "    move.l (%a6),%a0\n"
  "    lea cone_lr,%a2\n"
  "    move.w #256,%d4\n"                     /* izquierda mínima */
  "    moveq #-1,%d5\n"                       /* derecha máxima */
  "    moveq #-1,%d2\n"                       /* izquierda máxima */
  "    move.w #256,%d3\n"                     /* derecha mínima */
  "    moveq #0,%d7\n"                        /* alguna línea sin haz */
  "    moveq #7,%d6\n"
  "    movea.l %a2,%a3\n"
  "1:  moveq #0,%d0\n"
  "    move.b (%a0)+,%d0\n"                   /* derecha */
  "    moveq #0,%d1\n"
  "    move.b (%a0)+,%d1\n"                   /* izquierda */
  "    cmp.w %d0,%d1\n"
  "    bls 2f\n"
  "    move.w #512,(%a3)\n"                   /* línea sin haz (2 * 256 y 2 * -1 + 1536) */
  "    move.w #1534,16(%a3)\n"
  "    moveq #1,%d7\n"
  "    bra 3f\n"
  "2:  movea.w %d1,%a1\n"                    /* se guardan 2 * izquierda y 2 * derecha + 1536 (para kBuildIdx) */
  "    adda.w %a1,%a1\n"
  "    move.w %a1,(%a3)\n"
  "    movea.w %d0,%a1\n"
  "    adda.w %a1,%a1\n"
  "    lea 1536(%a1),%a1\n"
  "    move.w %a1,16(%a3)\n"
  "    cmp.w %d4,%d1\n"
  "    bge 4f\n"
  "    move.w %d1,%d4\n"
  "4:  cmp.w %d5,%d0\n"
  "    ble 5f\n"
  "    move.w %d0,%d5\n"
  "5:  cmp.w %d2,%d1\n"
  "    ble 6f\n"
  "    move.w %d1,%d2\n"
  "6:  cmp.w %d3,%d0\n"
  "    bge 3f\n"
  "    move.w %d0,%d3\n"
  "3:  addq.l #2,%a3\n"
  "    dbra %d6,1b\n"
  "    tst.w %d5\n"
  "    bmi 96f\n"
  /* columnas llenas en las 8 líneas: de (izquierda máxima + 7) / 8 a (derecha mínima - 7) / 8 (con todas las
     líneas con haz): van con los tiles llenos fijos, sin armar */
  "    tst.w %d7\n"
  "    bne 7f\n"
  "    addq.w #7,%d2\n"
  "    asr.w #3,%d2\n"
  "    subq.w #7,%d3\n"
  "    asr.w #3,%d3\n"
  "    cmp.w %d3,%d2\n"
  "    ble 8f\n"
  "7:  move.w #1000,%d2\n"
  "    moveq #-1,%d3\n"
  "8:  move.w %d2,cone_fc0\n"
  "    move.w %d3,cone_fc1\n"
  "    lsr.w #3,%d4\n"                        /* columna */
  "    lsr.w #3,%d5\n"                        /* última */
  "    move.w 24(%a6),%d0\n"                 /* se sigue una banda ya empezada: desde esa columna */
  "    bmi 90f\n"
  "    move.w %d0,%d4\n"
  "90:\n"
  "    move.l 4(%a6),%a1\n"                   /* tiles */
  "    move.l 8(%a6),%a4\n"                   /* sprites */
  "    lea kBuildIdx+510,%a5\n"
  "    lea kRow,%a3\n"
  "10: cmp.w %d5,%d4\n"
  "    bgt 97f\n"
  "    cmpa.l 12(%a6),%a4\n"
  "    bcc 97f\n"
  "    move.w cone_fc1,%d3\n"
  "    cmp.w cone_fc0,%d4\n"
  "    blt 20f\n"                            /* antes de las llenas: armadas hasta la anterior a la primera llena */
  "    cmp.w %d3,%d4\n"
  "    bgt 21f\n"                            /* después: armadas hasta la última */
  /* llenas: hasta 4 con los tiles fijos */
  "    sub.w %d4,%d3\n"
  "    addq.w #1,%d3\n"
  "    cmp.w #4,%d3\n"
  "    ble 22f\n"
  "    moveq #4,%d3\n"
  "22: move.w 22(%a6),(%a4)+\n"
  "    move.w %d3,%d0\n"
  "    subq.w #1,%d0\n"
  "    lsl.w #8,%d0\n"
  "    lsl.w #2,%d0\n"
  "    or.w 20(%a6),%d0\n"
  "    move.w %d0,(%a4)+\n"
  "    addq.w #1,20(%a6)\n"
  "    move.w #0xE780,(%a4)+\n"               /* 0xE000 | CONE_FULL (1920) */
  "    move.w %d4,%d0\n"
  "    lsl.w #3,%d0\n"
  "    add.w #128,%d0\n"
  "    move.w %d0,(%a4)+\n"
  "    add.w %d3,%d4\n"
  "    bra 10b\n"
  "20: move.w cone_fc0,%d3\n"
  "    subq.w #1,%d3\n"
  "    cmp.w %d5,%d3\n"
  "    ble 23f\n"
  "21: move.w %d5,%d3\n"
  "23: sub.w %d4,%d3\n"
  "    addq.w #1,%d3\n"
  "    cmp.w #4,%d3\n"
  "    ble 11f\n"
  "    moveq #4,%d3\n"
  "11: move.w 16(%a6),%d0\n"
  "    cmp.w 28(%a6),%d0\n"                  /* un sprite no cruza el corte de la VRAM (split): se salta hasta él */
  "    bcc 15f\n"
  "    move.w %d0,%d1\n"
  "    add.w %d3,%d1\n"
  "    cmp.w 28(%a6),%d1\n"
  "    bls 15f\n"
  "    move.w 28(%a6),%d1\n"
  "    sub.w %d0,%d1\n"
  "    lsl.w #5,%d1\n"
  "    adda.w %d1,%a1\n"                      /* (esos tiles quedan sin usar) */
  "    move.w 28(%a6),%d0\n"
  "    move.w %d0,16(%a6)\n"
  "15: add.w %d3,%d0\n"
  "    cmp.w 18(%a6),%d0\n"
  "    bgt 30f\n"
  "    cmp.w 26(%a6),%d0\n"
  "    bgt 40f\n"                            /* ya armó lo que podía en esta llamada: sigue en la próxima */
  "    move.w 22(%a6),(%a4)+\n"               /* y */
  "    move.w %d3,%d0\n"
  "    subq.w #1,%d0\n"
  "    lsl.w #8,%d0\n"
  "    lsl.w #2,%d0\n"
  "    or.w 20(%a6),%d0\n"
  "    move.w %d0,(%a4)+\n"
  "    addq.w #1,20(%a6)\n"
  "    move.w 16(%a6),%d0\n"                 /* el tile del lugar ndyn: antes o después del corte */
  "    cmp.w 28(%a6),%d0\n"
  "    bcs 16f\n"
  "    add.w 32(%a6),%d0\n"
  "    bra 17f\n"
  "16: add.w 30(%a6),%d0\n"
  "17: move.w %d0,(%a4)+\n"
  "    move.w %d4,%d0\n"
  "    lsl.w #3,%d0\n"
  "    add.w #128,%d0\n"
  "    move.w %d0,(%a4)+\n"
  "    add.w %d3,16(%a6)\n"
  "    move.w %d3,%d7\n"
  "    subq.w #1,%d7\n"
  "    move.w %d4,%d2\n"
  "    lsl.w #4,%d2\n"                        /* 2 * x0 */
  "12: moveq #7,%d6\n"
  "    movea.l %a2,%a0\n"
  "13: move.w (%a0),%d0\n"                   /* 4 * (9a + b + 1) con kBuildIdx (a y b recortados) */
  "    sub.w %d2,%d0\n"
  "    move.w (%a5,%d0.w),%d1\n"
  "    move.w 16(%a0),%d0\n"
  "    sub.w %d2,%d0\n"
  "    add.w (%a5,%d0.w),%d1\n"
  "    move.l (%a3,%d1.w),(%a1)+\n"
  "    addq.l #2,%a0\n"
  "    dbra %d6,13b\n"
  "    add.w #16,%d2\n"
  "    dbra %d7,12b\n"
  "    add.w %d3,%d4\n"
  "    bra 10b\n"
  /* sin tiles para armar: esas columnas llenas si el centro (x + 4) está dentro del haz en la línea del medio de la
     banda (el borde de a 8 píxeles, en vez de cortar el haz) */
  "30: move.w 8(%a2),%d0\n"                  /* izquierda de la línea 4 (2 * x) */
  "    asr.w #1,%d0\n"
  "    addq.w #3,%d0\n"
  "    asr.w #3,%d0\n"                        /* primera columna con el centro dentro */
  "    cmp.w %d4,%d0\n"
  "    bge 31f\n"
  "    move.w %d4,%d0\n"
  "31: move.w 24(%a2),%d1\n"                 /* derecha de la línea 4 (2 * x + 1536) */
  "    sub.w #1536,%d1\n"
  "    asr.w #1,%d1\n"
  "    subq.w #4,%d1\n"
  "    asr.w #3,%d1\n"                        /* última */
  "    move.w %d4,%d2\n"
  "    add.w %d3,%d2\n"
  "    subq.w #1,%d2\n"
  "    cmp.w %d2,%d1\n"
  "    ble 32f\n"
  "    move.w %d2,%d1\n"
  "32: add.w %d3,%d4\n"                      /* la corrida sigue después de estas columnas */
  "33: cmp.w %d1,%d0\n"
  "    bgt 10b\n"
  "    cmpa.l 12(%a6),%a4\n"
  "    bcc 97f\n"
  "    move.w %d1,%d3\n"
  "    sub.w %d0,%d3\n"
  "    addq.w #1,%d3\n"
  "    cmp.w #4,%d3\n"
  "    ble 34f\n"
  "    moveq #4,%d3\n"
  "34: move.w 22(%a6),(%a4)+\n"
  "    move.w %d3,%d2\n"
  "    subq.w #1,%d2\n"
  "    lsl.w #8,%d2\n"
  "    lsl.w #2,%d2\n"
  "    or.w 20(%a6),%d2\n"
  "    move.w %d2,(%a4)+\n"
  "    addq.w #1,20(%a6)\n"
  "    move.w #0xE780,(%a4)+\n"
  "    move.w %d0,%d2\n"
  "    lsl.w #3,%d2\n"
  "    add.w #128,%d2\n"
  "    move.w %d2,(%a4)+\n"
  "    add.w %d3,%d0\n"
  "    bra 33b\n"
  "40: move.w %d4,24(%a6)\n"
  "    bra 98f\n"
  "96: move.w #-1,24(%a6)\n"
  "    bra 99f\n"
  "97: move.w #-1,24(%a6)\n"
  "98: move.l %a1,4(%a6)\n"
  "    move.l %a4,8(%a6)\n"
  "99: movem.l (%sp)+,%d2-%d7/%a2-%a6\n"
  "    rts\n");

/* cone_copy(dst, src, n): n sprites (8 bytes cada uno) de src a dst, de a 6 con movem */
void cone_copy(void *dst, const void *src, uint16 n);
__asm__(
  "    .text\n"
  "    .global cone_copy\n"
  "cone_copy:\n"
  "    movem.l %d2-%d7/%a2-%a6,-(%sp)\n"
  "    movea.l 48(%sp),%a1\n"
  "    movea.l 52(%sp),%a0\n"
  "    move.w 58(%sp),%d0\n"
  "1:  cmp.w #6,%d0\n"
  "    blt 2f\n"
  "    movem.l (%a0)+,%d1-%d7/%a2-%a6\n"      /* 12 largos = 6 sprites */
  "    movem.l %d1-%d7/%a2-%a6,(%a1)\n"
  "    lea 48(%a1),%a1\n"
  "    subq.w #6,%d0\n"
  "    bra 1b\n"
  "2:  subq.w #1,%d0\n"
  "    bmi 4f\n"
  "3:  move.l (%a0)+,(%a1)+\n"
  "    move.l (%a0)+,(%a1)+\n"
  "    dbra %d0,3b\n"
  "4:  movem.l (%sp)+,%d2-%d7/%a2-%a6\n"
  "    rts\n");

/* cone_copy_off(dst, src, n, dx, dy, link0): n sprites corridos (dx, dy) y con los enlaces desde link0 */
void cone_copy_off(void *dst, const void *src, uint16 n, int16 dx, int16 dy, uint16 link0);
__asm__(
  "    .text\n"
  "    .global cone_copy_off\n"
  "cone_copy_off:\n"
  "    movem.l %d2-%d5,-(%sp)\n"
  "    movea.l 20(%sp),%a1\n"
  "    movea.l 24(%sp),%a0\n"
  "    move.w 30(%sp),%d0\n"                  /* n */
  "    move.w 34(%sp),%d2\n"                  /* dx */
  "    move.w 38(%sp),%d3\n"                  /* dy */
  "    move.w 42(%sp),%d4\n"                  /* enlace */
  "    subq.w #1,%d0\n"
  "    bmi 2f\n"
  "1:  move.w (%a0)+,%d5\n"
  "    add.w %d3,%d5\n"
  "    move.w %d5,(%a1)+\n"                   /* y */
  "    move.w (%a0)+,%d5\n"
  "    and.w #0xFF80,%d5\n"
  "    or.w %d4,%d5\n"
  "    move.w %d5,(%a1)+\n"
  "    addq.w #1,%d4\n"
  "    move.w (%a0)+,(%a1)+\n"                /* atributo */
  "    move.w (%a0)+,%d5\n"
  "    add.w %d2,%d5\n"
  "    move.w %d5,(%a1)+\n"                   /* x */
  "    dbra %d0,1b\n"
  "2:  movem.l (%sp)+,%d2-%d5\n"
  "    rts\n");

/* cone_move(dst, n, ddx, ddy): corre n sprites ya armados (sumar a x e y en su lugar; si no cambia, nada) */
void cone_move(void *dst, uint16 n, int16 ddx, int16 ddy);
__asm__(
  "    .text\n"
  "    .global cone_move\n"
  "cone_move:\n"
  "    movea.l 4(%sp),%a0\n"
  "    move.w 10(%sp),%d0\n"
  "    move.w 14(%sp),%d1\n"                  /* ddx */
  "    subq.w #1,%d0\n"
  "    bmi 9f\n"
  "    tst.w %d1\n"
  "    beq 2f\n"
  "    movea.l %a0,%a1\n"
  "    addq.l #6,%a1\n"
  "1:  add.w %d1,(%a1)\n"
  "    addq.l #8,%a1\n"
  "    dbra %d0,1b\n"
  "    move.w 10(%sp),%d0\n"
  "    subq.w #1,%d0\n"
  "2:  move.w 18(%sp),%d1\n"                  /* ddy */
  "    beq 9f\n"
  "3:  add.w %d1,(%a0)\n"
  "    addq.l #8,%a0\n"
  "    dbra %d0,3b\n"
  "9:  rts\n");

/* md_post: los sprites del haz al final de la lista */
uint8 md_spr_bank(const GenSpr *p);     /* md_engine.c: 0 o 1, cuál de las dos listas es */

/* un paso del armado (unas líneas de la tabla o unas bandas de sprites); 1 cuando terminó */
static uint8 job_step(uint8 small) {
  if (job == 1) {
    if (xray_job_run(small ? CONE_TAB_SMALL : CONE_TAB_STEP)) {
#ifdef MD_TABCHK
      { extern void beam_job_check(void); beam_job_check(); }
#endif
      job = 2;
      cache_b = (cache == cache_a) ? CACHE_B : cache_a;
      jca.tp = (const uint8 *)(&ERAM(0x9100) + CONE_TOP - 2);
      jca.o = cache_b;
      jca.omax = cache_b + 2 * (CONE_SPR_MAX - 6);
      jca.link = 1;
      jca.y = 128 + CONE_TOP;
      jtb = cone_buf;                          /* (el primer tile del banco) */
      up_on = 0;
      jndyn = bank_s[pend];
      up_n = 0;
      up_on = 1;
      jcol = -1;
    }
    return 0;
  }
  if (job != 2) return job == 3;
  { uint16 st = small ? CONE_BAND_SMALL : CONE_BAND_STEP;
    cone_ymax = jca.y + st < 352 ? jca.y + st : 352; }
  if (jcol < 0) {
    jca.fb = jfby;
    cone_bands(&jca);
  }
  if (jcol >= 0 || jca.fb != jfby) {           /* una banda que no son dos bordes rectos: línea por línea */
    BuildArgs ba;
    ba.tp = (const uint8 *)(&ERAM(0x9100) + CONE_TOP - 2) + 2 * (jfby[0] - 128 - CONE_TOP);
    ba.tb = jtb; ba.o = jca.o; ba.omax = jca.omax;
    ba.ndyn = jndyn; ba.ndyn_max = bank_s[pend + 1]; ba.link = jca.link; ba.y = jfby[0];
    { uint16 k = seg_of(bank_s[pend]);       /* el tramo donde empieza el banco y el siguiente */
      ba.split = k < 2 ? seg_s[k + 1] : 0xFFFF;
      ba.base_lo = 0xE000 | (seg_t[k] - seg_s[k]);
      ba.base_hi = k < 2 ? 0xE000 | (seg_t[k + 1] - seg_s[k + 1]) : 0; }
    ba.col0 = jcol;
    ba.cap = jndyn + (small ? CONE_DYN_SMALL : CONE_DYN_STEP);   /* tiles armados por paso (cada uno cuesta) */
    cone_build(&ba);
    jcol = ba.col0;                            /* >= 0: la banda sigue en el próximo paso */
    jtb = ba.tb; jndyn = ba.ndyn;
    jca.o = ba.o;
    jca.link = ba.link;
    if (jcol >= 0) return 0;
  }
  if (jca.y >= 128 + 224 || jca.o >= jca.omax) {
    jn = (uint16)((jca.o - cache_b) >> 1);
    job = 3;
    return 1;
  }
  return 0;
}

/* ---------------------------------------------------------------- luz de la bomba de poder (docs/58) */
/* El SNES suma COLDATA dentro de una ventana por línea (HdmaobjPreInstr_PowerBombExplode_*, banco $88: tablas
   power_bomb_explosion_left_hdma / _right_hdma por distancia al centro; LayerBlendPowerBombFunc_0 $88:8219: CGADSUB
   0x37). La Genesis, en cada cuadro de la explosión:
   - si la forma cubre toda el área de juego (casi siempre: la etapa blanca crece hasta 508 x 382 y el resplandor
     queda así), el tinte de los colores con COLDATA (md_engine.c, tint_cram): el color y la bajada son los del SNES;
   - si no (mientras crece), sprites "aclarar" del modo sombra/luz con la forma que armó el SNES (nt_pb_shape,
     hdmaobj.c): un cuarto del óvalo preparado en el PC (tools/conv/mkpbomb.py: kPbShape, kPbBox, kPbTiles) y los
     otros tres con los giros. Los tiles de las cajas que se ven se suben en el vblank (una DMA por caja, a 0xF000,
     donde también va el haz del ojo) al cambiar la forma o lo que se ve; los llenos, una vez. Si no entran los
     sprites o los tiles (PB_UP_MAX por vblank), el tinte.
   Desde que se pone la bomba (power_bomb_flag, HudSelectionHandler_MorphBall $90:BF9D) hasta que termina la
   explosión, las celdas del plano A van con prioridad alta (zebes_force_prio: se reescriben de a unas columnas por
   cuadro mientras la bomba espera, cuando sobra tiempo; en la explosión el 68000 ya no da abasto) y los sprites
   también, con los dos que tapan el HUD (eye_room_sprites), como en las salas del ojo. Los colores 14 y 15 de la
   línea 3, que usan los enemigos, son "aclarar" y "oscurecer" en los cuadros con luz. */
extern uint16 nt_pb_shape;                    /* hdmaobj.c */
uint8 nt_pb_crystal(void);                    /* hdmaobj.c: la luz es del destello de cristal */
void md_cone_room(void);
void zebes_force_prio(uint8 on);              /* md_zebes.c */
void zebes_plane_b_low(uint8 low);
uint8 zebes_prio_busy(void);
#define PB_FULL CONE_TILE0                    /* 16 tiles llenos (cajas de hasta 4 x 4) */
#define PB_AREA (CONE_TILE0 + 16)             /* tiles de las cajas del borde (hasta el 2041; después, el gancho) */
#ifndef PB_UP_MAX
#define PB_UP_MAX 53                          /* tiles que sube como mucho un vblank (~10 líneas de DMA en H32) */
#endif
#define PB_QMAX 16
static uint8 pb_was, pb_prio, pb_cells;      /* explosión en curso; sprites con prioridad alta; celdas con
                                                 prioridad alta (pedida) */
static uint8 pb_light, pb_light_shown;        /* luz con sprites en este cuadro / en el que se muestra */
static uint8 pb_tint;                         /* tinte en este cuadro (md_engine.c) */
static int16 pb_res_shape = -1;               /* forma y cajas visibles cuyos tiles están en la VRAM */
static uint16 pb_res_sig;
static uint16 pb_q[PB_QMAX][3];               /* DMA del vblank: (tile en kPbTiles, tile de la VRAM, cantidad) */
static volatile uint8 pb_nq;
static volatile uint8 pb_full_ok;             /* los 16 llenos ya están en la VRAM */
static const uint16 kPbFullTiles[16 * 16] = { [0 ... 16 * 16 - 1] = 0xEEEE };   /* el color 14: aclarar */
void map_page_ext(uint8 p);                   /* md_zebes.c */
extern uint8 md_cur_page;
uint8 md_cone_pb_prio(void) { return pb_prio; }      /* md_engine.c: los dos primeros sprites, reservados */
/* md_engine.c (tinte): el color fijo del SNES (COLDATA, 5 bits por canal) si este cuadro va con el tinte */
/* (el color cambia casi en cada cuadro y rehacer los 64 colores cuesta ~25 líneas: se toma uno de cada
   PB_TINT_EVERY cuadros, salvo el primero; el resplandor del SNES baja de a 1 cada 3 cuadros) */
#ifndef PB_TINT_EVERY
#define PB_TINT_EVERY 3
#endif
uint8 md_cone_pb_tint(int16 *r, int16 *g, int16 *b) {
  static uint8 cd[3], was, k;
  if (!pb_tint) { was = 0; return 0; }
  if (!was || ++k >= PB_TINT_EVERY) { k = 0; cd[0] = reg_COLDATA[0] & 31; cd[1] = reg_COLDATA[1] & 31; cd[2] = reg_COLDATA[2] & 31; }
  was = 1;
  *r += cd[0]; *g += cd[1]; *b += cd[2];
  return 1;
}
static int16 pb_find(uint16 key) {
  int16 lo = 0, hi = PB_SHAPES - 1;
  while (lo <= hi) {
    int16 m = (lo + hi) >> 1;
    if (kPbKey[m] == key) return m;
    if (kPbKey[m] < key) lo = m + 1; else hi = m - 1;
  }
  return -1;
}
/* antes de los sprites del juego: si hay explosión y qué va (luz o tinte); -1: no hay */
static uint8 pb_full_line(int16 g, int16 cy) {   /* la línea g de la Genesis está toda dentro */
  int16 sl = g - 2, d = sl < cy ? cy - 1 - sl : sl - cy;   /* (línea del SNES; la tabla va por distancia al centro:
                                                              arriba cy - 1 - s, abajo s - cy) */
  return d < 192 && !power_bomb_explosion_left_hdma[d] && power_bomb_explosion_right_hdma[d] == 255;
}
static int8 pb_decide(void) {
  /* (el destello de cristal no pone la marca de la ventana de la bomba: su mezcla la arma su propio objeto) */
  uint8 on = (power_bomb_explosion_status & 0x8000) && ((fx_layer_blending_config_c & 0x8000) || nt_pb_crystal()) &&
             power_bomb_explosion_y_pos_rsub_0x1ff && nt_pb_shape;
  pb_tint = 0; pb_light = 0;
  /* celdas con prioridad alta desde que se pone la bomba hasta que termina la explosión */
  /* (no con el cuerpo de un jefe en el plano B: zebes_body_on_b) */
  uint8 zebes_body_on_b(void);
  uint8 cells = ((power_bomb_flag & 0x8000) || on) && !zebes_body_on_b();
  if (cells != pb_cells) { zebes_force_prio(cells); pb_cells = cells; }
  uint8 busy = zebes_prio_busy();
  pb_prio = pb_cells || busy;                  /* (los sprites, hasta que las celdas vuelven a la suya) */
  if (!on) {
    if (pb_was) {                              /* terminó: el haz del ojo vuelve a cargar 0xF000 */
      pb_was = 0;
      pb_res_shape = -1; pb_full_ok = 0;
      md_cone_room();
      { void zebes_boss_tiles_again(void); zebes_boss_tiles_again(); }   /* y los del cuerpo del jefe (docs/59) */
    }
    return -1;
  }
  pb_was = 1;
  /* ¿toda el área de juego dentro? Las formas se angostan hacia arriba y hacia abajo: basta con la primera y la
     última línea */
  int16 cy = (int16)(power_bomb_explosion_y_pos - layer1_y_pos);
  uint8 full = pb_full_line(CONE_TOP, cy) && pb_full_line(223, cy);
  /* la luz, cuando todas las celdas ya tienen prioridad alta (si la bomba explotó antes: el tinte) */
  if (!full && pb_cells && !busy && pb_find(nt_pb_shape) >= 0) pb_light = 1;
  else if (full || !nt_pb_crystal()) pb_tint = 1;
  /* (el destello de cristal: su mezcla va solo dentro del círculo, del tamaño de la burbuja; mientras la luz no
     puede ir, mejor nada que teñir toda la pantalla) */
#ifdef MD_PB_NOLIGHT                          /* pruebas de velocidad: sin la luz / sin el tinte */
  pb_light = 0;
#endif
#ifdef MD_PB_NOTINT
  pb_tint = 0;
#endif
  return 0;
}
/* pb_emit(&args): las cajas de la forma (kPbBox: columna << 8 | fila, tamaño, tile o 0xFFFF) y sus cuatro giros
   alrededor del centro: x a la derecha / izquierda, y abajo / arriba. Por caja que se ve (x en (-w, 256), y en
   (CONE_TOP - h, 224)), su lugar en la VRAM (si tiene tiles: los anota en q para el vblank, hasta up_max tiles y qmax
   cajas) y un sprite por cada giro que se ve. Devuelve 1 si no entran los sprites o los tiles. En ensamblador: en C
   eran ~450 ciclos por sprite (unas 30 líneas por cuadro con la forma grande). */
typedef struct { const uint16 *bx; GenSpr *o, *oend; uint16 *q; uint16 n, cx, cy, used, nq, sig, up_max, qmax; } PbArgs;
uint8 pb_emit(PbArgs *a);
#define PB_S_(x) #x
#define PB_S(x) PB_S_(x)
__asm__(
  "    .text\n"
  "    .global pb_emit\n"
  "pb_emit:\n"
  "    movem.l %d2-%d7/%a2-%a6,-(%sp)\n"
  "    movea.l 48(%sp),%a6\n"
  "    movea.l (%a6),%a0\n"                   /* cajas */
  "    movea.l 4(%a6),%a1\n"                  /* sprites */
  "    movea.l 8(%a6),%a2\n"                  /* fin de los sprites */
  "    movea.l 12(%a6),%a3\n"                 /* cola del vblank */
  "    move.w 16(%a6),%d7\n"
  "    move.w 18(%a6),%d6\n"                  /* cx */
  "    move.w 20(%a6),%d5\n"                  /* cy */
  "    lea -8(%sp),%sp\n"                     /* xr, xl, yb, yt */
  "    subq.w #1,%d7\n"
  "    bmi 90f\n"
  "10: move.w (%a0)+,%d0\n"
  "    move.w (%a0)+,%d1\n"
  "    movea.w %d1,%a4\n"                     /* tamaño */
  "    move.w (%a0)+,%d4\n"                   /* tile o 0xFFFF */
  "    move.w %d0,%d2\n"
  "    lsr.w #5,%d2\n"
  "    and.w #0x7F8,%d2\n"                    /* dx */
  "    and.w #0xFF,%d0\n"
  "    lsl.w #3,%d0\n"                        /* dy */
  "    move.w %d1,%d3\n"
  "    lsr.w #7,%d3\n"
  "    and.w #0x18,%d3\n"
  "    addq.w #8,%d3\n"                       /* w */
  "    lsr.w #5,%d1\n"
  "    and.w #0x18,%d1\n"
  "    addq.w #8,%d1\n"
  "    movea.w %d1,%a5\n"                     /* h */
  "    move.w %d6,%d1\n"
  "    add.w %d2,%d1\n"
  "    move.w %d1,(%sp)\n"                    /* xr = cx + dx */
  "    move.w %d6,%d1\n"
  "    sub.w %d2,%d1\n"
  "    sub.w %d3,%d1\n"
  "    addq.w #1,%d1\n"
  "    move.w %d1,2(%sp)\n"                   /* xl = cx - dx - w + 1 */
  "    move.w %d5,%d1\n"
  "    add.w %d0,%d1\n"
  "    move.w %d1,4(%sp)\n"                   /* yb = cy + dy */
  "    move.w %d5,%d1\n"
  "    sub.w %d0,%d1\n"
  "    sub.w %a5,%d1\n"
  "    move.w %d1,6(%sp)\n"                   /* yt = cy - dy - h */
  "    moveq #0,%d0\n"                        /* bits: 0 xr, 1 xl, 2 yb, 3 yt se ven */
  "    move.w %d3,%d2\n"
  "    add.w #255,%d2\n"
  "    move.w (%sp),%d1\n"
  "    add.w %d3,%d1\n"
  "    subq.w #1,%d1\n"
  "    cmp.w %d2,%d1\n"
  "    bcc.s 1f\n"
  "    bset #0,%d0\n"
  "1:  move.w 2(%sp),%d1\n"
  "    add.w %d3,%d1\n"
  "    subq.w #1,%d1\n"
  "    cmp.w %d2,%d1\n"
  "    bcc.s 2f\n"
  "    bset #1,%d0\n"
  "2:  move.w %a5,%d2\n"
  "    add.w #(223 - " PB_S(CONE_TOP) "),%d2\n"
  "    move.w 4(%sp),%d1\n"
  "    add.w %a5,%d1\n"
  "    sub.w #(1 + " PB_S(CONE_TOP) "),%d1\n"
  "    cmp.w %d2,%d1\n"
  "    bcc.s 3f\n"
  "    bset #2,%d0\n"
  "3:  move.w 6(%sp),%d1\n"
  "    add.w %a5,%d1\n"
  "    sub.w #(1 + " PB_S(CONE_TOP) "),%d1\n"
  "    cmp.w %d2,%d1\n"
  "    bcc.s 4f\n"
  "    bset #3,%d0\n"
  "4:  move.w %d0,%d1\n"
  "    and.w #3,%d1\n"
  "    beq 80f\n"
  "    move.w %d0,%d1\n"
  "    and.w #12,%d1\n"
  "    beq 80f\n"
  "    cmp.w #-1,%d4\n"
  "    bne.s 5f\n"
  "    move.w #(0xE000 + " PB_S(PB_FULL) "),%d4\n"
  "    bra.s 6f\n"
  "5:  move.w %d3,%d1\n"                      /* tiles de la caja: (w / 8) * (h / 8) */
  "    lsr.w #3,%d1\n"
  "    move.w %a5,%d2\n"
  "    lsr.w #3,%d2\n"
  "    mulu.w %d2,%d1\n"
  "    move.w 22(%a6),%d2\n"
  "    add.w %d1,%d2\n"
  "    cmp.w 28(%a6),%d2\n"
  "    bhi 95f\n"                             /* más de up_max tiles */
  "    move.w 24(%a6),%d3\n"
  "    cmp.w 30(%a6),%d3\n"
  "    bcc 95f\n"                             /* más de qmax cajas */
  "    addq.w #1,24(%a6)\n"
  "    move.w %d4,(%a3)+\n"                   /* cola: tile en kPbTiles, tile de la VRAM, cantidad */
  "    move.w 22(%a6),%d3\n"
  "    add.w #" PB_S(PB_AREA) ",%d3\n"
  "    move.w %d3,(%a3)+\n"
  "    move.w %d1,(%a3)+\n"
  "    move.w %d2,22(%a6)\n"
  "    move.w 26(%a6),%d2\n"                  /* firma de las cajas que se ven */
  "    rol.w #3,%d2\n"
  "    eor.w %d7,%d2\n"
  "    move.w %d2,26(%a6)\n"
  "    move.w %d3,%d4\n"
  "    or.w #0xE000,%d4\n"                    /* prioridad alta, línea 3 */
  "6:  btst #2,%d0\n"
  "    beq.s 7f\n"
  "    btst #0,%d0\n"
  "    beq.s 61f\n"
  "    move.w (%sp),%d2\n"
  "    move.w 4(%sp),%d3\n"
  "    move.w %d4,%d1\n"
  "    bsr 50f\n"
  "61: btst #1,%d0\n"
  "    beq.s 7f\n"
  "    move.w 2(%sp),%d2\n"
  "    move.w 4(%sp),%d3\n"
  "    move.w %d4,%d1\n"
  "    or.w #0x0800,%d1\n"
  "    bsr 50f\n"
  "7:  btst #3,%d0\n"
  "    beq.s 80f\n"
  "    btst #0,%d0\n"
  "    beq.s 71f\n"
  "    move.w (%sp),%d2\n"
  "    move.w 6(%sp),%d3\n"
  "    move.w %d4,%d1\n"
  "    or.w #0x1000,%d1\n"
  "    bsr 50f\n"
  "71: btst #1,%d0\n"
  "    beq.s 80f\n"
  "    move.w 2(%sp),%d2\n"
  "    move.w 6(%sp),%d3\n"
  "    move.w %d4,%d1\n"
  "    or.w #0x1800,%d1\n"
  "    bsr 50f\n"
  "80: dbra %d7,10b\n"
  "90: move.l %a1,4(%a6)\n"
  "    moveq #0,%d0\n"
  "    bra.s 99f\n"
  "95: moveq #1,%d0\n"
  "99: lea 8(%sp),%sp\n"
  "    movem.l (%sp)+,%d2-%d7/%a2-%a6\n"
  "    rts\n"
  "50: cmpa.l %a2,%a1\n"                      /* un sprite (x = d2, y = d3, atributo d1) */
  "    bcc.s 51f\n"
  "    add.w #128,%d3\n"
  "    move.w %d3,(%a1)+\n"
  "    move.w %a4,(%a1)+\n"
  "    move.w %d1,(%a1)+\n"
  "    add.w #128,%d2\n"
  "    move.w %d2,(%a1)+\n"
  "    rts\n"
  "51: addq.l #4,%sp\n"                       /* no entran: fuera de la subrutina */
  "    bra.s 95b\n");

/* después de los sprites del juego: los de la luz en cone_sat[b] (al final de la tabla del VDP), o 0 */
static uint16 pb_build(void) {
  if (!pb_light) return 0;
  if (pb_nq) { pb_light = 0; pb_tint = 1; return 0; }   /* (el vblank todavía no subió lo anterior) */
  int16 i = pb_find(nt_pb_shape);
  const uint16 *sh = kPbShape + 2 * i;
  uint16 nfree = (uint16)(spr + MAX_SPR - sp_ptr);
  if (nfree > CONE_SPR_MAX) nfree = CONE_SPR_MAX;
  GenSpr *o0 = cone_sat[md_spr_bank(spr)];
  PbArgs a;
  a.bx = kPbBox + 3 * sh[0]; a.o = o0; a.oend = o0 + nfree; a.q = &pb_q[0][0];
  a.n = sh[1];
  a.cx = (uint16)((int16)power_bomb_explosion_x_pos_plus_0x100 - 256);
  a.cy = (uint16)(power_bomb_explosion_y_pos - layer1_y_pos + 2);   /* línea de la Genesis */
  a.used = 0; a.nq = 0; a.sig = (uint16)i; a.up_max = PB_UP_MAX; a.qmax = PB_QMAX;
  if (pb_emit(&a)) { pb_light = 0; pb_tint = 1; return 0; }   /* no entran los sprites o los tiles: el tinte */
  uint16 n = (uint16)(a.o - o0);
  /* los tiles, si cambió la forma o lo que se ve (si no, ya están) */
  if (i != pb_res_shape || a.sig != pb_res_sig) { pb_res_shape = i; pb_res_sig = a.sig; pb_nq = (uint8)a.nq; }
  uint16 l = MAX_SPR - n + 1;
  for (GenSpr *q = o0; q < a.o; q++, l++) q->size_link |= l;
  if (n) a.o[-1].size_link &= 0x0F00;
  bank_sig[0].serial = bank_sig[1].serial = 0;   /* (los del haz del ojo ya no están en cone_sat) */
  return n;
}

/* el tiempo libre del cuadro (md_main.c y md_engine.c, mientras esperan al vblank) */
static uint8 idle_ran;                  /* este cuadro hubo tiempo libre */
static uint8 cone_live;                 /* md_cone_frame pidió el haz (la sala con el ojo, encendido)... */
static uint16 live_frame;               /* ...en este cuadro del motor (si no se llamó, no vale) */
void md_cone_idle(void) {
  idle_ran = 1;
  /* solo mientras se juega en la sala (sus búferes son del texto de las cinemáticas: no en la muerte ni en la caja) */
  if (cone_live && (uint16)(md_frame_count - live_frame) <= 1 && (job == 1 || job == 2)) job_step(0);
}

uint16 md_cone_frame(void) {
  cone_on = 0;
  uint8 eye = zebes_eye_room();
  int8 pb = pb_decide();                      /* bomba de poder: luz, tinte o nada (-1) */
#ifndef CONE_NOSPRFIX
  if (eye || pb_prio) eye_room_sprites();
#endif
  if (pb >= 0) {                              /* (el haz del ojo no se arma mientras tanto) */
    cone_live = 0;
    return pb_build();                        /* (cone_on no: los tiles fijos del haz no hacen falta) */
  }
  cone_live = 0;
  /* rayos X (hdmaobj.c): el mismo cono, con sus valores en beam_memo; el modo sombra/luz oscurece lo demás */
  /* rayos X: el modo sombra/luz oscurece la pantalla y el cono (sprites "aclarar") la deja normal. Para que el VDP
     oscurezca, los dos planos con prioridad baja mientras duran (en muchas salas el plano A y casi todo el B la tienen
     alta). El tinte de md_engine.c aclara un poco todo: así el cono se distingue (en el SNES es gris claro) */
  static uint8 xr_cells;
  if (xray_on != xr_cells && pb < 0) { zebes_force_prio(xray_on ? 2 : 0); zebes_plane_b_low(xray_on); xr_cells = xray_on; }
  uint8 xr = xray_on && xray_cone_ok;
  if (!xr) {
    if (!eye || fx_layer_blending_config_c != 16 || !zebes_cone_slot(CONE_COLOR)) return 0;
    uint16 k = reg_COLDATA[0] & 31;          /* la intensidad del SNES (R = G) */
    if (k < 4 || (k < 8 && (nmi_frame_counter_word & 1))) return 0;
  }
#ifdef CONE_NODRAW
  return 0;
#endif
  cone_live = 1; live_frame = md_frame_count;
  if (!layout_ok) dyn_layout();
  uint16 nfree = (uint16)(spr + MAX_SPR - sp_ptr);
  if (nfree > CONE_SPR_MAX) nfree = CONE_SPR_MAX;
  if (nfree < 8) return 0;
  /* El haz solo cambia de forma si cambia su ángulo o su ancho; si solo se mueve el ojo en la pantalla (la cámara)
     es la misma forma corrida: se muestran los sprites armados corridos. */
  uint16 p[4];
  beam_params(p);                             /* x, y del ojo en la pantalla, ángulo, ancho */
  if (!cache_ok && !job) {                   /* nada que mostrar todavía: se arma todo en este cuadro (sus tiles los
                                                 sube el vblank: se muestra en uno o dos cuadros) */
    beam_job_start();
    for (uint16 i = 0; i < 4; i++) jpar[i] = p[i];
    job = 1;
    while (!job_step(0)) {}
  }
  if (job == 3 && up_n >= jndyn - bank_s[pend]) {   /* el haz nuevo está armado y sus tiles en la VRAM: se
                                                            muestra desde este cuadro */
    uint32 *t = cache; cache = cache_b; cache_b = t;
    cache_n = jn;
    up_on = 0;
    pend ^= 1;
    for (uint16 i = 0; i < 4; i++) cpar[i] = jpar[i];
    cache_serial++;
    cache_ok = 1;
    job = 0;
  }
  if (!cache_ok) return 0;                    /* el primero todavía sube sus tiles */
  int16 dx = (int16)(p[0] - cpar[0]), dy = (int16)(p[1] - cpar[1]);
  /* el ángulo: se rearma si cambió 2 o más (1/128 de vuelta); un paso de 1/256 no se ve */
  int8 da = (int8)(uint8)(p[2] - cpar[2]);
  uint8 same = da > -2 && da < 2 && p[3] == cpar[3] && dx > -24 && dx < 24 && dy > -24 && dy < 24;
  if (!same && !job) {                        /* empieza a armarse el nuevo con estos valores */
    beam_job_start();
    for (uint16 i = 0; i < 4; i++) jpar[i] = p[i];
    job = 1;
  }
  uint16 n = cache_n < nfree ? cache_n : nfree;
  /* El haz va en los últimos lugares de la tabla de sprites del VDP (64 - n a 63), con sus propios enlaces: el último
     de la lista del juego enlaza con el primero del haz (md_engine.c, vblank). Así sus sprites se escriben en su
     propio búfer (uno por cada lista de sprites: el vblank manda la anterior mientras la lógica arma la nueva) y,
     si no cambió el haz, solo se corren x e y. */
  uint8 b = md_spr_bank(spr);
  BankSig *bs = &bank_sig[b];
  if (bs->serial != cache_serial || bs->n != n) {
    cone_copy_off(cone_sat[b], cache, n, dx, dy, MAX_SPR - n + 1);
    if (n) cone_sat[b][n - 1].size_link &= 0x0F00;
  } else if (bs->dx != dx || bs->dy != dy) {
    cone_move(cone_sat[b], n, dx - bs->dx, dy - bs->dy);
  }
  bs->serial = cache_serial; bs->n = n; bs->dx = dx; bs->dy = dy;
  if (n) cone_on = 1;
#ifndef CONE_NOFORCE
  /* un paso corto por cuadro aunque no sobre tiempo (el haz no se queda atrás); si el cuadro no tuvo nada de tiempo
     libre (md_cone_idle no corrió: va justo), uno cada dos */
  static uint8 tight;
  if ((job == 1 || job == 2) && (idle_ran || !tight || !CONE_THROTTLE)) { job_step(1); tight = !idle_ran; }
  else tight = 0;
  idle_ran = 0;
#endif
  return n;
}

/* vblank: dónde están los sprites del haz de la lista bank (0 o 1) */
const void *md_cone_sat(uint8 bank) { return cone_sat[bank]; }

/* md_post, después de los colores de los objetos (sin nada que hacer: el modo sombra/luz no usa colores) */
void md_cone_color(void) {}

/* vblank: los tiles llenos (una vez por sala), los armados de este cuadro y el modo sombra/luz */
void md_cone_vblank(void) {
#ifdef MD_VB_NOPS                               /* prueba: el vblank tarda MD_VB_NOPS instrucciones más (docs/54) */
#define VB_NOPS_S_(n) #n
#define VB_NOPS_S(n) VB_NOPS_S_(n)
  __asm__ volatile(".rept " VB_NOPS_S(MD_VB_NOPS) "\n\tnop\n\t.endr");
#endif
  if (cone_on && !cone_fixed_ok) {             /* llenos y bordes rectos: una vez por sala */
    uint32 t[8];
    vdp_set_vram_write(CONE_FULL * 32);
    for (uint16 i = 0; i < 4 * 16; i++) VDP_DATA = 0xEEEE;
    for (uint16 a = 0; a < 8; a++)
      for (uint16 d = 0; d < 8; d++)
        for (uint16 col = 0; col < ((a + d > 7) ? 2 : 1); col++) {
          edge_rows(a, d, col, t);
          for (uint16 i = 0; i < 8; i++) { VDP_DATA = (uint16)(t[i] >> 16); VDP_DATA = (uint16)t[i]; }
        }
    cone_fixed_ok = 1;
  }
  if (up_on) {                                 /* tiles armados del haz que se arma (banco pend): los que haya */
    uint16 b0 = bank_s[pend], s = b0 + up_n, e = jndyn;
    int16 left = (int16)(md_vb_lines_left() - 16);   /* (lo demás del vblank) */
    int16 n = (int16)(e - s), lim = left > 0 ? (int16)((left * 70) >> 4) : 0;   /* 70 palabras por línea (H32) */
    if (lim > CONE_UP_MAX) lim = CONE_UP_MAX;
    if (n > lim) n = lim;
    if (n > 0) {
      e = s + n;
      while (s < e) {                          /* por tramos de la VRAM */
        uint16 k = seg_of(s), e1 = e < seg_s[k + 1] ? e : seg_s[k + 1];
        vdp_dma_vram(cone_buf + 8 * (s - b0), (seg_t[k] + s - seg_s[k]) * 32, (e1 - s) * 16);
        s = e1;
      }
      up_n += n;
    }
  }
  /* bomba de poder: los 16 llenos (una vez por explosión) y los tiles de la forma nueva */
  if (pb_light && !pb_full_ok) { vdp_dma_vram(kPbFullTiles, PB_FULL * 32, 16 * 16); pb_full_ok = 1; }
  if (pb_nq) {
    uint8 lp = md_cur_page;
    map_page_ext(PB_PAGE);
    for (uint16 q = 0; q < pb_nq; q++) vdp_dma_vram(kPbTiles + (uint32)pb_q[q][0] * 32, pb_q[q][1] * 32, pb_q[q][2] * 16);
    map_page_ext(lp);
    pb_nq = 0;
  }
  pb_light_shown = pb_light;
  /* en las salas con el ojo, siempre (todo tiene prioridad alta); con la luz de la bomba, en sus cuadros */
  uint8 want = zebes_eye_room() || pb_light_shown || xray_on;   /* (rayos X: todo más oscuro, el cono normal) */
  if (want != sh_on) { vdp_reg(0x0C, want ? 0x08 : 0x00); sh_on = want; }
  cone_on_shown = cone_on;
}

uint8 md_cone_sh(void) { return sh_on; }      /* sombra/realce encendido (la caja de mensaje: md_engine.c, mb_map) */

/* la VRAM de 0xF000 se vuelve a llenar al cambiar de sala (la pueden usar las cinemáticas) */
void md_cone_room(void) {
  cone_fixed_ok = 0; cache_ok = 0; job = 0; up_on = 0; layout_ok = 0;
  bank_sig[0].serial = bank_sig[1].serial = 0;
}
