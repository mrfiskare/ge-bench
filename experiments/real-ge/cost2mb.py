# cost2mb.py HIDIR: frame time estimate with 2 MB of video memory: drawing (model of sum.py) plus moving pixels at RATE MB/s
import sys,re,os
sys.argv,H=['x','out1'],sys.argv[1]
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open('/home/user/an/sum.py').read())
T={d['n']:d for d in R}
S={}
for f in glob.glob(H+'/*.ppm.txt'):
    S[os.path.basename(f)[:-8]]={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)\b',open(f).read()) if k not in('owner','display')}
def pc(v,q): v=sorted(v); return v[int(q*(len(v)-1))]
for rate in (250,400,800):
    X=[]
    for n,d in T.items():
        if d['tris']<=300 or n not in S: continue
        s=S[n]; r=max(1,d['runs']); present=1.044e6/rate/1e3; back=s['backpx']/r*2*3/rate/1e3; low=s['lowpx']/r*2*4/rate/1e3
        X.append((d['hi']+present+back+low,n,d['hi'],back,low,s['resolves'],d['one']))
    v=[x[0] for x in X]
    print(rate,'MB/s',len(X),'median %.1f p75 %.1f p90 %.1f'%(pc(v,.5),pc(v,.75),pc(v,.9)),'under 16.7: %d%% under 33.3: %d%%'%(100*sum(a<16.7 for a in v)/len(v),100*sum(a<33.3 for a in v)/len(v)),'back+low median %.1f p90 %.1f'%(pc([x[3]+x[4] for x in X],.5),pc([x[3]+x[4] for x in X],.9)))
    if rate==400: K=X
for x in sorted(K,key=lambda x:x[1]):
    if re.search('God [oO]f War|GOW|GoW|Need for|Daxter|Medal|Liberty City|Burnout|Gran Tur|Monster Hunter|Crisis|Persona|Tekken|Wipe',x[1]): print('%-58s total %5.1f = draw %5.1f + show 2.6 + read back %5.1f + small targets %5.1f  (plain %4.1f)'%(x[1][:58],x[0],x[2],x[3],x[4],x[6]))
