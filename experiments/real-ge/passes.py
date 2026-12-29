# passes.py PATTERN...: which render passes the PSP's own chip could take over, by how the game uses their pictures
import os,re,subprocess,sys,glob
from concurrent.futures import ThreadPoolExecutor
D='/home/user/hrydgard/ppsspp-framedumps/dumps/'
RX=re.compile(r'HR \d+ (\w+) hi \d fb (\w+)/(\d+)/(\d) z (\w+) vt (\w+) tex (\d) (\w+) (\d+)/(\d+) clear (\w+) blend (\d) .*? sc (\w+) box (-?\d+) (-?\d+) (-?\d+) (-?\d+) uv (-?\d+) (-?\d+) (-?\d+) (-?\d+) at')
BPP=[2,2,2,4]
def frame(f):
    e=dict(os.environ,HRLOG='1',HIRES=f'/tmp/p{os.getpid()}_{abs(hash(f))}.ppm')
    try: r=subprocess.run(['/home/user/ppbuild/PPSSPPHeadless',f,'--graphics=software','--timeout=20'],env=e,capture_output=True,timeout=90)
    except subprocess.TimeoutExpired: return None
    t=r.stderr.decode('latin1')+r.stdout.decode('latin1'); disp=0
    try: disp=int(re.search(r'display=(\w+)',open(e['HIRES']+'.txt').read())[1],16)&0x1fffff
    except Exception: pass
    for x in ('','.txt'):
        try: os.remove(e['HIRES']+x)
        except OSError: pass
    segs=[]
    for m in RX.finditer(t):
        g=m.groups(); fb=int(g[1],16)&0x1ffff0; st=int(g[2]); fm=int(g[3]); sc=int(g[12],16); W=(sc&1023)+1; H=(sc>>10&1023)+1
        if int(g[0],16)>>24!=4: continue
        if not segs or (segs[-1]['fb'],segs[-1]['st'])!=(fb,st): segs.append(dict(fb=fb,st=st,bpp=BPP[fm],n=0,w=0,h=0,uses=[],draws=0))
        s=segs[-1]; s['n']+=1; s['w']=max(s['w'],min(W,st)); s['h']=max(s['h'],H)
        if g[6]=='1' and not int(g[10],16)&1:
            a=int(g[7],16); a&=0x1fffffff
            if 0x04000000<=a<0x04800000 or a<0x200000: s['uses'].append((a&0x1fffff,tuple(map(int,g[13:21])),int(g[5],16)>>23&1))
    # who made the picture that each use reads
    main=[s for s in segs if s['fb']==disp and s['st']>=480]
    for s in segs: s['main']=s['fb']==disp and s['st']>=480; s['sharp']=s['main']; s['read']=False
    for i in range(len(segs)-1,-1,-1):
        s=segs[i]
        for a,b,thr in s['uses']:
            for j in range(i-1,-1,-1):
                p=segs[j]
                if p['fb']<=a<p['fb']+p['st']*p['h']*p['bpp']:
                    p['read']=True
                    if p['main'] or not s['sharp']: break
                    bw,bh,uw,uh=b[2]-b[0],b[3]-b[1],b[6]-b[4],b[7]-b[5]
                    # drawn about as large as it is, over a good part of the picture: must stay sharp
                    s.setdefault('area',{}); key=p['fb']
                    if thr and bw>0 and bh>0 and uw>=.8*bw and uh>=.8*bh and s['w']>=440:
                        s['area'][key]=s['area'].get(key,0)+bw*bh
                        if s['area'][key]>=.4*480*272: p['sharp']=True
                    if not thr and p['w']>=440 and p['h']>=240: p['sharp']=True
                    break
    keep=[s for s in segs if s['sharp']]
    merged=0; last=None
    for s in keep:
        if last!=(s['fb'],s['st']): merged+=1
        last=(s['fb'],s['st'])
    soft=[s for s in segs if not s['sharp']]
    # each time a sharp pass reads a picture of the PSP's chip that a soft pass made anew: one copy
    copies=0; px=0; seen=None
    for i,s in enumerate(segs):
        if not s['sharp']: continue
        got=set()
        for a,b,thr in s['uses']:
            for j in range(i-1,-1,-1):
                p=segs[j]
                if p['fb']<=a<p['fb']+p['st']*p['h']*p['bpp']:
                    if not p['sharp'] and j not in got: got.add(j); copies+=1; px+=p['w']*p['h']*p['bpp']
                    break
    return dict(name=os.path.basename(f)[:-6],disp=disp,segs=segs,before=len(segs),after=merged,soft=len(soft),copies=copies,bytes=px,draws=sum(s['n'] for s in soft),main=len(main))
if __name__=='__main__':
    fs=sorted({f for p in sys.argv[1:] for f in glob.glob(D+p) if f.endswith('.ppdmp')})
    with ThreadPoolExecutor(4) as ex: R=[r for r in ex.map(frame,fs) if r]
    if len(R)<=3:
        for r in R:
            print(r['name'],hex(r['disp']))
            for s in r['segs']: print('  %06x/%d %dx%d draws %d %s reads %s'%(s['fb'],s['st'],s['w'],s['h'],s['n'],'MAIN' if s['main'] else 'sharp' if s['sharp'] else 'soft',sorted({hex(u[0]) for u in s['uses']})[:4]))
    if len(R)<60:
        for r in R: print('%-60s passes %d -> %d, copies %d, %d KB'%(r['name'][:60],r['before'],r['after'],r['copies'],r['bytes']//1024))
    G=[r for r in R if r['main']]
    import statistics as st
    if len(R)>=60:
        q=lambda v,p: sorted(v)[int(p*(len(v)-1))]
        print(len(R),'frames',len(G),'draw into the shown buffer')
        for k in ('before','after','copies'): print(k,[q([r[k] for r in G],p) for p in (.25,.5,.75,.9,.95)],'mean %.1f'%st.mean(r[k] for r in G))
        print('KB copied p50 p75 p90',[q([r['bytes']//1024 for r in G],p) for p in (.5,.75,.9)],'frames with fewer passes',sum(r['after']<r['before'] for r in G),'at least halved',sum(r['after']*2<=r['before'] for r in G))
