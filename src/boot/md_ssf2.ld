/* MegaMetroid: md.ld de SGDK (2.12) con las páginas del mapeador SSF2 (docs/29, docs/36).
   Las variables del juego (todo lo que no es de SGDK ni de las pantallas de antes del juego) van juntas en la RAM,
   entre _game_data_start/_end y _game_bss_start/_end: para volver a empezar una partida se ponen como al
   encender (md_main.c) sin reiniciar la consola. */
OUTPUT_ARCH(m68k)
SEARCH_DIR(.)
/*GROUP(-lbcc -lc -lgcc)*/
__DYNAMIC  =  0;

/*
 * Setup the memory map of the SEGA Genesis.
 * stack grows down from high memory.
 *
 * The memory map look like this:
 * +--------------------+ <- low memory
 * | .text              |
 * |        _etext      |
 * |        ctor list   | the ctor and dtor lists are for
 * |        dtor list   | C++ support
 * +--------------------+
 * .                    .
 * .                    .
 * .                    .
 * +--------------------+ <- 0xE0FF0000
 * | .data              | initialized data goes here
 * |        _data       |
 * |        _edata      |
 * +--------------------+
 * | .bss               |
 * |        _bstart     | start of bss, cleared by crt0
 * |        _bend       | start of heap, used by sbrk()
 * +--------------------+
 * .                    .
 * .                    .
 * .                    .
 * |        __stack     | top of stack
 * +--------------------+ <- 0xE1000000
 */
MEMORY
{
	rom (rx) : ORIGIN = 0x00000000, LENGTH = 0xE0000000
	ram : ORIGIN = 0xE0FF0000, LENGTH = 0x00010000
}

/*
 * allocate the stack to be at the top of memory, since the stack
 * grows down
 */

PROVIDE (__stack = 0xE1000000);


SECTIONS
{
  .text 0x00000000:
  {
    KEEP(*(.text.keepboot)) *(EXCLUDE_FILE(*pause.o *md_pause_data.o *front_menu.o) .text.* EXCLUDE_FILE(*pause.o *md_pause_data.o *front_menu.o) .text)
    . = ALIGN(0x4);
     __CTOR_LIST__ = .;
    LONG((__CTOR_END__ - __CTOR_LIST__) / 4 - 2)
    *(.ctors)
    LONG(0)
    __CTOR_END__ = .;
    __DTOR_LIST__ = .;
    LONG((__DTOR_END__ - __DTOR_LIST__) / 4 - 2)
    *(.dtors)
     LONG(0)
    __DTOR_END__ = .;

    *(EXCLUDE_FILE(*pause.o *md_pause_data.o) .rodata EXCLUDE_FILE(*pause.o *md_pause_data.o) .rodata.*)
    *(.gcc_except_table .gcc_except_table.*)

    . = ALIGN(0x4);
    __INIT_SECTION__ = . ;
    *(.init)
    SHORT (0x4E75)	/* rts */

    __FINI_SECTION__ = . ;
    *(.fini)
    SHORT (0x4E75)	/* rts */

    _etext = .;
    *(.lit)

    *(.rodata_bin)
    *(.rodata_binf)
    /* MegaMetroid: datos que solo usa el título, al final. Todo lo de antes queda por debajo de
       0x380000, así la ventana 7 del mapeador SSF2 se puede cambiar de página fuera del título. */
    /* MegaMetroid: lo que se agregó después de aprobar la regresión de imagen (docs/41) al final de lo común, para no
       correr las direcciones de lo demás (los tiempos de la intro y de Ceres dependen de dónde caen los datos que se
       copian por DMA): la pausa (docs/53) */
    . = ALIGN(0x4);
    *pause.o(.text .text.* .rodata .rodata.*)
    *md_pause_data.o(.text .text.* .rodata .rodata.*)
    *(.late_text .late_text.*)
    *(.late_rodata .late_rodata.*)
    . = ALIGN(0x4);
    __mm_common_end = .;
  } > rom
  /* MegaMetroid: lo común (código y datos que se leen siempre) debajo de 0x300000: la ventana 6 (0x300000-0x37FFFF)
     muestra la página de sonido del conjunto de música cargado (docs/55, docs/48) */
  ASSERT(__mm_common_end <= 0x300000, "MegaMetroid: codigo o datos comunes por encima de 0x300000 (ventana 6 del SSF2: sonido)")
  _stext = SIZEOF (.text);

  .data 0xE0FF0000 :
  AT ( ADDR (.text) + SIZEOF (.text) )
  {
    *(.got.plt) *(.got)
    *(.shdata)
    _game_data_start = .;
    *(EXCLUDE_FILE (*libmd.a:* *libgcc.a:* *front_*.o) .data EXCLUDE_FILE (*libmd.a:* *libgcc.a:* *front_*.o) .data.*)
    . = ALIGN(2);
    _game_data_end = .;
    *(.data .data.*)
    *(.ramprog .ramprog.*)
    _edata = .;
  } > ram
  _sdata = SIZEOF (.data);
  _game_data_rom = LOADADDR (.data) + (_game_data_start - ADDR (.data));   /* copia en la ROM (md_main.c) */

  ASSERT(ADDR (.text) + SIZEOF (.text) + SIZEOF (.data) <= 0x300000, "MegaMetroid: la copia de las variables pasa de 0x300000")

  /* Página 7 (0x380000-0x3FFFFF, la de siempre de la ventana 7): lo que se lee con la ventana 7 en 7, fuera del juego
     en Zebes: las salas de Ceres (niveles, tiles y planos; docs/48) */
  .page7 0x380000 : AT (0x380000) { KEEP(*(.bank7)) KEEP(*(.rodata_page7)) }
  ASSERT(SIZEOF (.page7) <= 0x80000, "MegaMetroid: la pagina 7 pasa de 512 KB")

  /* Páginas de sonido (docs/55): se ven en la ventana 6 (0x300000-0x37FFFF) después de escribir el número de página en
     $A130FD (md_snd.c, music_upload). La 6 es la de siempre de esa ventana. */
  .snd6 0x300000 : AT (0x300000) { KEEP(*(.snd_page6)) }
  ASSERT(SIZEOF (.snd6) <= 0x80000, "MegaMetroid: la pagina de sonido 6 pasa de 512 KB")

  /* Páginas del mapeador SSF2 más allá de los 4 MB: se ven en la ventana 7 (0x380000-0x3FFFFF)
     después de escribir el número de página en $A130FF (mm_ssf2.h). */
  /* (en cada página los datos de la intro van primero: la nave lee sus cuadros como 0x380000 + el desplazamiento que
     calculó mkintro.py, md_intro.c ship_rec; con un bloque de las cinemáticas delante en la 20 salía basura) */
  .bank8 0x380000 : AT (0x400000) { KEEP(*md_intro_data.o(.bank8)) KEEP(*(.bank8)) }
  ASSERT(SIZEOF (.bank8) <= 0x80000, "MegaMetroid: la pagina 8 pasa de 512 KB")
  .bank9 0x380000 : AT (0x480000) { KEEP(*md_intro_data.o(.bank9)) KEEP(*(.bank9)) }
  ASSERT(SIZEOF (.bank9) <= 0x80000, "MegaMetroid: la pagina 9 pasa de 512 KB")
  .bank10 0x380000 : AT (0x500000) { KEEP(*md_intro_data.o(.bank10)) KEEP(*(.bank10)) }
  ASSERT(SIZEOF (.bank10) <= 0x80000, "MegaMetroid: la pagina 10 pasa de 512 KB")
  .bank11 0x380000 : AT (0x580000) { KEEP(*md_intro_data.o(.bank11)) KEEP(*(.bank11)) }
  ASSERT(SIZEOF (.bank11) <= 0x80000, "MegaMetroid: la pagina 11 pasa de 512 KB")
  .bank12 0x380000 : AT (0x600000) { KEEP(*md_intro_data.o(.bank12)) KEEP(*(.bank12)) }
  ASSERT(SIZEOF (.bank12) <= 0x80000, "MegaMetroid: la pagina 12 pasa de 512 KB")
  .bank13 0x380000 : AT (0x680000) { KEEP(*md_intro_data.o(.bank13)) KEEP(*(.bank13)) }
  ASSERT(SIZEOF (.bank13) <= 0x80000, "MegaMetroid: la pagina 13 pasa de 512 KB")
  .bank14 0x380000 : AT (0x700000) { KEEP(*md_intro_data.o(.bank14)) KEEP(*(.bank14)) }
  ASSERT(SIZEOF (.bank14) <= 0x80000, "MegaMetroid: la pagina 14 pasa de 512 KB")
  .bank15 0x380000 : AT (0x780000) { KEEP(*md_intro_data.o(.bank15)) KEEP(*(.bank15)) }
  ASSERT(SIZEOF (.bank15) <= 0x80000, "MegaMetroid: la pagina 15 pasa de 512 KB")
  .bank16 0x380000 : AT (0x800000) { KEEP(*md_intro_data.o(.bank16)) KEEP(*(.bank16)) }
  ASSERT(SIZEOF (.bank16) <= 0x80000, "MegaMetroid: la pagina 16 pasa de 512 KB")
  .bank17 0x380000 : AT (0x880000) { KEEP(*md_intro_data.o(.bank17)) KEEP(*(.bank17)) }
  ASSERT(SIZEOF (.bank17) <= 0x80000, "MegaMetroid: la pagina 17 pasa de 512 KB")
  .bank18 0x380000 : AT (0x900000) { KEEP(*md_intro_data.o(.bank18)) KEEP(*(.bank18)) }
  ASSERT(SIZEOF (.bank18) <= 0x80000, "MegaMetroid: la pagina 18 pasa de 512 KB")
  .bank19 0x380000 : AT (0x980000) { KEEP(*md_intro_data.o(.bank19)) KEEP(*(.bank19)) }
  ASSERT(SIZEOF (.bank19) <= 0x80000, "MegaMetroid: la pagina 19 pasa de 512 KB")
  .bank20 0x380000 : AT (0xA00000) { KEEP(*md_intro_data.o(.bank20)) KEEP(*(.bank20)) }
  ASSERT(SIZEOF (.bank20) <= 0x80000, "MegaMetroid: la pagina 20 pasa de 512 KB")
  .bank21 0x380000 : AT (0xA80000) { KEEP(*md_intro_data.o(.bank21)) KEEP(*(.bank21)) }
  ASSERT(SIZEOF (.bank21) <= 0x80000, "MegaMetroid: la pagina 21 pasa de 512 KB")
  /* el título (src/front/title.c) va al final de la página 22: se ve con la ventana 7 en MD_TITLE_PAGE (md.h) */
  .bank22 0x380000 : AT (0xB00000) { KEEP(*md_intro_data.o(.bank22)) KEEP(*(.bank22)) . = ALIGN(0x4); __mm_title_start = .; KEEP(*(.rodata_title)) __mm_title_end = .; }
  ASSERT(SIZEOF (.bank22) <= 0x80000, "MegaMetroid: la pagina 22 pasa de 512 KB")
  .bank23 0x380000 : AT (0xB80000) { KEEP(*md_intro_data.o(.bank23)) KEEP(*(.bank23)) *front_menu.o(.text .text.*) }   /* (el menú: md_main.c la pone) */
  ASSERT(SIZEOF (.bank23) <= 0x80000, "MegaMetroid: la pagina 23 pasa de 512 KB")
  /* 24 y 25: Zebes (los objetos de los enemigos de todas las áreas); el sonido va en la 6 y de la 26 a la 31 */
  .bank24 0x380000 : AT (0xC00000) { KEEP(*md_intro_data.o(.bank24)) KEEP(*(.bank24)) }
  ASSERT(SIZEOF (.bank24) <= 0x80000, "MegaMetroid: la pagina 24 pasa de 512 KB")
  .bank25 0x380000 : AT (0xC80000) { KEEP(*md_intro_data.o(.bank25)) KEEP(*(.bank25)) }
  ASSERT(SIZEOF (.bank25) <= 0x80000, "MegaMetroid: la pagina 25 pasa de 512 KB")
  /* sonido también en las páginas que Zebes deja libres (mkzebes.py: pages_free.txt; mksnd.py las usa antes que la 26):
     una página con Zebes y con sonido a la vez da superposición de secciones (el enlazador avisa) */
  .snd8 0x300000 : AT (0x400000) { KEEP(*(.snd_page8)) }
  ASSERT(SIZEOF (.snd8) <= 0x80000, "MegaMetroid: la pagina de sonido 8 pasa de 512 KB")
  .snd9 0x300000 : AT (0x480000) { KEEP(*(.snd_page9)) }
  ASSERT(SIZEOF (.snd9) <= 0x80000, "MegaMetroid: la pagina de sonido 9 pasa de 512 KB")
  .snd10 0x300000 : AT (0x500000) { KEEP(*(.snd_page10)) }
  ASSERT(SIZEOF (.snd10) <= 0x80000, "MegaMetroid: la pagina de sonido 10 pasa de 512 KB")
  .snd11 0x300000 : AT (0x580000) { KEEP(*(.snd_page11)) }
  ASSERT(SIZEOF (.snd11) <= 0x80000, "MegaMetroid: la pagina de sonido 11 pasa de 512 KB")
  .snd12 0x300000 : AT (0x600000) { KEEP(*(.snd_page12)) }
  ASSERT(SIZEOF (.snd12) <= 0x80000, "MegaMetroid: la pagina de sonido 12 pasa de 512 KB")
  .snd13 0x300000 : AT (0x680000) { KEEP(*(.snd_page13)) }
  ASSERT(SIZEOF (.snd13) <= 0x80000, "MegaMetroid: la pagina de sonido 13 pasa de 512 KB")
  .snd14 0x300000 : AT (0x700000) { KEEP(*(.snd_page14)) }
  ASSERT(SIZEOF (.snd14) <= 0x80000, "MegaMetroid: la pagina de sonido 14 pasa de 512 KB")
  .snd15 0x300000 : AT (0x780000) { KEEP(*(.snd_page15)) }
  ASSERT(SIZEOF (.snd15) <= 0x80000, "MegaMetroid: la pagina de sonido 15 pasa de 512 KB")
  .snd16 0x300000 : AT (0x800000) { KEEP(*(.snd_page16)) }
  ASSERT(SIZEOF (.snd16) <= 0x80000, "MegaMetroid: la pagina de sonido 16 pasa de 512 KB")
  .snd17 0x300000 : AT (0x880000) { KEEP(*(.snd_page17)) }
  ASSERT(SIZEOF (.snd17) <= 0x80000, "MegaMetroid: la pagina de sonido 17 pasa de 512 KB")
  .snd18 0x300000 : AT (0x900000) { KEEP(*(.snd_page18)) }
  ASSERT(SIZEOF (.snd18) <= 0x80000, "MegaMetroid: la pagina de sonido 18 pasa de 512 KB")
  .snd19 0x300000 : AT (0x980000) { KEEP(*(.snd_page19)) }
  ASSERT(SIZEOF (.snd19) <= 0x80000, "MegaMetroid: la pagina de sonido 19 pasa de 512 KB")
  .snd20 0x300000 : AT (0xA00000) { KEEP(*(.snd_page20)) }
  ASSERT(SIZEOF (.snd20) <= 0x80000, "MegaMetroid: la pagina de sonido 20 pasa de 512 KB")
  .snd21 0x300000 : AT (0xA80000) { KEEP(*(.snd_page21)) }
  ASSERT(SIZEOF (.snd21) <= 0x80000, "MegaMetroid: la pagina de sonido 21 pasa de 512 KB")
  .snd22 0x300000 : AT (0xB00000) { KEEP(*(.snd_page22)) }
  ASSERT(SIZEOF (.snd22) <= 0x80000, "MegaMetroid: la pagina de sonido 22 pasa de 512 KB")
  .snd23 0x300000 : AT (0xB80000) { KEEP(*(.snd_page23)) }
  ASSERT(SIZEOF (.snd23) <= 0x80000, "MegaMetroid: la pagina de sonido 23 pasa de 512 KB")
  .snd24 0x300000 : AT (0xC00000) { KEEP(*(.snd_page24)) }
  ASSERT(SIZEOF (.snd24) <= 0x80000, "MegaMetroid: la pagina de sonido 24 pasa de 512 KB")
  .snd25 0x300000 : AT (0xC80000) { KEEP(*(.snd_page25)) }
  ASSERT(SIZEOF (.snd25) <= 0x80000, "MegaMetroid: la pagina de sonido 25 pasa de 512 KB")
  .snd26 0x300000 : AT (0xD00000) { KEEP(*(.snd_page26)) }
  ASSERT(SIZEOF (.snd26) <= 0x80000, "MegaMetroid: la pagina de sonido 26 pasa de 512 KB")
  .snd27 0x300000 : AT (0xD80000) { KEEP(*(.snd_page27)) }
  ASSERT(SIZEOF (.snd27) <= 0x80000, "MegaMetroid: la pagina de sonido 27 pasa de 512 KB")
  .snd28 0x300000 : AT (0xE00000) { KEEP(*(.snd_page28)) }
  ASSERT(SIZEOF (.snd28) <= 0x80000, "MegaMetroid: la pagina de sonido 28 pasa de 512 KB")
  .snd29 0x300000 : AT (0xE80000) { KEEP(*(.snd_page29)) }
  ASSERT(SIZEOF (.snd29) <= 0x80000, "MegaMetroid: la pagina de sonido 29 pasa de 512 KB")
  .snd30 0x300000 : AT (0xF00000) { KEEP(*(.snd_page30)) }
  ASSERT(SIZEOF (.snd30) <= 0x80000, "MegaMetroid: la pagina de sonido 30 pasa de 512 KB")
  .snd31 0x300000 : AT (0xF80000) { KEEP(*(.snd_page31)) }
  ASSERT(SIZEOF (.snd31) <= 0x80000, "MegaMetroid: la pagina de sonido 31 pasa de 512 KB (tope: 16 MB)")

  .bss 0xE0FF0000 + SIZEOF (.data) :
  {
    _start = . ;
    *(.shbss)
    . = ALIGN(2);
    _game_bss_start = .;
    *(EXCLUDE_FILE (*libmd.a:* *libgcc.a:* *front_*.o) .bss EXCLUDE_FILE (*libmd.a:* *libgcc.a:* *front_*.o) .bss.* EXCLUDE_FILE (*libmd.a:* *libgcc.a:* *front_*.o) COMMON)
    . = ALIGN(2);
    _game_bss_end = .;
    *(.bss .bss.*)
    *(COMMON)
    _bend = . ;
  } > ram
  /* El montón de SGDK va de _bend a 0xE0FFF600 (MEMORY_HIGH: 0xE1000000 - STACK_SIZE). Medido (docs/60): lo único que
     queda reservado es la cola de DMA (md_main.c la deja en 32 entradas: 514 bytes, al principio del montón); lo
     demás lo pide VDP_init un momento (la fuente por defecto descomprimida: 3082 bytes) al arrancar y al volver al
     título. Con menos que eso la consola no arranca (2026-10-21: se quedaba en VDP_init). */
  ASSERT(_bend + 514 + 3082 + 256 <= 0xE0FFF5FE, "MegaMetroid: falta RAM para SGDK (la cola de DMA y la fuente de VDP_init)")
  /* RAM de la partida (NT_GAMEHI, nt.h): después de la cola de DMA, dentro del montón; md_main.c la reserva con
     MEM_allocAt al empezar cada partida (SGDK no pide nada mientras se juega) y la suelta al volver al título */
  .gamehi ALIGN(_bend + 0x210, 4) (NOLOAD) :
  {
    __gamehi_start = .;
    *(.gamehi .gamehi.*)
    . = ALIGN(4);
    __gamehi_end = .;
  } > ram
  ASSERT(__gamehi_end + 64 <= 0xE0FFF5FE, "MegaMetroid: la RAM de la partida (.gamehi) no entra en el montón de SGDK")

  .stab 0 (NOLOAD) :
  {
    *(.stab)
  }

  .stabstr 0 (NOLOAD) :
  {
    *(.stabstr)
  }

  .eh_frame 0 (NOLOAD) :
  {
    *(.eh_frame)
  }
}
