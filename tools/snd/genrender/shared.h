/* MegaMetroid — lo mínimo de "shared.h" de Genesis Plus GX para compilar solos sus chips de sonido (ym2612.c, ym3438.c,
 * psg.c, blip_buf.c de third_party/gpgx/core/sound) en tools/snd/genrender/genrender.c (docs/55, "Timbres"). */
#ifndef _SHARED_H_
#define _SHARED_H_
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "../../../third_party/gpgx/core/types.h"
#include "../../../third_party/gpgx/core/macros.h"
#include "../../../third_party/gpgx/core/z80/osd_cpu.h"
#ifndef INLINE
#define INLINE static __inline__
#endif
#include "blip_buf.h"
#include "psg.h"
#include "ym2612.h"
#include "ym3438.h"

typedef struct {
  int hq_fm, hq_psg, ym2612, ym3438, psg_preamp, fm_preamp;
  int md_ch_volumes[6], psg_ch_volumes[4];
} gr_config_t;
extern gr_config_t config;

typedef struct { blip_t *blips[4]; } gr_snd_t;
extern gr_snd_t snd;

#define save_param(p, n) do { } while (0)
#define load_param(p, n) do { } while (0)
#endif
