import bpy,bmesh,math,random,sys,os
from mathutils import Vector,Euler,Matrix
D=os.path.dirname(os.path.abspath(__file__));TX=D+'/tx/'
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene;random.seed(7)
# ---------- materials
def mat(name,color,rough=.5,metal=0,noise=0,nscale=200,rvar=0,coat=0,spec=.5,stretch=None,tex=None,emit=0,sheen=0,trans=0):
    m=bpy.data.materials.new(name);m.use_nodes=True;nt=m.node_tree;n=nt.nodes;l=nt.links;p=n.get('Principled BSDF') or n.new('ShaderNodeBsdfPrincipled')
    c=[((x/255)/12.92 if x/255<=.04045 else ((x/255+.055)/1.055)**2.4) for x in color]+[1]
    p.inputs['Base Color'].default_value=c;p.inputs['Roughness'].default_value=rough;p.inputs['Metallic'].default_value=metal
    p.inputs['Coat Weight'].default_value=coat;p.inputs['Coat Roughness'].default_value=.05;p.inputs['Transmission Weight'].default_value=trans
    if noise or rvar:
        tc=n.new('ShaderNodeTexCoord');mp=n.new('ShaderNodeMapping');ns=n.new('ShaderNodeTexNoise');ns.inputs['Scale'].default_value=nscale;ns.inputs['Detail'].default_value=3
        if stretch:mp.inputs['Scale'].default_value=stretch
        l.new(tc.outputs['Object'],mp.inputs[0]);l.new(mp.outputs[0],ns.inputs['Vector'])
        if noise:
            bp=n.new('ShaderNodeBump');bp.inputs['Strength'].default_value=noise;bp.inputs['Distance'].default_value=.004;l.new(ns.outputs[0],bp.inputs['Height']);l.new(bp.outputs[0],p.inputs['Normal'])
        if rvar:   # smudges and wear: roughness is never perfectly even
            n2=n.new('ShaderNodeTexNoise');n2.inputs['Scale'].default_value=2.3;n2.inputs['Detail'].default_value=8;l.new(tc.outputs['Object'],n2.inputs['Vector'])
            mr=n.new('ShaderNodeMapRange');mr.inputs['From Min'].default_value=.3;mr.inputs['From Max'].default_value=.7;mr.inputs['To Min'].default_value=max(.02,rough-rvar);mr.inputs['To Max'].default_value=rough+rvar;l.new(n2.outputs[0],mr.inputs[0]);l.new(mr.outputs[0],p.inputs['Roughness'])
    if tex:
        im=n.new('ShaderNodeTexImage');im.image=bpy.data.images.load(TX+tex);im.extension='EXTEND';l.new(im.outputs[0],p.inputs['Base Color'])
        if emit:l.new(im.outputs[0],p.inputs['Emission Color']);p.inputs['Emission Strength'].default_value=emit
        if tex=='logo.png':l.new(im.outputs[1],p.inputs['Alpha'])
    return m
STEEL=mat('steel',(24,26,31),.46,.0,.35,260,.07);STEEL2=mat('steel2',(38,42,50),.42,.0,.3,260,.06);FRONT=mat('front',(16,74,190),.36,.0,.22,300,.06,coat=.25)
ABS=mat('abs',(30,32,37),.55,0,.25,420,.06);ABSW=mat('absw',(226,228,230),.42,0,.12,420,.06);DARK=mat('dark',(12,13,15),.35,0,.1,300,.08);BEZEL=mat('bezel',(8,9,11),.12,0,0,1,.05,coat=.6)
CHROME=mat('chrome',(205,208,212),.16,1,0,1,.06);BRUSH=mat('brush',(176,179,184),.30,1,.12,60,.05,stretch=(1,60,60));GOLD=mat('gold',(201,158,82),.27,1,.05,120,.09);SILV=mat('silv',(190,192,196),.24,1,.05,120,.08)
WOOD=mat('wood',(120,78,46),.42,0,.12,14,.08,coat=.12);PAPER=mat('paper',(247,245,238),.75);BAND=mat('band',(238,232,214),.7);LINER=mat('liner',(46,48,54),.9,0,.4,500)
LED=mat('led',(40,230,120),.3);LED.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value=(.05,1,.3,1);LED.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value=6
SCREEN=mat('screen',(0,0,0),.10,0,0,1,.04,coat=.5,tex='screen.png',emit=.72);RECEIPT=mat('receipt',(255,255,255),.62,tex='receipt.png');LOGO=mat('logo',(255,255,255),.4,tex='logo.png');KEYS=mat('keys',(0,0,0),.18,coat=.4,tex='keypad.png',emit=.15)
NOTES={v:mat('n'+v,(255,255,255),.72,0,.15,90,tex=f'note{v}.png') for v in('20','10','5','1')}
def wood():
    nt=WOOD.node_tree;n=nt.nodes;l=nt.links;p=n['Principled BSDF'];tc=n.new('ShaderNodeTexCoord');mp=n.new('ShaderNodeMapping');mp.inputs['Scale'].default_value=(.22,1.25,1);a=n.new('ShaderNodeTexNoise');a.inputs['Scale'].default_value=1.5;a.inputs['Detail'].default_value=9;a.inputs['Distortion'].default_value=1.1
    r=n.new('ShaderNodeValToRGB');r.color_ramp.elements[0].position=.32;r.color_ramp.elements[0].color=(.115,.052,.022,1);r.color_ramp.elements[1].position=.70;r.color_ramp.elements[1].color=(.36,.19,.088,1);e=r.color_ramp.elements.new(.52);e.color=(.24,.118,.05,1)
    l.new(tc.outputs['Object'],mp.inputs[0]);l.new(mp.outputs[0],a.inputs['Vector']);l.new(a.outputs[0],r.inputs[0]);l.new(r.outputs[0],p.inputs['Base Color'])
wood()
# ---------- shapes
def add(me,name,m,parent=None):
    o=bpy.data.objects.new(name,me);sc.collection.objects.link(o)
    if m:me.materials.append(m)
    if parent:o.parent=parent
    return o
def box(name,w,d,h,loc,m,r=.03,seg=3,parent=None,rot=(0,0,0)):
    bm=bmesh.new();bmesh.ops.create_cube(bm,size=1);bmesh.ops.scale(bm,vec=(w,d,h),verts=bm.verts)
    r=min(r,min(w,d,h)*.49);bmesh.ops.bevel(bm,geom=bm.edges[:],offset=r,segments=seg,profile=.5,affect='EDGES')
    me=bpy.data.meshes.new(name);bm.to_mesh(me);bm.free()
    for f in me.polygons:f.use_smooth=True
    o=add(me,name,m,parent);o.location=loc;o.rotation_euler=rot;x=o.modifiers.new('wn','WEIGHTED_NORMAL');x.keep_sharp=False;return o
def cyl(name,r,h,loc,m,bev=.01,parent=None,rot=(0,0,0),v=64):
    bm=bmesh.new();bmesh.ops.create_cone(bm,cap_ends=True,segments=v,radius1=r,radius2=r,depth=h)
    bmesh.ops.bevel(bm,geom=[e for e in bm.edges if len(e.link_faces)==2 and any(len(f.verts)>4 for f in e.link_faces)],offset=bev,segments=2,profile=.5,affect='EDGES')
    me=bpy.data.meshes.new(name);bm.to_mesh(me);bm.free()
    for f in me.polygons:f.use_smooth=len(f.vertices)<=4
    o=add(me,name,m,parent);o.location=loc;o.rotation_euler=rot;return o
def grid(name,nu,nv,f,m,parent=None,thick=0):
    vs=[f(i/nu,j/nv) for j in range(nv+1) for i in range(nu+1)];fs=[(j*(nu+1)+i,j*(nu+1)+i+1,(j+1)*(nu+1)+i+1,(j+1)*(nu+1)+i) for j in range(nv) for i in range(nu)]
    me=bpy.data.meshes.new(name);me.from_pydata(vs,[],fs);uv=me.uv_layers.new().data
    for p in me.polygons:
        p.use_smooth=True
        for li in p.loop_indices:
            k=me.loops[li].vertex_index;uv[li].uv=((k%(nu+1))/nu,(k//(nu+1))/nv)
    o=add(me,name,m,parent)
    if thick:s=o.modifiers.new('t','SOLIDIFY');s.thickness=thick
    return o
def empty(name,parent=None):
    o=bpy.data.objects.new(name,None);sc.collection.objects.link(o);o.parent=parent;return o
# ---------- counter and the shop behind it, far out of focus
box('counter',40,9,.5,(3,.6,-.25),WOOD,.06)
wall=mat('wall',(214,206,194),.9);box('wall',60,.3,30,(3,24,8),wall,.02)
shelfm=mat('shelf',(92,64,42),.6)
for k in range(5):box('sh',46,2.2,.22,(3,17.5,-1.0+3.0*k),shelfm,.03,1)
pal=[(150,58,48),(204,160,74),(70,108,84),(58,84,124),(224,216,200),(128,78,52),(190,112,62),(128,146,160),(74,56,48)]
pm=[mat('g%d'%i,c,.45) for i,c in enumerate(pal)]
for k in range(5):
    x=-19
    while x<25:
        w=random.uniform(.55,1.2);h=random.uniform(1.0,2.3);q=random.choice(pm);run=random.randint(2,5)
        for _ in range(run):
            hh=h;lb=random.choice(pm)
            if run%2:box('gd',w*.94,1.1,h,(x,17.1,-.89+3*k+h/2),q,.05,1);box('gl',w*.7,.02,h*.34,(x,16.54,-.89+3*k+h*.55),lb,.004,1)
            else:cyl('gc',w*.45,h*.8,(x,17.1,-.89+3*k+h*.4),q,.06,v=20);cyl('gt',w*.2,h*.2,(x,17.1,-.89+3*k+h*.9),lb,.03,v=16);cyl('gb',w*.455,h*.3,(x,17.1,-.89+3*k+h*.42),lb,.01,v=20)
            x+=w
        x+=random.uniform(.05,.5)
bulb=mat('bulb',(255,214,150),.3);b=bulb.node_tree.nodes['Principled BSDF'];b.inputs['Emission Color'].default_value=(1,.68,.36,1);b.inputs['Emission Strength'].default_value=16
for i in range(0):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=.26,location=(-12+4.4*i,14,9.4+.5*(i%2)));bpy.context.object.data.materials.append(bulb)
# ---------- cash drawer (1 unit = 10 cm)
W,L,H=4.1,4.2,1.02
box('top',W,L,.05,(0,0,H),STEEL,.018);box('bot',W-.04,L-.04,.05,(0,0,.10),STEEL,.015)
for s in(-1,1):box('side',.05,L,H-.08,(s*(W/2-.025),0,.57),STEEL,.015)
box('back',W,.05,H-.08,(0,L/2-.025,.57),STEEL,.015)
for x in(-1.8,1.8):
    for y in(-1.85,1.85):cyl('foot',.16,.09,(x,y,.045),DARK,.02)
box('lipl',W-.02,.05,.06,(0,-L/2+.03,H-.05),STEEL,.012)
dr=empty('drawer')
box('front',W-.05,.09,.80,(0,-L/2-.02,.555),FRONT,.03,4,dr)
g=grid('flogo',1,1,lambda u,v:(-.62+1.24*u,-L/2-.0665,.40+.39*v),LOGO,dr)
cyl('lockring',.125,.05,(1.52,-L/2-.075,.56),CHROME,.015,dr,(math.pi/2,0,0));cyl('lock',.085,.07,(1.52,-L/2-.08,.56),BRUSH,.012,dr,(math.pi/2,0,0));box('slit',.018,.02,.10,(1.52,-L/2-.112,.56),DARK,.004,1,dr)
box('floor',W-.22,L-.25,.03,(0,.0,.19),STEEL2,.01,1,dr)
for s in(-1,1):
    box('ds',.03,L-.25,.60,(s*(W/2-.12),0,.48),STEEL2,.01,1,dr);box('rail',.03,L-.3,.08,(s*(W/2-.075),.05,.44),BRUSH,.01,1,dr)
box('db',W-.22,.03,.60,(0,L/2-.16,.48),STEEL2,.01,1,dr)
# till insert: one moulded tray with rounded walls
ty0,ty1=-L/2+.13,L/2-.24;tw=W-.32;top=.735
box('insert_floor',tw,ty1-ty0,.05,(0,(ty0+ty1)/2,.245),ABS,.02,2,dr)
for s in(-1,1):box('iw',.06,ty1-ty0,.50,(s*(tw/2-.03),(ty0+ty1)/2,.485),ABS,.028,3,dr)
for y in(ty0+.03,ty1-.03,ty0+1.27):box('iy',tw,.06,.50,(0,y,.485),ABS,.028,3,dr)
cw=(tw-.06)/4;cx=[-tw/2+.03+cw*(i+.5) for i in range(4)]
for i in(1,2,3):box('ix',.055,ty1-ty0,.48,(-tw/2+.03+cw*i,(ty0+ty1)/2,.475),ABS,.026,3,dr)
for i in range(4):     # coin cups: a scooped floor, easy to pick coins from
    grid('cup',10,14,lambda u,v,i=i:(cx[i]+(u-.5)*(cw-.05),ty0+.05+v*1.19,.27+.30*(2*v-1)**4+.10*(2*u-1)**6),ABS,dr)
# notes: loose sheets, each a little out of line
ny=(ty0+1.27+ty1)/2+.02;moved=empty('moved');NH={}
def note(v,x,y,z,parent,a,curl):
    w,l=.76,1.62
    return grid('note',6,10,lambda u,t:(x-(t-.5)*w*math.cos(a)-(u-.5)*l*math.sin(a),y+(u-.5)*l*math.cos(a)-(t-.5)*w*math.sin(a),z+curl*(2*u-1)**2*(.6+.4*t)),NOTES[v],parent,.0022)
for i,v in enumerate(('20','10','5','1')):
    cnt=(34,26,22,16)[i]
    for k in range(cnt):
        a=random.gauss(0,.010);note(v,cx[i]+random.gauss(0,.010),ny+random.gauss(0,.014),.285+k*.0062,dr if i else moved,a,.010+.022*k/cnt+random.random()*.004)
    NH[v]=.285+cnt*.0062
# the bundle that goes to the safe is the 20s: paper band around it
grid('mband',14,1,lambda u,t:(cx[0]+(-.395+.79*u),ny-.13+.26*t,NH['20']+.009),BAND,moved,.003)
for i in range(1,4):    # sprung bill clips
    cyl('clipr',.022,.70,(cx[i],ty1-.12,.70),CHROME,.004,dr,(0,math.pi/2,0),20)
    box('clip',.13,.95,.018,(cx[i],ty1-.58,(.70+NH[('20','10','5','1')[i]]+.03)/2),CHROME,.008,2,dr,(math.atan2(.70-NH[('20','10','5','1')[i]]-.03,.93),0,0))
clip0=box('clip0',.13,.95,.018,(cx[0],ty1-.45,1.0),CHROME,.008,2,dr,(-1.0,0,0));cyl('clipr0',.022,.70,(cx[0],ty1-.12,.70),CHROME,.004,dr,(0,math.pi/2,0),20);clip0.hide_render=True
# coins
def coin(r,h,loc,m,rot):
    o=cyl('coin',r,h,loc,m,.006,dr,rot,72);nt=None;return o
for i in range(4):
    m=(GOLD,SILV,GOLD,SILV)[i];r=(.125,.135,.115,.105)[i]
    spots=[]
    for k in range(26):
        for _ in range(30):
            x=random.uniform(-1,1)*(cw/2-.07-r);y=random.uniform(.24+r*.3,1.0)
            if k<9 and any((x-a)**2+(y-b)**2<(1.75*r)**2 for a,b,_ in spots):continue
            break
        lay=k//9;v=y/1.19;base=.285+.30*(2*v-1)**4
        spots.append((x,y,0));slope=math.atan(.30*4*(2*v-1)**3*2/1.19)
        coin(r,.030,(cx[i]+x,ty0+.05+y,base+.016+.036*lay+random.random()*.01),m,(slope*.8+random.gauss(0,.05+.07*lay),random.gauss(0,.05+.08*lay),random.random()*6))
# ---------- terminal
tx=-.78;tz=H+.025
box('tbase',2.0,1.55,.10,(tx,.55,tz+.05),DARK,.045,4);
box('tneck',.62,.16,1.25,(tx,.98,tz+.66),DARK,.05,4,rot=(-.12,0,0))
hd=empty('head');hd.location=(tx,.72,tz+1.62);hd.rotation_euler=(-.20,0,0)
box('tbody',3.75,.20,2.42,(0,.06,0),DARK,.07,5,hd);box('tglass',3.72,.03,2.39,(0,-.045,0),BEZEL,.012,3,hd)
sw=3.52;sh=sw*900/1440
grid('tscreen',1,1,lambda u,v:(-sw/2+sw*u,-.0615,-sh/2+.02+sh*v),SCREEN,hd)
# ---------- receipt printer
px,py=1.30,.30;pz=tz
box('pbody',1.42,1.85,1.02,(px,py,pz+.53),ABSW,.10,6);box('pbase',1.36,1.79,.07,(px,py,pz+.035),DARK,.02,2)
box('plid',1.30,1.05,.07,(px,py+.30,pz+1.055),ABSW,.032,4);box('pface',1.18,.02,.30,(px,py-.922,pz+.34),DARK,.008,2)
box('pmouth',1.06,.17,.05,(px,py-.36,pz+1.035),DARK,.015,2)
for k in range(44):box('tooth',.013,.02,.03,(px-.50+k*.0232,py-.275,pz+1.075),BRUSH,.002,1)
box('pcut',1.04,.03,.02,(px,py-.262,pz+1.062),BRUSH,.004,1)
cyl('pbtn',.055,.03,(px+.45,py-.935,pz+.34),ABS,.008,rot=(math.pi/2,0,0));cyl('pled',.018,.02,(px+.25,py-.932,pz+.34),LED,.003,rot=(math.pi/2,0,0),v=20)
g=grid('plogo',1,1,lambda u,v:(px-.48+.46*u,py-.9335,pz+.27+.145*v),LOGO)
rec=None
def receipt(t):
    global rec
    if rec:bpy.data.objects.remove(rec);rec=None
    if t<=.01:return
    full=.80*1500/800*1.18;w=.80*1.18;length=full*t
    def f(u,v):
        s=v*length;c=s/full;ang=.10+.10*c+1.05*c**3.2       # stands up, then the top curls back
        steps=24;y=z=0
        for q in range(steps):
            k=s*(q+.5)/steps/full;b=.06+.18*k+1.15*k**3;y+=math.sin(b)*s/steps;z+=math.cos(b)*s/steps
        return(px+(u-.5)*w,py-.33-y*.55+.03*math.sin((u-.5)*3)*c,pz+1.03+z)
    rec=grid('receipt',10,40,f,RECEIPT,None,.002)
    for l in rec.data.uv_layers[0].data:l.uv.y=1-t+l.uv.y*t
# ---------- safe
sx,sy=4.95,.35;sw2,sd,shh=3.1,3.0,3.0;t=.16;fy=sy-sd/2
SAFE=mat('safe',(58,63,72),.44,.0,.45,230,.06)
box('sb',sw2,.12,shh,(sx,sy+sd/2-.06,shh/2+.06),SAFE,.03);box('st',sw2,sd,t,(sx,sy,shh+.06-t/2),SAFE,.045,4);box('sf',sw2,sd,t,(sx,sy,.06+t/2),SAFE,.045,4)
for s in(-1,1):box('ss',t,sd-.012,shh-.10,(sx+s*(sw2/2-t/2-.006),sy,shh/2+.06),SAFE,.02,3)
for s in(-1,1):box('sl',.02,sd-.3,shh-2*t,(sx+s*(sw2/2-t-.01),sy,shh/2+.06),LINER,.004,1)
box('slb',sw2-2*t,.02,shh-2*t,(sx,sy+sd/2-.13,shh/2+.06),LINER,.004,1);box('slf',sw2-2*t,sd-.3,.02,(sx,sy,.06+t+.01),LINER,.004,1);box('shelfs',sw2-2*t,sd-.75,.05,(sx,sy+.22,1.35),SAFE,.012,2)
door=empty('door');hx=sx-sw2/2+.06;door.location=(hx,fy-.02,0)
dw=sw2-.10;dx=dw/2-.01;zc=shh/2+.06
box('dplate',dw,.17,shh-.10,(dx,-.075,zc),SAFE,.04,4,door);box('dinner',dw-.5,.16,shh-.52,(dx,.08,zc),STEEL2,.03,3,door);box('drec',dw-.42,.012,shh-.52,(dx,-.163,zc),SAFE,.005,2,door)
for z in(.75,zc,2.35):cyl('bolt',.085,.30,(dw-.20,.08,z),CHROME,.02,door,(0,math.pi/2,0),32)
box('kpb',.86,.07,1.40,(dx-.42,-.195,zc+.22),DARK,.03,4,door);grid('kp',1,1,lambda u,v:(dx-.42-.36+.72*u,-.2325,zc+.22-.60+1.16*v),KEYS,door)
cyl('hb',.30,.07,(dx+.62,-.195,zc),CHROME,.02,door,(math.pi/2,0,0));cyl('hb2',.13,.26,(dx+.62,-.27,zc),BRUSH,.03,door,(math.pi/2,0,0))
for k in range(3):
    a=k*2*math.pi/3+.5;cyl('spoke',.05,.62,(dx+.62+.30*math.sin(a),-.36,zc+.30*math.cos(a)),CHROME,.02,door,(0,a,0),32)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=.10,location=(dx+.62+.62*math.sin(a),-.36,zc+.62*math.cos(a)));o=bpy.context.object;o.parent=door;o.data.materials.append(DARK);bpy.ops.object.shade_smooth()
for z in(.62,2.5):cyl('hinge',.075,.42,(hx-.03,fy-.09,z),CHROME,.015,v=32)
# ---------- light
def area(loc,to,size,power,color,sy=None):
    l=bpy.data.lights.new('a','AREA');l.energy=power;l.color=color;l.size=size
    if sy:l.shape='RECTANGLE';l.size_y=sy
    o=bpy.data.objects.new('a',l);sc.collection.objects.link(o);o.location=loc;o.rotation_euler=(Vector(to)-Vector(loc)).to_track_quat('-Z','Y').to_euler();return o
area((-7,-7,11),(1,0,1),5.5,2300,(1,.965,.92),3.5);area((11,-5,7),(3,0,1),4,800,(.80,.88,1));area((2,9,10),(1.5,0,1.5),9,700,(1,.90,.78),2);area((3,10,12),(3,17,4),16,5200,(1,.86,.70),5)
wd=bpy.data.worlds.new('w');sc.world=wd;wd.use_nodes=True;bg=wd.node_tree.nodes.get('Background') or wd.node_tree.nodes.new('ShaderNodeBackground');bg.inputs[0].default_value=(.62,.68,.78,1);bg.inputs[1].default_value=.42
if not wd.node_tree.nodes.get('World Output'):
    o=wd.node_tree.nodes.new('ShaderNodeOutputWorld');wd.node_tree.links.new(bg.outputs[0],o.inputs[0])
cam=bpy.data.cameras.new('c');co=bpy.data.objects.new('c',cam);sc.collection.objects.link(co);sc.camera=co;cam.lens=57;cam.clip_end=200;cam.dof.use_dof=True;cam.dof.aperture_fstop=.25
def lerp(a,b,t):return a+(b-a)*t
def pose(drawer=0,paper=0,dopen=0,cash=0,view=0):
    dr.location=(0,-2.75*drawer,0);receipt(paper);door.rotation_euler=(0,0,-math.radians(114)*dopen)
    base=Vector((0,-2.75*drawer if cash<=0 else -2.75,0))
    end=Vector((sx+.25-cx[0],sy-.10-ny,1.375-.285));way=[Vector((0,-2.75,0)),Vector((0,-2.82,.45)),Vector((0,-3.60,.50)),Vector((.5,-3.65,2.0)),Vector((2.3,-3.6,3.35)),Vector((4.7,-3.8,3.35)),Vector((end.x-.1,-3.7,end.z+.35)),end]
    if cash<=0:moved.location=base
    else:
        def at(q):
            i=min(len(way)-2,int(q));f=q-i;P=lambda k:way[max(0,min(len(way)-1,k))];a,b,c,d=P(i-1),P(i),P(i+1),P(i+2)
            return .5*((2*b)+(c-a)*f+(2*a-5*b+4*c-d)*f*f+(3*b-a-3*c+d)*f**3)
        pts=[at(i*(len(way)-1)/400) for i in range(401)];acc=[0]
        for i in range(400):acc.append(acc[-1]+(pts[i+1]-pts[i]).length)
        g=min(1,cash)*acc[-1];i=next(k for k in range(400) if acc[k+1]>=g-1e-9);moved.location=pts[i].lerp(pts[i+1],(g-acc[i])/max(1e-9,acc[i+1]-acc[i]))
    clip0.hide_render=True
    co.location=Vector((.5,-18.3,8.9));to=Vector((2.15,-.75,1.36-.12*drawer));co.rotation_euler=(to-co.location).to_track_quat('-Z','Y').to_euler();cam.dof.focus_distance=(Vector((.8,-1.9,.8))-co.location).length
def setup(w,h,spp):
    r=sc.render;r.engine='CYCLES';c=sc.cycles;c.device='CPU';c.samples=spp;c.use_adaptive_sampling=True;c.adaptive_threshold=.03;c.use_denoising=True
    try:c.denoiser='OPENIMAGEDENOISE'
    except Exception as e:print('denoiser',e)
    c.max_bounces=6;c.diffuse_bounces=3;c.glossy_bounces=4;c.caustics_reflective=False;c.caustics_refractive=False;c.sample_clamp_indirect=6
    r.resolution_x=w;r.resolution_y=h;r.use_persistent_data=True;r.image_settings.file_format='PNG'
    v=sc.view_settings;v.view_transform='AgX'
    try:v.look='AgX - Medium High Contrast'
    except Exception:pass
    v.exposure=.0
def shoot(path,**k):pose(**k);sc.render.filepath=path;bpy.ops.render.render(write_still=True)
