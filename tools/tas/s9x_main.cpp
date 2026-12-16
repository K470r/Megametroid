// driver sin pantalla para snes9x-rr 1.43: reproduce un .smv y traza RAM por cuadro
unsigned char g_nmiram[0x20000];
#include "snes9x.h"
#include "memmap.h"
#include "cpuexec.h"
#include "ppu.h"
#include "apu.h"
#include "soundux.h"
#include "gfx.h"
#include "display.h"
#include "movie.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint16 scrbuf[512*478*2*2];
static uint16 *scr = scrbuf;
static uint8 zbuf[512*478*2*2];
long g_render_next; static long fr; static long shot_at[4096]; static int nshot, ishot; static char shotpfx[512];
int main(int argc, char **argv) {
  // uso: s9x143 rom.smc movie.smv nframes trace.bin addr:len,... [shots_prefix f1,f2,...]
  memset(&Settings, 0, sizeof Settings);
  Settings.SoundSync = FALSE; Settings.InterpolatedSound = TRUE; Settings.SoundEnvelopeHeightReading = TRUE;
  Settings.SoundSkipMethod = 0; Settings.SoundPlaybackRate = 32000; Settings.SixteenBitSound = TRUE; Settings.Stereo = TRUE;
  Settings.DisableSampleCaching = TRUE; Settings.InitFastROMSetting = TRUE;
  Settings.PAL = false; Settings.FrameTimePAL = 20000; Settings.FrameTimeNTSC = 16667; Settings.FrameTime = 16667;
  Settings.CyclesPercentage = 100; Settings.Shutdown = TRUE; Settings.ShutdownMaster = TRUE;
  Settings.NextAPUEnabled = Settings.APUEnabled = TRUE; Settings.H_Max = SNES_CYCLES_PER_SCANLINE;
  Settings.HBlankStart = (256 * Settings.H_Max) / SNES_HCOUNTER_MAX; Settings.SkipFrames = 0;
  Settings.ControllerOption = SNES_JOYPAD; Settings.Transparency = TRUE;
  Settings.SupportHiRes = FALSE; Settings.JoystickEnabled = FALSE; Settings.Mute = TRUE;
  GFX.Pitch = 512 * 2; GFX.RealPitch = GFX.Pitch;
  GFX.Screen = (uint8 *)scrbuf; GFX.SubScreen = (uint8 *)(scrbuf + 512*478*2); GFX.ZBuffer = zbuf; GFX.SubZBuffer = zbuf + 512*478*2;
  GFX.Delta = (GFX.SubScreen - GFX.Screen) >> 1;
  if (!Memory.Init() || !S9xInitAPU()) { fprintf(stderr, "init\n"); return 1; }
  S9xInitSound(7, TRUE, 0);
  S9xSetRenderPixelFormat(RGB565);
  if (!S9xGraphicsInit()) { fprintf(stderr, "gfx\n"); return 1; }
  if (!Memory.LoadROM(argv[1])) { fprintf(stderr, "rom\n"); return 1; }
  FILE *mf = fopen(argv[2], "rb"); uint8 hdr[32]; fread(hdr, 1, 32, mf); fclose(mf);
  int r = S9xMovieOpen(argv[2], TRUE, hdr[0x17], hdr[0x16]);
  fprintf(stderr, "movie open %d sync %02X %02X UpAndDown %d WIP %d\n", r, hdr[0x17], hdr[0x16], Settings.UpAndDown, Settings.UseWIPAPUTiming);
  long n = atol(argv[3]);
  FILE *tf = fopen(argv[4], "wb");
  int ta[64], tl[64], nt = 0; char *s = strdup(argv[5]);
  for (char *t = strtok(s, ","); t; t = strtok(0, ",")) { ta[nt] = strtoul(t, 0, 16); char *c = strchr(t, ':'); tl[nt++] = c ? atoi(c + 1) : 2; }
  if (argc > 7) { strcpy(shotpfx, argv[6]); char *q = strdup(argv[7]); for (char *t = strtok(q, ","); t; t = strtok(0, ",")) shot_at[nshot++] = atol(t); }
  IPPU.RenderThisFrame = FALSE;
  for (fr = 0; fr < n; fr++) {
    g_render_next = (ishot < nshot && fr + 1 == shot_at[ishot]);
    S9xMainLoop();
    for (int i = 0; i < nt; i++) fwrite((getenv("S9X_NMI") ? g_nmiram : Memory.RAM) + ta[i], 1, tl[i], tf);
    { static long *df; static int nd = -1, id = 0; static char *pfx;
      if (nd < 0) { nd = 0; if (getenv("S9X_DUMP")) { pfx = getenv("S9X_DUMPPFX"); df = (long *)malloc(sizeof(long) * 100000);
          FILE *f = fopen(getenv("S9X_DUMP"), "r"); while (fscanf(f, "%ld", &df[nd]) == 1) nd++; fclose(f); } }
      while (id < nd && df[id] < fr) id++;
      if (id < nd && df[id] == fr) { char fn[600]; sprintf(fn, "%s%ld.ram", pfx, fr); FILE *f = fopen(fn, "wb"); fwrite(getenv("S9X_NMI") ? g_nmiram : Memory.RAM, 1, 0x20000, f); fclose(f); id++; } }
    uint32 lc = IPPU.LagCounter; fwrite(&lc, 4, 1, tf);
    uint16 jp = IPPU.Joypads[0]; fwrite(&jp, 2, 1, tf);
  }
  fclose(tf);
  return 0;
}

extern "C" bool8 S9xDeinitUpdate(int w, int h) {
  if (ishot < nshot && fr == shot_at[ishot]) {
    char fn[600]; sprintf(fn, "%s%06ld.ppm", shotpfx, fr); FILE *f = fopen(fn, "wb");
    fprintf(f, "P6\n%d %d\n255\n", w, h);
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) { uint16 p = scr[y * 512 + x];
      fputc(((p >> 11) & 31) << 3, f); fputc(((p >> 5) & 63) << 2, f); fputc((p & 31) << 3, f); }
    fclose(f); ishot++;
  }
  return TRUE;
}
