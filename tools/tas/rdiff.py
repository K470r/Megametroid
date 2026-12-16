# rdiff.py s0 s1 off: diferencias de RAM SNES s{s} vs hl h{s-off}, sin las variables REMOVED_ del decomp
import re,sys
s0,s1,off=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3])
rem=set()
for l in open('/home/user/Megametroid/sm/src/variables.h'):
    m=re.match(r'#define REMOVED_\w+ \(\*\((uint8|uint16|uint32)\*\)\(g_ram\+0x([0-9A-Fa-f]+)\)\)',l)
    if m: n={'uint8':1,'uint16':2,'uint32':4}[m.group(1)]; a=int(m.group(2),16); rem|=set(range(a,a+n))
    m=re.match(r'#define REMOVED_\w+ \(\((uint8|uint16)\*\)\(g_ram\+0x([0-9A-Fa-f]+)\)\)',l)
    if m: a=int(m.group(2),16); rem|=set(range(a,a+64))
rem|={0xB04,0xB05,0xB06,0xB07,0xAC8,0xAC9,0xACA,0xACB}|set(range(0x186E,0x1890))
for s in range(s0,s1+1):
  a=open(f's9xb/sn/s{s}.ram','rb').read(); b=open(f'rs/hd/h{s-off}.ram','rb').read()
  d=[i for i in list(range(0x700,0x1F00))+list(range(0x7800,0xA000)) if a[i]!=b[i] and i not in rem]
  print(s, len(d), ' '.join('%04X:%02X/%02X'%(i,a[i],b[i]) for i in d[:30]))
