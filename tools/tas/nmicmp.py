# nmicmp.py hl_dir sn_dir off s0 s1 [noise_s0 noise_s1]: primera diferencia de juego entre la RAM de hl (h{s-off}) y la foto NMI del SNES (s{s})
import sys,os
hd,sd,off,s0,s1=sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5])
ns=[int(x) for x in sys.argv[6:8]] if len(sys.argv)>6 else [10126,10200]
def ld(s):
  p=f'{hd}/h{s-off}.ram'; q=f'{sd}/s{s}.ram'
  if not (os.path.exists(p) and os.path.exists(q)): return None,None
  return open(q,'rb').read(), open(p,'rb').read()
noise=set()
for s in range(ns[0],ns[1]+1):
  a,b=ld(s)
  if a: noise|={i for i in range(0x20000) if a[i]!=b[i]}
ign=set(range(0x186E,0x1890))|{0xB04,0xB05,0xB06,0xB07,0xAC8,0xAC9,0xACA,0xACB,0x7819}
n=0
for s in range(s0,s1+1):
  a,b=ld(s)
  if not a: continue
  d=[i for i in range(0x20000) if a[i]!=b[i] and i not in noise and (0x700<=i<0x1FC0 or i>=0x2000) and i not in ign]
  if d:
    print(s,s-off,len(d),' '.join('%05X:%02X/%02X'%(i,a[i],b[i]) for i in d[:16])); n+=1
    if n>8: break
