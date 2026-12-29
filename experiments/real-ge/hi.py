# hi.py OUT PATTERN...: frames drawn at 960x544 by the list rewriter, compared with the plain picture
import os,subprocess,sys,glob
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image,ImageFilter
D='/home/user/hrydgard/ppsspp-framedumps/dumps/'
O=sys.argv[1]; pats=sys.argv[2:] or ['*']; os.makedirs(O,exist_ok=True)
fs=sorted({f for p in pats for f in glob.glob(D+p) if f.endswith('.ppdmp')})
H=os.environ.get('HEADLESS','/home/user/ppbuild/PPSSPPHeadless')
def go(f):
    n=os.path.basename(f)[:-6]; hi=f'{O}/{n}.ppm'; lo=f'{O}/{n}.lo.png'
    if not os.path.exists(hi):
        try: subprocess.run([H,f,'--graphics=software','--timeout=20',f'--screenshot-save={lo}'],env=dict(os.environ,HIRES=hi),capture_output=True,timeout=60)
        except subprocess.TimeoutExpired: return n,None,'timeout'
    try:
        s=open(hi+'.txt').read().strip(); a=Image.open(lo).convert('RGB'); b=Image.open(f'/home/user/an/out1/{n}.png').convert('RGB')
        if a.size!=b.size: return n,None,f'size {a.size} {b.size} {s}'
        g=lambda i: np.asarray(i.filter(ImageFilter.BoxBlur(2))).astype(int)
        d=np.abs(g(a)-g(b)).max(axis=2)
        return n,(d>24).mean()*100,s
    except Exception as e: return n,None,repr(e)
with ThreadPoolExecutor(4) as ex: R=list(ex.map(go,fs))
R.sort(key=lambda r:-(r[1] if r[1] is not None else 999))
with open(O+'/summary.txt','w') as f:
    for n,d,s in R: print(f'{n:24} {"-" if d is None else "%.2f"%d:>6} {s}',file=f)
v=np.array([r[1] for r in R if r[1] is not None])
print(len(R),'none',len(R)-len(v),'median %.2f'%np.median(v),{t:int((v<=t).sum()) for t in (0.5,1,2,5,10,25)}) if len(v) else print(R[:3])
