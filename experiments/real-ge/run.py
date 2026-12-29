import os,subprocess,sys,glob
from concurrent.futures import ThreadPoolExecutor
D='/home/user/hrydgard/ppsspp-framedumps/dumps/'
O=sys.argv[1]; pats=sys.argv[2:] or ['*']
os.makedirs(O,exist_ok=True)
fs=sorted({f for p in pats for f in glob.glob(D+p) if f.endswith('.ppdmp')})
H='/home/user/ppbuild/PPSSPPHeadless'
def go(f):
    n=os.path.basename(f)[:-6]
    st=f'{O}/{n}.txt'
    if os.path.exists(st): return
    e=dict(os.environ,HWSTATS=st)
    try: r=subprocess.run([H,f,'--graphics=software','--timeout=20',f'--screenshot-save={O}/{n}.png'],env=e,capture_output=True,text=True,timeout=60)
    except subprocess.TimeoutExpired: print('timeout',n)
with ThreadPoolExecutor(4) as ex: list(ex.map(go,fs))
print(len(fs), len(glob.glob(O+'/*.txt')))
