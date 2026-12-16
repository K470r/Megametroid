import struct,sys
tr,sf,W,a,b=sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5])
d=open(tr,'rb').read();H=[struct.unpack('<8Hi',d[i:i+20]) for i in range(0,len(d)-19,20)]
d=open('../s9xb/nfull.bin','rb').read();N=[struct.unpack('<7HIH',d[i:i+20]) for i in range(0,len(d)-19,20)]
d=open(sf,'rb').read();S=[struct.unpack('<%dH'%W,d[i:i+2*W]) for i in range(0,len(d)-2*W+1,2*W)]
for f in range(a,b):
  h=H[f]; p=h[8]; kk=S[p-1][5]
  while kk<p-1: kk+=65536
  r=N[kk]
  print(h[0],r[0],f,kk,'in %03X'%S[p-1][0],'hl pose %d %d,%d rng %04X'%(h[2],h[3],h[4],h[5]),'| snes pose %d %d,%d rng %04X'%(r[2],r[3],r[4],r[5]),'' if (h[2:6]==r[2:6]) else '  <<')
