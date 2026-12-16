"""North-facing oblique voxel sampler. No engine imports, Python 2.7/3."""
from math import sin, cos, radians, floor, exp

S, C = sin(radians(50)), cos(radians(50))
FOG = (210, 215, 228)
CAVE_FOG = (46, 49, 62)
COLORS = [
    ('torch', (255, 207, 87)), ('lantern',(246,176,68)), ('glowstone',(233,195,113)),
    ('netherrack',(113,49,50)), ('nether_brick',(62,30,34)), ('basalt',(75,69,76)),
    ('crimson',(133,38,52)), ('warped',(36,135,128)), ('soul_sand',(93,73,62)),
    ('end_stone',(221,224,159)), ('purpur',(178,127,177)), ('obsidian',(36,25,52)),
    ('bedrock',(77,75,77)), ('quartz',(232,225,216)), ('iron_block',(202,202,202)),
    ('gold_block',(246,211,51)), ('copper',(187,103,75)), ('terracotta',(163,93,67)),
    ('gravel',(141,134,130)), ('clay',(160,167,179)), ('mud',(74,70,76)),
    ('granite',(156,108,91)), ('diorite',(195,194,188)), ('andesite',(135,135,135)),
    ('spruce_planks',(119,88,57)), ('birch_planks',(207,192,139)), ('dark_oak_planks',(66,46,27)),
    ('cherry_leaves',(234,169,195)), ('cherry_planks',(229,179,170)),
    ('lava', (255, 113, 23)), ('leaves', (73, 133, 52)),
    ('grass', (119, 168, 74)), ('moss', (98, 138, 57)),
    ('snow', (239, 247, 249)), ('ice', (143, 200, 235)),
    ('sand', (223, 211, 153)), ('brick', (165, 88, 64)),
    ('planks', (187, 147, 89)), ('log', (120, 86, 55)),
    ('dirt', (143, 100, 70)), ('deepslate', (73, 74, 82)),
    ('stone', (149, 149, 145)), ('wool', (220, 218, 205))]
WATER = ('water', 'flowing_water')
AIR = ('air', 'cave_air', 'void_air', 'structure_void', 'tallgrass', 'short_grass')
MISSING = object()


def project(x, y, z):
    return x, z*S-y*C


def mix(a, b, weight):
    return tuple(int(x*(1-weight)+y*weight+0.5) for x, y in zip(a, b))


def direction(azimuth,elevation):
    a,e = radians(azimuth),radians(elevation)
    return (cos(e)*cos(a),sin(e),cos(e)*sin(a),sin(e))


SKY = [direction(60*i+phase,elevation) for elevation,phase in ((25,0),(55,30))
       for i in range(6)]+[(0,1,0,1.5)]
SUN = direction(151.39,38)[:3]
JITTER = ((.03,0,-.02),(-.02,0,.03),(.02,0,.02),(-.03,0,-.03))


def path(side,ray,distance):
    # The ray always starts at the same sub-voxel coordinates. Translation
    # by integer coordinates leaves the crossing sequence unchanged.
    origin = (.5,.5 if side else 1.0001,1.0001 if side else .5)
    cell = [int(a) for a in origin]
    step = [1 if a>0 else -1 for a in ray]
    dt = [1./abs(a) if a else 1e12 for a in ray]
    times = [abs(cell[i]+(step[i]>0)-a)*dt[i] if ray[i] else 1e12
             for i,a in enumerate(origin)]
    out = []
    while True:
        out.append(tuple(cell))
        t = min(times)
        if t>=distance:
            return tuple(out)
        for i in range(3):
            if times[i]<=t:
                cell[i] += step[i]
                times[i] += dt[i]


SKY_PATH = [[(path(side,d[:3],12),d[3]) for d in SKY] for side in (False,True)]
TOTAL = sum(d[3] for d in SKY)
SUN_PATH = [[path(side,tuple(a+b for a,b in zip(SUN,j)),40)
             for j in JITTER] for side in (False,True)]
TRANSPARENT = AIR+WATER
DYES = dict(white=(227,230,226),orange=(226,113,28),magenta=(176,54,169),
            light_blue=(60,174,211),yellow=(238,189,41),lime=(118,185,42),
            pink=(235,139,174),gray=(71,75,79),light_gray=(153,153,143),
            cyan=(21,140,146),purple=(127,55,177),blue=(53,67,159),
            brown=(125,81,52),green=(86,113,27),red=(171,48,43),black=(31,32,38))


def pigment(name,side):
    for suffix in ('_wool','_concrete','_terracotta','_carpet','_concrete_powder'):
        if name.endswith(suffix) and name[:-len(suffix)] in DYES:
            return DYES[name[:-len(suffix)]]
    if side and name in ('grass','grass_block','podzol','mycelium'):
        return (132,106,69)
    if 'log' in name and not side:
        return (184,151,102)
    if 'sandstone' in name:
        return (215,200,153)
    if 'stone_brick' in name or name=='stonebrick':
        return (125,129,132)
    if 'cobblestone' in name:
        return (116,120,114)
    if 'spruce_leaves' in name:
        return (49,104,78)
    if 'mangrove' in name and 'leaves' not in name:
        return (118,53,48)
    if 'spruce' in name and 'leaves' not in name:
        return (111,80,51)
    if 'roof' in name or 'tile' in name:
        return (67,65,70)
    return next((rgb for tag,rgb in COLORS if tag in name),(157,149,135))


DYENAMES = ('white','orange','magenta','light_blue','yellow','lime','pink','gray',
            'light_gray','cyan','purple','blue','brown','green','red','black')
WOODS = ('oak','spruce','birch','jungle','acacia','dark_oak')


def canonical(name,aux):
    if name in ('wool','carpet','stained_glass','stained_glass_pane','stained_hardened_clay',
                'concrete','concrete_powder'):
        return DYENAMES[aux&15]+'_'+('terracotta' if name=='stained_hardened_clay' else name)
    if name in ('leaves','log','leaves2','log2','planks'):
        index = (aux&7) if name=='planks' else (aux&3)+(4 if name.endswith('2') else 0)
        if index<len(WOODS):
            return WOODS[index]+'_'+name.rstrip('2')
    return name


class ReadPause(Exception):
    """Pause a cached terrain sample, never confuse a quota with unloaded air."""


class ReadBudget(object):
    def __init__(self,source):
        self.source=source
        self.left=None

    def GetTopBlockHeight(self,p):
        if self.left is not None:
            if not self.left:raise ReadPause()
            self.left-=1
        return self.source.GetTopBlockHeight(p)

    def GetBlock(self,p):
        if self.left is not None:
            if not self.left:raise ReadPause()
            self.left-=1
        return self.source.GetBlock(p)


class Scene(object):
    def __init__(self, source, cut=None, roof=False, biome=None, lights=None,
                 quality=False, shading=True):
        self.cut, self.roof, self.biome = cut, roof, biome
        self.lights, self.quality, self.shading = lights, quality, shading
        self.hit = None
        self.biomes = {}
        self.sky = {}
        self.faces = {}
        self.bands = {}



        self.index = 0
        self.emission = False
        self.source = source
        self.heights = {}
        self.blocks = {}
        self.colors = {}

    def block(self, x, y, z):
        column = (x, z)
        heights = self.heights
        h = heights.get(column, MISSING)
        if h is MISSING:
            h = self.source.GetTopBlockHeight(column)
            heights[column] = h
        if h is None:
            return None
        if y > h:
            return 'air'
        p = (x, y, z)
        blocks = self.blocks
        value = blocks.get(p, MISSING)
        if value is MISSING:
            raw = self.source.GetBlock(p)
            value = canonical(raw[0].split(':')[-1],raw[1] or 0) if raw and raw[0] else None
            blocks[p] = value
        return value

    def climate(self,x,y,z):
        key = (x//8,z//8)
        if key not in self.biomes:
            self.biomes[key] = (self.biome.GetBiomeName((x,y,z)) or '') if self.biome else ''
        return self.biomes[key]

    def light_sample(self,x,y,z):
        if not self.lights:
            return None
        px,py,pz = self.lights['pos']
        i,j = int(round((x-px)/4.0))+3, int(round((z-pz)/4.0))+3
        if 0<=i<7 and 0<=j<7:
            raw = self.lights['light'][j*7+i]
            if raw is not None and 0<=raw<=15:
                return max(0,raw-abs(py-y))/15.0
        return None

    def glow(self,x,y,z):
        return self.light_sample(x,y,z) or 0.0

    def dark(self,x,y,z):
        px,py,pz = self.lights['pos']
        return (abs(px-x)<=12 and abs(pz-z)<=12 and abs(py-y-1)<=3
                and self.light_sample(x,y+1,z)==0)

    def occluded(self,x,y,z,offsets):
        heights = self.heights
        get = self.source.GetTopBlockHeight
        for dx,dy,dz in offsets:
            loc = (x+dx,z+dz)
            if loc not in heights:
                heights[loc] = get(loc)
            top = heights[loc]
            if top is None:
                return False
            if top<y+dy:
                continue
            block = self.block(loc[0],y+dy,loc[1])
            if block is None:
                return False
            if block not in TRANSPARENT and 'glass' not in block:
                return True
        return False

    def illumination(self,x,y,z,side):
        key = x,y,z,side
        if key in self.sky:
            return self.sky[key]
        sky = sum(w for offsets,w in SKY_PATH[side] if not self.occluded(x,y,z,offsets))/TOTAL
        # Test the full jitter pattern near shadow boundaries only.
        paths = SUN_PATH[side]
        a = self.occluded(x,y,z,paths[0])
        b = self.occluded(x,y,z,paths[1])
        dark = float(a) if a==b else (1+sum(self.occluded(x,y,z,p) for p in paths[2:]))*.25
        ambient = .34*(1-.85*(1-(.15+.85*sky)))
        height = 1+.22*max(-1,min(1,(y+1-64)/64.0))
        value = (ambient,.62*(1-dark),height)
        self.sky[key] = value
        return value

    def entry(self,x,v,start):
        # Cache a conservative Y bound for eight adjacent projected rows.
        # The ray goes north as it descends. Once the highest possible
        # remaining ray elevation is below the bound, no further scan is needed.
        row = int(floor(v/8))
        key = x,row,start
        bands = self.bands
        cached = bands.get(key, MISSING)
        if cached is not MISSING:
            return cached
        lo = row*8
        last_v = getattr(self,"last_v",lo+8)
        if last_v>lo+8:last_v=lo+8
        south = int(floor((last_v+start*C)/S))
        limit = getattr(self,"min_y",start-112)
        stop = int(floor((lo+limit*C)/S))-1
        ignore = getattr(self,"ignore_distant_unknown",False)
        heights = self.heights
        get = self.source.GetTopBlockHeight
        hget = heights.get
        miss = MISSING
        z = south
        while z>=stop:
            zs = (z+1)*S-lo
            if zs < limit*C:
                break
            loc = (x,z)
            h = hget(loc, miss)
            if h is miss:
                h = get(loc)
                heights[loc] = h
            if h is not None:
                bound = int(floor(zs/C))+1
                if h+1<bound:
                    bound = h+1
                if bound>limit:
                    limit = bound
            elif not ignore and zs < (start-30)*C:
                if start-30>limit:
                    limit = start-30
            if limit>=start:
                break
            z -= 1
        result = limit+1 if limit+1<start else start
        bands[key] = result
        return result

    def shade(self,x,y,z,side,name):
        k = (x,y,z,side,id(self.lights))
        if k not in self.faces:
            self.faces[k] = (self.shade_face(x,y,z,side,name),self.emission)
        color,self.emission = self.faces[k]
        return color

    def shade_face(self,x,y,z,side,name):
        key = name,side
        if key not in self.colors:
            self.colors[key] = pigment(name,side)
        base = self.colors[key]
        if 'grass' in name or 'leaves' in name:
            biome = self.climate(x,y,z)
            for tag,tint in [('swamp',(80,101,55)), ('savanna',(186,177,81)),
                             ('jungle',(68,175,42)), ('taiga',(97,142,111)),
                             ('desert',(191,173,80)), ('snow',(115,146,124))]:
                if tag in biome:
                    base = mix(base,tint,0.68)
                    break
        self.emission = any(tag in name for tag in ('lava','torch','glowstone','lantern'))
        if self.emission or not self.shading:
            return base
        # Sample from the centre of the visible face towards a low sun.
        light = 0.84 if side else 1.0
        # Small local occlusion approximation around the exposed face.
        fy, fz = (y, z+1) if side else (y+1, z)
        for dx, dy, dz in ((1,0,0),(-1,0,0),(0,1,0) if side else (0,0,1),
                           (0,-1,0) if side else (0,0,-1)):
            neighbor = self.block(x+dx, fy+dy, fz+dz)
            if neighbor and neighbor not in AIR+WATER and 'glass' not in neighbor:
                light *= 0.92
        if self.cut is not None or self.roof:
            glow = self.glow(x,y+1,z)
            return tuple(int(v*light*(0.44+0.56*glow)) for v in base)
        if self.quality:
            ambient,sun,height = self.illumination(x,y,z,side)
            lum = sum(a*b for a,b in zip(base,(.213,.715,.072)))
            # Keep detail under overhangs. Apply a display transfer curve
            # to irradiance, not to the already display-encoded albedo.
            return tuple(max(0,min(255,int((lum+1.22*(v-lum))*1.12*height*light*
                (ambient*cool+sun*warm)**.71))) for v,cool,warm in zip(base,(.78,.91,1.22),(1.13,1,.84)))
        for step in range(1, 17):
            b = self.block(int(floor(x+0.5-0.878*step)),
                           int(floor(y+(0.51 if side else 1.01)+0.70*step)),
                           int(floor(z+(1.01 if side else 0.5)+0.479*step)))
            if b is None:
                break
            if b not in AIR+WATER and 'glass' not in b:
                light *= 0.62
                break
        return tuple(int(v*light) for v in base)

    def ray(self, u, v, center_y):
        # Walk the exact Y/Z grid crossings from south to north.
        x = int(floor(u))
        self.hit = None
        self.emission = False
        start = self.cut if self.cut is not None else (121 if self.roof else center_y+48)
        bottom = start-48 if self.cut is not None else (0 if self.roof else center_y-64)
        opened = not self.roof and self.cut is None
        if opened:
            start = self.entry(x,v,start)
        origin = (v+start*C)/S
        z, y = int(floor(origin)), start-1
        dy, dz = 1.0/S, 1.0/C
        ty, tz = dy, (origin-z)*dz
        side, depth, glass = False, 0.0, False
        t = 0.0
        while y >= bottom:
            name = self.block(x, y, z)
            if name is None:
                # A ray can start beyond the client's loaded radius.
                if y>center_y+16 and not depth and self.cut is None and not self.roof:
                    name = 'air'
                else:
                    self.hit = None
                    return CAVE_FOG if (self.cut is not None or self.roof) else FOG
            if not opened and (name in AIR or name in WATER or 'lava' in name):
                opened = True
            if not opened:
                pass
            elif name in WATER:
                if not depth:
                    self.hit = (x,y,z)
                depth += min(ty, tz)-t
            elif 'glass' in name:
                glass = True
            elif name not in AIR:
                if self.hit is None:
                    self.hit = (x,y,z)
                rgb = self.shade(x, y, z, side, name)
                if depth:
                    biome = self.climate(x,y,z)
                    water = (67,110,90) if 'swamp' in biome else ((31,155,182) if 'warm_ocean' in biome else (28,94,166))
                    if self.cut is not None or self.roof:
                        water = tuple(int(c*0.55) for c in water)
                    if self.quality and self.shading and self.cut is None and not self.roof:
                        ambient,sun,height = self.illumination(*(self.hit+(False,)))
                        water = tuple(min(255,int(c*(ambient+sun)**.65*height)) for c in water)
                    if self.quality:
                        # Absorption increases with water path length and is
                        # strongest in the red channel. Keep skylight on top.
                        r,g,b = rgb
                        wr,wg,wb = water
                        rgb = (int(r*.46*exp(-.37*depth)+wr*.82),
                               int(g*.48*exp(-.23*depth)+wg*.82),
                               min(255,int(b*.42*exp(-.14*depth)+wb*.94)))
                    else:
                        rgb = mix(rgb,water,max(.5,min(.94,1-exp(-.2*depth))))
                return mix(rgb, (194, 228, 241), 0.3) if glass else rgb
            t = min(ty, tz)
            if ty <= t:
                y -= 1
                ty += dy
                side = False
            if tz <= t:
                z -= 1
                tz += dz
                side = True
        return (28, 94, 166) if depth else (CAVE_FOG if (self.cut is not None or self.roof) else FOG)


def pixels(scene, pos, size, scale=1.0, samples=((0.5, 0.5),)):
    u, v = project(*pos)
    for j in range(size):
        for i in range(size):
            colors = [scene.ray(u+(i+a-size/2.0)*scale,
                                v+(j+b-size/2.0)*scale, pos[1]) for a, b in samples]
            yield i, j, tuple(sum(channel)//len(colors) for channel in zip(*colors))
