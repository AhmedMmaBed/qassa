import sys,time;sys.path.insert(0,'.')
exec(open('scene.py').read().replace("TX+tex","TX.replace('/tx/','/tx-en/')+tex").replace("os.path.abspath(__file__)","'"+__import__('os').getcwd()+"/x'"))

os.makedirs('fe',exist_ok=True)
e=lambda x:0 if x<=0 else 1 if x>=1 else x*x*x*(x*(6*x-15)+10)
o=lambda x:0 if x<=0 else 1 if x>=1 else 1-(1-x)**3
A,B=36,66
def state(c,i):
    k=i/((A if c=='a' else B)-1)
    if c=='a':return dict(paper=e(k/.62),drawer=o((k-.36)/.64))
    return dict(paper=1,drawer=1,dopen=e(k/.36),cash=e((k-.24)/.76))
jobs=[(c,i) for c,n in(('a',A),('b',B)) for i in range(n)]
if len(sys.argv)>1 and sys.argv[1]=='test':
    setup(720,450,10)
    for i in(20,26,31,36,41,47,53,58):shoot(D+'/fe/t%02d.png'%i,**state('b',i))
else:
    setup(1200,750,30);r=bpy.context.scene.render;r.use_border=True;r.use_crop_to_border=True;r.border_min_x=.08;r.border_max_x=.50;r.border_min_y=.46;r.border_max_y=.91
    for c,i in jobs:
        f=D+'/fe/%s%02d.png'%(c,i)
        if not os.path.exists(f):t0=time.time();shoot(f,**state(c,i));print('FRAME',c,i,round(time.time()-t0,1),flush=True)
