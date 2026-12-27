"""Progressive, lossless near-view pass shared by the HUD and world map."""
from __future__ import division
from math import floor
from collections import OrderedDict
from DioramaScripts.fidelity import INK
from DioramaScripts import accelerated
from DioramaScripts.accelerated import Accelerated, RowBaker
from DioramaScripts.atlas import SCALES
from DioramaScripts.renderer import mix, ReadPause
from DioramaScripts.mapping import slime_chunk

EDGE=16
NEXT_FRAME=object()
_MISSING=object()


def check_layout(node,x,y,w,h):
    for method,expected in (('GetSize',(w,h)),('GetPosition',(x,y))):
        read=getattr(node,method,None)
        if read:
            actual=read()
            if not actual or len(actual)!=2 or any(abs(a-b)>.01 for a,b in zip(actual,expected)):
                raise ValueError('detail %s mismatch: %r vs %r'%(method,actual,expected))



def rectangles(rows):
    # Merge only identical colours, first along X, then along Y.
    active={}
    out=[]
    append=out.append
    for y,row in enumerate(rows):
        new={}
        n=len(row)
        x=0
        while x<n:
            c=row[x]
            end=x+1
            while end<n and row[end]==c:
                end+=1
            if c is not None:
                k=x,end-x,c
                y0=active.pop(k,None)
                if y0 is None:
                    y0=y
                new[k]=y0
            x=end
        for k,y0 in active.items():
            append((k[0],y0,k[1],y-y0,k[2]))
        active=new
    total=len(rows)
    for k,y0 in active.items():
        append((k[0],y0,k[1],total-y0,k[2]))
    return out


class Raster(object):
    def __init__(self,scene):
        self.scene=scene
        self.raw=OrderedDict()
        self.bits={}

    def tile(self,x0,y0,w,h):
        raw=self.raw
        bits=self.bits
        pixel=self.scene.pixel
        missing=_MISSING
        pending=0
        for y in range(y0-1,y0+h+1):
            for x in range(x0-1,x0+w+1):
                key=x,y
                p=raw.pop(key,missing)
                if p is missing:
                    while True:
                        try:
                            raw[key]=pixel(x*.25,y*.25)
                            break
                        except ReadPause:
                            yield NEXT_FRAME
                    bits[key]=getattr(self.scene,'last_bits',0)
                    if len(raw)>8192:
                        old,_=raw.popitem(last=False)
                        bits.pop(old,None)
                    # Check deadlines once every few pixels rather than on
                    # every pixel; rows still yield below and native reads
                    # still pause the generator at once.
                    pending+=1
                    if pending>=4:
                        pending=0
                        yield None
                else:
                    raw[key]=p
                    b=bits.pop(key,0)
                    bits[key]=b
        # Index three rows once instead of rehashing four coordinate pairs
        # per pixel. Hold the neighbourhood during outlining.
        xs=range(x0-1,x0+w+1)
        above=[raw[x,y0-1] for x in xs]
        current=[raw[x,y0] for x in xs]
        for y in range(y0,y0+h):
            row=[]
            below=[raw[x,y+1] for x in xs]
            for i in range(1,w+1):
                p=current[i]
                if p:
                    depth=p[1]
                    left,right,up,down=current[i-1],current[i+1],above[i],below[i]
                    if ((left and depth-left[1]>1.5) or (right and depth-right[1]>1.5) or
                            (up and depth-up[1]>1.5) or (down and depth-down[1]>1.5)):
                        c=p[0]
                        color=(INK[c[0]],INK[c[1]],INK[c[2]])
                    else:
                        color=p[0]
                    row.append((color,p[2],p[3],p[4],bits.get((x0+i-1,y),0)))
                else:
                    row.append(None)
            above,current=current,below
            yield row


def tiles(x0,y0,w,h):
    result=[]
    for y in range(y0//EDGE*EDGE,y0+h,EDGE):
        for x in range(x0//EDGE*EDGE,x0+w,EDGE):
            a,b=max(x,x0),max(y,y0)
            result.append((a,b,min(x+EDGE,x0+w)-a,min(y+EDGE,y0+h)-b))
    return sorted(result,key=lambda t:(2*t[0]+t[2]-2*x0-w)**2+(2*t[1]+t[3]-2*y0-h)**2)


class Detail(object):
    def __init__(self,hud):
        self.hud=hud
        self.panel=hud.ctrl('/map/detail')
        self.pool=[]
        self.cache=OrderedDict()
        self.task=self.key=None
        self.since=0
        self.progress=0
        self.disabled=False
        self.panel.SetVisible(False)

    def reset(self,clear=False):
        if self.key is not None:
            self.panel.SetVisible(False)
        self.task=self.key=None
        self.progress=0
        if clear:
            self.cache.clear()

    def begin(self,frame,unit,now,edited):
        v=frame.view
        scale=SCALES[v.zoom]
        if edited:
            self.reset(True)
        if self.disabled or scale>1 or not frame.opt['quality']:
            self.reset()
            return
        w,h=int(v.w*scale*4),int(v.h*scale*4)
        x0,y0=int(round(v.u*4))-w//2,int(round(v.v*4))-h//2
        key=(frame.name,x0,y0,w,h,tuple(sorted(frame.opt.items())),int(frame.night*8),frame.lighting)
        if key==self.key and now-self.since<45:
            return
        self.since=now
        self.reset()
        self.key=key
        self.task=self.generate(frame,x0,y0,w,h,unit,now)

    def generate(self,frame,x0,y0,w,h,unit,now):
        base=frame.scene
        cls=Accelerated if accelerated.QUICK else RowBaker
        scene=cls(base.source,base.cut,base.roof,base.biome,base.lights,True,base.shading)
        scene.min_y=-64 if frame.dim==0 else 0
        scene.max_y=320 if frame.dim==0 else (128 if frame.dim==1 else 256)
        scene.heights,scene.blocks,scene.biomes=base.heights,base.blocks,base.biomes
        view=frame.view
        ratio=view.w*unit/w
        raster=Raster(scene)
        cells=tiles(x0,y0,w,h)
        for index,(x,y,tw,th) in enumerate(cells):
            k=(frame.name,x,y,tw,th,base.shading,frame.lighting)
            cached=self.cache.pop(k,None)
            if cached and now-cached[0]<45:
                rows=cached[1]
                self.cache[k]=cached
            else:
                rows=[]
                for row in raster.tile(x,y,tw,th):
                    if row is not None:
                        rows.append(row)
                    yield
                if all(p is not None for row in rows for p in row):
                    self.cache[k]=now,rows
                    if len(self.cache)>256:
                        self.cache.popitem(last=False)
            colors=[]
            for j,row in enumerate(rows):
                line=[]
                for i,p in enumerate(row):
                    if not p:
                        line.append(None)
                        continue
                    color,hit,emits,alpha=p[:4]
                    if frame.night and frame.opt['night'] and not emits:
                        color=mix(color,(15,24,53),frame.night*(1-scene.glow(hit[0],hit[1]+1,hit[2]))*.64)
                    bits=(p[4] if len(p)>4 else 0)
                    if frame.opt['grid'] and (bits&3 or (len(p)<=4 and (hit[0]%16==0 or hit[2]%16==0))):
                        color=mix(color,(255,255,255),160.0/255)
                    elif frame.opt['danger'] and scene.lights and scene.dark(*hit):
                        color=mix(color,(255,40,40),.48)
                    elif frame.opt['slime'] and frame.dim==0:
                        chunk=hit[0]//16,hit[2]//16
                        if chunk not in frame.slime:
                            frame.slime[chunk]=slime_chunk(*chunk)
                        if frame.slime[chunk]:
                            color=mix(color,(80,240,64),112.0/255)
                    if x+i==x0+w//2 and y+j==y0+h//2:
                        frame.targets[view.w//2,view.h//2]=hit
                    line.append(color+(alpha,))
                colors.append(line)
            runs=list(rectangles(colors))
            if index>=len(self.pool):
                group=self.hud.CreateChildControl('diorama_cn.tile','t%d'%index,self.panel,False)
                if not group:
                    raise ValueError('tile panel unavailable')
                self.pool.append((group,[]))
            group,nodes=self.pool[index]
            group.SetVisible(False,False)
            group.SetPosition(((x-x0)*ratio,(y-y0)*ratio))
            group.SetSize((tw*ratio,th*ratio))
            for n,(i,j,rw,rh,color) in enumerate(runs):
                if n>=len(nodes):
                    ctrl=self.hud.CreateChildControl('diorama_cn.cell','s%d'%n,group,False)
                    if not ctrl:
                        raise ValueError('colour rectangle unavailable')
                    nodes.append(ctrl)
                node=nodes[n]
                node.SetPosition((i*ratio,j*ratio))
                node.SetSize((rw*ratio,rh*ratio))
                node.asImage().SetSpriteColor(tuple(c/255 for c in color[:3]))
                node.SetAlpha(color[3]/255)
                node.SetVisible(True,False)
                yield
            for node in nodes[len(runs):]:
                node.SetVisible(False,False)
            if not index:
                for old,_ in self.pool[1:]:
                    old.SetVisible(False,False)
                self.panel.SetVisible(True,False)
            group.SetVisible(True,False)
            # ModSDK 3.10: CreateChildControl(...,False) defers layout.
            # Commit one batch, then read geometry. At most one sync per Update.
            self.hud.UpdateScreen(True)
            check_layout(group,(x-x0)*ratio,(y-y0)*ratio,tw*ratio,th*ratio)
            if runs:
                for idx in {0,len(runs)//2,len(runs)-1}:
                    i,j,rw,rh,_=runs[idx]
                    check_layout(nodes[idx],i*ratio,j*ratio,rw*ratio,rh*ratio)
            self.progress=int(100*(index+1)/len(cells))
            yield NEXT_FRAME

    def step(self,clock):
        if self.task is None:
            return
        start=clock()
        try:
            for _ in range(160):
                if next(self.task) is NEXT_FRAME:
                    return
                if clock()-start>.009:
                    return
        except StopIteration:
            self.task=None
            self.since=clock()
        except Exception as exc:
            self.reset(True)
            self.disabled=True
            print('[DioramaCN] detail disabled: %r'%exc)
