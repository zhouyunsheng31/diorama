"""Exact surface sampling for the Java grid. No worker touches the engine."""
from __future__ import division
from math import floor, exp
from DioramaScripts.renderer import C, S, SKY
from DioramaScripts.fidelity import (AA, SUN, SUNS, TOTAL, FineScene, kind,
                                      emission, display)


def sun_cone():
    # Conservative union over every launch point in a unit cube and every
    # jitter direction. Reject columns that no sun ray can possibly touch.
    out={}
    for dx,dy,dz in SUNS+[SUN]:
        for i in range(int(-40*dx)+2):
            for j in range(int(40*dz)+2):
                lo=max(0,(i-1)/-dx,(j-1)/dz)
                hi=min(40,(i+1)/-dx,(j+1)/dz)
                if lo>hi:continue
                a,b=out.get((-i,j),(1000,-1))
                out[-i,j]=(min(a,int(floor(lo*dy))),max(b,int(floor(1+hi*dy))))
    return sorted(((x,z,a,b) for (x,z),(a,b) in out.items()),key=lambda q:q[2])


CONE=sun_cone()
SUN_INV=dict((d,(-1/d[0],1/d[1],1/d[2])) for d in SUNS+[SUN])


def sky_paths():
    # Translate a vertex by integer coordinates only. Axial rays must keep
    # the same half-open boundary rule as FineScene.blocked.
    out=[]
    for dx,dy,dz,w in SKY:
        origin=[32+a*.001 for a in (dx,dy,dz)]
        cell=[int(floor(v)) for v in origin]
        step=[1 if a>0 else -1 for a in (dx,dy,dz)]
        dt=[abs(1/a) if a else 1e100 for a in (dx,dy,dz)]
        times=[abs(cell[i]+(a>0)-origin[i])/abs(a) if a else 1e100 for i,a in enumerate((dx,dy,dz))]
        path=[]
        while True:
            path.append(tuple(v-32 for v in cell))
            tx,ty,tz=times
            axis=0 if tx<ty and tx<tz else (1 if ty<tz else 2)
            if times[axis]>12:break
            cell[axis]+=step[axis]
            times[axis]+=dt[axis]
        out.append((tuple(path),w))
    return out


PATHS=sky_paths()
MISSING=object()


class Accelerated(FineScene):
    """Batch four adjacent pixels. North-facing rays never change their X column."""
    def __init__(self,*args,**kwargs):
        FineScene.__init__(self,*args,**kwargs)
        self.cones={}
        self.rows={}
        self.emissions={}
        self.kinds={'air':0}
        self.kind_cache={}

    def solid(self,x,y,z):
        p=x,y,z
        cached=self.kind_cache.get(p,MISSING)
        if cached is not MISSING:return cached
        name=self.block(x,y,z)
        val=None if name is None else self.category(name)==1
        self.kind_cache[p]=val
        return val

    def skylight(self,x,y,z):
        key=x,y,z
        if key in self.sky:return self.sky[key]
        total=0
        heights=self.heights
        get=self.source.GetTopBlockHeight
        cached=self.kind_cache.get
        limit=self.max_y
        # Use reference DDA for vertices on zero axes (sub-ULP offsets).
        if x==0 or z==0:
            return FineScene.skylight(self,x,y,z)
        for path,w in PATHS:
            for dx,dy,dz in path:
                a,b,c=x+dx,y+dy,z+dz
                if b>=limit:
                    total+=w
                    break
                p=a,c
                if p not in heights:heights[p]=get(p)
                h=heights[p]
                if h is None:
                    total+=w
                    break
                if h>=b:
                    block=cached((a,b,c),MISSING)
                    if block is MISSING:block=self.solid(a,b,c)
                    if block is None:
                        total+=w
                        break
                    if block:break
            else:
                total+=w
        self.sky[key]=total/TOTAL
        return self.sky[key]

    def occluders(self,x,y,z):
        heights=self.heights
        get=self.source.GetTopBlockHeight
        blocks=[]
        for i,j,lo,hi in CONE:
            a,c=x+i,z+j
            p=a,c
            if p not in heights:heights[p]=get(p)
            h=heights[p]
            if h is None:
                return None
            if h<y+lo:continue
            for b in range(y+lo,min(h+1,y+hi+1,self.max_y)):
                val=self.solid(a,b,c)
                if val is None:return None
                if val:
                    blocks.append((a,b,c))
                    if len(blocks)>8:return None
        return blocks

    def shadows(self,x,y,z,dx,direction):
        # Adjacent sub-rays are parallel. Solve the common Y and Z slab
        # once, then test the four X intervals. At exact grid crossings
        # let the original DDA decide which half-open cell owns the edge.
        key=x,int(floor(y)),int(floor(z))
        if key not in self.cones:
            self.cones[key]=self.occluders(*key)
        boxes=self.cones[key]
        if boxes==[]:return 0
        inv=SUN_INV[direction]
        u=x+dx*.25
        if boxes is None:
            return sum(1<<k for k in range(4) if self.walk(u+k*.25,y,z,key,inv))
        rx,ry,rz=inv
        mask=0
        for a,b,c in boxes:
            ty,tz=(b-y)*ry,(c-z)*rz
            near=max(0,ty,tz)
            far=min(40,ty+ry,tz+rz)
            if near>far:continue
            left=(u-a-1)*rx
            for k in range(4):
                bit=1<<k
                if mask&bit:continue
                tx=left+k*(.25*rx)
                span=min(far,tx+rx)-max(near,tx)
                if span>1e-9 or (abs(span)<=1e-9 and self.walk(u+k*.25,y,z,key,inv)):
                    mask|=bit
            if mask==15:break
        return mask

    def blocked(self,x,y,z,dx,dy,dz,reach):
        inv=SUN_INV.get((dx,dy,dz)) if reach==40 else None
        if not inv:
            return FineScene.blocked(self,x,y,z,dx,dy,dz,reach)
        key=int(floor(x)),int(floor(y)),int(floor(z))
        if key not in self.cones:
            self.cones[key]=self.occluders(*key)
        boxes=self.cones[key]
        if boxes is None:
            return self.walk(x,y,z,key,inv)
        if not boxes:return False
        rx,ry,rz=inv
        for a,b,c in boxes:
            tx,ty,tz=(x-a-1)*rx,(b-y)*ry,(c-z)*rz
            start=max(0,tx,ty,tz)
            end=min(tx+rx,ty+ry,tz+rz,40)
            if start<end:return True
            if abs(start-end)<1e-9:
                return self.walk(x,y,z,key,inv)
        return False

    def walk(self,x,y,z,key,inv):
        # Close walls and incomplete sky queries are cheaper as a direct walk.
        a,b,c=key
        rx,ry,rz=inv
        tx,ty,tz=(x-a)*rx,(b+1-y)*ry,(c+1-z)*rz
        heights=self.heights
        limit=self.max_y
        cached=self.kind_cache.get
        for _ in range(97):
            if b>=limit:return False
            p=a,c
            if p not in heights:heights[p]=self.source.GetTopBlockHeight(p)
            h=heights[p]
            if h is None:return False
            if h>=b:
                v=cached((a,b,c),MISSING)
                if v is MISSING:v=self.solid(a,b,c)
                if v is None:return False
                if v:return True
            if tx<ty and tx<tz:
                if tx>40:return False
                a-=1
                tx+=rx
            elif ty<tz:
                if ty>40:return False
                b+=1
                ty+=ry
            else:
                if tz>40:return False
                c+=1
                tz+=rz
        return False

    def beam(self,x,v,start=None):
        if start is None:start=self.entry(x,v,self.max_y)
        origin=(v+start*C)/S
        z,y=int(floor(origin)),start-1
        ty,tz=1/S,(origin-z)/C
        t,top=0,True
        water=None
        heights=self.heights
        data=self.blocks
        low=self.min_y
        # Skip the dispatcher on known air and cached hits. Never skip an
        # unloaded column: None has different semantics from empty space.
        while y>=low:
            height=heights.get((x,z),MISSING)
            if height is MISSING:
                name=self.block(x,y,z)
            elif height is None:return None
            elif y>height:name='air'
            else:
                name=data.get((x,y,z),MISSING)
                if name is MISSING:name=self.block(x,y,z)
            if name is None:return None
            if name!='air':
                k=self.category(name)
                if k==1:
                    return (x,y,z),name,top,start-t*S,origin-t*C,water,t
                if k==2:
                    if water is None:water=x,y,z,t,start-t*S,origin-t*C
                elif k:return None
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
        return None

    def row(self,x,py):
        # Only one YZ traversal for four X pixels at each rotated-grid offset.
        v=py*.25
        sums=[[0.,0.,0.] for i in range(4)]
        depth=0.
        emits=False
        # All four offsets are inside [py/4, (py+1)/4); the 8-block
        # entry band is identical, including negative pixel coordinates.
        start=self.entry(x,v,self.max_y)
        for index,(dx,dy) in enumerate(AA):
            beam=self.beam(x,v+dy*.25,start)
            if beam is None:
                return tuple(FineScene.pixel(self,x+i*.25,v) for i in range(4))
            hit,name,top,hy,hz,water,t=beam
            if not index:target=hit
            _,y,z=hit
            depth+=-S*hy-C*hz
            if name not in self.emissions:self.emissions[name]=emission(name)
            e=self.emissions[name]
            if e:emits=True
            minimum=.35+e/15*.85 if e else 0
            r,g,b=self.albedo(name,x,y,z,not top)
            by,bz=y+int(top),z+int(not top)
            fy=hz-z if top else hy-y
            key=x,by,bz,top
            if key not in self.surfaces:self.face(x,by,bz,top,0,fy)
            ao,sky=self.surfaces[key]
            al=ao[0]+(ao[2]-ao[0])*fy
            ad=ao[1]+(ao[3]-ao[1])*fy-al
            sl=sky[0]+(sky[2]-sky[0])*fy
            sd=sky[1]+(sky[3]-sky[1])*fy-sl
            shade=(1+.22*max(-1,min(1,(hy-64)/64)))*(1 if top else .82)
            sx,sy,sz=SUNS[index]
            oy,oz=(by+.0001,hz) if top else (hy,bz+.0001)
            sun=.62*(1 if top else sz/sy)
            shadow=self.shadows(x,oy,oz,dx,SUNS[index])
            if water:
                wx,wy,wz,wt,wh,ws=water
                tint=self.albedo('water',wx,wy,wz,False)
                wet=wx,wy+1,wz,True
                if wet not in self.surfaces:self.face(wx,wy+1,wz,True,0,ws-wz)
                corners=self.surfaces[wet][1]
                wl=corners[0]+(corners[2]-corners[0])*(ws-wz)
                wd=corners[1]+(corners[3]-corners[1])*(ws-wz)-wl
                wsun=self.shadows(x,wh+.0001,ws,dx,SUN)
                whgt=1+.22*max(-1,min(1,(wy+1-64)/64))
                alpha=max(.5,min(.94,1-exp(-.2*max(0,t-wt))))
            for i,line in enumerate(sums):
                fx=(i+dx)*.25
                direct=0 if shadow&(1<<i) else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                lr,lg,lb=(ambient*.74+direct*1.14)*shade,(ambient*.86+direct)*shade,(ambient*1.18+direct*.8)*shade
                if minimum:
                    m=minimum*(1 if top else .82)
                    lr,lg,lb=max(m,lr),max(m,lg),max(m,lb)
                cr,cg,cb=lr*r,lg*g,lb*b
                if water:
                    wlight=(.34*(1-.85*(1-(.15+.85*(wl+wd*fx))))+(0 if wsun&(1<<i) else .62))*whgt
                    cr=cr*(1-alpha)+tint[0]*wlight*alpha
                    cg=cg*(1-alpha)+tint[1]*wlight*alpha
                    cb=cb*(1-alpha)+tint[2]*wlight*alpha
                line[0]+=cr
                line[1]+=cg
                line[2]+=cb
        return tuple((display((r*.25,g*.25,b*.25)),depth*.25,target,emits,255) for r,g,b in sums)

    def pixel(self,u,v):
        if self.lit or not self.shading:
            return FineScene.pixel(self,u,v)
        k=int(floor(u)),int(round(v*4))
        row=self.rows.get(k)
        if row is None:
            if len(self.rows)>=8192:self.rows.clear()
            row=self.rows[k]=self.row(*k)
        return row[int(round(u*4))%4]


class Guide(Accelerated):
    """Fast lower-resolution pass while the full four-sample tiles bake.

    Use the same palette, transfer function, water absorption, directional
    sunlight and projection as the final pass. Estimate sky at face centres.
    """
    def blocked(self,x,y,z,dx,dy,dz,reach):
        return self.walk(x,y,z,(int(floor(x)),int(floor(y)),int(floor(z))),
                         SUN_INV[dx,dy,dz])

    def face(self,x,y,z,top,fx,fy):
        key=x,y,z,top
        if key not in self.surfaces:
            cover=0
            near=0
            get=self.source.GetTopBlockHeight
            for i,j in ((-1,0),(1,0),(0,-1),(0,1)):
                col=x+i,z+j
                if col not in self.heights:self.heights[col]=get(col)
                h=self.heights[col]
                if h is not None and h>=y:
                    cover+=1 if h>y+1 else .5
                    if self.solid(x+i,y,z+j):near+=1
            self.surfaces[key]=(1-.065*near,1-.20*cover)
        return self.surfaces[key]

    def point(self,u,v):
        key=u,v
        if key not in self.rows:self.rows[key]=self.trace(u,v,0)
        return self.rows[key]

    def guide(self,u,v,step):
        sample=self.point(u,v)
        if not sample:return None
        rgb,depth,hit,emits=sample
        mask=0
        # Match the reference depth test. Comparing bed height to water
        # height would draw every submerged block as a dark square.
        for a,b,bit in ((u-step,v,1),(u+step,v,2),(u,v-step,4),(u,v+step,8)):
            neighbor=self.point(a,b)
            if neighbor and depth-neighbor[1]>1.5:
                mask|=bit
        return display(rgb),hit,emits,64+mask if mask else 0
