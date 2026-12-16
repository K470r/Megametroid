# mksync8.py nfull3.bin out: como mksync7, y además los cuadros de las cajas de mensaje (rachas de 380 cuadros de lag
# en el estado 8) uno por uno, marcados con 0xB0C5 en el campo 4 (hltas no resincroniza por el RNG en ellos)
import struct,sys
d=open(sys.argv[1],'rb').read()
R0=[struct.unpack_from('<4HB6HIH',d,i) for i in range(0,len(d)-26,27)]
R=[r[:9]+r[11:] for r in R0]   # sin 1c1f ni e44: mismo orden que nfull2
E44=[r[10] for r in R0]
def dec(jp): return sum(1<<i for i in range(12) if jp & (1<<(15-i)))
def nr(r):
  lo=(r&0xff)*5; hi=((r>>8)*5)&0xff; c=(lo>>8)+hi+1
  return ((c>>8)+((lo&0xff)|((c&0xff)<<8))+17)&0xffff
n=len(R); box={}
s=1
while s<n-1:
  if R[s+1][9]!=R[s][9]:
    t=s
    while t<n-1 and R[t+1][9]!=R[t][9]: t+=1
    if t-s>=300 and R[s][0]==8: box[s+1]=t   # lag s..t-1, t: la tecla que cierra la caja
    s=t
  s+=1
out=bytearray(); k=0
skip=set()
for s in range(1,n-1):
  if s in box:   # caja del decomp: el cuadro que la abre (con su entrada), 13 (abrir) + 360 (espera) cuadros sin entrada, la tecla, 13 (cerrar)
    t=box[s]; pre=R[s-1]
    m=0
    while R[t+m+1][9]==R[t+m][9]: m+=1   # cuadros sin lag esperando la tecla (leen el mando)
    # espera de la tecla ($85:84A7): el SNES lee el mando crudo cada cuadro hasta que no es cero y cierra en ese cuadro
    kk=[]; j=0
    while True:
      kk.append(dec(R[t+j][10]))
      if R[t+j][10] or j>=m+30: break
      j+=1
    keys=[dec(R[s-1][10])]+[0]*373+kk+[0]*13
    for key in keys:
      out+=struct.pack('<12H',key,8,pre[1],0,0xB0C5,s&0xFFFF,0,0,0,pre[3],pre[3],E44[s-1])
    u=t+m
    while R[u+1][9]!=R[u][9]: u+=1   # lag al cerrar
    skip.update(x for x in range(s,u) if R[x][3]==R[x-1][3]); continue
  if s in skip: continue
  if R[s+1][9]!=R[s][9] and R[s][3]==R[s-1][3]: continue
  pre=R[s-1]
  cf = pre[2] if pre[0]!=8 else 0
  # cuadro del juego largo (racha de lag de 8 o más en el estado 8, p. ej. Mother Brain en DD58): usa el mando leído
  # antes de la racha, no el del último cuadro de lag
  ji=s-1; t0=s-1
  while t0>1 and R[t0+1][9]!=R[t0][9] and R[t0][3]==R[t0-1][3]: t0-=1
  if s-1-t0>=8 and pre[0]==8: ji=t0
  out+=struct.pack('<12H',dec(R[ji][10]),pre[0],pre[1],cf,nr(pre[3]),s&0xFFFF,(pre[4]+1)&0xFF,(pre[5]+1)&0xFFFF,(pre[6]+1)&0xFFFF,pre[3],R[s][3],E44[s-1]); k+=1
open(sys.argv[2],'wb').write(out); print(k, len(box))
