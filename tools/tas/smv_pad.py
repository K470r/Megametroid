# smv_pad.py in.smv out.smv [n]: agrega n cuadros sin entrada al principio de un .smv v1 de un mando (por defecto 1).
# El TAS de Cpadolf sincroniza en snes9x 1.43 sin pantalla con un cuadro de más al principio (tools/tas/README.md).
import struct, sys
d = bytearray(open(sys.argv[1], 'rb').read()); n = int(sys.argv[3]) if len(sys.argv) > 3 else 1
assert d[:4] == b'SMV\x1a' and d[0x14] == 1
off = struct.unpack_from('<I', d, 0x1C)[0]; fr = struct.unpack_from('<I', d, 0x10)[0]
struct.pack_into('<I', d, 0x10, fr + n)
d[off:off] = b'\0\0' * n
open(sys.argv[2], 'wb').write(d)
