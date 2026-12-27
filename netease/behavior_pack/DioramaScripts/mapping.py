"""Map-space sampling shared by minimap, world view and offline tests."""
from math import floor, atan2
from DioramaScripts.renderer import Scene, S, C, FOG, CAVE_FOG, mix
from DioramaScripts.atlas import SCALES, number, world

AA = ((.375,.125),(.875,.375),(.125,.625),(.625,.875))


ROOF_TAGS = ('stone','dirt','deepslate','tuff','granite','ore','gravel','cobblestone',
             'andesite','diorite','calcite','sandstone','terracotta','basalt','blackstone',
             'mud','clay')


def roof_kind(name):
    return bool(name) and any(k in name for k in ROOF_TAGS)


def _block_name(block):
    if not block:
        return None
    return block[0] if isinstance(block,(tuple,list)) else block.get('name')


def column_covered(blocks,x,y,z,limit=32):
    """Reliable solid rock roof above feet: True/False, or None when unknown."""
    h = blocks.GetTopBlockHeight((x,z))
    if h is None:
        return None
    if h < y+4:
        return False
    top = min(h,y+limit)
    unknown = False
    # Scan from the top down: the roof is normally just under the top block,
    # while most of a cave column is empty air. Finding any roof block gives
    # the same answer as scanning upward; only the number of reads changes.
    for dy in range(top-y,1,-1):
        block = blocks.GetBlock((x,y+dy,z))
        if block is None:
            unknown = True
            continue
        name = _block_name(block) or ''
        # Foliage, glass, water and other transparent blocks do not count.
        if roof_kind(name):
            return True
    return None if unknown else False


def cave_observation(blocks,dim,pos):
    """Heuristic underground observation (covered centre + neighbouring roofs).

    Returns True (reliably covered), False (open) or None (unknown; keep state).
    """
    if dim == 1:
        return False
    x,y,z = pos
    center = column_covered(blocks,x,y,z)
    if center is not True:
        return center
    # Stop once the remaining columns cannot change the consensus.
    yes = no = 0
    for dx,dz in ((-1,0),(1,0),(0,-1),(0,1)):
        covered = column_covered(blocks,x+dx,y,z+dz)
        if covered is True:
            yes += 1
            if yes >= 2:return True
        elif covered is False:
            no += 1
            if no >= 3:return False
    return None


class CaveDetector(object):
    """Auto cave mode with hysteresis and manual override.

    Entering needs two consecutive covered observations; leaving needs three
    consecutive open ones. Unknown readings keep the current slice. Manual
    surface/cave modes bypass the detector.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.state = False
        self.cover = 0
        self.open = 0
        self.dim = None
        self.pos = None
        self.mode = None
        self.next_time = 0

    def update(self,blocks,dim,pos,mode,shift,now=None):
        if mode != 0:
            self.reset()
            return layer_info(blocks,dim,pos,mode,shift)
        jump = self.pos is not None and (abs(pos[0]-self.pos[0])>32 or
                                          abs(pos[1]-self.pos[1])>32 or
                                          abs(pos[2]-self.pos[2])>32)
        if dim != self.dim or jump:
            self.state = False
            self.cover = 0
            self.open = 0
            self.next_time = 0
        self.dim = dim
        self.pos = tuple(pos)
        if now is None or now >= self.next_time:
            observation = cave_observation(blocks,dim,pos)
            if now is not None:
                self.next_time = now+0.2
            if observation is True:
                self.open = 0
                if not self.state:
                    self.cover += 1
                    if self.cover >= 2:
                        self.state = True
                        self.cover = 0
            elif observation is False:
                self.cover = 0
                if self.state:
                    self.open += 1
                    if self.open >= 3:
                        self.state = False
                        self.open = 0
        return layer_info(blocks,dim,pos,2 if self.state else 1,shift)


def layer_info(blocks,dim,pos,mode,shift):
    x,y,z = pos
    cave = mode==2
    if mode==0 and dim!=1:
        if column_covered(blocks,x,y,z):
            cave = True
    cut = ((y+5)//4)*4+shift if cave else None
    roof = dim==1 and not cave
    layer = 'd'+number(dim)+('_c'+number(cut) if cave else ('_n' if roof else '_s'))
    return layer, cut, roof


def hostile(name):
    return any(t in name for t in ('zombie','creeper','skeleton','spider','drowned','slime',
        'ghast','blaze','husk','witch','guardian','ravager','warden','pillager','vindicator',
        'phantom','magma_cube','shulker','wither','endermite','silverfish','dragon','evoker',
        'bogged','breeze','vex','hoglin','zoglin','stray','piglin_brute','creaking'))


def classify(name):
    if name=='player':
        return 'player'
    if hostile(name) and 'zombie_pig' not in name:
        return 'hostile'
    if name in ('bee','enderman','wolf','piglin','polar_bear','iron_golem','zombified_piglin'):
        return 'neutral'
    return 'passive'


# Face keys shipped in the resource pack (textures/ui/diorama_face_<key>).
# Exactly the mobs whose face is one clean rectangle of their texture in Diorama's
# MobFaces.java (plus the player). Other mobs fall back to coloured dots, as original.
MOB_FACE_KEYS = set((
    'zombie','husk','drowned','zombie_villager','skeleton','stray','wither_skeleton',
    'bogged','creeper','spider','cave_spider','enderman','witch','blaze','piglin',
    'piglin_brute','zombified_piglin','pillager','vindicator','evoker','ravager',
    'villager','wandering_trader','iron_golem','cow','mooshroom','pig','sheep',
    'chicken','wolf','cat','fox','rabbit','polar_bear','panda','allay','breeze',
    'creaking','dolphin','bee','axolotl','strider','player'))
MOB_ALIASES = {}


def mob_face(name):
    key = MOB_ALIASES.get(name, name)
    return key if key in MOB_FACE_KEYS else None

def clean_name(value):
    """Player/entity display name without formatting codes or control characters."""
    if isinstance(value, bytes):
        value = value.decode('utf8', 'ignore')
    if not isinstance(value, str):
        return ''
    out = []
    skip = False
    for ch in value:
        if skip:
            skip = False
            continue
        if ch == u'\u00a7':
            skip = True
            continue
        code = ord(ch)
        if code < 32 or code == 127:
            continue
        out.append(ch)
    return u''.join(out).strip()


def radar_bounds(view, foot, rng):
    """Bounded world AABB covering the screen projection and the vertical range."""
    scale = SCALES[view.zoom]
    halfx = max(32.0, min(192.0, view.w*scale/2.0 + 4))
    halfz = max(32.0, min(192.0, (view.h*scale/2.0 + rng*C)/S + 4))
    cx = view.u
    cz = (view.v + foot[1]*C)/S
    start = (int(floor(cx-halfx)), int(floor(foot[1]-rng-4)), int(floor(cz-halfz)))
    end = (int(floor(cx+halfx))+1, int(floor(foot[1]+rng+4))+1, int(floor(cz+halfz))+1)
    return start, end


def icon_pos(view,pos):
    x,y = view.screen(pos)
    if 0<=x<view.w and 0<=y<view.h:
        return x,y


def pin_position(view, pos, unit, big):
    """Waypoint centre in view cells, disc size in logical units, edge clamp info.

    Matches WaypointOverlay.layout: fullscreen disc 14, minimap disc 10, inset
    size/2+3, points off screen pulled onto the view edge at 0.85 size.
    """
    x,y = view.screen((pos[0]+.5, pos[1], pos[2]+.5))
    cx,cy = view.w/2.0, view.h/2.0
    size = 14.0 if big else 10.0
    inset = (size/2.0 + 3.0)/unit
    halfW = view.w/2.0 - inset
    halfH = view.h/2.0 - inset
    dx,dy = x-cx, y-cy
    if halfW>0 and halfH>0:
        reach = max(abs(dx)/halfW, abs(dy)/halfH)
        if reach>1:
            return cx+dx/reach, cy+dy/reach, size*.85, True, atan2(dy,dx)
    return x,y,size,False,0.0


def pin_segment(view, x, y, unit, big):
    """Edge segment identity used to aggregate overlapping clamped waypoints."""
    size = 14.0 if big else 10.0
    inset = (size/2.0 + 3.0)/unit
    halfW = max(1e-6, view.w/2.0-inset)
    halfH = max(1e-6, view.h/2.0-inset)
    cx,cy = view.w/2.0, view.h/2.0
    dx,dy = x-cx, y-cy
    if abs(dx)/halfW >= abs(dy)/halfH:
        side = 1 if dx>=0 else 3
        along = y
    else:
        side = 0 if dy<0 else 2
        along = x
    step = max(2.0, (size+4.0)/unit)
    return side, int(floor(along/step))


def sample(scene,u,v,cy,scale,quality):
    if not quality:
        color = scene.ray(u,v,cy)
        return color,scene.hit,scene.emission
    colors,hits,glow = [],[],False
    for scene.index,(a,b) in enumerate(AA):
        color = scene.ray(u+(a-.5)*min(scale,1),v+(b-.5)*min(scale,1),cy)
        if scene.hit is not None:
            hits.append(scene.hit)
            colors.append(color)
            glow = glow or scene.emission
    if not hits:
        return (CAVE_FOG if (scene.cut is not None or scene.roof) else FOG),None,False
    return tuple(sum(c)//len(colors) for c in zip(*colors)),hits[0],glow


class Frame(object):
    def __init__(self, atlas, blocks, biome, lights, pos, dim, view, layer, night=0):
        self.atlas, self.pos, self.dim, self.view = atlas,pos,dim,view
        self.name,cut,roof = layer
        self.night = night if cut is None and dim==0 else 0
        self.opt = atlas.options.copy()
        self.lighting = (tuple(lights['pos']),tuple(lights['light'])) if lights and (
            cut is not None or roof or self.opt['danger'] or (self.night and self.opt['night'])) else None
        self.scene = Scene(blocks,cut,roof,biome,lights,self.opt['quality'],self.opt['shade'])
        self.targets = {}
        self.unknown = set()
        self.hits = 0
        self.slime = {}
        self.origin = (view.u,view.v,view.zoom)
        self.buffer = {}
        self.reused = 0
        self.unchanged = False
        self.details = {}
        self.unit = 4 if view.w==64 else 3

    def render(self,patches=None,previous=None):
        view,scene = self.view,self.scene
        scale = SCALES[view.zoom]
        scene.last_v = view.v+view.h*scale*.5
        shift = None
        if previous and previous.name==self.name and previous.origin[2]==view.zoom and previous.opt==self.opt and previous.lighting==self.lighting and previous.night==self.night:
            dx = (view.u-previous.origin[0])/scale
            dy = (view.v-previous.origin[1])/scale
            if abs(dx-round(dx))<.00001 and abs(dy-round(dy))<.00001:
                shift = int(round(dx)),int(round(dy))
                # Only share immutable observations within the current refresh interval.
                if (len(previous.scene.blocks)<32000 and len(previous.scene.heights)<24000):
                    scene.heights = previous.scene.heights
                    scene.blocks = previous.scene.blocks
                    scene.biomes = previous.scene.biomes
        # Finite columns make it possible to update the screen in strips.
        unit = self.unit
        for i in sorted(range(view.w),key=lambda n:abs(n-view.w//2)):
            self.unchanged = bool(shift and not shift[1] and 0<=i+shift[0]<view.w and
                                  not any((i+shift[0],row) in previous.unknown for row in range(view.h)))
            for j in range(view.h):
                if self.unchanged:
                    old = i+shift[0],j
                    self.targets[i,j] = previous.targets[old]
                    self.buffer[i,j] = previous.buffer[old]
                    if old in previous.details:
                        self.details[i,j] = previous.details[old]
                    self.reused += 1
                    yield i,j,self.buffer[i,j]
                    continue
                u,v = view.point(i,j)
                if patches and not any(-13<=u-x<=40 and -14<=v-y<=16 for x,y in patches):
                    if (i,j) in self.buffer:
                        yield i,j,self.buffer[i,j]
                    continue
                if shift:
                    old = i+shift[0],j+shift[1]
                    if old in previous.targets and old in previous.buffer:
                        self.targets[i,j] = previous.targets[old]
                        self.buffer[i,j] = previous.buffer[old]
                        if old in previous.details:
                            self.details[i,j] = previous.details[old]
                        self.reused += 1
                        yield i,j,self.buffer[i,j]
                        continue
                self.targets.pop((i,j),None)
                self.unknown.discard((i,j))
                hit,emission = None,False
                color = CAVE_FOG if (self.scene.cut is not None or self.scene.roof) else FOG
                sub = None
                self.details.pop((i,j),None)
                # At distant zoom levels only query the saved map.
                near = abs(u-self.pos[0])<48 and abs((v+self.pos[1]*C)/S-self.pos[2])<48
                if near and scale<=2:
                    if self.opt['quality'] and scale<=1:
                        # North-up orthographic projection never changes X along
                        # a ray. Resolve the vertical samples independently.
                        samples = []
                        for n in range(unit):
                            rgb = scene.ray(u,v+((n+.5)/unit-.5)*scale,self.pos[1])
                            samples.append((rgb,scene.hit,scene.emission))
                        hit = samples[unit//2][1]
                        if hit is None:
                            hit = next((r[1] for r in samples if r[1]),None)
                        emission = any(r[2] for r in samples)
                        sub = [r[0] for r in samples]
                        color = tuple(sum(c)//unit for c in zip(*sub))
                    else:
                        color,hit,emission = sample(scene,u,v,self.pos[1],scale,self.opt['quality'])
                    if hit is not None:
                        self.hits += 1
                        if scale>=1 or (i%int(1/scale)==0 and j%int(1/scale)==0):
                            self.atlas.put(self.name,u,v,color,hit[1])
                if hit is None:
                    cached = self.atlas.read(self.name,u,v,scale)
                    if cached:
                        color,h = cached
                        hit = world(u,v,h)
                    else:
                        self.unknown.add((i,j))
                neutral = color
                if hit is not None:
                    self.targets[i,j] = hit
                    if self.opt['night'] and self.night and not emission:
                        light = scene.glow(hit[0],hit[1]+1,hit[2])
                        color = mix(color,(15,24,53),self.night*(1-light)*0.64)
                    if self.opt['grid'] and scale<=2 and (hit[0]%16==0 or hit[2]%16==0):
                        color = mix(color,(255,255,255),160.0/255)
                    elif self.opt['danger'] and scene.lights and scale<=2 and scene.dark(*hit):
                        color = mix(color,(255,40,40),0.48)
                    elif self.opt['slime'] and self.dim==0 and scale<=2:
                        chunk = hit[0]//16,hit[2]//16
                        if chunk not in self.slime:
                            self.slime[chunk] = slime_chunk(*chunk)
                        if self.slime[chunk]:
                            color = mix(color,(80,240,64),112.0/255)
                elif not self.opt['fog']:
                    color = (16,23,30)
                if sub and hit and any(c!=sub[0] for c in sub):
                    if neutral!=color:
                        sub = [tuple(max(0,min(255,k+t-b)) for k,t,b in zip(c,color,neutral)) for c in sub]
                    self.details[i,j] = tuple(sub)
                self.buffer[i,j] = color
                yield i,j,color


def slime_chunk(cx,cz):
    """Standard Bedrock rule, first output of MT19937 only."""
    mask = 0xffffffff
    seed = ((cx*0x1f1f1f1f)^cz)&mask
    state = seed
    for i in range(1,398):
        state = (1812433253*(state^(state>>30))+i)&mask
        if i==1:
            pair = (seed&0x80000000)|(state&0x7fffffff)
    n = state^(pair>>1)^(0x9908b0df if pair&1 else 0)
    n ^= n>>11
    n ^= (n<<7)&0x9d2c5680
    n ^= (n<<15)&0xefc60000
    n ^= n>>18
    return n%10==0
