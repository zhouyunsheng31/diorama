"""World-anchored, interruptible original-quality map for both screens."""
from __future__ import division
from collections import OrderedDict
from DioramaScripts.detail import EDGE, Raster, check_layout, rectangles, NEXT_FRAME
from DioramaScripts import accelerated
from DioramaScripts.accelerated import Accelerated, RowBaker
from DioramaScripts.renderer import S,C,mix
from DioramaScripts.mapping import slime_chunk


class Bank(object):
    """Only immutable uncomposited pixels cross the HUD / world map boundary."""
    def __init__(self):
        self.tiles=OrderedDict()
        self.revision=0

    def change(self,patches):
        self.revision+=1
        # A block affects its silhouette and sun/sky occlusion downrange.
        for key in list(self.tiles):
            x,y=key[-2:]
            if any(abs(x*.25+2-u)<38 and abs(y*.25+2-v)<40 for u,v in patches):
                del self.tiles[key]

    def get(self,key,now):
        record=self.tiles.pop(key,None)
        if record and record[0]>now:
            self.tiles[key]=record
            return record

    def put(self,key,rows,now):
        complete=all(p and p[3]==255 for row in rows for p in row)
        record=(now+(45 if complete else 1),rows,complete)
        self.tiles[key]=record
        if len(self.tiles)>1152:
            self.tiles.popitem(last=False)
        return record


def resolve(rows,step):
    if step==1:return rows
    out=[]
    for j in range(0,EDGE,step):
        line=[]
        for i in range(0,EDGE,step):
            pixels=[p for row in rows[j:j+step] for p in row[i:i+step] if p]
            if not pixels:
                line.append(None)
                continue
            n=len(pixels)
            line.append(tuple((sum(c)+n//2)//n for c in zip(*pixels)))
        out.append(line)
    return out


class Layer(object):
    def __init__(self,group):
        self.group=group
        self.nodes=[]
        self.states=[]
        self.checked=set()
        self.group_checked=False
        self.last=[]
        self.where=self.size=None
        self.identity=None
        self.visible=False
        self.record=None
        self.reuse_key=None

    def move(self,where):
        if self.where!=where:
            self.group_checked=False
            self.group.SetPosition(where)
            self.where=where

    def hide(self):
        if self.visible:
            self.group.SetVisible(False,False)
            self.visible=False

    def draw(self,hud,lines,step,ratio):
        # Never expose a partly rewritten group. Children retain geometry and
        # colour between uses. No immediate UI traversal per rectangle.
        runs=rectangles(resolve(lines,step))
        size=ratio*step
        used=len(self.last)
        new=[]
        for n,(x,y,w,h,color) in enumerate(runs):
            state=((x*size,y*size),(w*size,h*size),color)
            new.append(state)
            fresh=n>=len(self.nodes)
            if fresh:
                node=hud.CreateChildControl('diorama_cn.cell','c%d'%n,self.group,False)
                if not node:raise ValueError('HD cell unavailable')
                self.nodes.append(node)
                self.states.append(None)
            node=self.nodes[n]
            prev=self.states[n]
            changed=fresh
            # Hidden pooled cells keep their actual geometry and colour. A
            # half-written cell is invalidated before touching the engine.
            if state!=prev:
                self.states[n]=None
                if not prev or state[0]!=prev[0]:
                    self.checked.discard(n)
                    node.SetPosition(state[0])
                if not prev or state[1]!=prev[1]:
                    self.checked.discard(n)
                    node.SetSize(state[1])
                if not prev or prev[2][:3]!=color[:3]:
                    node.asImage().SetSpriteColor((color[0]/255,color[1]/255,color[2]/255))
                if (not fresh and not prev) or (prev[2][3] if prev else 255)!=color[3]:
                    node.SetAlpha(color[3]/255)
                self.states[n]=state
                changed=True
            if not fresh and n>=used:
                node.SetVisible(True,False)
                changed=True
            if changed:yield 1
        for node in self.nodes[len(new):used]:
            node.SetVisible(False,False)
            yield 1
        self.last=new
        if self.size!=ratio:
            self.group_checked=False
            self.group.SetSize((EDGE*ratio,EDGE*ratio))
            self.size=ratio
        self.show()

    def show(self):
        if not self.visible:
            self.group.SetVisible(True,False)
            self.visible=True

    def verify(self,ratio):
        if not self.group_checked:
            check_layout(self.group,self.where[0],self.where[1],EDGE*ratio,EDGE*ratio)
            self.group_checked=True
        n=len(self.last)
        if n:
            for i in set((0,n//2,n-1))-self.checked:
                pos,size,_=self.last[i]
                check_layout(self.nodes[i],pos[0],pos[1],size[0],size[1])
                self.checked.add(i)


class Stream(object):
    """Move the parent only. Keep all overlapping tiles and pending work."""
    def __init__(self,hud):
        self.hud=hud
        self.panel=hud.ctrl('/map/detail')
        self.track=hud.ctrl('/map/detail/track')
        self.bank=hud.terrain.bank
        self.all=[]
        self.free=OrderedDict()
        self.free_exact={}
        self.free_same={}
        self.active={}
        self.visible=False
        self.disabled=False
        self.integral=False
        self.reset()

    def dispose(self):
        self.work=self.raster=self.hud=self.frame=None
        self.free=OrderedDict()
        self.free_exact={}
        self.free_same={}
        self.active.clear()
        self.all=[]
        self.commits=[]
        self.track=self.panel=None

    def reset(self,clear=False):
        if getattr(self,'work',None) is not None:
            self.cancel()
        self.panel.SetVisible(False)
        for layer in self.active.values():
            layer.hide()
        self.active.clear()
        self.free.clear()
        self.free_exact.clear()
        self.free_same.clear()
        for layer in self.all:
            # Reset can follow a failed or rounded native layout.
            layer.group_checked=False
            layer.checked.clear()
            self.park(layer)
        self.visible=False
        self.origin=self.anchor=self.offset=self.key=self.work=self.task=self.frame=None
        self.pending=[]
        self.pending_remaining=0
        self.progress=0
        self.retained=0
        self.direction=(0,0)
        self.requested=set()
        self.total=0
        self.commits=[]
        self.source_key=None
        self.raster=None
        self.dirty=False
        self.unknown=False

    def scene(self):
        f=self.frame
        base=f.scene
        source_key=f.name,base.shading,self.bank.revision,f.lighting if not f.surface else None
        if self.source_key!=source_key or self.raster is None:
            cls=Accelerated if accelerated.QUICK else RowBaker
            s=cls(base.source,base.cut,base.roof,base.biome,base.lights,True,base.shading)
            s.min_y=-64 if f.dim==0 else 0
            s.max_y=320 if f.dim==0 else (128 if f.dim==1 else 256)
            s.blocks,s.heights,s.biomes=base.blocks,base.heights,base.biomes
            self.raster=Raster(s)
            self.source_key=source_key
            self.sample_start=f.now
        return self.raster

    def keys(self,at):
        f=self.frame
        # Baked surface geometry is independent of player, scale, time and
        # overlays. Only the nearby tiles include the changing light probe.
        x,y=at
        light=None
        if f.lighting:
            (a,b,c),values=f.lighting
            if abs(x*.25+2-a)<21 and abs(y*.25+2-(c*S-b*C))<23:
                light=f.lighting
        raw=(f.name,f.scene.shading,light if not f.surface else None,x,y)
        return raw,(raw,self.style,light)

    def position(self,at):
        return ((at[0]-self.anchor[0])*self.ratio,(at[1]-self.anchor[1])*self.ratio)

    def begin(self,f,unit,defer_flush=False):
        if self.disabled or not f.opt['hd'] or not f.opt['quality'] or f.scale>2:
            if self.key is not None:self.reset()
            return
        ratio=unit/(4*f.scale)
        key=f.name,ratio
        if self.key!=key:
            self.reset()
            self.key=key
        self.ratio=ratio
        self.fold=max(int(f.scale),1,int((1 if self.integral else .5)/ratio))
        self.frame=f
        self.style=(tuple(f.opt[k] for k in ('grid','danger','slime','night')),
                    int(f.night*12) if f.opt['night'] else 0,self.fold)
        x0,y0=int(f.x0*4*f.scale),int(f.y0*4*f.scale)
        w,h=int(f.view.w*4*f.scale),int(f.view.h*4*f.scale)
        # A slow stationary pass can outlive the 45 s raw cache TTL. Don't
        # continuously rebake its centre before ever reaching the edge. Only
        # pin already displayed, complete records for this pass; bank edits
        # still remove them immediately. A new pass checks real time again.
        if (not self.task or self.origin!=(x0,y0) or
                (self.unknown and self.requested.issubset(self.active))):
            self.pass_start=f.now
        if self.origin and self.origin!=(x0,y0):
            dx,dy=x0-self.origin[0],y0-self.origin[1]
            if f.view.track and abs(dx)<w//2 and abs(dy)<h//2:
                self.direction=((dx>0)-(dx<0),(dy>0)-(dy<0))
            else:
                self.direction=(0,0)
        self.origin=x0,y0
        self.center=x0+w//2,y0+h//2
        if self.anchor is None or not (0<=x0-self.anchor[0]<=2*w and 0<=y0-self.anchor[1]<=2*h):
            self.anchor=x0-w,y0-h
            for at,layer in self.active.items():layer.move(self.position(at))
        offset=((self.anchor[0]-x0)*ratio,(self.anchor[1]-y0)*ratio)
        if self.offset!=offset:
            self.track.SetPosition(offset)
            self.offset=offset
        coords=set((x,y) for y in range(y0//EDGE*EDGE,y0+h,EDGE)
                         for x in range(x0//EDGE*EDGE,x0+w,EDGE))
        self.requested=set(coords)
        self.total=len(coords)
        # One extra tile beyond the leading edge. The panel clips these
        # pixels until the next scroll. Never prioritise them over visible work.
        dx,dy=self.direction
        if dx or dy:
            coords.update((x+dx*EDGE,y+dy*EDGE) for x,y in self.requested)
        if self.work and (self.work[0] not in coords or self.work[1]!=self.keys(self.work[0])[1]
                          or self.work[2]!=self.bank.revision):
            self.cancel()
        for at in list(self.active):
            if at not in coords:
                layer=self.active.pop(at)
                layer.hide()
                self.park(layer)
                self.dirty=True
        queue=[]
        self.unknown=False
        self.retained=0
        if self.raster and (f.scene.source is not self.raster.scene.source or f.now-self.sample_start>90 or len(self.raster.scene.surfaces)>14000
                            or len(self.raster.scene.heights)>65000 or len(self.raster.scene.blocks)>80000):
            self.raster=None
        for at in coords:
            raw,identity=self.keys(at)
            layer=self.active.get(at)
            shown=layer and layer.visible and layer.identity==identity and layer.record
            record=self.bank.get(raw,self.pass_start if shown and shown[2] else f.now)
            if shown and record and shown is record:
                if at in self.requested:self.retained+=1
                self.aim(at,record)
                if at in self.requested:self.unknown|=not record[2]
                continue
            if self.raster and layer and layer.record and self.sample_start<=layer.record[0]<=f.now:
                self.raster=None
            if self.work and at==self.work[0]:continue
            x,y=at
            dist=(x+8-self.center[0])**2+(y+8-self.center[1])**2
            # Retry an expired, incomplete tile only after unseen tiles.
            priority=0 if record else (2 if shown else 1)
            queue.append((0 if at in self.requested else 1,priority,shown[0] if shown else 0,dist,at))
        queue.sort(reverse=True)
        self.pending=queue
        self.pending_remaining=sum(1 for item in queue if not item[0])
        self.update_progress()
        if self.dirty and not defer_flush:self.flush()

    def cancel(self):
        at=self.work[0]
        if at in self.active:
            # A half-written tile must never be reused as if its previous
            # colours and visibility were still present.
            layer=self.active.pop(at)
            layer.hide()
            layer.last=[]
            layer.reuse_key=None
            for node in layer.nodes:node.SetVisible(False,False)
            self.park(layer)
            self.dirty=True
        self.work=None

    def update_progress(self):
        remain=self.pending_remaining
        if self.work and self.work[0] in self.requested:
            remain+=1
        self.task=True if self.pending or self.work else None
        self.progress=int(100*(self.total-remain)/max(1,self.total))

    def aim(self,at,rec):
        i,j=self.center[0]-at[0],self.center[1]-at[1]
        if 0<=i<EDGE and 0<=j<EDGE:
            p=rec[1][j][i]
            if p:
                v=self.frame.view
                self.frame.targets[v.w//2,v.h//2]=p[1]

    def composite(self,rows):
        f=self.frame
        flags=f.opt
        night=f.night if flags['night'] else 0
        grid=flags['grid']
        danger=flags['danger'] and f.scene.lights
        slime=flags['slime'] and f.dim==0
        if not (night or grid or danger or slime):
            return [[p[0]+(p[3],) if p else None for p in row] for row in rows]
        lines=[]
        for row in rows:
            line=[]
            for p in row:
                if not p:
                    line.append(None)
                    continue
                rgb,hit,emits,alpha=p[:4]
                bits=(p[4] if len(p)>4 else 0)
                x,y,z=hit
                if night and not emits:rgb=mix(rgb,(15,24,53),night*(1-f.scene.glow(x,y+1,z))*.64)
                if grid and (bits&3):
                    rgb=mix(rgb,(255,255,255),160.0/255)
                elif danger and f.scene.dark(*hit):
                    rgb=mix(rgb,(255,40,40),.48)
                elif slime:
                    chunk=x//16,z//16
                    if chunk not in f.slime:f.slime[chunk]=slime_chunk(*chunk)
                    if f.slime[chunk]:rgb=mix(rgb,(80,240,64),112.0/255)
                line.append(rgb+(alpha,))
            lines.append(line)
        return lines

    def park(self,layer):
        self.free[layer]=None
        if layer.reuse_key is not None:
            self.free_exact[layer.reuse_key]=layer
        if layer.identity is not None:
            self.free_same[layer.identity]=layer

    def drop(self,layer):
        if self.free_exact.get(layer.reuse_key) is layer:
            del self.free_exact[layer.reuse_key]
        if layer.identity is not None and self.free_same.get(layer.identity) is layer:
            del self.free_same[layer.identity]

    def take(self,key,identity=None):
        hit=self.free_exact.pop(key,None)
        if hit is not None:
            del self.free[hit]
            self.drop(hit)
            return hit,True
        if identity is not None:
            layer=self.free_same.get(identity)
            if layer is not None and layer in self.free:
                del self.free[layer]
                self.drop(layer)
                # Same world tile with a freshly baked record: redraw in
                # place so identical rectangles need no native writes.
                return layer,False
        if self.free:
            layer,_=self.free.popitem()
            self.drop(layer)
            return layer,False
        return None,False

    def tile(self,at,raw,identity):
        x,y=at
        record=self.bank.get(raw,self.frame.now)
        if not record:
            rows=[]
            for row in self.scene().tile(x,y,EDGE,EDGE):
                if row is NEXT_FRAME:
                    yield NEXT_FRAME
                    continue
                if row is not None:rows.append(row)
                yield
            record=self.bank.put(raw,rows,self.frame.now)
        if at in self.requested:self.unknown|=not record[2]
        self.aim(at,record)
        f=self.frame
        # A record is immutable. Include scale and compositing identity;
        # explicitly avoid cached native pixels for live light overlays.
        dynamic=(f.opt['night'] and f.night) or (f.opt['danger'] and f.scene.lights)
        key=None if dynamic else (identity,id(record),self.ratio)
        layer=self.active.get(at)
        reused=False
        if layer is None:
            layer,reused=self.take(key,identity)
            if layer is None:
                g=self.hud.CreateChildControl('diorama_cn.tile','t%d'%len(self.all),self.track,False)
                if not g:raise ValueError('HD tile unavailable')
                layer=Layer(g)
                self.all.append(layer)
                g.SetVisible(False,False)
            self.active[at]=layer
            layer.move(self.position(at))
        if reused:
            layer.show()
        else:
            layer.reuse_key=None
            layer.hide()
            for count in layer.draw(self.hud,self.composite(record[1]),self.fold,self.ratio):
                yield count
            layer.record=record
            layer.identity=identity
            layer.reuse_key=key
        self.commits.append(layer)
        self.dirty=True
        if not self.visible:
            self.panel.SetVisible(True,False)
            self.visible=True

    def flush(self):
        if self.commits:
            self.hud.UpdateScreen(True)
            for layer in self.commits:layer.verify(self.ratio)
            self.commits=[]
        elif self.dirty:
            self.hud.UpdateScreen(False)
        self.dirty=False

    def step(self,clock,deadline):
        if self.task is None:return
        try:
            # Also throttle native geometry bursts when Python's clock is coarse.
            painted=0
            for _ in range(1024):
                if not self.work:
                    if not self.pending:break
                    item=self.pending.pop()
                    at=item[-1]
                    if not item[0]:
                        self.pending_remaining-=1
                    raw,identity=self.keys(at)
                    self.work=at,identity,self.bank.revision,self.tile(at,raw,identity)
                try:
                    result=next(self.work[3])
                    if result is NEXT_FRAME:break
                    if result:
                        painted+=result
                        if painted>=32:break
                except StopIteration:
                    self.work=None
                if clock()>=deadline:break
            self.flush()
            self.update_progress()
        except Exception as exc:
            # Some screen scales round fractional geometry to whole UI units.
            retry=isinstance(exc,ValueError) and self.ratio<1 and not self.integral
            frame=self.frame
            self.reset()
            if retry:
                self.integral=True
                self.begin(frame,self.hud.unit)
                print('[DioramaCN] HD using whole UI units: %r'%exc)
            else:
                self.disabled=True
                print('[DioramaCN] HD fallback: %r'%exc)
