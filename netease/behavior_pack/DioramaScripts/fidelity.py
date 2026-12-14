"""Diorama default Java-style sample pipeline. See LICENSE (Dara Adedeji)."""
from __future__ import division
from math import sin, cos, radians, floor, exp
from DioramaScripts.renderer import Scene, S, C, SKY, JITTER, WATER, AIR, pigment, mix

try:
    from DioramaScripts.face_table import FACES
except ImportError:
    FACES={}

LINEAR = [(n/255)/12.92 if n/255<=.04045 else ((n/255+.055)/1.055)**2.4 for n in range(256)]
DISPLAY = [int(.5+255*(12.92*n/4095 if n/4095<=.0031308 else 1.055*(n/4095)**(1/2.4)-.055))
           for n in range(4096)]
SUN = (-.878*cos(radians(38)),sin(radians(38)),.479*cos(radians(38)))
SUNS = [tuple(a+b for a,b in zip(SUN,d)) for d in JITTER]
AA = ((.375,.125),(.875,.375),(.125,.625),(.625,.875))
TOTAL = sum(d[3] for d in SKY)
AO = (.6,.74,.87,1.)
PLANTS = ('tallgrass','short_grass','fern','large_fern','poppy','dandelion','seagrass',
          'tall_seagrass','cornflower','vine','sugar_cane','yellow_flower','red_flower')
DIRECTIONS = ((-1,-1),(1,-1),(-1,1),(1,1))
INK = tuple(int(i*.62+.5) for i in range(256))


def kind(name):
    if name in PLANTS:
        return 5
    if name in AIR or not name:
        return 0
    if name in WATER:
        return 2
    if name in ('lava','flowing_lava'):
        return 3
    if 'glass' in name:
        return 4
    return 1


def emission(name):
    if 'torch' in name:
        return 14
    return 15 if any(k in name for k in ('lava','glowstone','lantern','shroomlight')) else 0


def material(name,side):
    if name in WATER:
        return (58,100,211)
    if name in PLANTS:
        return (190,50,30) if name in ('poppy','red_flower') else (104,158,65)
    if 'glass' in name:
        if '_stained_glass' in name:
            return pigment(name.split('_stained_glass')[0]+'_wool',False)
        return (192,218,222)
    if FACES and not ('grass' in name or 'leaves' in name):
        face=FACES.get(name+('_side' if side else '_top'),FACES.get(name))
        if face:
            return face
    return pigment(name,side)


def lum(c):
    return c[0]*.2126+c[1]*.7152+c[2]*.0722


def display(c):
    l=lum(c)
    # Keep reference operation order and truncation. Avoid the per-component
    # generator and min/max dispatch in the per-pixel colour transfer.
    r,g,b=c
    r=int((l+(r-l)*1.35)*1.16*4095)
    g=int((l+(g-l)*1.35)*1.16*4095)
    b=int((l+(b-l)*1.35)*1.16*4095)
    return (DISPLAY[0 if r<0 else 4095 if r>4095 else r],
            DISPLAY[0 if g<0 else 4095 if g>4095 else g],
            DISPLAY[0 if b<0 else 4095 if b>4095 else b])


def bilinear(values,u,v):
    a,b,c,d=values
    t=a+(b-a)*u
    return t+(c+(d-c)*u-t)*v


def noise(x,y,z):
    h=((x*73856093)^(y*19349663)^(z*83492791))&0xffffffff
    h=((h^(h>>13))*0x5bd1e995)&0xffffffff
    h ^= h>>15
    return (h&65535)/32767.5-1


class FineScene(Scene):
    def __init__(self,*args,**kw):
        Scene.__init__(self,*args,**kw)
        self.surfaces={}
        self.kinds={}
        self.lit=self.roof or self.cut is not None
        self.max_y=320
        self.ignore_distant_unknown=True
        self.min_y=-64

    def category(self,name):
        if name not in self.kinds:
            self.kinds[name]=kind(name)
        return self.kinds[name]

    def albedo(self,name,x,y,z,side):
        key=name,side,x//8,z//8
        if key not in self.colors:
            rgb=material(name,side)
            if self.biome and (name in WATER or 'leaves' in name or 'grass' in name):
                region=self.climate(x,y,z)
                if name in WATER:
                    if 'swamp' in region:
                        rgb=(74,111,87)
                    elif 'warm_ocean' in region:
                        rgb=(34,154,184)
                elif not side or 'leaves' in name:
                    for tag,tint in [('swamp',(80,101,55)),('savanna',(186,177,81)),
                                     ('jungle',(68,175,42)),('taiga',(97,142,111)),
                                     ('desert',(191,173,80)),('snow',(115,146,124))]:
                        if tag in region:
                            rgb=mix(rgb,tint,.68)
                            break
            self.colors[key]=tuple(LINEAR[k] for k in rgb)
        return self.colors[key]

    def blocked(self,x,y,z,dx,dy,dz,reach):
        ix,iy,iz=int(floor(x)),int(floor(y)),int(floor(z))
        sx,sy,sz=(1 if a>0 else -1 for a in (dx,dy,dz))
        ax,ay,az=(abs(1/a) if a else 1e100 for a in (dx,dy,dz))
        tx=abs(ix+(sx>0)-x)*ax if dx else 1e100
        ty=abs(iy+(sy>0)-y)*ay if dy else 1e100
        tz=abs(iz+(sz>0)-z)*az if dz else 1e100
        for _ in range(97):
            if iy>=self.max_y:
                return False
            name=self.block(ix,iy,iz)
            if name is None:
                return False
            if self.category(name)==1:
                return True
            if min(tx,ty,tz)>reach:
                return False
            if tx<ty and tx<tz:
                ix+=sx
                tx+=ax
            elif ty<tz:
                iy+=sy
                ty+=ay
            else:
                iz+=sz
                tz+=az
        return False

    def skylight(self,x,y,z):
        key=x,y,z
        if key not in self.sky:
            self.sky[key]=sum(w for a,b,c,w in SKY if not self.blocked(
                x+a*.001,y+b*.001,z+c*.001,a,b,c,12))/TOTAL
        return self.sky[key]

    def face(self,x,y,z,top,fx,fy):
        key=x,y,z,top
        if key not in self.surfaces:
            def solid(a,b):
                return self.category(self.block(x+a,y+(0 if top else b),z+(b if top else 0)))==1
            ao=[]
            sky=[]
            for i,j in DIRECTIONS:
                left,up=solid(i,0),solid(0,j)
                ao.append(AO[0] if left and up else AO[3-left-up-solid(i,j)])
                if not self.lit:
                    sky.append(self.skylight(x+(i>0),y+(not top and j>0),z+(top and j>0)))
            self.surfaces[key]=ao,sky
        ao,sky=self.surfaces[key]
        return bilinear(ao,fx,fy),bilinear(sky,fx,fy) if sky else 0

    def surface(self,name,x,y,z,u,hy,hz,top,index):
        base=self.albedo(name,x,y,z,not top)
        if self.category(name)==3:
            a=1+.3*noise(x,y,z)
            base=(base[0]*a,base[1]*a*a,base[2]*a)
        if not self.shading:
            return base,base
        by,bz=y+int(top),z+int(not top)
        ao,sky=self.face(x,by,bz,top,u-x,hz-z if top else hy-y)
        if self.lit:
            warm=self.glow(x,by,bz)**1.5
            fade=1-min(.5,(self.cut-hy)/60) if self.cut is not None else 1
            light=[(.42*a+warm*b)*ao*fade for a,b in ((.92,.9),(.96,.75),(1.08,.5))]
        else:
            sx,sy,sz=SUNS[index]
            direct=0 if self.blocked(u,by+.0001 if top else hy,hz if top else bz+.0001,
                                      sx,sy,sz,40) else .62*(1 if top else sz/sy)
            ambient=.34*ao*(1-.85*(1-(.15+.85*sky)))
            shade=1+.22*max(-1,min(1,(hy-64)/64))
            light=[(ambient*a+direct*b)*shade for a,b in ((.74,1.14),(.86,1),(1.18,.8))]
        e=emission(name)
        m=.35+e/15*.85 if e else 0
        return tuple(v*max(m,l)*(1 if top else .82) for v,l in zip(base,light)),base

    def water(self,entry,u,end,bottom,index):
        x,y,z,t,hy,hz=entry
        rgb=self.albedo('water',x,y,z,False)
        if not self.shading:
            light=1
        elif self.lit:
            light=.42+.8*self.glow(x,y+1,z)**1.5
        else:
            sky=self.face(x,y+1,z,True,u-x,hz-z)[1]
            direct=0 if self.blocked(u,hy+.0001,hz,SUN[0],SUNS[index][1],SUN[2],40) else .62
            light=(.34*(1-.85*(1-(.15+.85*sky)))+direct)*(1+.22*max(-1,min(1,(y+1-64)/64)))
        alpha=max(.5,min(.94,1-exp(-.2*max(0,end-t))))
        return tuple(b*(1-alpha)+c*light*alpha for b,c in zip(bottom,rgb))

    def trace(self,u,v,index):
        x=int(floor(u))
        start=self.cut if self.cut is not None else (121 if self.roof else self.entry(x,v,self.max_y))
        bottom=max(self.min_y,start-48) if self.cut is not None else self.min_y
        origin=(v+start*C)/S
        z,y=int(floor(origin)),start-1
        ty,tz=1/S,(origin-z)/C
        top,skip=True,self.lit
        t,through,over,water=0,1,(0,0,0),None
        while y>=bottom:
            name=self.block(x,y,z)
            if name is None:
                return None
            k=self.category(name)
            if k!=1:
                skip=False
            if not skip and k:
                hy,hz=start-t*S,origin-t*C
                if k in (1,3):
                    color,base=self.surface(name,x,y,z,u,hy,hz,top,index)
                    if through<1:
                        factor=lum(color)/max(.05,lum(base))
                        color=tuple(b*through+c*factor for b,c in zip(color,over))
                    if water:
                        color=self.water(water,u,t,color,index)
                    return color,-S*hy-C*hz,(x,y,z),bool(emission(name))
                if k==2 and water is None:
                    water=x,y,z,t,hy,hz
                if k in (4,5):
                    alpha=.4 if k==5 else .25
                    tint=self.albedo(name,x,y,z,False)
                    over=tuple(b+through*alpha*c for b,c in zip(over,tint))
                    through*=1-alpha
            if ty<tz:
                y-=1
                t=ty
                ty+=1/S
                top=True
            else:
                z-=1
                t=tz
                tz+=1/C
                top=False
        rgb=(.0065,.0068,.0085) if skip else (.01,.01,.015)
        if water:
            rgb=self.water(water,u,water[3]+64,(0,0,0),index)
        return rgb,-S*start-C*origin+t,(x,bottom,z),False

    def pixel(self,u,v):
        samples=[]
        for index,(dx,dy) in enumerate(AA):
            result=self.trace(u+dx*.25,v+dy*.25,index)
            if result:
                samples.append(result)
        if not samples:
            return None
        n=len(samples)
        rgb=display(tuple(sum(c)/n for c in zip(*(r[0] for r in samples))))
        return rgb,sum(r[1] for r in samples)/n,samples[0][2],any(r[3] for r in samples),n*255//4


def outline(center,neighbors):
    if center and any(n and center[1]-n[1]>1.5 for n in neighbors):
        return tuple(INK[n] for n in center[0])
    return center[0] if center else None
