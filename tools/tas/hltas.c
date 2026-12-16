/* hlbot: juega la parte de Ceres de Super Metroid con el decomp (snesrev) y graba la entrada.
   Uso: hlbot rom.smc prefijo.txt salida_entrada.txt log.txt [max_cuadros] [ref.bin desde] */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include <unistd.h>
#include <sys/wait.h>
#include "snes/snes.h"
#include "snes/ppu.h"
Snes *SnesInit(const char *filename);
static uint8_t pix1[256*4*240], pix2[256*4*240];
bool RtlRunFrame(int inputs);
extern uint8_t g_ram[];
extern uint8_t g_runmode;
bool g_debug_flag; int g_got_mismatch_count; bool g_new_ppu = true; bool g_other_image; void *g_spc_player;
void Die(const char *e) { fprintf(stderr, "DIE %s\n", e); exit(1); }
void Warning(const char *e) { fprintf(stderr, "WARN %s\n", e); }
void RtlApuLock(void) {} void RtlApuUnlock(void) {}
void SpcPlayer_CopyVariablesFromRam(void *p) {} void SpcPlayer_CopyVariablesToRam(void *p) {}
void SpcPlayer_GenerateSamples(void *p) {} void SpcPlayer_Initialize(void *p) {} void SpcPlayer_Upload(void *p, const uint8_t *d) {}
#define MAXF 16384
static void *seen[MAXF]; static int nseen; static int seen_on;
void __attribute__((no_instrument_function)) __cyg_profile_func_enter(void *fn, void *cs) {
  if (!seen_on) return;
  for (int i = nseen - 1; i >= 0; i--) if (seen[i] == fn) return;
  if (nseen < MAXF) seen[nseen++] = fn;
}
static uint8_t ramprev[0x20000], ramw[0x20000];
void __attribute__((no_instrument_function)) __cyg_profile_func_exit(void *fn, void *cs) {}
enum { B_ = 1, Y_ = 2, SEL = 4, ST = 8, UP = 16, DN = 32, LE = 64, RI = 128, A_ = 256, X_ = 512, L_ = 1024, R_ = 2048 };
static int parse(const char *b) {
  int r = 0;
  for (; *b && *b != '\n'; b++) switch (*b) {
    case 'B': r |= 1; break; case 'Y': r |= 2; break; case 's': r |= 4; break; case 'S': r |= 8; break;
    case 'U': r |= 16; break; case 'D': r |= 32; break; case '<': r |= 64; break; case '>': r |= 128; break;
    case 'A': r |= 256; break; case 'X': r |= 512; break; case 'L': r |= 1024; break; case 'R': r |= 2048; break;
  }
  return r;
}
static uint16_t w16(int a) { return g_ram[a] | g_ram[a + 1] << 8; }
static FILE *fin, *flog; static long frame; static int last_in = -1, run = 0;
static void emit(int in) {
  if (in == last_in) { run++; return; }
  if (run) { fprintf(fin, "%d ", run); for (int b = 0; b < 12; b++) if (last_in & (1 << b)) fputc("BYsSUD<>AXLR"[b], fin); if (!last_in) fputc('-', fin); fputc('\n', fin); }
  last_in = in; run = 1;
}
static long shot_from = -1, shot_step = 1, shot_to = 0; static char shot_pfx[400];
static long seen_from = -1;
static void step(int in) {
  seen_on = seen_from >= 0 && frame >= seen_from;
  emit(in); RtlRunFrame(in); frame++;
  if (seen_on) { for (int i = 0; i < 0x20000; i++) if (g_ram[i] != ramprev[i]) ramw[i] = 1; }
  memcpy(ramprev, g_ram, 0x20000);
  if (shot_from >= 0 && frame >= shot_from && (frame - shot_from) % shot_step == 0 && frame < shot_to) {
    char fn[512]; snprintf(fn, sizeof fn, "%s%05ld.ppm", shot_pfx, frame);
    FILE *pf = fopen(fn, "wb"); fprintf(pf, "P6\n256 224\n255\n");
    for (int y = 0; y < 224; y++) for (int x = 0; x < 256; x++) { uint8_t *q = pix1 + (y + 1) * 1024 + x * 4; fputc(q[2], pf); fputc(q[1], pf); fputc(q[0], pf); }
    fclose(pf);
  }
}

/* hlref: corre un guion completo (formato g2.txt) y desde el primer cuadro >= desde en que
   game_state != 0x1E escribe en el archivo de salida: [RAM 128 KB + VRAM 64 KB] del estado inicial y
   luego, por cuadro: entrada (u16, orden del decomp) + RAM 128 KB (después del cuadro).
   Uso: hlref rom guion salida desde [hasta] */
extern Snes *g_snes;
int main(int argc, char **argv) {
  Snes *sn = SnesInit(argv[1]); if (!sn) return 1;
  PpuBeginDrawing(sn->snes_ppu, pix1, 256 * 4, 0);
  PpuBeginDrawing(sn->my_ppu, pix2, 256 * 4, 0);
  g_runmode = getenv("HL_RUNMODE") ? atoi(getenv("HL_RUNMODE")) : 1;
  { extern int g_hl_nom7; g_hl_nom7 = getenv("HL_NOM7") != 0; }   /* sin la capa del modo 7 (patch_decomp.py) */
  if (getenv("HL_SHOTS")) sscanf(getenv("HL_SHOTS"), "%ld,%ld,%ld,%399s", &shot_from, &shot_step, &shot_to, shot_pfx);
  FILE *g = fopen(argv[2], "r"); char line[256];
  FILE *out = fopen(argv[3], "wb"); long from = atol(argv[4]), to = argc > 5 ? atol(argv[5]) : 1L << 30;
  fin = fopen("/dev/null", "w"); flog = fopen("/dev/null", "w");
  int started = 0; long n = 0;
  static long vram_f[32]; static char vram_fn[32][300]; int vram_n = 0, vram_i = 0;
  if (getenv("HL_VRAM")) {   /* "cuadro:archivo,cuadro:archivo" en orden */
    char *s = strdup(getenv("HL_VRAM")), *t = strtok(s, ",");
    for (; t && vram_n < 32; t = strtok(0, ",")) { vram_f[vram_n] = atol(t); strcpy(vram_fn[vram_n], strchr(t, ':') + 1); vram_n++; }
  }
  /* HL_WARP="n:puerta,n:puerta": antes del cuadro grabado n (0 = el primero), si el juego está en el estado 8,
     entra por esa puerta como el visor de la Genesis (transición de ascensor) */
  static long warp_n[64]; static unsigned warp_door[64]; int nwarp = 0, iwarp = 0;
  extern int g_viewer_noenemy;
  if (getenv("HL_WARP")) {
    g_viewer_noenemy = !getenv("HL_ENEMIES");  /* como el visor: sin enemigos (salvo la nave); HL_ENEMIES: con */
    char *s = strdup(getenv("HL_WARP")), *t = strtok(s, ",");
    for (; t && nwarp < 64; t = strtok(0, ",")) { warp_n[nwarp] = atol(t); warp_door[nwarp] = strtoul(strchr(t, ':') + 1, 0, 16); nwarp++; }
  }
  /* HL_SETXY="n:x:y,...": Samus a (x, y) antes del cuadro grabado n (para pruebas en un lugar de la sala, como el
     ascensor; check.c hace lo mismo) */
  static long sxy_n[256]; static int sxy_x[256], sxy_y[256]; int nsxy = 0, isxy = 0;
  if (getenv("HL_SETXY")) {
    char *s = strdup(getenv("HL_SETXY")), *t = strtok(s, ",");
    for (; t && nsxy < 256; t = strtok(0, ",")) { sscanf(t, "%ld:%d:%d", &sxy_n[nsxy], &sxy_x[nsxy], &sxy_y[nsxy]); nsxy++; }
  }
  if (getenv("HL_TAS")) {   /* TAS anclado por salas: HL_TAS=entradas u16 (orden del decomp) por cuadro del TAS;
                               HL_PRE=prefijo (u16 por cuadro del juego) hasta el primer estado 8; HL_P0=cuadro del TAS ahí */
    FILE *f = fopen(getenv("HL_TAS"), "rb"); fseek(f, 0, SEEK_END); long nt = ftell(f) / 2; fseek(f, 0, SEEK_SET);
    uint16_t *ti = malloc(nt * 2); fread(ti, 2, nt, f); fclose(f);
    f = fopen(getenv("HL_PRE"), "rb"); fseek(f, 0, SEEK_END); long npre = ftell(f) / 2; fseek(f, 0, SEEK_SET);
    uint16_t *pre = malloc(npre * 2); fread(pre, 2, npre, f); fclose(f);
    long p0 = atol(getenv("HL_P0"));
    FILE *lf = fopen(getenv("HL_SYNCLOG"), "w");
    FILE *of = fopen(getenv("HL_OUT"), "wb");      /* la entrada usada, u16 por cuadro del juego */
    FILE *tf = getenv("HL_TRACE") ? fopen(getenv("HL_TRACE"), "wb") : 0;
    long T = getenv("HL_T") ? atol(getenv("HL_T")) : 5000;
    int npar = 4;
    long p = -1, p_door = -1, nf_out = 0, lag = 56, pi = 0; int prev_st = -1, prev_room = -1, cur_room = -1;
    while (frame < to) {
      int st = w16(0x998);
      if (p < 0) {                                  /* prefijo */
        if (st == 8) { p = p0; prev_st = 8; }
        else { int in = pi < npre ? pre[pi] : 0; pi++; fwrite(&in, 2, 1, of); step(in); continue; }
      }
      if (prev_st == 8 && st != 8) { p_door = p; nf_out = 0; prev_room = cur_room; }
      if (st == 8) cur_room = w16(0x79B);
      if (st == 8 && prev_st != 8 && p_door >= 0) {
        long est = p_door + nf_out + lag;
        long bestD = -1, bestF = 1L << 30; int bestRm = 0;
        static long cand_c[1024], cand_ep[1024]; static int cand_rm[1024]; int ncand = 0;
        static const int W[3] = {12, 60, 300};
        for (int allow_back = 0; allow_back < 2 && bestD < 0; allow_back++)
        for (int w = 0; w < 3 && bestD < 0; w++) {
          long lo = est - W[w], hi = est + W[w];
          for (long c0 = lo; c0 <= hi; c0 += npar) {
            int pfd[8][2]; pid_t pid[8]; int nc = 0;
            for (long c = c0; c < c0 + npar && c <= hi; c++, nc++) {
              if (w > 0 && c >= est - W[w-1] && c <= est + W[w-1]) { pid[nc] = 0; continue; }
              if (c < p_door) { pid[nc] = 0; continue; }
              pipe(pfd[nc]); pid[nc] = fork();
              if (!pid[nc]) {
                close(pfd[nc][0]); long q = c, k = 0; int r[3] = {0, 0, 0};
                if (tf) tf = 0;
                for (k = 0; k < T; k++) {
                  int s2 = w16(0x998);
                  if (s2 != 8) { r[0] = (int)k; r[2] = s2;
                    for (int z = 0; z < 600 && w16(0x998) != 8 && w16(0x998) != 35; z++) step(0);
                    r[1] = w16(0x79B); break; }
                  step(q < nt ? ti[q] : 0); q++;
                }
                if (k == T) { r[0] = -1; }
                write(pfd[nc][1], r, sizeof r); _exit(0);
              }
              close(pfd[nc][1]);
            }
            for (int j = 0; j < nc; j++) if (pid[j] > 0) {
              int r[3]; read(pfd[j][0], r, sizeof r); close(pfd[j][0]); waitpid(pid[j], 0, 0);
              long c = c0 + j;
              int dead = (r[2] >= 0x13 && r[2] <= 0x1A) || r[2] == 35;
              fprintf(lf, "   c %ld (D %+ld): %d cuadros -> estado %d sala %04X\n", c, c - est, r[0], r[2], r[1]);
              if (r[0] >= 0 && !dead && (r[1] != prev_room || allow_back) && ncand < 1024) {
                cand_c[ncand] = c; cand_ep[ncand] = c + r[0]; cand_rm[ncand] = r[1]; ncand++;
              }
            }
          }
          /* elegir: el grupo más grande con la misma salida (±2): ahí el TAS está sincronizado (su salida no depende del
             desfase); si ninguno tiene 3 o más, el más cercano al estimado */
          int bi = -1, bsz = 0;
          for (int a = 0; a < ncand; a++) {
            int sz = 0; for (int b = 0; b < ncand; b++) if (labs(cand_ep[a] - cand_ep[b]) <= 2) sz++;
            if (sz > bsz || (sz == bsz && labs(cand_c[a] - est) < labs(cand_c[bi] - est))) { bsz = sz; bi = a; }
          }
          if (bi >= 0 && bsz < 3) { for (int a = 0; a < ncand; a++) if (labs(cand_c[a] - est) < labs(cand_c[bi] - est)) bi = a; }
          if (bi >= 0) { bestD = cand_c[bi]; bestF = cand_ep[bi]; bestRm = cand_rm[bi]; }
          fprintf(lf, "   grupo %d\n", bsz);
        }
        fprintf(lf, "%ld sala %04X: puerta en p %ld, fuera %ld cuadros, estimado %ld, elegido %ld (lag %ld) sale en p %ld hacia %04X\n",
                frame, w16(0x79B), p_door, nf_out, est, bestD, bestD >= 0 ? bestD - p_door - nf_out : -1, bestF, bestRm);
        fflush(lf);
        if (bestD >= 0) { p = bestD; lag = bestD - p_door - nf_out; } else p = est;
      }
      if (st != 8) nf_out++;
      prev_st = st;
      int in = p < nt ? ti[p] : 0; p++;
      fwrite(&in, 2, 1, of);
      step(in);
      if (tf) { static const int A[8]={0x998,0x79b,0xa1c,0xaf6,0xafa,0x5e5,0x9c4,0x9c2}; for(int q=0;q<8;q++) fwrite(g_ram+A[q],1,2,tf); fwrite(&p,4,1,tf); }
      if (p >= nt) break;
    }
    fclose(lf); fclose(of); if (tf) fclose(tf);
    return 0;
  }
  if (getenv("HL_SYNC")) {   /* entrada anclada: por cuadro del juego (sin lag) del SNES: entrada, estado, sala, cinemática, rng, cuadro */
    FILE *sf = fopen(getenv("HL_SYNC"), "rb"); fseek(sf, 0, SEEK_END); int W = getenv("HL_SYNCW") ? atoi(getenv("HL_SYNCW")) : 9;
    long ns = ftell(sf) / (2 * W); fseek(sf, 0, SEEK_SET);
    uint16_t *sd = malloc(ns * 2 * W); fread(sd, 2 * W, ns, sf); fclose(sf);
    FILE *lf = getenv("HL_SYNCLOG") ? fopen(getenv("HL_SYNCLOG"), "w") : 0; if (lf) setvbuf(lf, 0, _IOLBF, 0);
    FILE *of = getenv("HL_OUT") ? fopen(getenv("HL_OUT"), "wb") : 0;
    FILE *tf = getenv("HL_TRACE") ? fopen(getenv("HL_TRACE"), "wb") : 0;
    int rngfix = getenv("HL_RNGFIX") != 0;
    long p = 0; int pst = -1, prm = -1, pcf = -1;
#define KEYEQ(i, a, b, c) (sd[(i)*W+1] == (a) && sd[(i)*W+2] == (b) && sd[(i)*W+3] == (c))
    while (p < ns && frame < to) {
      int st = w16(0x998), rm = w16(0x79B), cf = st == 8 ? 0 : w16(0x1F51);
      int keych = st != pst || rm != prm || cf != pcf;
      if (keych) {
        long best = -1;
        if (!KEYEQ(p, st, rm, cf) || (p > 0 && KEYEQ(p - 1, st, rm, cf)))
          for (long i = (p > 60 ? p - 60 : 1); i < ns && i < p + 4000; i++)
            if (KEYEQ(i, st, rm, cf) && !KEYEQ(i - 1, st, rm, cf)) { best = i; break; }
        if (best >= 0 && best != p) {
          if (lf) fprintf(lf, "%ld st %d sala %04X cf %04X: p %ld -> %ld (snes %u) rng %04X/%04X\n", frame, st, rm, cf, p, best, sd[best*W+5], w16(0x5E5), sd[best*W+4]);
          p = best;
          /* el mando del cuadro anterior del SNES: si hl se saltó registros (la puerta dura distinto), un botón que el
             SNES ya tenía apretado no debe salir como pulsación nueva en el primer cuadro (joypad1_prev $97) */
          { unsigned in0 = sd[(best-1)*W], jp = 0; for (int b = 0; b < 12; b++) if (in0 & (1 << b)) jp |= 1 << (15 - b);
            if (w16(0x97) != jp) { if (lf) fprintf(lf, "%ld mando previo %04X -> %04X\n", frame, w16(0x97), jp);
              g_ram[0x97] = jp; g_ram[0x98] = jp >> 8; } }
        }
        if (st == 8 && pst != 8) {
          uint16_t *e = sd + p*W;
          if (rngfix || w16(0x5E5) != e[4] || g_ram[0x5B5] != (e[6] & 0xFF) || w16(0x5B6) != e[7]) {
            if (lf) fprintf(lf, "%ld sala %04X: rng %04X/%04X fc %02X/%02X %04X/%04X %04X/%04X%s\n", frame, rm, w16(0x5E5), e[4],
                            g_ram[0x5B5], e[6] & 0xFF, w16(0x5B6), e[7], w16(0x5B8), e[8], rngfix ? " (corregido)" : "");
            if (rngfix) { /* la foto del SNES es de la línea 0: el RNG y los contadores ya van un cuadro adelantados */
                          unsigned r0 = e[4];
                          for (unsigned v = 0; v < 0x10000; v++) { unsigned lo = (v & 0xFF) * 5, hi = ((v >> 8) * 5) & 0xFF, c = (lo >> 8) + hi + 1;
                            if ((((c >> 8) + ((lo & 0xFF) | (c & 0xFF) << 8) + 17) & 0xFFFF) == e[4]) { r0 = v; break; } }
                          uint16_t f6 = e[7], f8 = e[8];   /* (los contadores suben en el NMI: ya están bien) */
                          g_ram[0x5E5] = r0; g_ram[0x5E6] = r0 >> 8; g_ram[0x5B5] = e[6]; g_ram[0x5B6] = f6; g_ram[0x5B7] = f6 >> 8;
                          g_ram[0x5B8] = f8; g_ram[0x5B9] = f8 >> 8;
                          if (W >= 12) { g_ram[0xE44] = e[11]; g_ram[0xE45] = e[11] >> 8; } }   /* random_enemy_counter (las puertas duran distinto: el sonido) */
          }
        }
        /* HL_DOORRNG: al cambiar de sala en la puerta, el RNG del SNES (la carga de la sala inicia los enemigos con él) */
        if (W >= 11 && st == 11 && rm != prm && prm >= 0 && getenv("HL_DOORRNG") && KEYEQ(p, st, rm, cf)) {
          if (lf) fprintf(lf, "%ld puerta %04X: rng %04X -> %04X\n", frame, rm, w16(0x5E5), sd[p*W+9]);
          g_ram[0x5E5] = sd[p*W+9]; g_ram[0x5E6] = sd[p*W+9] >> 8; }
        pst = st; prm = rm; pcf = cf;
      }
      /* HL_SYNCW=11: en el juego (estado 8 antes y ahora), el registro del cuadro del SNES que empieza con el RNG
         de hl y lo cambia (NextRandom corre una vez por vuelta del juego): las cajas de mensaje y otras esperas duran
         distinto en hl */
      /* después de una caja de mensaje: el SNES corre una vez más los objetos HDMA (la lava cambia de orden los bytes
         del RNG en cada uno): al primer registro que cambia el RNG, con el RNG que da su valor en hl */
      if (W >= 11 && st == 8 && !keych && p > 0 && sd[p*W+4] != 0xB0C5 && sd[(p-1)*W+4] == 0xB0C5) {
        #define NR(r) ({ unsigned _r = (r), lo = (_r & 0xFF) * 5, hi = ((_r >> 8) * 5) & 0xFF, c = (lo >> 8) + hi + 1; ((c >> 8) + ((lo & 0xFF) | (c & 0xFF) << 8) + 17) & 0xFFFF; })
        #define SW(r) ((((r) >> 8) | ((r) << 8)) & 0xFFFF)
        /* (la foto de un cuadro con lag puede ser de la mitad del cuadro: solo cuenta un cambio que sea NextRandom) */
        #define REALCH(i) (sd[(i)*W+9] != sd[(i)*W+10] && (sd[(i)*W+10] == NR(sd[(i)*W+9]) || sd[(i)*W+10] == NR(SW(sd[(i)*W+9]))))
        long q = p;
        while (q < ns && q < p + 60 && !(REALCH(q) && sd[q*W+1] == 8)) q++;
        /* (en 9F64, tras la caja del objeto, el RNG avanza dos veces por cuadro durante ~20 cuadros: solo si es en seguida) */
        for (long q2 = p; q2 <= p + 1 && q2 < q && q2 < ns; q2++)
          if (sd[q2*W+1] == 8 && sd[q2*W+9] != sd[q2*W+10] && sd[q2*W+10] == NR(NR(sd[q2*W+9]))) { q = q2; break; }
        long j = p - 1; while (j > 0 && sd[j*W+4] == 0xB0C5) j--;
        while (j > 0 && !(REALCH(j) && sd[j*W+4] != 0xB0C5)) j--;
        int swp = sd[j*W+10] == NR(SW(sd[j*W+9])) && sd[j*W+10] != NR(sd[j*W+9]);
        /* (si el propio registro q muestra el cambio de bytes de la lava, manda q: la lava no lo hace en todos los cuadros) */
        int dbl = q < ns && sd[q*W+10] != NR(sd[q*W+9]) && sd[q*W+10] == NR(NR(sd[q*W+9])); if (dbl) swp = 0;
        if (q < ns && q < p + 60 && !dbl && sd[q*W+10] != NR(sd[q*W+9])) swp = 1;
        if (q < ns && q < p + 60) {
          unsigned want = sd[q*W+10], x = 0;
          for (unsigned v = 0; v < 0x10000; v++) if ((swp ? NR(SW(v)) : dbl ? NR(NR(v)) : NR(v)) == want) { x = v; break; }
          if (lf) fprintf(lf, "%ld tras la caja: p %ld -> %ld, rng %04X -> %04X%s\n", frame, p, q, w16(0x5E5), x, swp ? " (lava)" : dbl ? " (doble)" : "");
          p = q; g_ram[0x5E5] = x; g_ram[0x5E6] = x >> 8;
        }
      } else
      if (W >= 11 && st == 8 && !keych && sd[p*W+4] != 0xB0C5) {
        uint16_t r = w16(0x5E5);
        if (!(sd[p*W+9] == r && sd[p*W+10] != r)) {
          for (long i = p; i < ns && i < p + 800; i++)
            if (sd[i*W+9] == r && sd[i*W+10] != r && sd[i*W+1] == 8 && sd[i*W+2] == rm) {
              if (lf) fprintf(lf, "%ld rng %04X: p %ld -> %ld (snes %u)\n", frame, r, p, i, sd[i*W+5]);
              p = i; break;
            }
        }
      }
      /* HL_DOORRNG: en las puertas (estado 11) el RNG del SNES de ese cuadro (la carga de la sala inicia los enemigos con él) */
      { /* HL_POKELOG: lo que se cambió a mano antes de este cuadro (cuadro dirección valor), para la ROM de prueba */
        static FILE *pl; static uint8_t prev[0x20000]; static int pinit;
        static const int PA[] = {0x5B5, 0x5E5, 0x5B6, 0x5B8, 0xE44, 0x97};
        if (getenv("HL_POKELOG")) {
          if (!pl) pl = fopen(getenv("HL_POKELOG"), "w");
          for (int q = 0; q < 6; q++) { int a = PA[q];
            if (pinit && (g_ram[a] != prev[a] || (a != 0x5B5 && g_ram[a+1] != prev[a+1])))
              fprintf(pl, "%ld %X %X\n", frame, a, a == 0x5B5 ? (g_ram[a] | g_ram[a+1] << 8) : w16(a)); }
          fflush(pl);
        }
        /* puertas: el último cuadro de la puerta del SNES ya corre el juego (estado 11 -> 8 en el mismo cuadro) con la
           entrada de ese cuadro (p. ej. el disparo o el gancho). La puerta de hl dura distinto: se prueba el paso en un
           hijo y, si termina la puerta, este cuadro usa el registro del último cuadro de puerta del SNES */
        if (st == 11 && getenv("HL_DOORLOOK")) {
          int pf[2]; pipe(pf); pid_t c = fork();
          if (!c) { step(sd[p*W]); int r = w16(0x998); write(pf[1], &r, 4); _exit(0); }
          int r = -1; read(pf[0], &r, 4); close(pf[0]); close(pf[1]); waitpid(c, 0, 0);
          if (r == 8) {
            long best = -1;
            for (long i = (p > 60 ? p - 60 : 2); i < ns && i < p + 4000; i++)
              if (KEYEQ(i, 8, rm, 0) && !KEYEQ(i - 1, 8, rm, 0)) { best = i; break; }
            if (best > 1) {
              unsigned in0 = sd[(best-2)*W], jp = 0; for (int b = 0; b < 12; b++) if (in0 & (1 << b)) jp |= 1 << (15 - b);
              if (lf) fprintf(lf, "%ld fin de puerta %04X: p %ld -> %ld, mando previo %04X -> %04X\n", frame, rm, p, best - 1, w16(0x97), jp);
              p = best - 1; g_ram[0x97] = jp; g_ram[0x98] = jp >> 8;
            }
          }
        }
        #define POKESNAP() do { if (getenv("HL_POKELOG")) { memcpy(prev, g_ram, 0x20000); pinit = 1; } } while (0)
      int in = sd[p*W]; p++;
      if (of) fwrite(&in, 2, 1, of);
      step(in); POKESNAP(); }
      if (tf) { static const int A[8]={0x998,0x79b,0xa1c,0xaf6,0xafa,0x5e5,0x9c4,0x9c2}; for(int q=0;q<8;q++) fwrite(g_ram+A[q],1,2,tf); fwrite(&p,4,1,tf); }
      if (getenv("HL_DUMPEVERY") && frame % atol(getenv("HL_DUMPEVERY")) == 0) { char fn[300]; snprintf(fn, sizeof fn, "%s%ld.ram", getenv("HL_DUMPPFX"), frame); FILE *df = fopen(fn, "wb"); fwrite(g_ram, 1, 0x20000, df); fclose(df); }
      if (getenv("HL_DUMPFROM")) { long a = atol(getenv("HL_DUMPFROM")), b = atol(getenv("HL_DUMPTO"));
        if (frame >= a && frame <= b) { char fn[300]; snprintf(fn, sizeof fn, "%s%ld.ram", getenv("HL_DUMPPFX"), frame); FILE *df = fopen(fn, "wb"); fwrite(g_ram, 1, 0x20000, df); fclose(df); } }
    }
    if (lf) fclose(lf); if (of) fclose(of); if (tf) fclose(tf);
    return 0;
  }
  while (fgets(line, sizeof line, g)) {
    int cnt = atoi(line); char *b = strchr(line, ' '); int in = b ? parse(b + 1) : 0;
    for (int i = 0; i < cnt && frame < to; i++) {
      if (getenv("HL_LOGSTATE")) { static int last = -1; if (w16(0x998) != last) { last = w16(0x998); fprintf(stderr, "cuadro %ld: estado %d\n", frame, last); } }
      if (!started && frame >= from && (w16(0x998) != 0x1E || getenv("HL_ANY"))) {
        if (getenv("HL_ITEMS")) {   /* HL_ITEMS=hex: objetos tomados y equipados desde el principio (pruebas: la bola sin su caja de mensaje) */
          unsigned it = strtoul(getenv("HL_ITEMS"), 0, 16);
          g_ram[0x9A2] |= it; g_ram[0x9A3] |= it >> 8; g_ram[0x9A4] |= it; g_ram[0x9A5] |= it >> 8;
        }
        if (getenv("HL_POKE")) {    /* HL_POKE="dir:valor,...": palabras de la RAM al empezar (pruebas: misiles, HUD) */
          char *ps = strdup(getenv("HL_POKE"));
          for (char *t = strtok(ps, ","); t; t = strtok(0, ",")) {
            unsigned ad = strtoul(t, 0, 16), v = strtoul(strchr(t, ':') + 1, 0, 16);
            g_ram[ad] = v; g_ram[ad + 1] = v >> 8;
          }
        }
        started = 1; fwrite(g_ram, 1, 0x20000, out); fwrite(g_snes->ppu->vram, 1, 0x10000, out);
        fprintf(stderr, "inicio en el cuadro %ld (estado %d)\n", frame, w16(0x998));
      }
      if (started && iwarp < nwarp && n >= warp_n[iwarp] && w16(0x998) == 8) {
        if (getenv("HL_WARP_ALIGN")) {   /* la cámara de la sala de antes a un múltiplo de 512: si no, la transición deja
                                            bg1_x_offset (7E:091D) torcido (0xB3B) y el BG1 del SNES sale corrido */
          unsigned lx = (g_ram[0x911] | g_ram[0x912] << 8) & ~0x1FFu, ly = (g_ram[0x915] | g_ram[0x916] << 8) & ~0xFFu;
          g_ram[0x911] = lx; g_ram[0x912] = lx >> 8; g_ram[0x915] = ly; g_ram[0x916] = ly >> 8;
        }
        g_ram[0x78D] = warp_door[iwarp]; g_ram[0x78E] = warp_door[iwarp] >> 8;
        g_ram[0x99C] = 0x7D; g_ram[0x99D] = 0xE1; g_ram[0x998] = 9; g_ram[0x999] = 0;
        g_ram[0x9C2] = g_ram[0x9C4]; g_ram[0x9C3] = g_ram[0x9C5];
        fprintf(stderr, "salto %d en el cuadro grabado %ld: puerta %04X\n", iwarp, n, warp_door[iwarp]);
        iwarp++;
      }
      /* HL_POKE_AT="n:dir:valor,...": una palabra de la RAM antes del cuadro grabado n (pruebas: llevar a un jefe a un
         momento de la pelea, p. ej. Crocomire al puente; check.c hace lo mismo) */
      { static long pa_n[32]; static unsigned pa_a[32], pa_v[32]; static int npa = -1, ipa = 0;
        if (npa < 0) { npa = 0; if (getenv("HL_POKE_AT")) { char *ps = strdup(getenv("HL_POKE_AT"));
          for (char *t = strtok(ps, ","); t && npa < 32; t = strtok(0, ",")) { sscanf(t, "%ld:%x:%x", &pa_n[npa], &pa_a[npa], &pa_v[npa]); npa++; } } }
        while (started && ipa < npa && n >= pa_n[ipa]) {
          g_ram[pa_a[ipa]] = pa_v[ipa]; g_ram[pa_a[ipa] + 1] = pa_v[ipa] >> 8;
          fprintf(stderr, "poke %04X=%04X en el cuadro grabado %ld\n", pa_a[ipa], pa_v[ipa], n);
          ipa++;
        } }
      if (started && isxy < nsxy && n >= sxy_n[isxy] && w16(0x998) == 8) {
        g_ram[0xAF6] = sxy_x[isxy]; g_ram[0xAF7] = sxy_x[isxy] >> 8;
        g_ram[0xAFA] = sxy_y[isxy]; g_ram[0xAFB] = sxy_y[isxy] >> 8;
        if (!getenv("HL_SETXY_SCROLL")) {   /* HL_SETXY_SCROLL: sin tocar la posición anterior: la cámara la sigue */
          g_ram[0xB10] = sxy_x[isxy]; g_ram[0xB11] = sxy_x[isxy] >> 8;
          g_ram[0xB14] = sxy_y[isxy]; g_ram[0xB15] = sxy_y[isxy] >> 8;
        }
        if (getenv("HL_OPENSCROLLS"))   /* pruebas: todas las pantallas de la sala desbloqueadas (scrolls $7E:CD20 = 2, azul) */
          for (int sc = 0; sc < 50; sc++) g_ram[0xCD20 + sc] = 2;
        fprintf(stderr, "Samus a %d,%d en el cuadro grabado %ld\n", sxy_x[isxy], sxy_y[isxy], n);
        isxy++;
      }
      if (started && getenv("HL_GOD") && w16(0x998) == 8) { g_ram[0x9C2] = g_ram[0x9C4]; g_ram[0x9C3] = g_ram[0x9C5]; }   /* HL_GOD: Samus no muere (check.c igual) */
      step(in);
      { static FILE *tf; static int ti=-1; if (ti<0) { ti = getenv("HL_TRACE")!=0; if (ti) tf=fopen(getenv("HL_TRACE"),"wb"); }
        if (ti) { static const int A[8]={0x998,0x79b,0xa1c,0xaf6,0xafa,0x5e5,0x9c4,0x9c2}; for(int q=0;q<8;q++) fwrite(g_ram+A[q],1,2,tf); } }
      if (vram_n && frame == vram_f[vram_i]) {   /* HL_VRAM: VRAM (64 KB) + CGRAM (512 B) del SNES tras ese cuadro */
        FILE *vf = fopen(vram_fn[vram_i], "wb"); fwrite(g_snes->ppu->vram, 1, 0x10000, vf); fwrite(g_snes->ppu->cgram, 1, 512, vf); fwrite(g_snes->ppu->oam, 1, 512, vf); fwrite(g_snes->ppu->highOam, 1, 32, vf); fclose(vf);
        if (vram_i + 1 < vram_n) vram_i++;
      }
      if (getenv("HL_VDUMP")) {   /* HL_VDUMP="desde,hasta,archivo": VRAM+CGRAM+OAM (66592 bytes) de cada cuadro, para
                                     ubicar en qué cuadro se hizo una captura (tools/inputs/find_frames.py) */
        static long vd_a = -1, vd_b; static FILE *vd;
        if (vd_a < 0) { char fn[300]; sscanf(getenv("HL_VDUMP"), "%ld,%ld,%299s", &vd_a, &vd_b, fn); vd = fopen(fn, "wb"); }
        if (frame >= vd_a && frame <= vd_b) { fwrite(g_snes->ppu->vram, 1, 0x10000, vd); fwrite(g_snes->ppu->cgram, 1, 512, vd);
                                              fwrite(g_snes->ppu->oam, 1, 512, vd); fwrite(g_snes->ppu->highOam, 1, 32, vd); }
      }
      if (started) { uint16_t v = in; fwrite(&v, 2, 1, out); fwrite(g_ram, 1, 0x20000, out); n++; }
    }
  }
  fclose(out); fprintf(stderr, "cuadros %ld\n", n);
  return 0;
}
