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
PATHS_C2=tuple((tuple((dx,dz,dys[0],dys) for dx,dz,dys in cols),w,path) for cols,w,path in PATHS_C)
MISSING=object()
FX4=tuple(tuple((i+dx)*.25 for i in range(4)) for dx,dy in AA)
QUICK=True


class RowBaker(FineScene):
    """Legacy row-by-row accelerated path, kept as the QUICK=False fallback."""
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
        # Per column (x,z): [height, one byte per y from -64 to 319 holding
        # kind+1 (0 unknown, 7 unloaded block)]. One lookup gives both the
        # column height and the block kind through the hot ray loops.
        self.cols={}

    def solid(self,x,y,z):
        i=y+64
        cols=self.cols
        col=(x,z)
        rec=cols.get(col)
        if rec is None:
            heights=self.heights
            h=heights.get(col,MISSING)
            if h is MISSING:
                h=self.source.GetTopBlockHeight(col)
                heights[col]=h
            if h is None:
                return None
            if y>h:
                return False
            rec=[h,None]
            cols[col]=rec
        h,buf=rec
        if y>h:
            return False
        if buf is None:
            buf=bytearray(384)
            rec[1]=buf
        if 0<=i<384:
            v=buf[i]
            if v:
                return True if v==2 else (None if v==7 else False)
            p=x,y,z
            blocks=self.blocks
            raw=blocks.get(p,MISSING)
            if raw is MISSING:
                raw=self.source.GetBlock(p)
                if raw and raw[0]:
                    raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                else:
                    raw=None
                blocks[p]=raw
            if raw is None:
                v=7
            else:
                kinds=self.kinds
                k=kinds.get(raw)
                if k is None:
                    k=kind(raw)
                    kinds[raw]=k
                v=k+1
            buf[i]=v
            return True if v==2 else (None if v==7 else False)
        name=self.block(x,y,z)
        if name is None:
            return None
        kinds=self.kinds
        k=kinds.get(name)
        if k is None:
            k=kind(name)
            kinds[name]=k
        return k==1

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


class Accelerated(RowBaker):
    """Column-oriented sky-view half of the ColumnBaker port.

    Colours and shapes are the same row tracer's; this path shares its work
    down a block column: a skyline of column-top thresholds jumps straight to
    the first column a camera ray can meet, chunk height maxima skip empty
    stretches of the approach, solid runs merge shadow boxes, and sky rays use
    precompressed per-column step lists.  QUICK off in stream.py selects the
    legacy RowBaker; both produce identical tiles (checked by the tile hash
    tests in test_stream.py).
    """

    def __init__(self,*args,**kwargs):
        RowBaker.__init__(self,*args,**kwargs)
        self.pcache={}
        self.cmax={}

    def skylight(self,x,y,z):
        key=x,y,z
        sky=self.sky
        cached=sky.get(key,MISSING)
        if cached is not MISSING:return cached
        total=0
        max_y=self.max_y
        if x==0 or z==0 or y>=max_y-12:
            return FineScene.skylight(self,x,y,z)
        heights=self.heights
        hget=heights.get
        get=self.source.GetTopBlockHeight
        blocks=self.blocks
        bget=blocks.get
        get_block=self.source.GetBlock
        cols=self.cols
        cget=cols.get
        kinds=self.kinds
        miss=MISSING
        for cols_r,w,path in PATHS_C2:
            blocked=False
            unknown=False
            for dx,dz,dy0,dys in cols_r:
                a=x+dx;c=z+dz;p=a,c
                rec=cget(p)
                if rec is None:
                    h=hget(p,miss)
                    if h is miss:
                        h=get(p);heights[p]=h
                    if h is None:
                        unknown=True;break
                    rec=[h,None]
                    cols[p]=rec
                else:
                    h=rec[0]
                if h<y+dy0:
                    continue
                buf=rec[1]
                if buf is None:
                    buf=bytearray(384)
                    rec[1]=buf
                limit=h-y
                for dy in dys:
                    if dy>limit:break
                    b=y+dy
                    if b>=max_y:break
                    i=b+64
                    if 0<=i<384:
                        v=buf[i]
                    else:
                        v=0
                    if v==0:
                        pp=a,b,c
                        raw=bget(pp,miss)
                        if raw is miss:
                            raw=get_block(pp)
                            if raw and raw[0]:
                                raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                            else:
                                raw=None
                            blocks[pp]=raw
                        if raw is None:
                            v=7
                        else:
                            k=kinds.get(raw)
                            if k is None:
                                k=kind(raw);kinds[raw]=k
                            v=k+1
                        if 0<=i<384:buf[i]=v
                    if v==7:
                        unknown=True;break
                    if v==2:
                        blocked=True;break
                if unknown or blocked:break
            if unknown:
                for dx,dy,dz in path:
                    a,b,c=x+dx,y+dy,z+dz
                    if b>=max_y:
                        total+=w;break
                    p=a,c
                    rec=cget(p)
                    if rec is None:
                        h=hget(p,miss)
                        if h is miss:
                            h=get(p);heights[p]=h
                        if h is None:
                            total+=w;break
                        rec=[h,None];cols[p]=rec
                        if h<b:continue
                        buf=bytearray(384);rec[1]=buf
                    else:
                        h=rec[0]
                        if h<b:continue
                        buf=rec[1]
                        if buf is None:
                            buf=bytearray(384);rec[1]=buf
                    i=b+64
                    if 0<=i<384:
                        v=buf[i]
                    else:
                        v=0
                    if v==0:
                        pp=a,b,c
                        raw=bget(pp,miss)
                        if raw is miss:
                            raw=get_block(pp)
                            if raw and raw[0]:
                                raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                            else:
                                raw=None
                            blocks[pp]=raw
                        if raw is None:
                            v=7
                        else:
                            k=kinds.get(raw)
                            if k is None:
                                k=kind(raw);kinds[raw]=k
                            v=k+1
                        if 0<=i<384:buf[i]=v
                    if v==7:
                        total+=w;break
                    if v==2:break
                else:
                    total+=w
            elif not blocked:
                total+=w
        value=total/TOTAL
        sky[key]=value
        return value

    def occluders(self,x,y,z):
        heights=self.heights
        hget=heights.get
        get=self.source.GetTopBlockHeight
        found=[]
        append=found.append
        max_y=self.max_y
        blocks=self.blocks
        bget=blocks.get
        get_block=self.source.GetBlock
        kinds=self.kinds
        cols=self.cols
        cget=cols.get
        miss=MISSING
        for i,j,lo,hi in CONE:
            a=x+i
            c=z+j
            p=a,c
            rec=cget(p)
            if rec is None:
                h=hget(p,miss)
                if h is miss:
                    h=get(p)
                    heights[p]=h
                if h is None:
                    return None
                rec=[h,None];cols[p]=rec
            else:
                h=rec[0]
            if h<y+lo:continue
            buf=rec[1]
            if buf is None:
                buf=bytearray(384);rec[1]=buf
            yhi=y+hi
            if yhi>h:yhi=h
            if yhi>=max_y:yhi=max_y-1
            # Merge consecutive solid blocks of one column into one shadow
            # box; the ray slab test is identical, with far fewer boxes.
            start=None
            end=None
            for b in range(y+lo,yhi+1):
                i2=b+64
                if 0<=i2<384:
                    v=buf[i2]
                else:
                    v=0
                if v==0:
                    pp=a,b,c
                    raw=bget(pp,miss)
                    if raw is miss:
                        raw=get_block(pp)
                        if raw and raw[0]:
                            raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                        else:
                            raw=None
                        blocks[pp]=raw
                    if raw is None:
                        v=7
                    else:
                        k=kinds.get(raw)
                        if k is None:
                            k=kind(raw)
                            kinds[raw]=k
                        v=k+1
                    if 0<=i2<384:buf[i2]=v
                if v==7:return None
                if v==2:
                    if start is None:start=b
                    end=b
                elif start is not None:
                    append((a,start,end,c))
                    start=None
                    if len(found)>32:
                        return (found,False)
            if start is not None:
                append((a,start,end,c))
                if len(found)>32:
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
            if type(boxes) is list:
                boxes=(boxes,True)
            cones[key]=boxes
        if boxes is None:
            inv=SUN_INV[direction]
            a0,b0,c0=key
            h0=self.heights.get((a0,c0),MISSING)
            if h0 is MISSING:
                h0=self.source.GetTopBlockHeight((a0,c0))
                self.heights[(a0,c0)]=h0
            if h0 is None:return 0
            if h0>=b0 and self.solid(a0,b0,c0) is True:
                return 15
            u=x+dx*.25
            mask=0
            walk=self.walk
            if walk(u,y,z,key,inv):mask|=1
            if walk(u+.25,y,z,key,inv):mask|=2
            if walk(u+.5,y,z,key,inv):mask|=4
            if walk(u+.75,y,z,key,inv):mask|=8
            return mask
        known,complete=boxes
        if complete and not known:return 0
        inv=SUN_INV[direction]
        rx,ry,rz=inv
        u=x+dx*.25
        q=.25*rx
        walk=self.walk
        mask=0
        for a,ylo,yhi,c in known:
            ty=(ylo-y)*ry
            tz=(c-z)*rz
            near=ty if ty>tz else tz
            if near<0:near=0
            far=(yhi+1-y)*ry
            f2=tz+rz
            if f2<far:far=f2
            if far>40:far=40
            if near>far:continue
            left=(u-a-1)*rx
            if not mask&1:
                tx=left
                right=tx+rx
                if right>far:right=far
                lo2=near if near>tx else tx
                span=right-lo2
                if span>1e-9 or (abs(span)<=1e-9 and walk(u,y,z,key,inv)):
                    mask|=1
            if not mask&2:
                tx=left+q
                right=tx+rx
                if right>far:right=far
                lo2=near if near>tx else tx
                span=right-lo2
                if span>1e-9 or (abs(span)<=1e-9 and walk(u+.25,y,z,key,inv)):
                    mask|=2
            if not mask&4:
                tx=left+2*q
                right=tx+rx
                if right>far:right=far
                lo2=near if near>tx else tx
                span=right-lo2
                if span>1e-9 or (abs(span)<=1e-9 and walk(u+.5,y,z,key,inv)):
                    mask|=4
            if not mask&8:
                tx=left+3*q
                right=tx+rx
                if right>far:right=far
                lo2=near if near>tx else tx
                span=right-lo2
                if span>1e-9 or (abs(span)<=1e-9 and walk(u+.75,y,z,key,inv)):
                    mask|=8
            if mask==15:break
        if not complete:
            if not mask&1 and walk(u,y,z,key,inv):mask|=1
            if not mask&2 and walk(u+.25,y,z,key,inv):mask|=2
            if not mask&4 and walk(u+.5,y,z,key,inv):mask|=4
            if not mask&8 and walk(u+.75,y,z,key,inv):mask|=8
        return mask

    def walk(self,x,y,z,key,inv):
        a,b,c=key
        rx,ry,rz=inv
        tx,ty,tz=(x-a)*rx,(b+1-y)*ry,(c+1-z)*rz
        heights=self.heights
        get=self.source.GetTopBlockHeight
        hget=heights.get
        max_y=self.max_y
        blocks=self.blocks
        bget=blocks.get
        kinds=self.kinds
        get_block=self.source.GetBlock
        cols=self.cols
        cget=cols.get
        miss=MISSING
        if b>=max_y:return False
        p=a,c
        rec=cget(p)
        if rec is None:
            h=hget(p,miss)
            if h is miss:
                h=get(p)
                heights[p]=h
            if h is None:return False
            rec=[h,None]
            cols[p]=rec
        h,buf=rec
        for _ in range(97):
            if h>=b:
                if buf is None:
                    buf=bytearray(384);rec[1]=buf
                i=b+64
                if 0<=i<384:
                    v=buf[i]
                else:
                    v=0
                if v==0:
                    pp=a,b,c
                    raw=bget(pp,miss)
                    if raw is miss:
                        raw=get_block(pp)
                        if raw and raw[0]:
                            raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                        else:
                            raw=None
                        blocks[pp]=raw
                    if raw is None:
                        v=7
                    else:
                        k=kinds.get(raw)
                        if k is None:
                            k=kind(raw)
                            kinds[raw]=k
                        v=k+1
                    if 0<=i<384:buf[i]=v
                if v==7:return False
                if v==2:return True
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
                rec=cget(p)
                if rec is None:
                    h=hget(p,miss)
                    if h is miss:
                        h=get(p)
                        heights[p]=h
                    if h is None:return False
                    rec=[h,None]
                    cols[p]=rec
                h,buf=rec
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
                rec=cget(p)
                if rec is None:
                    h=hget(p,miss)
                    if h is miss:
                        h=get(p)
                        heights[p]=h
                    if h is None:return False
                    rec=[h,None]
                    cols[p]=rec
                h,buf=rec
        return False

    def entry(self,x,v,start):
        # Same conservative ray-start bound as Scene.entry, but skip whole
        # 16-block z chunks whose highest column cannot raise the bound.
        row=int(floor(v/8))
        key=x,row,start
        bands=self.bands
        cached=bands.get(key,MISSING)
        if cached is not MISSING:
            return cached
        lo=row*8
        last_v=getattr(self,"last_v",lo+8)
        if last_v>lo+8:last_v=lo+8
        south=int(floor((last_v+start*C)/S))
        limit=getattr(self,"min_y",start-112)
        stop=int(floor((lo+limit*C)/S))-1
        ignore=getattr(self,"ignore_distant_unknown",False)
        heights=self.heights
        get=self.source.GetTopBlockHeight
        hget=heights.get
        miss=MISSING
        z=south
        cmax=self.cmax
        while z>=stop:
            zs=(z+1)*S-lo
            if zs < limit*C:
                break
            # Try whole 16-column chunk skip when its highest height cannot beat limit.
            ck=(x,z>>4)
            mx=cmax.get(ck,miss)
            if mx is miss:
                zlo=z&~15
                m=-10**9
                ok=True
                for zz in range(zlo,zlo+16):
                    loc=(x,zz)
                    h=hget(loc,miss)
                    if h is miss:
                        h=get(loc)
                        heights[loc]=h
                    if h is None:
                        ok=False;break
                    if h>m:m=h
                mx=m if ok else None
                cmax[ck]=mx
            if mx is not None and mx+1<=limit:
                z=(z&~15)-1
                continue
            loc=(x,z)
            h=hget(loc,miss)
            if h is miss:
                h=get(loc)
                heights[loc]=h
            if h is not None:
                bound=int(floor(zs/C))+1
                if h+1<bound:
                    bound=h+1
                if bound>limit:
                    limit=bound
            elif not ignore and zs<(start-30)*C:
                if start-30>limit:
                    limit=start-30
            if limit>=start:
                break
            z-=1
        result=limit+1 if limit+1<start else start
        bands[key]=result
        return result

    def beam(self,x,v):
        start=self.entry(x,v,self.max_y)
        origin=(v+start*C)/S
        z,y=int(floor(origin)),start-1
        ty,tz=1/S,(origin-z)/C
        t,top=0,True
        water=None
        heights=self.heights
        hget=heights.get
        blocks=self.blocks
        bget=blocks.get
        get_h=self.source.GetTopBlockHeight
        get_block=self.source.GetBlock
        kinds=self.kinds
        cols=self.cols
        cget=cols.get
        miss=MISSING
        min_y=self.min_y
        col=(x,z)
        rec=cget(col)
        if rec is None:
            col_h=hget(col,miss)
            if col_h is miss:
                col_h=get_h(col)
                heights[col]=col_h
            if col_h is not None:
                rec=[col_h,None]
                cols[col]=rec
            else:
                rec=None
            buf=None
        else:
            col_h,buf=rec
        invS=1/S
        invC=1/C
        pcache=self.pcache
        pkey=(x,start)
        rec2=pcache.get(pkey)
        if rec2 is None:
            zlo=z-48
            zhi=z+48
            arr=[]
            harr=[]
            for zz in range(zlo,zhi+1):
                cp=(x,zz)
                rr=cget(cp)
                if rr is None:
                    hh=hget(cp,miss)
                    if hh is miss:
                        hh=get_h(cp)
                        heights[cp]=hh
                    if hh is not None:
                        cols[cp]=[hh,None]
                else:
                    hh=rr[0]
                if hh is None:
                    arr.append(None); harr.append(None)
                else:
                    arr.append(zz*S-(hh+1)*C); harr.append(hh)
            rec2=(zlo,zhi,arr,harr)
            pcache[pkey]=rec2
        zlo,zhi,arr,harr=rec2
        idx=z-zlo
        if 0<=idx<=zhi-zlo:
            k=z
            while idx>=0:
                cand=arr[idx]
                if cand is None:
                    idx=-2;break
                if cand<v:
                    break
                idx-=1
            if idx>=0:
                target=k-(z-zlo-idx)
                th=harr[idx]
                steps=z-target
                if steps>0:
                    t=tz+(steps-1)*invC
                    tz=t+invC
                    z=target
                    top=False
                    if ty<t:
                        down=int((t-ty)*S)+1
                        if down>0:
                            y-=down
                            ty+=down*invS
                col=(x,z)
                rec=cget(col)
                if rec is None:
                    if th is not None:
                        rec=[th,None]
                        cols[col]=rec
                col_h=th
                buf=rec[1] if rec is not None else None
                if y>col_h:
                    down=y-col_h
                    at=ty+(down-1)*invS
                    if at<tz:
                        y-=down
                        t=at
                        ty=at+invS
                        top=True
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
                    rec=cget(col)
                    if rec is None:
                        col_h=hget(col,miss)
                        if col_h is miss:
                            col_h=get_h(col)
                            heights[col]=col_h
                        if col_h is not None:
                            rec=[col_h,None]
                            cols[col]=rec
                        else:
                            rec=None
                        buf=None
                    else:
                        col_h,buf=rec
                    continue
            i=y+64
            if buf is None:
                buf=bytearray(384)
                rec=cget(col)
                if rec is not None and rec[1] is None:
                    rec[1]=buf
                elif col_h is not None:
                    cols[col]=[col_h,buf]
            if 0<=i<384:
                value=buf[i]
            else:
                value=0
            if value==0:
                p=(x,y,z)
                raw=bget(p,miss)
                if raw is miss:
                    raw=get_block(p)
                    if raw and raw[0]:
                        raw=canonical(raw[0].split(':')[-1],raw[1] or 0)
                    else:
                        raw=None
                    blocks[p]=raw
                if raw is None:
                    value=7
                else:
                    k=kinds.get(raw)
                    if k is None:
                        k=kind(raw)
                        kinds[raw]=k
                    value=k+1
                if 0<=i<384:
                    buf[i]=value
            if value==7:return None
            if value==2:
                p=(x,y,z)
                name=bget(p,miss)
                if name is miss:
                    name=get_block(p)
                    if name and name[0]:
                        name=canonical(name[0].split(':')[-1],name[1] or 0)
                    else:
                        name=None
                    blocks[p]=name
                if name is None:return None
                return (x,y,z),name,top,start-t*S,origin-t*C,water,t
            if value==3:
                if water is None:water=x,y,z,t,start-t*S,origin-t*C
            elif value!=1:
                return None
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
                rec=cget(col)
                if rec is None:
                    col_h=hget(col,miss)
                    if col_h is miss:
                        col_h=get_h(col)
                        heights[col]=col_h
                    if col_h is not None:
                        rec=[col_h,None]
                        cols[col]=rec
                    else:
                        rec=None
                    buf=None
                else:
                    col_h,buf=rec
        return None

    def row(self,x,py):
        # Only one YZ traversal for four X pixels at each rotated-grid offset.
        # The four shaded samples are unrolled into scalar accumulators so the
        # hot interior keeps every value in local variables.
        v=py*.25
        s0r=s0g=s0b=s1r=s1g=s1b=0.0
        s2r=s2g=s2b=s3r=s3g=s3b=0.0
        depth=0.
        emits=False
        beam_fn=self.beam
        emissions=self.emissions
        albedo=self.albedo
        surfaces=self.surfaces
        face=self.face
        shadows=self.shadows
        display_fn=display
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
            hv=(hy-64)/64
            if hv>1:hv=1
            elif hv<-1:hv=-1
            shade=(1+.22*hv)*(1 if top else .82)
            sun_dir=SUNS[index]
            sx,sy,sz=sun_dir
            oy,oz=(by+.0001,hz) if top else (hy,bz+.0001)
            sun=.62*(1 if top else sz/sy)
            shadow=shadows(x,oy,oz,dx,sun_dir)
            fx0=(0+dx)*.25
            fx1=(1+dx)*.25
            fx2=(2+dx)*.25
            fx3=(3+dx)*.25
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
                whv=(wy+1-64)/64
                if whv>1:whv=1
                elif whv<-1:whv=-1
                whgt=1+.22*whv
                alpha=max(.5,min(.94,1-exp(-.2*max(0,t-wt))))
            if water is None and not minimum:
                fx=fx0
                direct=0 if shadow&1 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                s0r+=(ambient*.74+direct*1.14)*shade*r
                s0g+=(ambient*.86+direct)*shade*g
                s0b+=(ambient*1.18+direct*.8)*shade*b
                fx=fx1
                direct=0 if shadow&2 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                s1r+=(ambient*.74+direct*1.14)*shade*r
                s1g+=(ambient*.86+direct)*shade*g
                s1b+=(ambient*1.18+direct*.8)*shade*b
                fx=fx2
                direct=0 if shadow&4 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                s2r+=(ambient*.74+direct*1.14)*shade*r
                s2g+=(ambient*.86+direct)*shade*g
                s2b+=(ambient*1.18+direct*.8)*shade*b
                fx=fx3
                direct=0 if shadow&8 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                s3r+=(ambient*.74+direct*1.14)*shade*r
                s3g+=(ambient*.86+direct)*shade*g
                s3b+=(ambient*1.18+direct*.8)*shade*b
            else:
                minimum_side=minimum*(1 if top else .82)
                fx=fx0
                direct=0 if shadow&1 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                lr=(ambient*.74+direct*1.14)*shade
                lg=(ambient*.86+direct)*shade
                lb=(ambient*1.18+direct*.8)*shade
                if minimum:
                    if minimum_side>lr:lr=minimum_side
                    if minimum_side>lg:lg=minimum_side
                    if minimum_side>lb:lb=minimum_side
                cr, cg, cb=lr*r,lg*g,lb*b
                if water:
                    wlight=(.34*(1-.85*(1-(.15+.85*(wl+wd*fx))))+(0 if wsun&1 else .62))*whgt
                    cr=cr*(1-alpha)+tint[0]*wlight*alpha
                    cg=cg*(1-alpha)+tint[1]*wlight*alpha
                    cb=cb*(1-alpha)+tint[2]*wlight*alpha
                s0r+=cr
                s0g+=cg
                s0b+=cb
                fx=fx1
                direct=0 if shadow&2 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                lr=(ambient*.74+direct*1.14)*shade
                lg=(ambient*.86+direct)*shade
                lb=(ambient*1.18+direct*.8)*shade
                if minimum:
                    if minimum_side>lr:lr=minimum_side
                    if minimum_side>lg:lg=minimum_side
                    if minimum_side>lb:lb=minimum_side
                cr, cg, cb=lr*r,lg*g,lb*b
                if water:
                    wlight=(.34*(1-.85*(1-(.15+.85*(wl+wd*fx))))+(0 if wsun&2 else .62))*whgt
                    cr=cr*(1-alpha)+tint[0]*wlight*alpha
                    cg=cg*(1-alpha)+tint[1]*wlight*alpha
                    cb=cb*(1-alpha)+tint[2]*wlight*alpha
                s1r+=cr
                s1g+=cg
                s1b+=cb
                fx=fx2
                direct=0 if shadow&4 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                lr=(ambient*.74+direct*1.14)*shade
                lg=(ambient*.86+direct)*shade
                lb=(ambient*1.18+direct*.8)*shade
                if minimum:
                    if minimum_side>lr:lr=minimum_side
                    if minimum_side>lg:lg=minimum_side
                    if minimum_side>lb:lb=minimum_side
                cr, cg, cb=lr*r,lg*g,lb*b
                if water:
                    wlight=(.34*(1-.85*(1-(.15+.85*(wl+wd*fx))))+(0 if wsun&4 else .62))*whgt
                    cr=cr*(1-alpha)+tint[0]*wlight*alpha
                    cg=cg*(1-alpha)+tint[1]*wlight*alpha
                    cb=cb*(1-alpha)+tint[2]*wlight*alpha
                s2r+=cr
                s2g+=cg
                s2b+=cb
                fx=fx3
                direct=0 if shadow&8 else sun
                ambient=.34*(al+ad*fx)*(1-.85*(1-(.15+.85*(sl+sd*fx))))
                lr=(ambient*.74+direct*1.14)*shade
                lg=(ambient*.86+direct)*shade
                lb=(ambient*1.18+direct*.8)*shade
                if minimum:
                    if minimum_side>lr:lr=minimum_side
                    if minimum_side>lg:lg=minimum_side
                    if minimum_side>lb:lb=minimum_side
                cr, cg, cb=lr*r,lg*g,lb*b
                if water:
                    wlight=(.34*(1-.85*(1-(.15+.85*(wl+wd*fx))))+(0 if wsun&8 else .62))*whgt
                    cr=cr*(1-alpha)+tint[0]*wlight*alpha
                    cg=cg*(1-alpha)+tint[1]*wlight*alpha
                    cb=cb*(1-alpha)+tint[2]*wlight*alpha
                s3r+=cr
                s3g+=cg
                s3b+=cb
        half=depth*.25
        q=.25
        return ((display_fn((s0r*q,s0g*q,s0b*q)),half,target,emits,255),
                (display_fn((s1r*q,s1g*q,s1b*q)),half,target,emits,255),
                (display_fn((s2r*q,s2g*q,s2b*q)),half,target,emits,255),
                (display_fn((s3r*q,s3g*q,s3b*q)),half,target,emits,255))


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
