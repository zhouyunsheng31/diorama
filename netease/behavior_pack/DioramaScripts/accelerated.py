"""Exact surface sampling for the Java grid. No worker touches the engine."""
from __future__ import division
from math import floor, exp
from DioramaScripts.renderer import C, S, SKY, canonical, MISSING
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
        cache=self.kind_cache
        cached=cache.get(p,MISSING)
        if cached is not MISSING:return cached
        name=self.block(x,y,z)
        if name is None:
            val=None
        else:
            kinds=self.kinds
            k=kinds.get(name)
            if k is None:
                k=kind(name)
                kinds[name]=k
            val=(k==1)
        cache[p]=val
        return val

    def skylight(self,x,y,z):
        key=x,y,z
        sky=self.sky
        cached=sky.get(key,MISSING)
        if cached is not MISSING:return cached
        total=0
        heights=self.heights
        get=self.source.GetTopBlockHeight
        # Use reference DDA for vertices on zero axes (sub-ULP offsets).
        if x==0 or z==0:
            return FineScene.skylight(self,x,y,z)
        max_y=self.max_y
        block=self.block
        cache=self.kind_cache
        kinds=self.kinds
        for path,w in PATHS:
            for dx,dy,dz in path:
                a,b,c=x+dx,y+dy,z+dz
                if b>=max_y:
                    total+=w
                    break
                p=a,c
                h=heights.get(p,MISSING)
                if h is MISSING:
                    h=get(p)
                    heights[p]=h
                if h is None:
                    total+=w
                    break
                if h>=b:
                    kp=a,b,c
                    v=cache.get(kp,MISSING)
                    if v is MISSING:
                        name=block(a,b,c)
                        if name is None:
                            v=None
                        else:
                            k=kinds.get(name)
                            if k is None:
                                k=kind(name)
                                kinds[name]=k
                            v=(k==1)
                        cache[kp]=v
                    if v is None:
                        total+=w
                        break
                    if v:break
            else:
                total+=w
        value=total/TOTAL
        sky[key]=value
        return value

    def occluders(self,x,y,z):
        heights=self.heights
        get=self.source.GetTopBlockHeight
        blocks=[]
        solid=self.solid
        max_y=self.max_y
        for i,j,lo,hi in CONE:
            a,c=x+i,z+j
            p=a,c
            h=heights.get(p,MISSING)
            if h is MISSING:
                h=get(p)
                heights[p]=h
            if h is None:
                return None
            if h<y+lo:continue
            for b in range(y+lo,min(h+1,y+hi+1,max_y)):
                val=solid(a,b,c)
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
        cones=self.cones
        boxes=cones.get(key,MISSING)
        if boxes is MISSING:
            boxes=self.occluders(*key)
            cones[key]=boxes
        if boxes==[]:return 0
        inv=SUN_INV[direction]
        u=x+dx*.25
        walk=self.walk
        if boxes is None:
            mask=0
            if walk(u,y,z,key,inv):mask|=1
            if walk(u+.25,y,z,key,inv):mask|=2
            if walk(u+.5,y,z,key,inv):mask|=4
            if walk(u+.75,y,z,key,inv):mask|=8
            return mask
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
                if span>1e-9 or (abs(span)<=1e-9 and walk(u+k*.25,y,z,key,inv)):
                    mask|=bit
            if mask==15:break
        return mask

    def blocked(self,x,y,z,dx,dy,dz,reach):
        inv=SUN_INV.get((dx,dy,dz)) if reach==40 else None
        if not inv:
            return FineScene.blocked(self,x,y,z,dx,dy,dz,reach)
        key=int(floor(x)),int(floor(y)),int(floor(z))
        cones=self.cones
        boxes=cones.get(key,MISSING)
        if boxes is MISSING:
            boxes=self.occluders(*key)
            cones[key]=boxes
        if boxes is None:
            return self.walk(x,y,z,key,inv)
        if not boxes:return False
        rx,ry,rz=inv
        walk=self.walk
        for a,b,c in boxes:
            tx,ty,tz=(x-a-1)*rx,(b-y)*ry,(c-z)*rz
            start=max(0,tx,ty,tz)
            end=min(tx+rx,ty+ry,tz+rz,40)
            if start<end:return True
            if abs(start-end)<1e-9:
                return walk(x,y,z,key,inv)
        return False

    def walk(self,x,y,z,key,inv):
        # Close walls and incomplete sky queries are cheaper as a direct walk.
        a,b,c=key
        rx,ry,rz=inv
        tx,ty,tz=(x-a)*rx,(b+1-y)*ry,(c+1-z)*rz
        heights=self.heights
        get=self.source.GetTopBlockHeight
        max_y=self.max_y
        cache=self.kind_cache
        blocks=self.blocks
        kinds=self.kinds
        get_block=self.source.GetBlock
        dirty=True
        h=None
        for _ in range(97):
            if b>=max_y:return False
            if dirty:
                p=a,c
                h=heights.get(p,MISSING)
                if h is MISSING:
                    h=get(p)
                    heights[p]=h
                if h is None:return False
                dirty=False
            if h>=b:
                pp=a,b,c
                v=cache.get(pp,MISSING)
                if v is MISSING:
                    raw=blocks.get(pp,MISSING)
                    if raw is MISSING:
                        raw=get_block(pp)
                        if raw and raw[0]:
                            raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                        else:
                            raw=None
                        blocks[pp]=raw
                    if raw is None:
                        v=None
                    else:
                        k=kinds.get(raw)
                        if k is None:
                            k=kind(raw)
                            kinds[raw]=k
                        v=(k==1)
                    cache[pp]=v
                if v is None:return False
                if v:return True
            else:
                # Air in this column: y only rises, so skip all y steps
                # until the next horizontal return or the reach limit.
                while ty<=tx and ty<tz:
                    if ty>40:return False
                    b+=1
                    ty+=ry
                    if b>=max_y:return False
            if tx<ty and tx<tz:
                if tx>40:return False
                a-=1
                tx+=rx
                dirty=True
            elif ty<tz:
                if ty>40:return False
                b+=1
                ty+=ry
            else:
                if tz>40:return False
                c+=1
                tz+=rz
                dirty=True
        return False

    def beam(self,x,v):
        start=self.entry(x,v,self.max_y)
        origin=(v+start*C)/S
        z,y=int(floor(origin)),start-1
        ty,tz=1/S,(origin-z)/C
        t,top=0,True
        water=None
        heights=self.heights
        blocks=self.blocks
        get_h=self.source.GetTopBlockHeight
        get_block=self.source.GetBlock
        kinds=self.kinds
        min_y=self.min_y
        col=(x,z)
        col_h=heights.get(col,MISSING)
        if col_h is MISSING:
            col_h=get_h(col)
            heights[col]=col_h
        while y>=min_y:
            if col_h is None:return None
            if y>col_h:
                name='air'
            else:
                p=(x,y,z)
                value=blocks.get(p,MISSING)
                if value is MISSING:
                    raw=get_block(p)
                    value=canonical(raw[0].split(':')[-1],raw[1] or 0) if raw and raw[0] else None
                    blocks[p]=value
                name=value
            if name is None:return None
            if name!='air':
                k=kinds.get(name)
                if k is None:
                    k=kind(name)
                    kinds[name]=k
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
                col=(x,z)
                col_h=heights.get(col,MISSING)
                if col_h is MISSING:
                    col_h=get_h(col)
                    heights[col]=col_h
        return None

    def row(self,x,py):
        # Only one YZ traversal for four X pixels at each rotated-grid offset.
        v=py*.25
        sums=[[0.,0.,0.] for i in range(4)]
        depth=0.
        emits=False
        beam_fn=self.beam
        emissions=self.emissions
        albedo=self.albedo
        surfaces=self.surfaces
        face=self.face
        shadows=self.shadows
        for index,(dx,dy) in enumerate(AA):
            beam=beam_fn(x,v+dy*.25)
            if beam is None:
                return tuple(FineScene.pixel(self,x+i*.25,v) for i in range(4))
            hit,name,top,hy,hz,water,t=beam
            if not index:target=hit
            _,y,z=hit
            depth+=-S*hy-C*hz
            e=emissions.get(name)
            if e is None:
                e=emission(name)
                emissions[name]=e
            if e:emits=True
            minimum=.35+e/15*.85 if e else 0
            r,g,b=albedo(name,x,y,z,not top)
            by,bz=y+int(top),z+int(not top)
            fy=hz-z if top else hy-y
            key=x,by,bz,top
            if key not in surfaces:face(x,by,bz,top,0,fy)
            ao,sky=surfaces[key]
            al=ao[0]+(ao[2]-ao[0])*fy
            ad=ao[1]+(ao[3]-ao[1])*fy-al
            sl=sky[0]+(sky[2]-sky[0])*fy
            sd=sky[1]+(sky[3]-sky[1])*fy-sl
            shade=(1+.22*max(-1,min(1,(hy-64)/64)))*(1 if top else .82)
            sun_dir=SUNS[index]
            sx,sy,sz=sun_dir
            oy,oz=(by+.0001,hz) if top else (hy,bz+.0001)
            sun=.62*(1 if top else sz/sy)
            shadow=shadows(x,oy,oz,dx,sun_dir)
            if water:
                wx,wy,wz,wt,wh,ws=water
                tint=albedo('water',wx,wy,wz,False)
                wet=wx,wy+1,wz,True
                if wet not in surfaces:face(wx,wy+1,wz,True,0,ws-wz)
                corners=surfaces[wet][1]
                wl=corners[0]+(corners[2]-corners[0])*(ws-wz)
                wd=corners[1]+(corners[3]-corners[1])*(ws-wz)-wl
                wsun=shadows(x,wh+.0001,ws,dx,SUN)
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
        rows=self.rows
        row=rows.get(k)
        if row is None:
            if len(rows)>=8192:rows.clear()
            row=self.row(*k)
            rows[k]=row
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
        surfaces=self.surfaces
        cached=surfaces.get(key)
        if cached is not None:
            return cached
        cover=0
        near=0
        get=self.source.GetTopBlockHeight
        heights=self.heights
        solid=self.solid
        for i,j in ((-1,0),(1,0),(0,-1),(0,1)):
            col=x+i,z+j
            h=heights.get(col,MISSING)
            if h is MISSING:
                h=get(col)
                heights[col]=h
            if h is not None and h>=y:
                cover+=1 if h>y+1 else .5
                if solid(x+i,y,z+j):near+=1
        value=(1-.065*near,1-.20*cover)
        surfaces[key]=value
        return value

    def point(self,u,v):
        key=u,v
        rows=self.rows
        cached=rows.get(key,MISSING)
        if cached is not MISSING:
            return cached
        value=self.trace(u,v,0)
        rows[key]=value
        return value

    def guide(self,u,v,step):
        rows=self.rows
        key=u,v
        sample=rows.get(key,MISSING)
        if sample is MISSING:
            sample=self.trace(u,v,0)
            rows[key]=sample
        if not sample:return None
        rgb,depth,hit,emits=sample
        mask=0
        # Match the reference depth test. Comparing bed height to water
        # height would draw every submerged block as a dark square.
        for a,b,bit in ((u-step,v,1),(u+step,v,2),(u,v-step,4),(u,v+step,8)):
            nk=a,b
            neighbor=rows.get(nk,MISSING)
            if neighbor is MISSING:
                neighbor=self.trace(a,b,0)
                rows[nk]=neighbor
            if neighbor and depth-neighbor[1]>1.5:
                mask|=bit
        if len(rows)>32768:
            rows.clear()
        return display(rgb),hit,emits,64+mask if mask else 0
