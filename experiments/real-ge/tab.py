import re,sys
R=[]
for l in open(sys.argv[1]+'/summary.txt'):
    v=re.search(r' ([\d.]+) shown',l)
    if v: R.append((float(v[1]),dict(re.findall(r'(\w+)=(\w+)',l)),l))
for name,f in (('all',lambda d:1),('alpha',lambda d:int(d['alpha'])>0),('no alpha',lambda d:int(d['alpha'])==0)):
    X=[r for r in R if f(r[1])]; print(name,len(X),{t:sum(r[0]<=t for r in X) for t in (.5,1,2,5,10)},'over 10 resolves',sum(int(r[1]['resolves'])>10 for r in X))
print('notshown',sum(r[1]['shown']=='0' for r in R),'z',sum(r[1]['zchanges']!='0' for r in R),'ztex',sum(r[1]['depthtex']!='0' for r in R))
for r in [r for r in R if r[1]['alpha']=='0' and r[1]['shown']!='0'][:int(sys.argv[2])]: print(re.sub(' +',' ',re.sub(r'(shown|owner|wraps|curved)=\w+ ?','',r[2]))[:200].strip())
