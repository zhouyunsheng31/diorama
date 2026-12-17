"""Retained 4x4 world tiles for the mobile map. No engine imports."""
from __future__ import division
from collections import OrderedDict
from math import floor
from DioramaScripts.atlas import SCALES, world
from DioramaScripts.mapping import Frame, slime_chunk
from DioramaScripts.stream import Bank
from DioramaScripts.accelerated import Guide
from DioramaScripts.renderer import AIR, WATER, C, S, mix, ReadPause
from DioramaScripts.fidelity import material, emission, display, effective_rgb
from DioramaScripts import fog as fogmod

EDGE = 4
MIST = (210, 215, 228)
CAVE_MIST = (46, 49, 62)
# Each index addresses one 4x4 patch of the greyscale terrain texture.
PLAIN, LEAF, GRASS, RIPPLE, ROCK, WOOD, WALL, GLAZE = range(8)
LIP, LEFT, RIGHT, FRONT, DEEP, CANOPY, EARTH, FLAME = range(8,16)


class Terrain(object):
    """Shared by both screens. Only the visible dimension owns live samples."""
    def __init__(self):
        self.dim = None
        self.bank=Bank()
        self.tiles = OrderedDict()
        self.guide = None
        self.guide_cfg = None
        self.reset_samples(0)

    def reset_samples(self, now):
        self.heights, self.blocks, self.biomes = {}, {}, {}
        self.guide = None
        self.guide_cfg = None
        self.until = now+9
        self.defer_since = None
        self.retry = now+1
        self.retry_heights = True

    def guide_for(self, scene, min_y, max_y):
        cfg = (scene.source, scene.cut, scene.roof, scene.biome,
               scene.shading, min_y, max_y)
        guide = self.guide
        if guide is not None and self.guide_cfg == cfg:
            guide.lights = scene.lights
            return guide
        guide = Guide(scene.source, scene.cut, scene.roof, scene.biome,
                      scene.lights, True, scene.shading)
        guide.heights, guide.blocks, guide.biomes = scene.heights, scene.blocks, scene.biomes
        guide.min_y = min_y
        guide.max_y = max_y
        self.guide = guide
        self.guide_cfg = cfg
        return guide

    def prepare(self, dim, now, changes, defer=False):
        if dim!=self.dim:
            self.dim = dim
            self.tiles.clear()
            self.bank.tiles.clear()
            self.bank.revision+=1
            self.reset_samples(now)
        stale = now>=self.until or len(self.blocks)>32000 or len(self.heights)>24000
        if stale and defer:
            # A stationary HD pass shares the native read quota with the live
            # map. Refreshing every 9 s clears all samples and makes both
            # passes refetch the same terrain; wait for the pass to finish,
            # but never stale the live map for more than 45 s.
            if self.defer_since is None:
                self.defer_since = now
            if now-self.defer_since < 45:
                stale = False
            else:
                self.defer_since = None
        if stale:
            self.reset_samples(now)
        elif now>=self.retry:
            self.retry=now+1
            # Scan one cache per tick: a single full scan of both sparse
            # caches costs milliseconds on mobile.
            cache = self.heights if self.retry_heights else self.blocks
            self.retry_heights = not self.retry_heights
            for key in [k for k,v in cache.items() if v is None]:
                del cache[key]
        if changes:
            self.bank.change(changes)
            self.reset_samples(now)
            for key in list(self.tiles):
                name,zoom,tx,ty = key[:4]
                span = SCALES[zoom]*EDGE
                # Include screen-space contact shadows and a height margin.
                if any(abs(x-(tx+.5)*span)<=38+span and abs(v-(ty+.5)*span)<=40+span
                       for x,v in changes):
                    del self.tiles[key]

    def lookup(self, key, now):
        record = self.tiles.pop(key,None)
        if record and now<record[0]:
            self.tiles[key] = record
            return record[1]

    def put(self, key, data, expiry):
        self.tiles[key] = (expiry,data)
        if len(self.tiles)>768:
            self.tiles.popitem(last=False)


class HitMap(dict):
    """Resolve a tap without copying every cached pixel when the view moves."""
    def __init__(self,frame):
        dict.__init__(self)
        self.tiles,self.x0,self.y0=frame.tiles,frame.x0,frame.y0

    def get(self,loc,default=None):
        if loc in self:
            return self[loc]
        cell=self.cell(*loc)
        return cell[1] if cell and cell[1] is not None else default

    def cell(self,i,j):
        x,y=self.x0+i,self.y0+j
        tile=self.tiles.get((x//EDGE,y//EDGE))
        if tile:
            return tile[(x%EDGE)*EDGE+y%EDGE]


def ground_color(name,side,biome):
    zone=biome or 'plains'
    def java_rgb():
        value=effective_rgb(name,side,zone)
        return value if value else material(name,side)
    if name in WATER:
        return effective_rgb('water',False,zone),RIPPLE
    if 'leaves' in name:
        rgb=java_rgb()
        if 'cherry' in name:return rgb,LEAF
        if 'spruce' in name or 'taiga' in zone:return rgb,CANOPY
        if 'birch' in name or 'birch' in zone:return rgb,LEAF
        if 'jungle' in zone:return rgb,CANOPY
        return rgb,LEAF
    if name in ('grass','grass_block','moss_block','podzol','mycelium'):
        return java_rgb(),(EARTH if side else GRASS)
    if 'lava' in name:return java_rgb(),FLAME
    if 'glass' in name:return material(name,side),GLAZE
    if 'sand' in name or 'snow' in name:return java_rgb(),GRASS
    if 'log' in name or 'planks' in name:return java_rgb(),WOOD
    if 'stone' in name or 'brick' in name:return java_rgb(),ROCK
    return java_rgb(),WALL if side else PLAIN


class LiveFrame(Frame):
    """Scan projected ridges front to back; visit exposed blocks, skip empty sky."""
    def __init__(self,terrain,now,*args):
        Frame.__init__(self,*args)
        self.now,self.terrain = now,terrain
        v=self.view
        self.scale=SCALES[v.zoom]
        self.x0=int(round(v.u/self.scale))-v.w//2
        self.y0=int(round(v.v/self.scale))-v.h//2
        self.tiles={}
        self.targets=HitMap(self)
        self.paints={}
        self.strips={}
        self.drawn=0
        self.total=0
        scene=self.scene
        scene.heights,scene.blocks,scene.biomes=terrain.heights,terrain.blocks,terrain.biomes
        self.surface=scene.cut is None and not scene.roof
        # A moving all-dark light probe does not change the colours, unless
        # the separate zero-light overlay is enabled.
        if self.lighting and not self.opt['danger'] and max(self.lighting[1] or (0,))<=0:
            self.lighting=None
        # The cave preview walks one ray. Four sub-rays and sky visibility are
        # reserved for the separate high-definition pass.
        scene.quality=False
        self.guide=None
        if self.opt['hd'] and self.opt['quality'] and self.scale<=2:
            g=self.guide=self.terrain.guide_for(
                scene, -64 if self.dim==0 else 0,
                min(320 if self.dim==0 else 256,max(122,self.pos[1]+48)))
        self.style=tuple(self.opt[k] for k in ('hd','quality','shade','night','grid','slime','danger','fog'))+(
            int(self.night*12) if self.opt['night'] else 0,)
        self.fog_anim=False
        self.fog=fogmod.FogField(v.w,v.h,self.x0,self.y0,self.scale,
                                 not self.surface,not self.opt['quality'],now,
                                 unit=4 if v.w==64 else 2)

    def cell(self,i,j):
        return self.targets.cell(i,j)

    def tile_key(self,tx,ty):
        scale=self.scale*EDGE
        light=None
        if self.lighting:
            (x,y,z),levels=self.lighting
            if abs((tx+.5)*scale-x)<16+scale and abs((ty+.5)*scale-(z*S-y*C))<18+scale:
                light=self.lighting
        return self.name,self.view.zoom,tx,ty,self.style,light

    def height(self,x,z):
        p=x,z
        heights=self.scene.heights
        if p in heights:
            return heights[p]
        h=self.scene.source.GetTopBlockHeight(p)
        heights[p]=h
        return h

    def surface_column(self,x,base):
        # A band is independent of UI tile boundaries and shared by up to
        # eight rows of tiles. Higher Z is nearer the sloping camera.
        s=self.scale
        cy=self.pos[1]
        lo=max(base,(self.y0//EDGE)*EDGE)
        hi=min(base+31,((self.y0+self.view.h-1)//EDGE+1)*EDGE-1)
        first=int(floor(((hi+.5)*s+(cy+28)*C)/S))
        end=int(floor(((lo+.5)*s+(cy-72)*C)/S))-1
        out=[None]*32
        j=hi-base
        for z in range(first,end,-1):
            h=self.height(x,z)
            if h is None:
                continue
            ridge=z*S-(h+1)*C
            while (j+base+.5)*s>=ridge:
                out[j]=(z,h)
                j-=1
                if j+base<lo:
                    return out
        return out

    def visible_face(self,x,z,h,v):
        # Do not paint a tower of wood below a bridge or a floating tree.
        # Continue through open gaps to a deeper candidate.
        for offset in range(24):
            if offset:
                z-=1
                h=self.height(x,z)
                if h is None:return None
            near=int(floor(((z+1)*S-v)/C))
            far=int(floor((z*S-v)/C))
            if far>h:
                continue
            y=min(near,h)
            while y>=far:
                name=self.scene.block(x,y,z)
                if name is None:return None
                if name not in AIR:
                    return (x,y,z),name,y==near
                y-=1

    def tone(self,hit,name,side):
        x,y,z=hit
        scene=self.scene
        key=name,side,x//8,z//8
        if key not in self.paints:
            zone=scene.climate(x,y,z) if name in WATER or 'leaves' in name or 'grass' in name else ''
            self.paints[key]=ground_color(name,side,zone)
        rgb,tex=self.paints[key]
        if not self.opt['shade'] or emission(name):
            return rgb,tex
        if name in WATER:
            # The bed can be many blocks below. Two depth probes differentiate
            # shallows, channels and deep water without tracing the whole bed.
            if scene.block(x,y-1,z) not in WATER:
                return mix(rgb,(122,223,199),.58),RIPPLE
            if scene.block(x,y-4,z) in WATER:
                return mix(rgb,(26,62,150),.55),DEEP
            return rgb,tex
        west=self.height(x-1,z)
        east=self.height(x+1,z)
        south=self.height(x,z+1)
        shade=self.height(x-3,z+2)
        dim=(west is not None and west>y+1) or (shade is not None and shade>y+2)
        height=max(-.09,min(.14,(y-64)*.002))
        factor=(.76 if side else 1.04)+height
        if not dim and not side:
            horizon=self.height(x-7,z+4)
            if horizon is not None and horizon>y+5:
                dim=True
        if dim:factor*=.81 if side else .69
        if tex in (LEAF,CANOPY):
            # Keep a leafy silhouette. Flat rim marks belong to buildings.
            if west is not None and west<y:
                factor+=.07
            if east is not None and east<y:
                factor-=.08
            if south is not None and south<y:
                factor-=.06
            if side:tex=CANOPY
        elif west is not None and west<y-1 and not side:
            factor+=.09
            tex=LEFT
        if east is not None and east<y-1 and tex not in (LEAF,CANOPY):
            tex=RIGHT
        if south is not None and south<y-1 and not side and tex not in (LEAF,CANOPY):
            tex=FRONT
        if side and tex not in (RIGHT,LEAF,CANOPY,EARTH):
            tex=WALL
        if tex in (LEAF,CANOPY,GRASS):
            factor+=(((x*41+z*17+y*13)^(x*z))%11-5)*.009
        if not side and not dim and south is not None and south==y-1 and tex not in (LEAF,CANOPY):
            tex=LIP
        r,g,b=rgb
        return (min(255,int(r*factor*(.88 if dim else 1.03))),
                min(255,int(g*factor)),min(255,int(b*factor+(16 if dim else 0)))),tex

    def coarse(self,tx,ty):
        # A single underpainting sample per new tile. It is never persisted.
        u,v=(tx*EDGE+2)*self.scale,(ty*EDGE+2)*self.scale
        x=int(floor(u))
        z=int(floor((v+self.pos[1]*C)/S))
        if self.surface and self.scale<=2 and abs(x-self.pos[0])<=72 and abs(z-self.pos[2])<=72:
            h=self.height(x,z)
            if h is not None:
                name=self.scene.block(x,h,z)
                if name and name not in AIR:
                    if self.guide:
                        r,g,b=self.guide.albedo(name,x,h,z,False)
                        rgb=display((r*.92,g*.88,b*.86))
                    else:
                        rgb=ground_color(name,False,'')[0]
                    return mix(rgb,(22,39,64),self.night*.6) if self.opt['night'] else rgb
        cached=self.atlas.read(self.name,u,v,self.scale)
        if cached:
            return cached[0]
        if not self.opt['fog']:
            return fogmod.DARK
        # Cheap world-anchored fog cover for the underpainting tile.
        gx = tx * EDGE
        gy = ty * EDGE
        return self.fog.color(gx, gy)

    def sample_live(self,gx,gy):
        s=self.scale
        u,v=(gx+.5)*s,(gy+.5)*s
        x=int(floor(u))
        hit=None
        tex=PLAIN
        emits=False
        if s<=2 and abs(u-self.pos[0])<=72 and abs((v+self.pos[1]*C)/S-self.pos[2])<=72:
            if self.guide:
                sample=self.guide.guide(u,v,s)
                if sample:rgb,hit,emits,tex=sample
            elif self.surface:
                key=x,gy//32
                if key not in self.strips:
                    self.strips[key]=self.surface_column(x,(gy//32)*32)
                candidate=self.strips[key][gy%32]
                face=self.visible_face(x,candidate[0],candidate[1],v) if candidate else None
                if face:
                    hit,name,side=face
                    rgb,tex=self.tone(hit,name,side)
                    emits=bool(emission(name))
            else:
                rgb=self.scene.ray(u,v,self.pos[1])
                hit,emits=self.scene.hit,self.scene.emission
                tex=FLAME if emits else ROCK
            if hit is not None:
                self.hits+=1
                self.fog.mark(gx,gy)
                if s>=1 or (gx%int(1/s)==0 and gy%int(1/s)==0):
                    self.atlas.put(self.name,u,v,rgb,hit[1])
        if hit is None:
            saved=self.atlas.read(self.name,u,v,s)
            if saved is None:
                if not self.opt['fog']:
                    return fogmod.DARK,None,PLAIN
                self.fog_anim=True
                return self.fog.color(gx,gy),None,PLAIN
            rgb,y=saved
            hit=world(u,v,y)
            self.fog.mark(gx,gy)
        a,b,c=hit
        if self.night and self.opt['night'] and not emits:
            rgb=mix(rgb,(15,24,53),self.night*(1-self.scene.glow(a,b+1,c))*.64)
        if s<=2:
            if self.opt['grid'] and (a%16==0 or c%16==0):
                rgb=mix(rgb,(255,255,255),160.0/255)
            elif self.opt['danger'] and self.scene.lights and self.scene.dark(*hit):
                rgb=mix(rgb,(255,40,40),.48)
            elif self.opt['slime'] and self.dim==0:
                chunk=a//16,c//16
                if chunk not in self.slime:self.slime[chunk]=slime_chunk(*chunk)
                if self.slime[chunk]:rgb=mix(rgb,(80,240,64),112.0/255)
        if not self.opt['quality']:
            tex=PLAIN
        elif tex in (LEAF,GRASS,CANOPY,RIPPLE,ROCK,DEEP):
            tex+=16*((a*71+b*5+c*37+a*c)%4)
        return rgb,hit,tex


class Slot(object):
    """A recycled group owns its sixteen paint controls for the screen lifetime."""
    def __init__(self,hud,index):
        self.hud=hud
        self.path='/map/viewport/track/g%d'%index
        self.node=hud.ctrl(self.path)
        self.cover=hud.ctrl(self.path+'/cover')
        self.cells=[None]*16
        self.location=None
        self.identity=None
        self.data=None
        self.covered=True  # New covers have alpha 1 in the UI definition.
        self.uvs=[PLAIN]*16
        self.textured=True

    def move(self,position):
        if self.location!=position:
            self.node.SetPosition(position)
            self.location=position

    def bind(self,frame,key,tx,ty):
        # Refresh already-visible blocks in place, never blanking old pixels.
        if self.identity!=key[:4]:
            self.identity=key[:4]
            self.cover.asImage().SetSpriteColor(tuple(k/255 for k in frame.coarse(tx,ty)))
            if not self.covered:
                self.cover.SetAlpha(1.0)
            self.covered=True

    def paint(self,data):
        if data is not self.data:
            for n,(color,_,tex) in enumerate(data):
                prev=self.data[n] if self.data else None
                if prev and prev[0]==color and prev[2]==tex:
                    continue
                img=self.cells[n]
                if img is None:
                    img=self.hud.ctrl(self.path+'/p%d'%n).asImage()
                    self.cells[n]=img
                if not prev or prev[0]!=color:
                    img.SetSpriteColor(tuple(k/255 for k in color))
                if self.uvs[n]!=tex:
                    self.textured=False
            self.data=data
        if self.covered:
            self.cover.SetAlpha(0.0)
            self.covered=False

    def texture(self):
        # Defer optional pattern writes until every visible tile has colour.
        # Track applied UVs separately; panning can interrupt this pass.
        for n,(_,_,tex) in enumerate(self.data):
            if self.uvs[n]==tex:
                continue
            try:
                if self.cells[n].SetSpriteUV((4*(tex%4),4*(tex//4))) is False:
                    raise ValueError('UV unavailable')
                self.uvs[n]=tex
            except Exception as exc:
                self.hud.uv=False
                print('[DioramaCN] texture fallback %r'%exc)
                return
        self.textured=True


class Board(object):
    """World-aligned toroidal grid; panning moves groups instead of every cell."""
    def __init__(self,hud):
        self.hud=hud
        self.slots={}
        self.track=hud.ctrl('/map/viewport/track')
        self.partial=None
        self.base=None
        self.position=None

    def reset(self):
        # A partial native write may already have taken effect. Keep all
        # groups known so the next start also parks any surplus edge rows.
        self.position=self.partial=None
        for slot in self.slots.values():
            slot.location=slot.identity=slot.data=None
            slot.covered=False
            slot.cells=[None]*16
            slot.uvs=[-1]*16

    def start(self,f):
        x0,y0=f.x0,f.y0
        width,height=f.view.w,f.view.h
        cols,rows=width//EDGE+1,height//EDGE+1
        unit=self.hud.unit
        # One parent transform scrolls all retained cells. Keep its coordinates
        # small by rebasing only after travelling a full screen.
        if not self.base or not (0<=x0-self.base[0]<=2*width and 0<=y0-self.base[1]<=2*height):
            self.base=x0-width,y0-height
        bx,by=self.base
        position=((bx-x0)*unit,(by-y0)*unit)
        if position!=self.position:
            self.track.SetPosition(position)
            self.position=position
        dirty=[]
        active=set()
        for tx in range(x0//EDGE,(x0+width-1)//EDGE+1):
            for ty in range(y0//EDGE,(y0+height-1)//EDGE+1):
                idx=tx%cols+(ty%rows)*cols
                active.add(idx)
                if idx not in self.slots:
                    self.slots[idx]=Slot(self.hud,idx)
                slot=self.slots[idx]
                dx,dy=tx*EDGE-x0,ty*EDGE-y0
                slot.move(((tx*EDGE-bx)*unit,(ty*EDGE-by)*unit))
                key=f.tile_key(tx,ty)
                data=f.terrain.lookup(key,f.now)
                if data is not None and slot.data is data and not slot.covered:
                    f.fog.mark_tile(tx,ty,data)
                    f.tiles[tx,ty]=data
                    f.reused+=16
                    f.drawn+=1
                    continue
                slot.bind(f,key,tx,ty)
                score=(dx+2-width/2)**2+(dy+2-height/2)**2
                dirty.append((score,tx,ty,slot,key,data))
        for idx,slot in self.slots.items():
            if idx not in active:
                slot.move((-128,-128))
        f.total=len(active)
        # Finish one interrupted world tile even while the origin scrolls.
        # Edits and dimension changes reset the shared sample dictionaries.
        if self.partial and (self.partial[1] is not f.scene.heights or
                             f.now-self.partial[2]>.6):
            self.partial=None
        resume=self.partial[0] if self.partial else None
        dirty.sort(key=lambda row:(row[4]!=resume,row[0]))
        return self.fill(f,dirty,active)

    def fill(self,f,work,active):
        for _,tx,ty,slot,key,data in work:
            if data is None:
                if self.partial and self.partial[0]==key:
                    pixels=self.partial[3]
                else:
                    pixels=[]
                    self.partial=(key,f.scene.heights,f.now,pixels)
                while len(pixels)<EDGE*EDGE:
                    i,j=divmod(len(pixels),EDGE)
                    try:
                        pixels.append(f.sample_live(tx*EDGE+i,ty*EDGE+j))
                    except ReadPause:
                        # Retry the same cell; completed block reads are cached.
                        yield ReadPause
                    else:
                        yield
                self.partial=None
                data=tuple(pixels)
                unknown=any(p[1] is None for p in data)
                if unknown:
                    if f.opt['fog']:f.fog_anim=True
                    ttl=(0.6 if f.opt['quality'] else 1.0) if f.opt['fog'] else 1
                else:
                    ttl=10+(tx*11+ty*7)%6
                f.fog.mark_tile(tx,ty,data)
                f.terrain.put(key,data,f.now+ttl)
            else:
                f.reused+=16
                f.fog.mark_tile(tx,ty,data)
            slot.paint(data)
            f.tiles[tx,ty]=data
            f.drawn+=1
            yield

        for idx in active:
            if not self.hud.uv:
                return
            slot=self.slots[idx]
            if not slot.textured:
                slot.texture()
                yield EDGE*EDGE
