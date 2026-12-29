import glob,os,sys,re
O=sys.argv[1]
K='runs prims verts vertNs tris trisSeen px pxThrough rects ns1 ns2 lostTris lostPx lostShiftTris lostShiftPx rttPx selfPx lostRects mixed main1 main2 mainPx'.split()
R=[]
for f in glob.glob(O+'/*.txt'):
    v=open(f).read().split()
    if len(v)!=len(K): continue
    d=dict(zip(K,map(float,v))); r=max(1,d['runs'])
    for k in K[1:]: d[k]/=r
    d['n']=os.path.basename(f)[:-4]; 
    vt=d['vertNs']/1e6+d['prims']*2e-4
    d['one']=vt+d['ns1']/1e6; d['hi']=vt+d['mixed']/1e6; d['dual']=d['one']+vt+d['main2']/1e6; d['tile']=5*d['one']
    R.append(d)
# dumps with several frames? ignore
R3=[d for d in R if d['tris']>300]
def pct(k,q,S): s=sorted(d[k] for d in S); return s[int(q*(len(s)-1))]
print(len(R),len(R3))
for k in ('one','hi','dual','tile'):
    print(k,' '.join('p%d %.1f'%(q*100,pct(k,q,R3)) for q in (.1,.25,.5,.75,.9,.95,.99)), 'under16 %d%% under33 %d%%'%(100*sum(d[k]<16.7 for d in R3)/len(R3),100*sum(d[k]<33.3 for d in R3)/len(R3)))
L=[d for d in R3 if d['lostTris']>0]
print('frames with lost tris',len(L),'over 0.5%% of screen px: %d, over 5%%: %d'%(sum(d['lostPx']>650 for d in R3),sum(d['lostPx']>6500 for d in R3)), 'shiftable share of px', sum(d['lostShiftPx'] for d in R3)/max(1,sum(d['lostPx'] for d in R3)),'lost tris median among L',sorted(d['lostTris'] for d in L)[len(L)//2], 'max',max(d['lostTris'] for d in L))
for d in sorted(R3,key=lambda d:d['n']):
    if re.search('God [oO]f War|Need for|Daxter|Medal|Liberty City|God Eater|Gran Tur|Monster Hunter|Crisis',d['n']): print('%-60s one %5.1f hi %5.1f dual %5.1f tris %6d px/scr %5.1f lostTris %d lostPx/scr %.2f shiftTris %d'%(d['n'][:60],d['one'],d['hi'],d['dual'],d['tris'],d['px']/130560,d['lostTris'],d['lostPx']/130560,d['lostShiftTris']))
