"""Per-save sparse projected tiles. Only public ConfigClient calls are used."""
from collections import OrderedDict
from math import floor
from DioramaScripts.renderer import S, C, project

LEVELS = (1, 4, 16, 64, 256)
SCALES = (0.25, 0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256)
DEFAULT = dict(hd=1,quality=1, slime=0, radar=1, mode=0, grid=0, night=0, zoom=2, hud=1,
               pins=1, fog=1, shade=1, danger=0,
               radarPlayers=1, radarHostile=1, radarNeutral=1, radarPassive=1, radarRangeIndex=1)
# Vertical radar range steps, in blocks (original Settings.RANGES).
RADAR_RANGES = (16, 32, 64, 128)
# Original Diorama waypoint palette (RGB), plus death grey at index 11.
PALETTE = ((229,72,77),(247,107,21),(255,197,61),(70,167,88),(18,165,148),(0,144,255),
           (62,99,221),(142,78,198),(214,64,159),(255,255,255),(176,180,186),(96,100,108),
           (141,107,75),(153,213,42),(124,226,254),(240,192,216))


def number(n):
    return ('m%d' % -n) if n < 0 else str(n)


def coordinate(pos):
    return tuple(int(floor(n)) for n in pos)


def world(u, v, y):
    return (int(floor(u)), y, int(floor((v+y*C)/S)))


class Atlas(object):
    def __init__(self, config):
        self.config = config
        self.tiles = OrderedDict()
        self.dirty = set()
        self.warned = False
        self._addresses = {}
        self.options = DEFAULT.copy()
        self.pins = []
        raw = self.load('diorama3_state')
        self.names = raw.get('names',{})
        if not isinstance(self.names,dict):
            self.names = {}
        self.colors = raw.get('colors',{})
        if not isinstance(self.colors,dict):
            self.colors = {}
        settings = raw.get('options', {})
        if isinstance(settings, dict):
            for k in DEFAULT:
                val = settings.get(k)
                if k == 'zoom':
                    limit = len(SCALES)-1
                elif k == 'mode':
                    limit = 2
                elif k == 'radarRangeIndex':
                    limit = len(RADAR_RANGES)-1
                else:
                    limit = 1
                if isinstance(val, int) and 0 <= val <= limit:
                    self.options[k] = val
        # In 0.5 the opt-in was full-screen only, and the default 'off'
        # was saved by any interaction. Migrate once to the new dual view.
        if raw.get('stream')!=1:
            self.options['quality']=self.options['hd']=self.options['shade']=1
            self.options['night']=0
        for pin in raw.get('pins', []) or []:
            if isinstance(pin, list) and len(pin)==5 and all(isinstance(n,int) for n in pin):
                self.pins.append(pin)

    def issue(self):
        if not self.warned:
            print('[DioramaCN] save unavailable, using memory')
            self.warned = True

    def load(self, key):
        try:
            data = self.config.GetConfigData(key, False)
            return data if isinstance(data, dict) else {}
        except Exception:
            self.issue()
            return {}

    def save(self, key, data):
        try:
            if self.config.SetConfigData(key, data, False):
                return True
        except Exception:
            pass
        self.issue()
        return False

    def state(self):
        return self.save('diorama3_state', dict(options=self.options, pins=self.pins, names=self.names, colors=self.colors, stream=1))

    def pin_key(self,pin):
        return '_'.join(number(n) for n in pin)

    def name(self,pin):
        return self.names.get(self.pin_key(pin),'')

    def color(self,pin):
        key = self.pin_key(pin)
        index = self.colors.get(key)
        if not isinstance(index,int) or not (0<=index<len(PALETTE)):
            index = 11 if pin[4] else 0
        return PALETTE[index]

    def rename(self,pin,name):
        if isinstance(name,bytes):
            name = name.decode('utf8','ignore')
        name = name.strip().replace(u'\xa7','').replace('\n',' ').replace('\r',' ')[:16]
        key = self.pin_key(pin)
        if name:
            self.names[key] = name
        else:
            self.names.pop(key,None)
        return self.state()

    def add(self, dim, pos, death=False):
        pin = [dim]+list(coordinate(pos))+[int(death)]
        if death:
            deaths = [p for p in self.pins if p[4]]
            for prev in deaths[:max(0,len(deaths)-2)]:
                self.names.pop(self.pin_key(prev),None)
                self.colors.pop(self.pin_key(prev),None)
                self.pins.remove(prev)
        if pin not in self.pins:
            self.pins.append(pin)
            key = self.pin_key(pin)
            if key not in self.colors:
                self.colors[key] = 11 if death else (((pin[1]*73856093)^(pin[3]*19349663))&0xffff)%9
        self.state()
        return self.pins.index(pin)

    def tile(self, key):
        data = self.tiles.pop(key,None)
        if data is None:
            data = self.load(key)
        self.tiles[key] = data
        while len(self.tiles)>160:
            old, values = self.tiles.popitem(last=False)
            if old in self.dirty:
                self.save(old, values)
                self.dirty.discard(old)
        return data

    def flush(self, count=2):
        for key in list(self.dirty)[:count]:
            if self.save(key, self.tiles[key]):
                self.dirty.remove(key)

    def address(self, layer, u, v, level):
        x, y = int(floor(u/level)), int(floor(v/level))
        bx, by = x//32, y//32
        cache = self._addresses
        ck = layer, level, bx, by
        key = cache.get(ck)
        if key is None:
            key = 'diorama3_%s_%d_%s_%s' % (layer, level, number(bx), number(by))
            if len(cache)>4096:
                cache.clear()
            cache[ck] = key
        return key, str((y%32)*32+x%32)

    def put(self, layer, u, v, rgb, height):
        # Each coarse cell holds one representative observed sample.
        value = (height+512)*16777216 + rgb[0]*65536 + rgb[1]*256 + rgb[2]
        value = str(value)
        iu, iv = int(floor(u)), int(floor(v))
        for level in LEVELS:
            key, cell = self.address(layer, u, v, level)
            data = self.tile(key)
            if level>1 and cell in data:
                # Keep a stable representative unless reobserving its position.
                if (iu%level or iv%level):
                    continue
            if data.get(cell)!=value:
                data[cell] = value
                self.dirty.add(key)

    def read(self, layer, u, v, scale):
        level = max(n for n in LEVELS if n<=max(1,scale))
        key, cell = self.address(layer, u, v, level)
        val = self.tile(key).get(cell)
        if val is not None:
            try:
                n = int(val)
                return ((n>>16&255,n>>8&255,n&255), (n>>24)-512)
            except (TypeError, ValueError):
                pass
        return None


class View(object):
    def __init__(self, width, height):
        self.w, self.h = width, height
        self.u = self.v = 0
        self.zoom = 2
        self.shift = 0
        self.track = True
        self.selected = None

    def follow(self, pos):
        self.u, self.v = project(*pos)
        self.track = True

    def pan(self, dx, dy):
        self.track = False
        self.selected = None
        self.u += dx*SCALES[self.zoom]
        self.v += dy*SCALES[self.zoom]

    def point(self, i, j):
        s = SCALES[self.zoom]
        return (self.u+(i+0.5-self.w/2.0)*s,self.v+(j+0.5-self.h/2.0)*s)

    def screen(self, pos):
        u,v = project(*pos)
        return ((u-self.u)/SCALES[self.zoom]+self.w/2.0,
                (v-self.v)/SCALES[self.zoom]+self.h/2.0)


def parse_pin(text,dim):
    if not text or len(text)>100:
        return None
    prefix = 'Diorama D%d ['%dim
    if not text.startswith(prefix) or not text.endswith(']'):
        return None
    try:
        x,y,z = [int(n.strip()) for n in text[len(prefix):-1].split(',')]
    except (TypeError,ValueError):
        return None
    if abs(x)<=30000000 and abs(z)<=30000000 and -512<=y<=1024:
        return (x,y,z)
    return None
