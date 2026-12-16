"""Exact surface sampling for the Java grid. No worker touches the engine."""
from __future__ import division
from math import floor, exp
from DioramaScripts.renderer import C, S, SKY, canonical, MISSING
from DioramaScripts.fidelity import (AA, SUN, SUNS, TOTAL, FineScene, kind,
                                      emission, display, AO, DIRECTIONS, bilinear)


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


def sky_paths(base=32):
    # Translate a vertex by integer coordinates only. Axial rays must keep
    # the same half-open boundary rule as FineScene.blocked.
    out=[]
    for dx,dy,dz,w in SKY:
        origin=[base+a*.001 for a in (dx,dy,dz)]
        cell=[int(floor(v)) for v in origin]
        step=[1 if a>0 else -1 for a in (dx,dy,dz)]
        dt=[abs(1/a) if a else 1e100 for a in (dx,dy,dz)]
        times=[abs(cell[i]+(a>0)-origin[i])/abs(a) if a else 1e100 for i,a in enumerate((dx,dy,dz))]
        path=[]
        while True:
            path.append(tuple(v-base for v in cell))
            tx,ty,tz=times
            axis=0 if tx<ty and tx<tz else (1 if ty<tz else 2)
            if times[axis]>12:break
            cell[axis]+=step[axis]
            times[axis]+=dt[axis]
        out.append((tuple(path),w))
    return out


PATHS=sky_paths(32)


def compress_paths(paths):
    # Same rays, grouped by the column they sample so each column's height
    # is fetched once. With loaded terrain the order of steps within a ray
    # cannot change whether any of them is solid.
    out=[]
    for path,w in paths:
        cols=[]
        index={}
        for dx,dy,dz in path:
            key=(dx,dz)
            entry=index.get(key)
            if entry is None:
                entry=(dx,dz,[dy])
                index[key]=entry
                cols.append(entry)
            else:
                entry[2].append(dy)
        compressed=tuple((dx,dz,tuple(sorted(dys))) for dx,dz,dys in cols)
        out.append((compressed,w,path))
    return tuple(out)


PATHS_C=compress_paths(PATHS)
MISSING=object()


class Accelerated(FineScene):
    """Batch four adjacent pixels. North-facing rays never change their X column."""
    def __init__(self,*args,**kwargs):
        FineScene.__init__(self,*args,**kwargs)
        self.cones={}
        self.rows={}
        self.bits={}
        self._row_bits=(0,0,0,0)
        self.last_bits=0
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

    def face(self,x,y,z,top,fx,fy):
        key=x,y,z,top
        surfaces=self.surfaces
        cached=surfaces.get(key)
        if cached is not None:
            ao,sky=cached
            return bilinear(ao,fx,fy),bilinear(sky,fx,fy) if sky else 0
        solid=self.solid
        ao=[]
        sky=[]
        if top:
            for i,j in DIRECTIONS:
                left=solid(x+i,y,z) is True
                up=solid(x,y,z+j) is True
                if left and up:
                    ao.append(AO[0])
                else:
                    diag=solid(x+i,y,z+j) is True
                    ao.append(AO[3-left-up-diag])
                if not self.lit:
                    sky.append(self.skylight(x+(i>0),y,z+(j>0)))
        else:
            for i,j in DIRECTIONS:
                left=solid(x+i,y,z) is True
                up=solid(x,y+j,z) is True
                if left and up:
                    ao.append(AO[0])
                else:
                    diag=solid(x+i,y+j,z) is True
                    ao.append(AO[3-left-up-diag])
                if not self.lit:
                    sky.append(self.skylight(x+(i>0),y+(j>0),z))
        surfaces[key]=ao,sky
        return bilinear(ao,fx,fy),bilinear(sky,fx,fy) if sky else 0

    def skylight(self,x,y,z):
        key=x,y,z
        sky=self.sky
        cached=sky.get(key,MISSING)
        if cached is not MISSING:return cached
        total=0
        heights=self.heights
        get=self.source.GetTopBlockHeight
        # Vertices on zero axes need the reference DDA for sub-ULP offsets.
        max_y=self.max_y
        if x==0 or z==0 or y>=max_y-12:
            return FineScene.skylight(self,x,y,z)
        paths=PATHS_C
        block=self.block
        cache=self.kind_cache
        kinds=self.kinds
        for cols,w,path in paths:
            blocked=False
            unknown=False
            for dx,dz,dys in cols:
                a=x+dx;c=z+dz
                p=a,c
                h=heights.get(p,MISSING)
                if h is MISSING:
                    h=get(p)
                    heights[p]=h
                if h is None:
                    unknown=True
                    break
                if h<y+dys[0]:
                    continue
                limit=h-y
                for dy in dys:
                    if dy>limit:
                        break
                    b=y+dy
                    if b>=max_y:
                        break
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
                        unknown=True
                        break
                    if v:
                        blocked=True
                        break
                if unknown or blocked:
                    break
            if unknown:
                # Unloaded columns or unknown blocks: preserve the exact
                # step-by-step early-out rule of the reference ray.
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
                        if v:
                            break
                else:
                    total+=w
            elif not blocked:
                total+=w
        value=total/TOTAL
        sky[key]=value
        return value

    def occluders(self,x,y,z):
        heights=self.heights
        get=self.source.GetTopBlockHeight
        found=[]
        append=found.append
        max_y=self.max_y
        cache=self.kind_cache
        blocks=self.blocks
        get_block=self.source.GetBlock
        kinds=self.kinds
        hget=heights.get
        miss=MISSING
        for i,j,lo,hi in CONE:
            a=x+i
            c=z+j
            p=a,c
            h=hget(p,miss)
            if h is miss:
                h=get(p)
                heights[p]=h
            if h is None:
                return None
            if h<y+lo:continue
            yhi=y+hi
            if yhi>h:yhi=h
            if yhi>=max_y:yhi=max_y-1
            for b in range(y+lo,yhi+1):
                pp=a,b,c
                val=cache.get(pp,miss)
                if val is miss:
                    raw=blocks.get(pp,miss)
                    if raw is miss:
                        raw=get_block(pp)
                        if raw and raw[0]:
                            raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                        else:
                            raw=None
                        blocks[pp]=raw
                    if raw is None:
                        val=None
                    else:
                        k=kinds.get(raw)
                        if k is None:
                            k=kind(raw)
                            kinds[raw]=k
                        val=(k==1)
                    cache[pp]=val
                if val is None:return None
                if val:
                    append((a,b,c))
                    if len(found)>32:
                        # Known blockers are sound for the rays they cover;
                        # rays they miss still get a direct walk.
                        return (found,False)
        return found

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
        inv=SUN_INV[direction]
        u=x+dx*.25
        walk=self.walk
        if boxes is None:
            a0,b0,c0=key
            h0=self.heights.get((a0,c0),MISSING)
            if h0 is MISSING:
                h0=self.source.GetTopBlockHeight((a0,c0))
                self.heights[(a0,c0)]=h0
            if h0 is None:return 0
            if h0>=b0 and self.solid(a0,b0,c0) is True:
                return 15
            mask=0
            if walk(u,y,z,key,inv):mask|=1
            if walk(u+.25,y,z,key,inv):mask|=2
            if walk(u+.5,y,z,key,inv):mask|=4
            if walk(u+.75,y,z,key,inv):mask|=8
            return mask
        if type(boxes) is tuple:
            known,complete=boxes
        else:
            known=boxes
            complete=True
        if complete and not known:return 0
        rx,ry,rz=inv
        mask=0
        for a,b,c in known:
            ty=(b-y)*ry
            tz=(c-z)*rz
            near=ty if ty>tz else tz
            if near<0:near=0
            far=ty+ry
            f2=tz+rz
            if f2<far:far=f2
            if far>40:far=40
            if near>far:continue
            left=(u-a-1)*rx
            for k in range(4):
                bit=1<<k
                if mask&bit:continue
                tx=left+k*(.25*rx)
                right=tx+rx
                if right>far:right=far
                lo2=near if near>tx else tx
                span=right-lo2
                if span>1e-9 or (abs(span)<=1e-9 and walk(u+k*.25,y,z,key,inv)):
                    mask|=bit
            if mask==15:break
        if not complete:
            if not mask&1 and walk(u,y,z,key,inv):mask|=1
            if not mask&2 and walk(u+.25,y,z,key,inv):mask|=2
            if not mask&4 and walk(u+.5,y,z,key,inv):mask|=4
            if not mask&8 and walk(u+.75,y,z,key,inv):mask|=8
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
        if type(boxes) is tuple:
            known,complete=boxes
        else:
            known=boxes
            complete=True
        if complete and not known:return False
        rx,ry,rz=inv
        walk=self.walk
        for a,b,c in known:
            tx=(x-a-1)*rx
            ty=(b-y)*ry
            tz=(c-z)*rz
            start=tx if tx>ty else ty
            if tz>start:start=tz
            if start<0:start=0
            end=tx+rx
            e2=ty+ry
            if e2<end:end=e2
            e2=tz+rz
            if e2<end:end=e2
            if end>40:end=40
            if start<end:return True
            if abs(start-end)<1e-9:
                return walk(x,y,z,key,inv)
        if not complete:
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
        if b>=max_y:return False
        p=a,c
        h=heights.get(p,MISSING)
        if h is MISSING:
            h=get(p)
            heights[p]=h
        if h is None:return False
        for _ in range(97):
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
                p=a,c
                h=heights.get(p,MISSING)
                if h is MISSING:
                    h=get(p)
                    heights[p]=h
                if h is None:return False
            elif ty<tz:
                if ty>40:return False
                b+=1
                ty+=ry
                if b>=max_y:return False
            else:
                if tz>40:return False
                c+=1
                tz+=rz
                p=a,c
                h=heights.get(p,MISSING)
                if h is MISSING:
                    h=get(p)
                    heights[p]=h
                if h is None:return False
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
        invS=1/S
        invC=1/C
        while y>=min_y:
            if col_h is None:return None
            if y>col_h:
                # Empty sky above this column: take all y steps at once.
                while ty<tz and y>col_h and y>=min_y:
                    y-=1
                    t=ty
                    ty+=invS
                    top=True
                if y<min_y:return None
                if y>col_h:
                    z-=1
                    t=tz
                    tz+=invC
                    top=False
                    col=(x,z)
                    col_h=heights.get(col,MISSING)
                    if col_h is MISSING:
                        col_h=get_h(col)
                        heights[col]=col_h
                    continue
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
                ty+=invS
                top=True
            else:
                z-=1
                t=tz
                tz+=invC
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
            if not index:
                target=hit
                hx,hyb,hzb=hit
                hfz=hz-(hzb+(0 if top else 1))
                wb=1 if ((hx&15)==0) else 0
                nb=2 if (top and (hzb&15)==0 and hfz<1.0/(4*S)) else 0
                self._row_bits=(wb|nb, nb, nb, nb)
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
            corners=surfaces.get(key)
            if corners is None:
                face(x,by,bz,top,0,fy)
                corners=surfaces[key]
            ao,sky=corners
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
                wc=surfaces.get(wet)
                if wc is None:
                    face(wx,wy+1,wz,True,0,ws-wz)
                    wc=surfaces[wet]
                corners=wc[1]
                wl=corners[0]+(corners[2]-corners[0])*(ws-wz)
                wd=corners[1]+(corners[3]-corners[1])*(ws-wz)-wl
                wsun=shadows(x,wh+.0001,ws,dx,SUN)
                whgt=1+.22*max(-1,min(1,(wy+1-64)/64))
                alpha=max(.5,min(.94,1-exp(-.2*max(0,t-wt))))
            if water is None and not minimum:
                for i in range(4):
                    fx=(i+dx)*.25
                    direct=0 if shadow&(1<<i) else sun
                    ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                    line=sums[i]
                    line[0]+=(ambient*.74+direct*1.14)*shade*r
                    line[1]+=(ambient*.86+direct)*shade*g
                    line[2]+=(ambient*1.18+direct*.8)*shade*b
            else:
                minimum_side=minimum*(1 if top else .82)
                for i,line in enumerate(sums):
                    fx=(i+dx)*.25
                    direct=0 if shadow&(1<<i) else sun
                    ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                    lr,lg,lb=(ambient*.74+direct*1.14)*shade,(ambient*.86+direct)*shade,(ambient*1.18+direct*.8)*shade
                    if minimum:
                        lr,lg,lb=max(minimum_side,lr),max(minimum_side,lg),max(minimum_side,lb)
                    cr,cg,cb=lr*r,lg*g,lb*b
                    if water:
                        wlight=(.34*(1-.85*(1-(.15+.85*(wl+wd*fx))))+(0 if wsun&(1<<i) else .62))*whgt
                        cr=cr*(1-alpha)+tint[0]*wlight*alpha
                        cg=cg*(1-alpha)+tint[1]*wlight*alpha
                        cb=cb*(1-alpha)+tint[2]*wlight*alpha
                    line[0]+=cr
                    line[1]+=cg
                    line[2]+=cb
        half=depth*.25
        s0,s1,s2,s3=sums
        return ((display((s0[0]*.25,s0[1]*.25,s0[2]*.25)),half,target,emits,255),
                (display((s1[0]*.25,s1[1]*.25,s1[2]*.25)),half,target,emits,255),
                (display((s2[0]*.25,s2[1]*.25,s2[2]*.25)),half,target,emits,255),
                (display((s3[0]*.25,s3[1]*.25,s3[2]*.25)),half,target,emits,255))

    def pixel(self,u,v):
        if self.lit or not self.shading:
            self.last_bits=0
            return FineScene.pixel(self,u,v)
        k=int(floor(u)),int(round(v*4))
        rows=self.rows
        row=rows.get(k)
        if row is None:
            if len(rows)>=8192:
                rows.clear(); self.bits.clear()
            row=self.row(*k)
            rows[k]=row
            self.bits[k]=self._row_bits
        idx=int(round(u*4))%4
        bits=self.bits.get(k)
        self.last_bits=bits[idx] if bits else 0
        return row[idx]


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
