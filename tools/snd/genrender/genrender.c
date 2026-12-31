/* MegaMetroid — la Genesis de Genesis Plus GX sin la consola: sus chips de sonido (el YM2612 de MAME o el Nuked, el PSG
 * SN76489 y el remuestreo blip_buf) tocando un VGM de tools/snd/mksnd.py, con la mezcla de core/sound/sound.c y las
 * opciones de retrorun (MAME "discrete", FM 100, PSG 150, sin filtro, alta calidad). Lo usa tools/snd/timbres.py para
 * comparar cada instrumento del SNES con el de la Genesis (docs/55, "Timbres"). Es nuestro; los chips son de
 * third_party/gpgx (se compilan aparte, no se copian).
 *
 *   gr_render(vgm, largo, salida, máximo, núcleo): salida estéreo int16 a 44 100 Hz; devuelve las muestras escritas.
 *   núcleo: 0 MAME (lo de retrorun), 1 Nuked OPN2.
 * Del VGM lee 0x50 (PSG), 0x52/0x53 (YM2612), 0x61/0x62/0x63/0x7n (esperas), 0x66 (fin) y la batería PCM de los
 * estilos: el bloque de datos (0x67) y el flujo 0 al DAC (0x92 velocidad, 0x93 empezar), como el canal PCM 1 del XGM2
 * cuando suena solo (la muestra de 8 bits va tal cual al DAC del YM2612). pcm=0 calla la batería. */
#include "shared.h"

gr_config_t config;
gr_snd_t snd;
int8 audio_hard_disable = 0;

#define MCLK 53693175.0
#define RATE 44100
#define YM2612_CLOCK_RATIO (7 * 6)

static int fm_buffer[1080 * 2 * 24 * 4];
static int fm_last[2];
static int *fm_ptr;
static int fm_cycles_ratio, fm_cycles_start, fm_cycles_count;
static int core;
static ym3438_t ym3438;
static short ym3438_accm[24][2];
static int ym3438_sample[2];
static int ym3438_cycles;

static void YM3438_Update(int *buffer, int length) {
  for (int i = 0; i < length; i++) {
    OPN2_Clock(&ym3438, ym3438_accm[ym3438_cycles]);
    ym3438_cycles = (ym3438_cycles + 1) % 24;
    if (ym3438_cycles == 0) {
      ym3438_sample[0] = ym3438_sample[1] = 0;
      for (int j = 0; j < 24; j++) { ym3438_sample[0] += ym3438_accm[j][0]; ym3438_sample[1] += ym3438_accm[j][1]; }
    }
    *buffer++ = ym3438_sample[0] * 11;
    *buffer++ = ym3438_sample[1] * 11;
  }
}

static void fm_update(int cycles) {
  if (cycles > fm_cycles_count) {
    int samples = (cycles - fm_cycles_count + fm_cycles_ratio - 1) / fm_cycles_ratio;
    if (core) YM3438_Update(fm_ptr, samples); else YM2612Update(fm_ptr, samples);
    fm_ptr += samples * 2;
    fm_cycles_count += samples * fm_cycles_ratio;
  }
}

static void fm_write(int cycles, int a, int v) {
  fm_update(cycles);
  if (core) OPN2_Write(&ym3438, a, v); else YM2612Write(a, v);
}

/* como sound_update: el FM del cuadro al blip (con su preamplificación) y el PSG; devuelve las muestras listas */
static void frame_end(int cycles) {
  psg_end_frame(cycles);
  fm_update(cycles);
  int time = fm_cycles_start, pl = fm_last[0], pr = fm_last[1], *ptr = fm_buffer;
  do {
    int l = (*ptr++ * config.fm_preamp) / 100, r = (*ptr++ * config.fm_preamp) / 100;
    blip_add_delta(snd.blips[0], time, l - pl, r - pr);
    pl = l; pr = r;
    time += fm_cycles_ratio;
  } while (time < cycles);
  fm_ptr = fm_buffer;
  fm_last[0] = pl; fm_last[1] = pr;
  fm_cycles_count = fm_cycles_start = time - cycles;
  blip_end_frame(snd.blips[0], cycles);
}

static const unsigned char *pcm_data;              /* el bloque de datos del VGM (muestras sin signo) */
static unsigned pcm_len, pcm_pos, pcm_end, pcm_rate;
static double pcm_next;                             /* cuándo va la próxima muestra (ciclos del cuadro) */
static int pcm_on, pcm_enabled;

/* las muestras del flujo al DAC hasta el ciclo t del cuadro */
static void pcm_run(double t) {
  if (!pcm_on || !pcm_rate) return;
  double step = MCLK / pcm_rate;
  while (pcm_next < t && pcm_on) {
    if (pcm_pos >= pcm_end) { pcm_on = 0; break; }
    fm_write((int)pcm_next, 0, 0x2A);
    fm_write((int)pcm_next, 1, pcm_data[pcm_pos++]);
    pcm_next += step;
  }
}

int gr_render_pcm(int on) { pcm_enabled = on; return 0; }

int gr_render(const unsigned char *v, int len, short *out, int maxout, int which) {
  static int once;
  pcm_on = 0; pcm_rate = 0; pcm_data = 0; pcm_len = 0;
  core = which;
  config.hq_fm = config.hq_psg = 1;
  config.ym2612 = YM2612_DISCRETE;
  config.psg_preamp = 150;
  config.fm_preamp = 100;
  for (int i = 0; i < 6; i++) config.md_ch_volumes[i] = 100;
  for (int i = 0; i < 4; i++) config.psg_ch_volumes[i] = 100;
  if (!once) { snd.blips[0] = blip_new(RATE / 10); once = 1; }
  blip_clear(snd.blips[0]);
  blip_set_rates(snd.blips[0], MCLK, RATE);
  if (core) {
    memset(&ym3438, 0, sizeof ym3438); memset(ym3438_accm, 0, sizeof ym3438_accm);
    memset(ym3438_sample, 0, sizeof ym3438_sample); ym3438_cycles = 0;
    OPN2_Reset(&ym3438);
    OPN2_SetChipType(ym3438_mode_ym2612);
    fm_cycles_ratio = YM2612_CLOCK_RATIO;
  } else {
    YM2612Init(); YM2612Config(YM2612_DISCRETE); YM2612ResetChip();
    fm_cycles_ratio = YM2612_CLOCK_RATIO * 24;
  }
  psg_init(PSG_INTEGRATED); psg_reset(); psg_config(0, config.psg_preamp, 0xff);
  fm_last[0] = fm_last[1] = 0; fm_ptr = fm_buffer; fm_cycles_start = fm_cycles_count = 0;

  int p = 0x40;
  if (len >= 0x38 && !memcmp(v, "Vgm ", 4)) {
    unsigned off = v[0x34] | v[0x35] << 8 | v[0x36] << 16 | (unsigned)v[0x37] << 24;
    p = off ? 0x34 + off : 0x40;
  }
  double t = 0;                                     /* tiempo del VGM en ciclos del reloj maestro (en el cuadro) */
  int n = 0, wpos = 0;
  const double per = MCLK / 44100.0;
  const int frame = (int)(MCLK / 60.0);
  int spacing = core ? YM2612_CLOCK_RATIO * 32 : 0; /* el Nuked necesita tiempo entre dos escrituras */
  while (p < len && n < maxout) {
    int c = v[p], wait = 0;
    if (c == 0x66) break;
    if (c == 0x50) { psg_write((unsigned)t, v[p + 1]); p += 2; }
    else if (c == 0x52 || c == 0x53) {
      int port = (c - 0x52) * 2;
      fm_write((int)t + wpos, port, v[p + 1]); wpos += spacing;
      fm_write((int)t + wpos, port + 1, v[p + 2]); wpos += spacing;
      p += 3;
    } else if (c == 0x61) { wait = v[p + 1] | v[p + 2] << 8; p += 3; }
    else if (c == 0x62) { wait = 735; p++; }
    else if (c == 0x63) { wait = 882; p++; }
    else if ((c & 0xF0) == 0x70) { wait = (c & 15) + 1; p++; }
    else if (c == 0x67) {
      unsigned sz = v[p + 3] | v[p + 4] << 8 | v[p + 5] << 16 | (unsigned)v[p + 6] << 24;
      if (v[p + 2] == 0x00) { pcm_data = v + p + 7; pcm_len = sz; }
      p += 7 + sz;
    }
    else if (c == 0x90 || c == 0x91) p += 5;
    else if (c == 0x92) { pcm_run(t); pcm_rate = v[p + 2] | v[p + 3] << 8 | v[p + 4] << 16 | (unsigned)v[p + 5] << 24; p += 6; }
    else if (c == 0x93) {
      unsigned at = v[p + 2] | v[p + 3] << 8 | v[p + 4] << 16 | (unsigned)v[p + 5] << 24;
      unsigned ln = v[p + 7] | v[p + 8] << 8 | v[p + 9] << 16 | (unsigned)v[p + 10] << 24;
      p += 11;
      if (pcm_enabled && pcm_data && at < pcm_len) {
        pcm_run(t);
        if (!pcm_on) { fm_write((int)t, 0, 0x2B); fm_write((int)t, 1, 0x80); }   /* (el DAC encendido) */
        pcm_pos = at; pcm_end = at + ln > pcm_len ? pcm_len : at + ln; pcm_on = 1; pcm_next = t;
      }
    }
    else if (c == 0x94) p += 2;
    else if (c == 0x95) p += 5;
    else if (c == 0x4F) p += 2;
    else if (c >= 0x80 && c <= 0x8F) { wait = c & 15; p++; }
    else { fprintf(stderr, "genrender: orden %02X en %d\n", c, p); return -1; }
    if (wait) {
      pcm_run(t + wait * per < frame ? t + wait * per : frame);
      t += wait * per;
      if (wpos > (int)(wait * per)) wpos -= (int)(wait * per); else wpos = 0;
      while (t >= frame) {
        pcm_run(frame);
        frame_end(frame);
        t -= frame;
        pcm_next -= frame;
        pcm_run(t < frame ? t : frame);
        int a = blip_samples_avail(snd.blips[0]);
        if (a > maxout - n) a = maxout - n;
        if (a > 0) n += blip_read_samples(snd.blips[0], out + 2 * n, a);   /* (con 0 lee una de más) */
      }
    }
  }
  if (t > 0 && n < maxout) {
    frame_end((int)t);
    int a = blip_samples_avail(snd.blips[0]);
    if (a > maxout - n) a = maxout - n;
    if (a > 0) n += blip_read_samples(snd.blips[0], out + 2 * n, a);
  }
  return n;
}
