import sys,glob
sys.path.insert(0,'/home/user/ge-gxm/tools')
import ppdmp
from collections import Counter
import struct
D='/home/user/hrydgard/ppsspp-framedumps/dumps/'
for pat in sys.argv[1:]:
    for f in sorted(glob.glob(D+pat)):
        ops=Counter(); fb=[];vt=None;through=0;thr_v=0;v3=0;vps=0;last={}
        n=0; segs=0; cur=None; fbp=fbw=0
        for k,p in ppdmp.packets(open(f,'rb').read()):
            if k!=1: continue
            w=struct.unpack('<%dI'%(len(p)//4),p); n+=len(w)
            for x in w:
                c=x>>24; ops[c]+=1; d=x&0xffffff
                if c==0x9c: fbp=d
                elif c==0x9d: fbw=d&0xffff
                elif c==0x12: vt=d
                elif c==4:
                    t=(fbp,fbw)
                    if t!=cur: segs+=1; cur=t; fb.append((hex(fbp),fbw,0))
                    fb[-1]=(fb[-1][0],fb[-1][1],fb[-1][2]+1)
                    if vt and vt&0x800000: through+=1; thr_v+=d&0xffff
                    else: v3+=d&0xffff
                last[c]=d
        print(f[len(D):][:60],'words',n,'prims',ops[4],'through',through,'v2d',thr_v,'v3d',v3,'segs',segs,'viewport',ops[0x42],'scissor',ops[0xd4],'offs',ops[0x4c],'proj',ops[0x3e],'xfer',ops[0xea],'bbox',ops[7],'bez',ops[5]+ops[6])
        print('   ',fb[:14])
