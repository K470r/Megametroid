import struct,sys
tr,sf,W,a,b=sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5])
d=open(tr,'rb').read();H=[struct.unpack('<8Hi',d[i:i+20]) for i in range(0,len(d)-19,20)]
d=open('../s9xb/nfull.bin','rb').read();N=[struct.unpack('<7HIH',d[i:i+20]) for i in range(0,len(d)-19,20)]
d=open(sf,'rb').read();S=[struct.unpack('<%dH'%W,d[i:i+2*W]) for i in range(0,len(d)-2*W+1,2*W)]
pe=None
for f in range(a,b):
  h=H[f]; p=h[8]; kk=S[p-1][5]
  while kk<p-1: kk+=65536
  r=N[kk]
  if (h[7],r[6])!=pe: print(f,kk,'hl E %d  snes E %d'%(h[7],r[6]), 'pos %d,%d'%(h[3],h[4])); pe=(h[7],r[6])
