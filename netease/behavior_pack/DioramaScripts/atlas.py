"""Per-save sparse projected tiles. Only public ConfigClient calls are used."""
from collections import OrderedDict
from math import floor
import random
import re
import time
from DioramaScripts.renderer import S, C, project

LEVELS = (1, 4, 16, 64, 256)
SCALES = (0.25, 0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256)
CELL_KEYS = tuple(str(i) for i in range(1024))
DEFAULT = dict(hd=1,quality=1, slime=0, radar=1, mode=0, grid=0, night=0, zoom=2, hud=1,
               pins=1, fog=1, shade=1, danger=0,
               radarPlayers=1, radarHostile=1, radarNeutral=1, radarPassive=1, radarRangeIndex=1)
# Vertical radar range steps, in blocks (original Settings.RANGES).
RADAR_RANGES = (16, 32, 64, 128)
# Original Diorama waypoint palette (RGB), plus death grey at index 11.
PALETTE = ((229,72,77),(247,107,21),(255,197,61),(70,167,88),(18,165,148),(0,144,255),
           (62,99,221),(142,78,198),(214,64,159),(255,255,255),(176,180,186),(96,100,108),
           (141,107,75),(153,213,42),(124,226,254),(240,192,216))


def clean_label(text, limit=32):
    if isinstance(text,bytes):
        text = text.decode('utf8','ignore')
    if not isinstance(text,str):
        return ''
    out = []
    skip = False
    for ch in text:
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
    return u''.join(out).strip()[:limit]


def clean_initials(text, limit=2):
    if isinstance(text,bytes):
        text = text.decode('utf8','ignore')
    if not isinstance(text,str):
        return ''
    out = []
    skip = False
    for ch in text:
        if skip:
            skip = False
            continue
        if ch == u'\u00a7':
            skip = True
            continue
        code = ord(ch)
        if code < 32 or code == 127:
            continue
        if ch.isalnum():
            out.append(ch.upper())
            if len(out) >= limit:
                break
    return u''.join(out)


def number(n):
    return ('m%d' % -n) if n < 0 else str(n)


def coordinate(pos):
    return tuple(floor(n) for n in pos)


def world(u, v, y):
    return (floor(u), y, int(floor((v+y*C)/S)))


class Atlas(object):
    def __init__(self, config):
        self.config = config
        self.tiles = OrderedDict()
        self.dirty = set()
        self.warned = False
        self._addresses = {}
        self._pin_keys = {}
        self.options = DEFAULT.copy()
        self.pins = []
        raw = self.load('diorama3_state')
        self.names = raw.get('names',{})
        if not isinstance(self.names,dict):
            self.names = {}
        self.colors = raw.get('colors',{})
        if not isinstance(self.colors,dict):
            self.colors = {}
        self.initials = {}
        raw_initials = raw.get('initials',{})
        if isinstance(raw_initials,dict):
            for key,value in raw_initials.items():
                text = clean_initials(value)
                if isinstance(key,str) and text:
                    self.initials[key] = text
        self.hidden = set()
        raw_hidden = raw.get('hidden',[])
        if isinstance(raw_hidden,(list,tuple,set)):
            for key in raw_hidden:
                if isinstance(key,str) and key:
                    self.hidden.add(key)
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
        return self.save('diorama3_state', dict(options=self.options, pins=self.pins, names=self.names,
                                               colors=self.colors, initials=self.initials,
                                               hidden=sorted(self.hidden), stream=1))

    def pin_key(self,pin):
        key=tuple(pin)
        cached=self._pin_keys.get(key)
        if cached is None:
            cached='_'.join(number(n) for n in key)
            self._pin_keys[key]=cached
        return cached

    def name(self,pin):
        return self.names.get(self.pin_key(pin),'')

    def color_index(self,pin):
        key = self.pin_key(pin)
        index = self.colors.get(key)
        if not isinstance(index,int) or not (0<=index<len(PALETTE)):
            return 11 if pin[4] else 0
        return index

    def color(self,pin):
        return PALETTE[self.color_index(pin)]

    def stored_initials(self,pin):
        return self.initials.get(self.pin_key(pin),'')

    def visible(self,pin):
        return self.pin_key(pin) not in self.hidden

    def set_visible(self,pin,visible):
        key = self.pin_key(pin)
        if visible:
            self.hidden.discard(key)
        else:
            self.hidden.add(key)
        return self.state()

    def rename(self,pin,name):
        name = clean_label(name)
        key = self.pin_key(pin)
        if name:
            self.names[key] = name
        else:
            self.names.pop(key,None)
        return self.state()

    def add(self, dim, pos, death=False, name=None, color_index=None, initials=None):
        pin = [dim]+list(coordinate(pos))+[int(death)]
        if death:
            deaths = [p for p in self.pins if p[4]]
            for prev in deaths[:max(0,len(deaths)-2)]:
                pkey = self.pin_key(prev)
                self.names.pop(pkey,None)
                self.colors.pop(pkey,None)
                self.initials.pop(pkey,None)
                self.hidden.discard(pkey)
                self.pins.remove(prev)
        key = self.pin_key(pin)
        valid_color = isinstance(color_index,int) and not isinstance(color_index,bool) and 0<=color_index<len(PALETTE)
        shorthand = clean_initials(initials) if initials is not None else ''
        if pin not in self.pins:
            self.pins.append(pin)
            if name is not None:
                title = clean_label(name)
            elif death:
                title = u'\u6b7b\u4ea1 ' + time.strftime('%H:%M', time.localtime())
            else:
                title = u'\u8def\u6807 %d' % len(self.pins)
            if title:
                self.names[key] = title
            if valid_color:
                self.colors[key] = color_index
            elif key not in self.colors:
                self.colors[key] = 11 if death else random.randrange(9)
            if shorthand:
                self.initials[key] = shorthand
        else:
            if name is not None:
                title = clean_label(name)
                if title:
                    self.names[key] = title
            if valid_color:
                self.colors[key] = color_index
            if shorthand:
                self.initials[key] = shorthand
            self.hidden.discard(key)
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
        dirty = self.dirty
        if not dirty:
            return
        keys = []
        for key in dirty:
            keys.append(key)
            if len(keys) >= count:
                break
        tiles = self.tiles
        for key in keys:
            if self.save(key, tiles[key]):
                dirty.discard(key)

    def address(self, layer, u, v, level):
        x, y = floor(u/level), floor(v/level)
        bx, by = x//32, y//32
        cache = self._addresses
        ck = layer, level, bx, by
        key = cache.get(ck)
        if key is None:
            key = 'diorama3_%s_%d_%s_%s' % (layer, level, number(bx), number(by))
            if len(cache)>4096:
                cache.clear()
            cache[ck] = key
        return key, CELL_KEYS[((y&31)<<5)|(x&31)]

    def put(self, layer, u, v, rgb, height):
        # Each coarse cell holds one representative observed sample.
        value = str((height+512)*16777216 + rgb[0]*65536 + rgb[1]*256 + rgb[2])
        iu, iv = floor(u), floor(v)
        cache = self._addresses
        tiles = self.tiles
        dirty = self.dirty
        for level in LEVELS:
            x = iu // level
            y = iv // level
            bx = x // 32
            by = y // 32
            ck = layer, level, bx, by
            key = cache.get(ck)
            if key is None:
                key = 'diorama3_%s_%d_%s_%s' % (layer, level, number(bx), number(by))
                if len(cache) > 4096:
                    cache.clear()
                cache[ck] = key
            cell = CELL_KEYS[((y & 31) << 5) | (x & 31)]
            data = tiles.get(key)
            if data is None:
                data = self.tile(key)
            else:
                tiles.move_to_end(key)
            if level>1 and cell in data:
                # Keep a stable representative unless reobserving its position.
                if (iu%level or iv%level):
                    continue
            if data.get(cell)!=value:
                data[cell] = value
                dirty.add(key)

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


# Xaero's Minimap share line (WaypointShare.java): the 16 Minecraft legacy chat colours.
XAERO_COLORS = ((0,0,0),(0,0,170),(0,170,0),(0,170,170),(170,0,0),(170,0,170),
                (255,170,0),(170,170,170),(85,85,85),(85,85,255),(85,255,85),
                (85,255,255),(255,85,85),(255,85,255),(255,255,85),(255,255,255))
XAERO_DIMENSIONS = {0:'overworld', 1:'the-nether', 2:'the-end'}
XAERO_DIMENSION_IDS = {'overworld':0, 'the-nether':1, 'the-end':2}
XAERO_MAX_HORIZONTAL = 30000000
XAERO_MAX_VERTICAL = 4096
XAERO_MAX_CHAT = 256
XAERO_MAX_NAME = 32
XAERO_MAX_INITIALS = 2
XAERO_SHARED = re.compile(
    r"xaero-waypoint:([^:]{1,160}):([^:]{0,20}):(-?\d{1,9}):(~|-?\d{1,5}):(-?\d{1,9}):(\d{1,2}):(?:true|false):-?\d{1,5}:(Internal-[^\s]{1,200}-waypoints)")


def xaero_encode(text):
    return text.replace('-','^min^').replace('_','-').replace(':','^col^').replace('*','^ast^')


def xaero_decode(text):
    return text.replace('^ast^','*').replace('^col^',':').replace('-','_').replace('^min^','-')


def xaero_chat_safe(text):
    if isinstance(text,bytes):
        text = text.decode('utf8','ignore')
    if not isinstance(text,str):
        return ''
    out = []
    skip = False
    for ch in text:
        if skip:
            skip = False
            continue
        if ch == u'\u00a7':
            skip = True
            continue
        code = ord(ch)
        if code >= 32 and code != 127:
            out.append(ch)
    return u''.join(out)


def xaero_color_index(color):
    if isinstance(color,int):
        color = PALETTE[color] if 0<=color<len(PALETTE) else PALETTE[0]
    best = 15
    best_distance = None
    for i,rgb in enumerate(XAERO_COLORS):
        dr = color[0]-rgb[0]
        dg = color[1]-rgb[1]
        db = color[2]-rgb[2]
        distance = dr*dr+dg*dg+db*db
        if best_distance is None or distance<best_distance:
            best_distance = distance
            best = i
    return best


def xaero_palette_index(index):
    try:
        index = max(0,min(15,int(index)))
    except (TypeError,ValueError):
        index = 0
    chat = XAERO_COLORS[index]
    best = 0
    best_distance = None
    for i,rgb in enumerate(PALETTE):
        dr = rgb[0]-chat[0]
        dg = rgb[1]-chat[1]
        db = rgb[2]-chat[2]
        distance = dr*dr+dg*dg+db*db
        if best_distance is None or distance<best_distance:
            best_distance = distance
            best = i
    return best


def xaero_initials(name):
    out = ''
    for word in (name or '').split():
        if word:
            out += word[0].upper()
            if len(out)>=XAERO_MAX_INITIALS:
                break
    return out or '?'


def format_xaero(name, initials, x, y, z, color, dim):
    """Xaero share line for a waypoint, or None when it cannot be represented."""
    dim_name = XAERO_DIMENSIONS.get(dim)
    if dim_name is None:
        return None
    try:
        x = int(x)
        z = int(z)
        y_value = None if y is None else int(y)
    except (TypeError,ValueError):
        return None
    if abs(x)>XAERO_MAX_HORIZONTAL or abs(z)>XAERO_MAX_HORIZONTAL:
        return None
    if y_value is not None and abs(y_value)>XAERO_MAX_VERTICAL:
        return None
    if isinstance(color,int):
        color = PALETTE[color] if 0<=color<len(PALETTE) else PALETTE[0]
    safe_name = xaero_chat_safe(name).strip()
    if not safe_name:
        safe_name = 'Waypoint'
    safe_name = safe_name[:XAERO_MAX_NAME].strip() or 'Waypoint'
    if initials is None:
        initials_text = xaero_initials(safe_name)
    else:
        initials_text = u''.join(ch for ch in xaero_chat_safe(initials) if ch.isalnum())[:XAERO_MAX_INITIALS]
    tail = (':' + xaero_encode(initials_text) + ':' + str(x) + ':' +
            ('~' if y_value is None else str(y_value)) + ':' + str(z) + ':' +
            str(xaero_color_index(color)) + ':false:0:Internal-' + dim_name + '-waypoints')
    encoded = xaero_encode(safe_name)
    while len('xaero-waypoint:') + len(encoded) + len(tail) > XAERO_MAX_CHAT and len(safe_name) > 1:
        safe_name = safe_name[:-1]
        encoded = xaero_encode(safe_name)
    line = 'xaero-waypoint:' + encoded + tail
    return line if len(line)<=XAERO_MAX_CHAT else None


def parse_xaero(text):
    if isinstance(text,bytes):
        text = text.decode('utf8','ignore')
    if not isinstance(text,str) or not text or len(text)>1024:
        return None
    m = XAERO_SHARED.search(text)
    if not m:
        return None
    name = xaero_chat_safe(xaero_decode(m.group(1))).strip()
    name = name[:XAERO_MAX_NAME].strip()
    if not name:
        return None
    initials = u''.join(ch for ch in xaero_decode(m.group(2)) if ch.isalnum())
    initials = initials[:XAERO_MAX_INITIALS].upper()
    try:
        x = int(m.group(3))
        z = int(m.group(5))
        y = None if m.group(4)=='~' else int(m.group(4))
        color = int(m.group(6))
    except (TypeError,ValueError):
        return None
    raw = m.group(7)
    xaero_dim = raw[len('Internal-'):-len('-waypoints')]
    dim = XAERO_DIMENSION_IDS.get(xaero_dim.lower())
    if dim is None:
        return None
    if abs(x)>XAERO_MAX_HORIZONTAL or abs(z)>XAERO_MAX_HORIZONTAL:
        return None
    if y is not None and abs(y)>XAERO_MAX_VERTICAL:
        return None
    if color<0 or color>15:
        return None
    return dict(name=name, initials=initials, x=x, y=y, z=z, color=color,
                palette=xaero_palette_index(color), dimension=dim)
