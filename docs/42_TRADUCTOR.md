# 42 — Traductor del decomp (enemigos de Crateria)

Los enemigos y sus proyectiles no se escriben a mano uno por uno: `tools/port` traduce las funciones del decomp
(`sm/src`, la biblia) al motor nativo de 68000. El resultado es `src/core/port_gen.c` / `port_gen.h` (generados:
no se editan; se cambia el traductor o se escribe la función a mano en otro archivo y deja de generarse).

## Uso

    python3 tools/port/port.py          # lee tools/port/roots.txt, escribe port_gen.c/.h y tools/port/banks.txt
    sh host/build.sh             # mkdata.py saca de la ROM de cada quien los bancos de banks.txt (kBankXXB)

## Piezas

- `cgraph.py`: grafo de llamadas del decomp (también las tablas de punteros a funciones).
- `xlate.py`: las reglas de traducción (estructuras `Enemy_X` -> `EnemyData` y la RAM extra `ERAM`, tablas de la ROM
  -> lecturas `BW_XX/BB_XX` por dirección, macros, listas de instrucciones con punteros -> direcciones de 16 bits,
  tablas que no están en la ROM -> se copian del decomp tal cual).
- `port.py`: cierra el conjunto de funciones desde `roots.txt` (familias `Prefijo_*` o nombres), arma los despachos
  (`port_CallEnemyAi`, `port_CallEnemyInstr`, `port_CallEnemyPreInstr`, `port_CallEprojInit/PreInstr/Instr`,
  `port_call_void`) y declara las funciones escritas a mano que usa lo traducido (con su prototipo nativo).
  Lo de bancos que no se traducen y no está escrito a mano queda vacío y avisa (SIN PORTAR).
- `inc/core/dcompat.h`: LOBYTE/HIBYTE, multiplicaciones y divisiones del SNES, etc. para el 68000.
- `src/core/port_lib.c`: funciones pequeñas de otros bancos (Multiply16x16...).

## Detalles que importan

- Las instrucciones comunes de los enemigos (`EnemyInstr_*`, copiadas al principio de cada banco) leen la lista del
  banco del enemigo: `IW_EN(a)`.
- Bancos guardados como bytes (`kBankXXB`): la palabra se arma con dos lecturas y un `asm` vacío en medio; si no, gcc
  las junta en una lectura de palabra que en el 68000 falla con direcciones impares (Address Error). Los arreglos de
  bytes van alineados a 2.
- Bancos poco usados (81, 82, 86, 8B, 8D) están como bytes y no como palabras: la parte fija de la ROM (4 MB) no
  alcanzaba.

- Argumentos de las instrucciones: `jp[n]` es la palabra n después de la instrucción → `IW_XX(jp + 2n)`, y `jp + n`
  avanza n palabras → `jp + 2n`. Se reemplaza primero `jp + n` y después `jp[n]`; al revés, el `jp + 2n` de `jp[n]` se
  volvía a duplicar (`jp[1]` leía `jp + 4`: Spore Spawn giraba a toda velocidad, docs/50).

## Verificación

`tools/rooms/crall.sh` (ver docs/41): las 34 salas de Crateria con enemigos, grabadas en el SNES con un patrón de
disparos, comparadas cuadro a cuadro con el motor (`check`). Hoy: 0 diferencias en todas, salvo las 3 en que Samus
muere (la secuencia de muerte, estados 19-24, falta portar). Las grabaciones de Ceres siguen en 0.

## Gráficos de los enemigos en la Genesis (claves de dibujo)

Cada sala lleva ya convertidos los spritemaps que sus enemigos pueden dibujar (`mkzobj.py`, dentro de `mkzebes.py`).
La lista sale de `res/snes_ref/zdraw.log`, que junta:

- `zcover` (fuzz en el PC con `MM_DRAWLOG`): entra a cada sala y juega con un mando al azar, Samus sin morir;
- `mkzkeys.py` (recorrido estático de las listas de instrucciones): todo lo que una lista puede mostrar, también las
  explosiones al morir (`death_anim` del enemigo: listas $86:EFD5; los tipos 3 y 4 crean objetos de sprite con
  `CreateSpriteAtPos`, listas de $B4:BDA8), el humo al recibir un disparo y lo que pueden soltar.
- `merge.py` junta los registros (las claves de destello se quitan si son pocas).
- (2026-12-02) `make_data.sh` corre `mkzkeys.py ... todas` (las 255 salas de Zebes alcanzables por puertas) y
  `mkzebes.py` usa su salida (`res/gen/engine/zkeys.log`) junto con `zdraw.log`: lo que el registro no vio igual tiene
  clave. Si el código de la familia pone `palette_index = 0`, sus proyectiles también salen con g = 0.
- (docs/51) `mkzkeys.py` también agrega los proyectiles que crean los PLMs de la sala (recorre sus listas: `plm_walk`;
  p. ej. los trozos de la estatua del Bomb Torizo, la estación de guardado), sigue tablas de listas
  (`BW_86(0xA7AB + 2 * i)`, `Eproj_InitXYVelRandom`) y las pre-instrucciones puestas por una lista
  (`EprojInstr_SetPreInstr_`). Las familias que ponen `palette_index = 0` en su inicio dan proyectiles con g = 0.
- `port.py` agrega `nt_pal_dirty` después de cada escritura a `palette_buffer` del código traducido (la Genesis solo
  sube los colores marcados).

En la Genesis, `md_missing_ring` (RAM) guarda las últimas claves que no se encontraron: el recorrido de prueba de todas
las salas con enemigos tiene que dejarlo vacío.

(2026-12-02) Lo que el recorrido estático no ve, y cómo se cierra:

- `mkzkeys.py` ahora también toma los spritemaps que el código pone a mano en `spritemap_pointer` (en las funciones de
  la familia y en las de los punteros de IA de la definición del enemigo): al congelarse, `Gripper_Func_4` y
  `JetPowerRipper_Shot` ($A2:E43F/E44B) y `FastMovingSlowSinkingPlatform_Shot` ($A3:A009/A015). Antes el congelado
  de esos enemigos no tenía clave y desaparecían.
- Sigue las tablas `addr_off_XXXXXX` (Fune: `fune_var_A`, $A8:96D7/96DF; la tabla acaba donde empieza la función
  siguiente), salvo `current_instruction = addr_off_XXXXXX;`, que es una lista (YappingMaw_Func_3).
- `Sleep` ($A0:812F) deja la lista dormida en sí misma; el código la despierta con la palabra siguiente (Fune_Func_1:
  `fune_var_A - 4`, $A8:96D3 -> $939F). Se sigue como si la lista continuara. Antes Fune (las caras de la pared de
  Norfair) no tenía ninguna clave.
- El recorrido estático no puede ser completo: hay listas que el código elige con cuentas (el caracol de Maridia,
  Shaktool, los piratas de pared...). Para eso, `zcover` por todas las salas y `zmiss.py`:

      . work/inputs/env.sh; S=/tmp/zc; mkdir -p $S
      MM_DRAWLOG=$S/draw.log host/zcover $REF sm/sm.smc 10740 "$(awk '{print $2}' work/salas.txt | paste -sd,)" 1500 7
      python3 tools/conv/zmiss.py $S/draw.log                 # lo dibujado sin clave (tiene que salir 0)
      python3 tools/conv/zmiss.py $S/draw.log --lineas >> res/snes_ref/zdraw.log

  Con la semilla 7 salieron 53 claves (piratas de pared B2 en B3A5/B4AD, el caracol A3 en D5A7, Shaktool, proyectiles);
  se agregaron a `zdraw.log`. Más semillas o más cuadros por sala encuentran lo que solo sale jugando distinto.
- Los estados de sala que piden objetos o eventos (Zebes despierto: morph y misiles, `RoomDefStateSelect` $8F:E652) no
  salen desde el estado de la grabación: `ZC_POKE="dir:valor,..."` (zcover.c) pone palabras de la RAM al empezar.
  Con `ZC_POKE=9A2:4,9A4:4,9C6:5,9C8:5` por todas las salas salieron 39 claves de los piratas de pared de 975C (con
  el cuerpo incompleto en la Genesis), y con `D820:1` las de la huida en Tourian (DE7A/DEDE).

## Los bloques que dibujan los PLMs (mkzebes.py, plmaudit.py)

Cada sala de la Genesis tiene solo los bloques que se convirtieron para ella. Un PLM que escribe un bloque que la sala
no tiene, en la Genesis no se ve (la planta de A2F7). mkzebes.py junta por estado: el mapa (capas 1 y 2), la lista de
PLMs de la sala, las puertas que se cierran, las reacciones de los bloques ($94), el aire especial ($94:9B06), los
rayos X y **los PLMs que crea el código**: `plmaudit.code_plms()`, desde el decomp:

- busca cada llamada que crea un PLM (`SpawnHardcodedPlm`, `SpawnPLM`/`SpawnEnemyPLM` con una constante o con las
  cabeceras que nombra la función);
- sube por el grafo de llamadas hasta una raíz de una sala: el código de inicio y de la sala del estado ($8F, +24/+18),
  el código de las puertas que llevan a la sala ($83, +10), el efecto del estado ($83 por +6, tipo en +9:
  `kFxTypeFuncPtrs` $89:AB82, la estatua de Tourian) o las funciones de un enemigo de la población (y su familia);
- no sube al motor común ($80-$94 y $A0) desde otro banco: lo llama todo, y el PLM saldría en todas las salas;
- quedan a mano en `BOSS_CODE_PLMS` los que no ve: B763/B767 del Shitroid que suelta Mother Brain (no es de la
  población de DD58).

Encontró lo que faltaba: el techo que rompe Kraid al crecer y al morir (A59F, B7A3-B7BF: 180-182), la pared de
Crocomire (A98D, B74B: 10B), el paso que abre la estatua chozo (B1E5 y D8C5, D6FC) y el elevatubo (D408, B8F9: 180).

Comprobación, estática y en ejecución (`MM_DRAWLOG` anota cada bloque que escribe un PLM: `plmblock`; las puertas que la
ROM pone fuera de la sala, 9C5E y D72A, no cuentan):

    . work/inputs/env.sh; S=/tmp/zb; rm -rf $S; cp -r res/gen/engine $S
    MM_BLOCKS_ONLY=1 python3 tools/conv/mkzebes.py sm/sm.smc $S          # solo zblocks.log (bloques por estado)
    MM_DRAWLOG=$S/draw.log host/zcover $REF sm/sm.smc 10740 "$(awk '{print $2}' work/salas.txt | paste -sd,)" 1500 7
    python3 tools/conv/plmaudit.py sm/sm.smc $S/zblocks.log $S/draw.log  # las dos listas de faltas tienen que dar 0

Con las semillas 7 y 11 (5310 escrituras de PLM) y el recorrido estático: 0 faltas.
