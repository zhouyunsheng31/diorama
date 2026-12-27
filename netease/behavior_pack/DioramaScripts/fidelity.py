"""Diorama default Java-style sample pipeline. See LICENSE (Dara Adedeji)."""
from __future__ import division
from math import sin, cos, radians, floor, exp
from DioramaScripts.renderer import Scene, S, C, SKY, JITTER, WATER, AIR, pigment, mix, canonical, MISSING
IS, IC = 1/S, 1/C

try:
    from DioramaScripts.face_table import FACES, BLOCK_FACES, BIOMES
except ImportError:
    try:
        from DioramaScripts.face_table import FACES
    except ImportError:
        FACES={}
    BLOCK_FACES={}
    BIOMES={}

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
    if name in WATER and not (BLOCK_FACES and name in BLOCK_FACES):
        return (58,100,211)
    if name in PLANTS and not (BLOCK_FACES and name in BLOCK_FACES):
        return (190,50,30) if name in ('poppy','red_flower') else (104,158,65)
    if 'glass' in name and not (BLOCK_FACES and name in BLOCK_FACES):
        if '_stained_glass' in name:
            return pigment(name.split('_stained_glass')[0]+'_wool',False)
        return (192,218,222)
    face,kind=block_face(name,side)
    if face is not None:
        # Untinted display colour when called without a biome (compare_java
        # and live fallbacks); FineScene uses effective_linear directly.
        base,tinted,weight=face[:3]
        if weight>=.999 and base==(0,0,0):
            return tinted
        if weight<=.001:
            return base
        return tuple(_encode((LINEAR[base[i]]*(1-weight)+LINEAR[tinted[i]]*weight))
                     for i in range(3))
    if FACES and not ('grass' in name or 'leaves' in name):
        face=FACES.get(name+('_side' if side else '_top'),FACES.get(name))
        if face:
            return face
    return pigment(name,side)


def lum(c):
    return c[0]*.2126+c[1]*.7152+c[2]*.0722


def display(c):
    r,g,b=c
    l=r*.2126+g*.7152+b*.0722
    r=int((l+(r-l)*1.35)*1.16*4095)
    g=int((l+(g-l)*1.35)*1.16*4095)
    b=int((l+(b-l)*1.35)*1.16*4095)
    return (DISPLAY[0 if r<0 else 4095 if r>4095 else r],
            DISPLAY[0 if g<0 else 4095 if g>4095 else g],
            DISPLAY[0 if b<0 else 4095 if b>4095 else b])


def _encode(v):
    n=int(v*4095.5)
    return DISPLAY[0 if n<0 else 4095 if n>4095 else n]


def biome_name(value):
    if not value:
        return ''
    text=str(value)
    return text.split(':')[-1]


def biome_tint(kind, biome):
    if isinstance(kind,(tuple,list)) and kind and kind[0]=='const':
        return kind[1]
    if not kind or not BIOMES:
        return (255,255,255)
    key=biome_name(biome) or 'plains'
    entry=BIOMES.get(key) or BIOMES.get('plains')
    if not entry:
        return (255,255,255)
    index={'grass':0,'foliage':1,'dry_foliage':2,'water':3}.get(kind)
    return entry[index] if index is not None else (255,255,255)


def linear_face(face, tint):
    base,tinted,weight=face[:3]
    bw=1.0-weight
    t=[LINEAR[c] for c in tint]
    return (LINEAR[base[0]]*bw+LINEAR[tinted[0]]*t[0]*weight,
            LINEAR[base[1]]*bw+LINEAR[tinted[1]]*t[1]*weight,
            LINEAR[base[2]]*bw+LINEAR[tinted[2]]*t[2]*weight)


def block_face(name, side):
    if BLOCK_FACES and name in BLOCK_FACES:
        top,side_face,kind=BLOCK_FACES[name]
        return (side_face if side else top),kind
    return None,None


def effective_linear(name, side, biome=None):
    face,kind=block_face(name, side)
    if face is not None:
        if kind and biome is None:
            tint=(255,255,255)
        else:
            tint=biome_tint(kind,biome)
        return linear_face(face,tint)
    rgb=material(name,side)
    return tuple(LINEAR[c] for c in rgb)


def effective_rgb(name, side, biome=None):
    return tuple(_encode(c) for c in effective_linear(name,side,biome))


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
        self._em={}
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
        colors=self.colors
        cached=colors.get(key)
        if cached is not None:
            return cached
        region=self.climate(x,y,z) if self.biome else None
        face,kind=block_face(name,side)
        if face is not None:
            # Quantise the blended display colour once, the same way the
            # Java oracle receives a single RGB per face; this keeps the
            # Python/Java pixel parity exact.
            value=tuple(LINEAR[c] for c in effective_rgb(name,side,region))
        else:
            rgb=material(name,side)
            if region and (name in WATER or 'leaves' in name or 'grass' in name):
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
            value=tuple(LINEAR[k] for k in rgb)
        colors[key]=value
        return value

    def blocked(self,x,y,z,dx,dy,dz,reach):
        ix,iy,iz=floor(x),floor(y),floor(z)
        sx=1 if dx>0 else -1
        sy=1 if dy>0 else -1
        sz=1 if dz>0 else -1
        ax=abs(1/dx) if dx else 1e100
        ay=abs(1/dy) if dy else 1e100
        az=abs(1/dz) if dz else 1e100
        tx=abs(ix+(sx>0)-x)*ax if dx else 1e100
        ty=abs(iy+(sy>0)-y)*ay if dy else 1e100
        tz=abs(iz+(sz>0)-z)*az if dz else 1e100
        max_y=self.max_y
        heights=self.heights
        blocks=self.blocks
        get_h=self.source.GetTopBlockHeight
        get_block=self.source.GetBlock
        kinds=self.kinds
        category=self.category
        for _ in range(97):
            if iy>=max_y:
                return False
            col=(ix,iz)
            h=heights.get(col,MISSING)
            if h is MISSING:
                h=get_h(col)
                heights[col]=h
            if h is None:
                return False
            if iy>h:
                name='air'
            else:
                p=(ix,iy,iz)
                value=blocks.get(p,MISSING)
                if value is MISSING:
                    raw=get_block(p)
                    value=canonical(raw[0].split(':')[-1],raw[1] or 0) if raw and raw[0] else None
                    blocks[p]=value
                name=value
                if name is None:
                    return False
            k=kinds.get(name)
            if k is None:
                k=category(name)
            if k==1:
                return True
            if tx>reach and ty>reach and tz>reach:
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
        sky=self.sky
        value=sky.get(key)
        if value is not None:
            return value
        total=0
        blocked=self.blocked
        for a,b,c,w in SKY:
            if not blocked(x+a*.001,y+b*.001,z+c*.001,a,b,c,12):
                total+=w
        value=total/TOTAL
        sky[key]=value
        return value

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
        if self.kinds.get(name)==3:
            a=1+.3*noise(x,y,z)
            base=(base[0]*a,base[1]*a*a,base[2]*a)
        if not self.shading:
            return base,base
        by,bz=y+int(top),z+int(not top)
        ao,sky=self.face(x,by,bz,top,u-x,hz-z if top else hy-y)
        if self.lit:
            warm=self.glow(x,by,bz)**1.5
            fade=1-min(.5,(self.cut-hy)/60) if self.cut is not None else 1
            light=((.42*.92+warm*.9)*ao*fade,(.42*.96+warm*.75)*ao*fade,(.42*1.08+warm*.5)*ao*fade)
            e=self._em.get(name)
            if e is None:
                e=emission(name); self._em[name]=e
            m=.35+e/15*.85 if e else 0
            side=.82 if not top else 1
            return (base[0]*max(m,light[0])*side,base[1]*max(m,light[1])*side,
                    base[2]*max(m,light[2])*side),base
        sx,sy,sz=SUNS[index]
        direct=0 if self.blocked(u,by+.0001 if top else hy,hz if top else bz+.0001,
                                  sx,sy,sz,40) else .62*(1 if top else sz/sy)
        ambient=.34*ao*(1-.85*(1-(.15+.85*sky)))
        hv=(hy-64)/64
        if hv>1:hv=1
        elif hv<-1:hv=-1
        shade=1+.22*hv
        e=self._em.get(name)
        if e is None:
            e=emission(name); self._em[name]=e
        m=.35+e/15*.85 if e else 0
        side=1 if top else .82
        return (base[0]*max(m,(ambient*.74+direct*1.14)*shade)*side,
                base[1]*max(m,(ambient*.86+direct)*shade)*side,
                base[2]*max(m,(ambient*1.18+direct*.8)*shade)*side),base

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
        x=floor(u)
        start=self.cut if self.cut is not None else (121 if self.roof else self.entry(x,v,self.max_y))
        bottom=max(self.min_y,start-48) if self.cut is not None else self.min_y
        origin=(v+start*C)/S
        z,y=floor(origin),start-1
        ty,tz=IS,(origin-z)/C
        top,skip=True,self.lit
        t,through,over,water=0,1,(0,0,0),None
        heights=self.heights
        blocks=self.blocks
        get_h=self.source.GetTopBlockHeight
        get_block=self.source.GetBlock
        kinds=self.kinds
        em=self._em
        category=self.category
        surface=self.surface
        water_fn=self.water
        albedo=self.albedo
        while y>=bottom:
            col=(x,z)
            h=heights.get(col,MISSING)
            if h is MISSING:
                h=get_h(col)
                heights[col]=h
            if h is None:return None
            if y>h:
                if skip:skip=False
                # This column is all air above its top: walk the DDA down
                # to its top (or to the next column) without block lookups.
                while ty<tz and y>h and y>=bottom:
                    y-=1
                    t=ty
                    ty+=IS
                    top=True
                if y<bottom:break
                if y>h:
                    z-=1
                    t=tz
                    tz+=IC
                    top=False
                    continue
            p=(x,y,z)
            value=blocks.get(p,MISSING)
            if value is MISSING:
                raw=get_block(p)
                value=canonical(raw[0].split(':')[-1],raw[1] or 0) if raw and raw[0] else None
                blocks[p]=value
            name=value
            if name is None:return None
            k=kinds.get(name)
            if k is None:
                k=category(name)
            if k!=1:
                skip=False
            if not skip and k:
                hy,hz=start-t*S,origin-t*C
                if k==1 or k==3:
                    color,base=surface(name,x,y,z,u,hy,hz,top,index)
                    if through<1:
                        factor=lum(color)/max(.05,lum(base))
                        color=tuple(b*through+c*factor for b,c in zip(color,over))
                    if water:
                        color=water_fn(water,u,t,color,index)
                    e=em.get(name)
                    if e is None:
                        e=emission(name); em[name]=e
                    return color,-S*hy-C*hz,(x,y,z),bool(e)
                if k==2 and water is None:
                    water=x,y,z,t,hy,hz
                if k==4 or k==5:
                    alpha=.4 if k==5 else .25
                    tint=albedo(name,x,y,z,False)
                    over=tuple(b+through*alpha*c for b,c in zip(over,tint))
                    through*=1-alpha
            if ty<tz:
                y-=1
                t=ty
                ty+=IS
                top=True
            else:
                z-=1
                t=tz
                tz+=IC
                top=False
        rgb=(.0065,.0068,.0085) if skip else (.01,.01,.015)
        if water:
            rgb=water_fn(water,u,water[3]+64,(0,0,0),index)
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
