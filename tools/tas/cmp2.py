# cmp2.py traza_hl: hl (998,79b,a1c,af6,afa,5e5,9c4,9c2,p) contra la foto NMI del SNES del cuadro k-1 (k: registro p-1)
import struct,sys
d=open(sys.argv[1],'rb').read();H=[struct.unpack('<8Hi',d[i:i+20]) for i in range(0,len(d)-19,20)]
d=open('../s9xb/nfull.bin','rb').read();N=[struct.unpack('<7HIH',d[i:i+20]) for i in range(0,len(d)-19,20)]
W=int(sys.argv[3]) if len(sys.argv)>3 else 9
d=open((sys.argv[2] if len(sys.argv)>2 else '../s9xb/s3.bin'),'rb').read();S=[struct.unpack('<%dH'%W,d[i:i+2*W]) for i in range(0,len(d)-2*W+1,2*W)]
pr=None; bad=0; firstbad=None
for f in range(len(H)):
  h=H[f]; p=h[8]
  if p-1>=len(S): break
  kk=S[p-1][5]
  while kk < p-1: kk+=65536
  s=kk
  if s>=len(N): break
  r=N[s]
  if (h[1])!=pr:
    print(f,'hl','%X'%h[0],'%04X'%h[1],h[3],h[4],'| snes',s,'%X'%r[0],'%04X'%r[1],r[3],r[4]); pr=h[1]
  if h[0]==8 and r[0]==8 and (h[1],h[3],h[4],h[5])!=(r[1],r[3],r[4],r[5]):
    bad+=1
    if firstbad is None or f>firstbad+600:
      print('  DIF',f,'hl',h[3],h[4],'rng %04X'%h[5],'snes',s,r[3],r[4],'rng %04X'%r[5]); firstbad=f
