# -*- coding: utf-8 -*-
import math
import time
try:
    # Keep long-lived tile caches out of the cyclic collector's frequent scans.
    # A full collection runs at safe points (closing the map).
    import gc
    gc.set_threshold(2000,100000,100000)
except Exception:
    gc=None
import mod.client.extraClientApi as api
from DioramaScripts.renderer import project, ReadBudget, ReadPause
from DioramaScripts.stream import Stream
from DioramaScripts.atlas import (Atlas, View, SCALES, coordinate, parse_pin, RADAR_RANGES,
                                  format_xaero, parse_xaero, PALETTE)
from DioramaScripts.live import Board, Terrain, LiveFrame
from DioramaScripts.layout import Layout
from DioramaScripts.mapping import (layer_info, CaveDetector, classify, icon_pos, mob_face, clean_name,
                                    radar_bounds, pin_position, pin_segment)

NS = 'DioramaCN'
ACTIONS = ('close','plus','minus','home','mode','up','down','pin','next','delete',
           'copy','grid','night','quality','radar','pins','fog','shade','danger','hud',
           'west','east','north','south','slime','mark','paste','tp','rename','hd',
           'radarRange','radarPlayers','radarHostile','radarNeutral','radarPassive',
           'share','hide','tools','viewtab','pintab','layertab','lite') + tuple('color%d'%i for i in range(16))
TABS = ('viewtab','pintab','layertab')
PAGES = (('west','east','north','south','quality','hd','lite'),
         ('pin','next','mark','delete','copy','paste','tp','share','hide','rename',
          'namehint','namebox') + tuple('color%d'%i for i in range(16)),
         ('shade','night','radar','pins','fog','grid','slime','danger','hud','radarRange',
          'radarPlayers','radarHostile','radarNeutral','radarPassive','legend'))
QUICK = ('plus','minus','home','mode','up','down','tools')
SWITCHES = ('quality','hd','shade','night','radar','pins','fog','grid','slime','danger','hud',
            'radarPlayers','radarHostile','radarNeutral','radarPassive')
RADAR_OPTIONS = {'player':'radarPlayers','hostile':'radarHostile',
                 'neutral':'radarNeutral','passive':'radarPassive'}
ICON_LAYERS = {'mob':(7,8), 'pin':(9,10), 'player':(11,12)}
SCAN_INTERVAL = 0.2
NAME_SLOTS = 8
SYSTEM = None


def caret_text(dz):
    return u'\u25b2' if dz > 3 else (u'\u25bc' if dz < -3 else '')


def entity_ids(raw):
    """Accept a list of ids, or an older dict-of-ids return shape."""
    if isinstance(raw, dict):
        values = list(raw.values())
        if values and all(isinstance(v, str) for v in values):
            return values
        return [k for k in raw.keys() if isinstance(k, str)]
    if isinstance(raw, (list, tuple)):
        return list(raw)
    return []


def choose_icons(mobs, pins, players, selected=None, limit=32):
    """Pick bounded icons by priority, then order layers mobs, pins, players."""
    players_sorted = sorted(players, key=lambda r: (r['dist'], r['key']))
    selected_pins = [p for p in pins if p.get('selected')]
    other_pins = sorted([p for p in pins if not p.get('selected')],
                        key=lambda r: (r['dist'], r['key']))
    hostiles = sorted([m for m in mobs if m['kind'] == 'hostile'],
                      key=lambda r: (r['dist'], r['key']))
    rest = sorted([m for m in mobs if m['kind'] != 'hostile'],
                  key=lambda r: (r['dist'], r['key']))
    chosen = set()
    for group in (selected_pins, players_sorted, other_pins, hostiles, rest):
        for item in group:
            if len(chosen) >= limit:
                break
            chosen.add(id(item))
    mobs_out = sorted([m for m in mobs if id(m) in chosen],
                      key=lambda r: (r['dist'], r['key']))
    pins_out = sorted([p for p in pins if id(p) in chosen],
                      key=lambda r: (1 if r.get('selected') else 0, r['dist'], r['key']))
    players_out = sorted([p for p in players if id(p) in chosen],
                         key=lambda r: (r['dist'], r['key']))
    return mobs_out + pins_out + players_out


def name_width(text):
    return int(sum(7.5 if ord(ch) > 0x2e80 else 4.2 for ch in text) + 0.999)


def fit_name(text, width):
    if name_width(text) <= width:
        return text
    out = ''
    for ch in text:
        if name_width(out + ch) > width - 6:
            break
        out += ch
    return (out + u'\u2026') if out else text[:1]


def place_labels(candidates, width, height, slots=NAME_SLOTS):
    """Place non-overlapping name labels, higher priority and nearer first."""
    placed = []
    rects = []
    for item in sorted(candidates, key=lambda c: (c['priority'], c['dist'], c['key'])):
        if len(placed) >= slots:
            break
        text = fit_name(item['text'], width - 12)
        if not text:
            continue
        w = min(width - 4, name_width(text))
        tx = int(round(item['px'] - w/2.0))
        ty = int(round(item['py'] + item['below']))
        tx = max(2, min(width - 2 - w, tx))
        ty = max(2, min(height - 12, ty))
        rect = (tx - 2, ty - 1, w + 4, 10)
        if any(rect[0] < r[0] + r[2] and r[0] < rect[0] + rect[2] and
               rect[1] < r[1] + r[3] and r[1] < rect[1] + rect[3] for r in rects):
            continue
        rects.append(rect)
        placed.append(dict(item, text=text, w=w, tx=tx, ty=ty))
    return placed


def version_info():
    versions = []
    for name in ('GetEngineVersion','GetMinecraftVersion'):
        try:
            versions.append(str(getattr(api,name)() or '?')[:24])
        except Exception:
            versions.append('?')
    return tuple(versions)


class MapClient(api.GetClientSystemCls()):
    def __init__(self, namespace, systemName):
        global SYSTEM
        super(MapClient,self).__init__(namespace,systemName)
        SYSTEM = self
        self.hud = self.full = None
        self.light = self.beacon = self.destination = None
        self.changes = []
        self.edits = 0
        self.atlas = None
        self.events = [(api.GetEngineNamespace(),api.GetEngineSystemName(),'UiInitFinished',self.ready),
                       (NS,'MapServer','DioramaEdit',self.edit),
                       (NS,'MapServer','DioramaDeath',self.death),
                       (NS,'MapServer','DioramaLight',self.lighting)]
        for ns,sys,event,fn in self.events:
            self.ListenForEvent(ns,sys,event,self,fn)

    def ready(self,args):
        self.versions = version_info()
        print('[DioramaCN] 0.6.0 target=3.10 engine=%s minecraft=%s'%self.versions)
        self.factory = api.GetEngineCompFactory()
        level = api.GetLevelId()
        self.blocks = self.factory.CreateBlockInfo(level)
        self.game = self.factory.CreateGame(level)
        self.biome = self.factory.CreateBiome(level)
        self.clock = self.factory.CreateTime(level)
        self.atlas = Atlas(self.factory.CreateConfigClient(level))
        for key in ('MapHUD','WorldMap'):
            api.RegisterUI(NS,key,'DioramaScripts.client.'+key,'diorama_cn.'+key)
        api.RegisterUI(NS,'Beacon','DioramaScripts.client.Beacon','diorama_cn.Beacon')
        api.CreateUI(NS,'MapHUD',{'isHud':1})

    def edit(self,args):
        self.changes = (self.changes+[args])[-16:]
        self.edits += 1

    def navigate(self,pin):
        self.destination = pin
        if not pin:
            if self.beacon:
                self.beacon.SetRemove()
                self.beacon = None
            return
        point = (pin[1]+.5,pin[2]+1.6,pin[3]+.5)
        if self.beacon:
            self.beacon.SetBindWorldPosition(pin[0],point)
        else:
            self.beacon = api.CreateUI(NS,'Beacon',{'bindWorldPosition':(pin[0],point)})

    def lighting(self,args):
        self.light = args

    def death(self,args):
        if self.atlas:
            if self.destination and self.destination[4] and self.destination[0]==args['dim']:
                self.navigate(None)
            self.atlas.add(args['dim'],args['pos'],True)

    def Destroy(self):
        global SYSTEM
        if self.atlas:
            self.atlas.flush(160)
        for ns,sys,event,fn in self.events:
            self.UnListenForEvent(ns,sys,event,self,fn)
        SYSTEM = None


class Beacon(api.GetScreenNodeCls()):
    def Update(self):
        if SYSTEM and SYSTEM.destination:
            pin = SYSTEM.destination
            foot = SYSTEM.factory.CreatePos(api.GetLocalPlayerId()).GetFootPos()
            if foot:
                distance = sum((a-b)**2 for a,b in zip(foot,pin[1:4]))**.5
                self.GetBaseUIControl('/text').asLabel().SetText(('X' if pin[4] else '*')+' %dm'%distance)


class MapHUD(api.GetScreenNodeCls()):
    big = False

    def Create(self):
        self.sys = SYSTEM
        self.atlas = self.sys.atlas
        self.opt = self.atlas.options
        self.layout = Layout(self.big)
        self.view = View(self.layout.view_w, self.layout.view_h)
        self.unit = self.layout.unit
        # The HUD always follows a locally sampled range, even on a save
        # last opened at a distant atlas-only zoom.
        self.view.zoom = 2 if self.big else min(3,self.opt['zoom'])
        self.labels = {}
        self.page = 0
        self.drawer_open = False
        self._vis_state = None
        self.switches = {}
        self.arrow = None
        self.uv = True
        self.health_check = 0
        self.load_started = None
        self.first_paint = None
        self.first_complete = None
        self.board = Board(self)
        self.reader = ReadBudget(self.sys.blocks)
        if not hasattr(self.sys,'terrain'):
            self.sys.terrain = Terrain()
        self.terrain = self.sys.terrain
        self.map_visible = None
        self.job = self.frame = self.key = self.dim = self.pos = self.drag = None
        self.press = None
        self.deadline = self.overlay_time = self.save_time = 0
        self.last_move = 0
        self.read_us = 3e-5
        self.retry_at = 0
        self.failures = 0
        self.icon_state = {}
        self.icon_nodes = {}
        self.pin_meta = {}
        self.cave = CaveDetector()
        self.scan = []
        self.scan_me = self.scan_dim = None
        self.next_scan = 0
        self.names_cache = {}
        self.name_state = {}
        self.name_nodes = {}
        self.error = False
        self.detail = Stream(self)
        self.edit_counter = 0
        self.button_state = None
        self.overlay_error = False
        self.notice = ''
        self.notice_time = 0
        self.pending = None
        self.palette = None
        self.share_pending = None
        self.share_time = 0
        for name in (ACTIONS if self.big else ('open','plus','minus')):
            b = self.ctrl('/'+name).asButton()
            b.AddTouchEventParams({'isSwallow':True,'action':name})
            b.SetButtonTouchUpCallback(self.action)
        if self.big:
            self.sys.full = self
            b = self.ctrl('/map/drag').asButton()
            b.AddTouchEventParams({'isSwallow':True})
            b.SetButtonTouchDownCallback(self.down)
            b.SetButtonTouchMoveCallback(self.move)
            b.SetButtonTouchUpCallback(self.release)
            b.SetButtonTouchCancelCallback(self.release)
            self.sync_controls_visibility()
            self.sync_switches()
            self.sync_palette()
        else:
            self.sys.hud=self
        self.visibility()
        print('[DioramaCN] UI ready')

    def sync_controls_visibility(self):
        if not self.big:
            return
        open_ = bool(getattr(self, 'drawer_open', False))
        state = (open_, self.page)
        if self._vis_state == state:
            return
        self._vis_state = state
        self.ctrl('/drawerbg').SetVisible(open_, False)
        for tab in TABS:
            self.ctrl('/' + tab).SetVisible(open_, False)
        for i, keys in enumerate(PAGES):
            show = open_ and i == self.page
            for name in keys:
                self.ctrl('/' + name).SetVisible(show, False)
            self.ctrl('/' + TABS[i] + '/on').SetVisible(show, False)

    def select_page(self, page, open_drawer=True):
        if self.big and open_drawer:
            self.drawer_open = True
        if self.page == page and self._vis_state == (bool(self.big and self.drawer_open), page):
            return
        self.page = page
        if self.big:
            self.sync_controls_visibility()
        self.overlay_time = 0
        self.sync_switches()
        self.sync_palette()
        self.UpdateScreen(False)

    def sync_switches(self):
        for key in SWITCHES:
            on=bool(self.opt[key])
            if self.switches.get(key)!=on:
                self.ctrl('/'+key+'/on').SetVisible(on,False)
                self.switches[key]=on
        if self.big:
            lite=(self.opt['quality']==1 and self.opt['hd']==0)
            if self.switches.get('lite')!=lite:
                self.ctrl('/lite/on').SetVisible(lite,False)
                self.switches['lite']=lite
            rng = RADAR_RANGES[max(0,min(len(RADAR_RANGES)-1,int(self.opt['radarRangeIndex'])))]
            self.label('/radarRange/title','高度%d'%rng)

    def sync_palette(self):
        pins=self.atlas.pins
        selected=self.view.selected
        index=-1
        if selected is not None and 0<=selected<len(pins) and pins[selected][0]==self.dim:
            index=self.atlas.color_index(pins[selected])
        if getattr(self,'palette',None)==index:
            return
        for i in range(16):
            self.ctrl('/color%d/on'%i).SetVisible(i==index,False)
        self.palette=index

    def visibility(self):
        # Visibility is a function of current UI state, never render progress.
        active=self.big or not self.sys.full
        visible=active and (self.big or bool(self.opt['hud'])) and self.dim!=-1
        if visible and self.map_visible and time.time()>=self.health_check:
            self.health_check=time.time()+1
            if not self.ctrl('/map').GetVisible():
                self.map_visible=False
        changed=visible!=self.map_visible
        if changed:
            self.ctrl('/map').SetVisible(visible,False)
            self.map_visible=visible
        if not self.big:
            state=(active,active and bool(self.opt['hud']))
            if self.button_state!=state:
                changed=True
                self.ctrl('/open').SetVisible(active,False)
                for key in ('plus','minus'):
                    self.ctrl('/'+key).SetVisible(state[1],False)
                self.button_state=state
        if changed:
            self.UpdateScreen(False)
        return visible

    def ctrl(self,path):
        return self.GetBaseUIControl('/root'+path)

    def label(self,path,text):
        if self.labels.get(path)!=text:
            self.ctrl(path).asLabel().SetText(text)
            self.labels[path] = text

    def tell(self,msg):
        self.notice,self.notice_time = msg,time.time()+3

    def down(self,args):
        x,y = args['TouchPosX'],args['TouchPosY']
        self.drag = (x,y)
        self.press = [x,y,time.time(),False]

    def move(self,args):
        if self.drag:
            x,y = args['TouchPosX'],args['TouchPosY']
            if self.press and not self.press[3]:
                if abs(x-self.press[0])>6 or abs(y-self.press[1])>6:
                    self.press[3] = True
            dx,dy = [int(round(a/float(self.unit))) for a in (self.drag[0]-x,self.drag[1]-y)]
            if dx or dy:
                self.drag = (self.drag[0]-dx*self.unit,self.drag[1]-dy*self.unit)
                self.pan(dx,dy)

    def pan(self,dx,dy):
        self.view.pan(dx,dy)
        self.pending = None
        self.overlay_time = 0
        # An in-progress frame is tied to its original origin.
        if self.job is not None:
            self.invalidate()

    def release(self,args):
        self.drag = None
        self.press = None

    def poll_long_press(self, now):
        press = self.press
        if not press or press[3] or not self.big or self.frame is None:
            return
        if now - press[2] < 0.45:
            return
        press[3] = True
        cell = self.layout.touch_cell(press[0], press[1])
        hit = self.frame.targets.get(cell) if cell else None
        if hit is not None:
            self.view.selected = self.atlas.add(self.dim, hit)
            self.tell(u'已标记 %d %d %d' % tuple(hit))
            self.overlay_time = 0
            self.UpdateScreen(False)
        else:
            self.tell(u'未知区域，尚无落点')

    def invalidate(self):
        self.key = self.job = self.frame = None
        self.pending = None
        self.overlay_time = 0

    def next_delay(self):
        if self.frame is not None and getattr(self.frame,'fog_anim',False):
            return 0.6 if self.opt['quality'] else 1.0
        return 1.2

    def action(self,args):
        a = (args.get('AddTouchEventParams') or {}).get('action') or args['ButtonPath'].split('/')[-1]
        if a in TABS:
            self.select_page(TABS.index(a), True)
            return
        if a=='tools':
            if self.big:
                self.drawer_open = not getattr(self, 'drawer_open', False)
                self._vis_state = None
                self.sync_controls_visibility()
                self.UpdateScreen(False)
            return
        if a=='open':
            if not self.sys.full:
                api.PushScreen(NS,'WorldMap')
            return
        if a=='close':
            api.PopScreen()
            return
        if self.pos is None:
            return
        v = self.view
        pins = self.atlas.pins
        if a=='lite':
            # A preset, not a third persisted flag that can drift out of sync.
            # Lite keeps Diorama's live textured look (quality=1) and only
            # drops the expensive pixel-exact HD stream (hd=0). Clicking
            # again restores the full original layer.
            if self.opt['quality']==1 and self.opt['hd']==0:
                self.opt['quality']=1
                self.opt['hd']=1
                self.tell(u'已恢复原画')
            else:
                self.opt['quality']=1
                self.opt['hd']=0
                self.tell(u'已切换轻量模式（保留实时纹理，关闭原画流）')
            self.atlas.state()
            if self.big:
                self.sync_switches()
                self.UpdateScreen(False)
            self.invalidate()
            self.overlay_time=0
            return
        if a.startswith('color'):
            idx = int(a[5:])
            if v.selected is not None and 0<=v.selected<len(pins) and pins[v.selected][0]==self.dim:
                self.atlas.colors[self.atlas.pin_key(pins[v.selected])] = idx
                self.atlas.state()
                self.tell('颜色已更改')
                self.sync_palette()
                if self.big:
                    self.UpdateScreen(False)
                self.overlay_time = 0
            else:
                self.tell('请先选择路标')
            return
        if a=='home':
            v.follow(self.pos)
            v.shift,v.selected = 0,None
        elif a in ('plus','minus'):
            limit = len(SCALES)-1 if self.big else 3
            zoom = max(0,min(limit,v.zoom+(-1 if a=='plus' else 1)))
            if zoom==v.zoom:
                return
            v.zoom = zoom
            if not self.big:
                self.opt['zoom'] = v.zoom
        elif a=='mark':
            if v.selected is not None:
                dest = pins[v.selected]
                self.sys.navigate(None if self.sys.destination==dest else dest)
                self.tell('导航已开启' if self.sys.destination else '导航已关闭')
            else:
                self.sys.navigate(None)
                self.tell('请先选择路标')
        elif a=='mode':
            self.opt[a] = (self.opt[a]+1)%3
            v.shift = 0
        elif a in ('up','down'):
            self.opt['mode'] = 2
            v.shift = max(-120,min(120,v.shift+(4 if a=='up' else -4)))
        elif a=='pin':
            p = self.pos if v.track else self.target()
            if p is not None:
                v.selected = self.atlas.add(self.dim,p)
                self.tell('已标记 %d %d %d'%tuple(p))
            else:
                self.tell('未知区域，尚无落点')
        elif a=='next':
            choices = [i for i,p in enumerate(pins) if p[0]==self.dim]
            if choices:
                n = choices.index(v.selected)+1 if v.selected in choices else 0
                v.selected = choices[n%len(choices)]
                p = pins[v.selected]
                v.follow(p[1:4])
                v.track = False
                self.tell(('死亡点 ' if p[4] else '路标 ')+('%d %d %d'%tuple(p[1:4])))
            else:
                self.tell('当前维度暂无路标')
        elif a=='rename':
            if v.selected is not None and v.selected<len(pins):
                name = self.ctrl('/namebox').asTextEditBox().GetEditText()
                if name and name.strip():
                    self.tell('名称已保存' if self.atlas.rename(pins[v.selected],name) else '仅在本次生效')
                else:
                    self.tell('请在下方输入名称')
            else:
                self.tell('请先选择路标')
        elif a=='delete':
            if v.selected is not None and v.selected<len(pins) and pins[v.selected][0]==self.dim:
                if self.pending==tuple(pins[v.selected]) and time.time()<self.notice_time:
                    if getattr(self.sys,'destination',None)==pins[v.selected]:
                        self.sys.navigate(None)
                    old_key = self.atlas.pin_key(pins[v.selected])
                    self.atlas.names.pop(old_key,None)
                    self.atlas.colors.pop(old_key,None)
                    self.atlas.initials.pop(old_key,None)
                    self.atlas.hidden.discard(old_key)
                    pins.pop(v.selected)
                    v.selected = None
                    self.tell('已删除')
                else:
                    self.tell('再次点击删除以确认')
                    self.pending = tuple(pins[v.selected])
                    return
            else:
                self.tell('请先选择路标')
        elif a=='paste':
            clip = self.sys.game.GetClipboardContent()
            if isinstance(clip,bytes):
                clip = clip.decode('utf8','ignore')
            p = parse_pin(clip,self.dim)
            if p is not None:
                v.selected = self.atlas.add(self.dim,p)
                v.follow(p)
                v.track = False
                self.tell('已导入 %d %d %d'%p)
            else:
                shared = parse_xaero(clip)
                now = time.time()
                if shared is None:
                    self.tell('请复制当前维度的 Diorama 坐标或 Xaero 分享码')
                elif shared['dimension'] != self.dim:
                    self.share_pending = None
                    self.tell('分享码属于其他维度，无法在当前维度添加')
                else:
                    height_unknown = shared['y'] is None
                    yy = int(self.pos[1]) if height_unknown else shared['y']
                    if abs(shared['x'])>30000000 or abs(shared['z'])>30000000 or not (-512<=yy<=1024):
                        self.tell('分享码坐标超出本地范围')
                    else:
                        key = (clip, yy)
                        if self.share_pending==key and now<self.share_time:
                            v.selected = self.atlas.add(
                                self.dim,(shared['x'],yy,shared['z']),
                                name=shared['name'],color_index=shared['palette'],
                                initials=shared['initials'])
                            v.follow((shared['x'],yy,shared['z']))
                            v.track = False
                            self.share_pending = None
                            self.tell(u'已添加 %s'%shared['name'])
                        else:
                            self.share_pending = key
                            self.share_time = now+8.0
                            height = (u'高度未知，使用当前 Y=%d'%yy if height_unknown
                                      else u'Y=%d'%yy)
                            self.tell(u'预览：%s  %d %d %d  %s；再点粘贴确认'%(
                                shared['name'],shared['x'],yy,shared['z'],height))
        elif a=='hide':
            if v.selected is not None and 0<=v.selected<len(pins) and pins[v.selected][0]==self.dim:
                pin = pins[v.selected]
                shown = not self.atlas.visible(pin)
                self.atlas.set_visible(pin, shown)
                self.label('/hide/title', u'显示' if not shown else u'隐藏')
                self.tell(u'路标已显示' if shown else u'路标已隐藏')
                self.overlay_time = 0
                if self.big:
                    self.UpdateScreen(False)
            else:
                self.tell(u'请先选择路标')
        elif a=='share':
            if v.selected is not None and 0<=v.selected<len(pins) and pins[v.selected][0]==self.dim:
                pin = pins[v.selected]
                name = self.atlas.name(pin) or (u'死亡点' if pin[4] else u'路标')
                text = format_xaero(name,self.pin_initials(pin,v.selected),
                                    pin[1],pin[2],pin[3],self.atlas.color(pin),self.dim)
                if text:
                    ok = self.sys.game.SetClipboardContent(text)
                    self.tell(u'已复制 Xaero 分享码' if ok else u'复制失败')
                else:
                    self.tell(u'该维度或坐标不支持分享码')
            else:
                self.tell(u'请先选择路标')
        elif a in ('copy','tp'):
            p = pins[v.selected][1:4] if v.selected is not None else (self.pos if v.track else self.target())
            if p:
                text = ('/tp @s %d %d %d'%tuple(p)) if a=='tp' else ('Diorama D%d [%d, %d, %d]'%((self.dim,)+tuple(p)))
                ok = self.sys.game.SetClipboardContent(text)
                self.tell(('已复制指令，请检查落点' if a=='tp' else '已复制坐标') if ok else '复制失败')
            else:
                self.tell('未知区域')
        elif a in ('west','east','north','south'):
            self.pan({'west':-8,'east':8}.get(a,0),{'north':-8,'south':8}.get(a,0))
            return
        elif a=='radarRange':
            limit = len(RADAR_RANGES)-1
            self.opt['radarRangeIndex'] = (self.opt['radarRangeIndex']+1) % (limit+1)
            self.tell('雷达垂直范围 %d 格'%RADAR_RANGES[self.opt['radarRangeIndex']])
            self.next_scan = 0
            if self.big:
                self.sync_switches()
                self.UpdateScreen(False)
        elif a in self.opt:
            self.opt[a] = 1-self.opt[a]
            if a in ('radar','radarPlayers','radarHostile','radarNeutral','radarPassive'):
                self.next_scan = 0
            if a=='hd' and self.opt[a]:
                self.opt['quality']=1
                self.detail.disabled=False
                small=getattr(self.sys,'hud',None)
                if small:small.detail.disabled=False
                self.tell('双图原画已启用' if v.zoom<=3 else '放大到实时范围开启原画')
            if a=='quality' and not self.opt[a]:
                self.opt['hd']=0
            if self.big:
                self.sync_switches()
                self.UpdateScreen(False)
        self.atlas.state()
        if a in ('home','plus','minus','next','paste','mode','up','down','shade','quality','hd',
                 'night','grid','fog','danger','slime'):
            self.invalidate()
        self.overlay_time=0
        if self.big:
            was=self.palette
            self.sync_palette()
            if was!=self.palette:
                self.UpdateScreen(False)

    def pin_initials(self,pin,idx):
        stored = self.atlas.stored_initials(pin)
        if stored:
            return stored
        name = self.atlas.name(pin)
        if not name:
            return str(idx+1)
        out = ''
        for word in name.split():
            if word:
                out += word[0].upper()
                if len(out) >= 2:
                    break
        return out or str(idx+1)

    def target(self):
        if self.frame:
            return self.frame.targets.get((self.view.w//2,self.view.h//2))

    def Destroy(self):
        if getattr(self,'sys',None) and self.big:
            if self.sys.full is self:
                self.sys.full = None
                hud=getattr(self.sys,'hud',None)
                if hud:
                    hud.invalidate()
                    hud.visibility()
            self.atlas.flush(8)
            if gc:
                try:gc.collect()
                except Exception:pass
        # Native widgets can retain the script screen through callbacks.
        # Drop per-screen references, keeping only the shared terrain bank.
        if hasattr(self,'detail'):
            self.detail.dispose()
            self.board.slots.clear()
            self.board.hud=None
            self.icon_nodes.clear()
            self.name_nodes.clear()
            self.job=self.frame=None
            self.error=True

    def Update(self):
        if getattr(self,'error',True) or not SYSTEM:
            return
        if time.time()<self.retry_at:
            return
        try:
            self.step()
        except Exception as err:
            self.failures += 1
            self.retry_at = time.time()+min(8,0.5*2**min(4,self.failures-1))
            if self.failures<=3 or self.failures%10==0:
                print('[DioramaCN] update failed, retry %d: %r'%(self.failures,err))
            self.board.reset()
            self.map_visible = None
            self.job = self.key = self.frame = None
            self.deadline = 0
            self.overlay_time = 0
            try:
                self.detail.reset(True)
                self.label('/status','RETRY %d'%self.failures)
            except Exception:
                pass

    def step(self):
        sys = self.sys
        if not self.big and (sys.full or not self.opt['hud']):
            self.visibility()
            return
        dim=sys.game.GetCurrentDimension()
        if dim!=self.dim:
            self.detail.reset(True)
            self.dim=dim
            self.invalidate()
            self.pos=None
            self.scan=[]; self.scan_dim=None; self.next_scan=0; self.names_cache={}
            self.view.track,self.view.shift,self.view.selected=True,0,None
        if not self.visibility():
            return
        me=api.GetLocalPlayerId()
        foot=sys.factory.CreatePos(me).GetFootPos()
        if not foot:
            return
        now=time.time()
        if getattr(self,'block_source',None) is not sys.blocks:
            # A replaced block source invalidates shared height/block caches
            # (test/dev block reloads); keep stale None samples from hiding
            # the new source.
            self.block_source=sys.blocks
            self.reader=ReadBudget(sys.blocks)
            self.terrain.reset_samples(now)
            self.terrain.tiles.clear()
            self.terrain.bank.tiles.clear()
            self.frame=self.key=self.job=None
            self.detail.reset(True)
        if self.load_started is None:self.load_started=now
        pos=self.pos=coordinate(foot)
        v=self.view
        scale=SCALES[v.zoom]
        if v.track:
            v.follow(pos)
        # Snap both screens to one world-aligned lattice, including negative axes.
        v.u=round(v.u/scale)*scale
        v.v=round(v.v/scale)*scale
        key=(dim,v.u,v.v,v.zoom,v.shift,self.opt['mode'])
        moved=key!=self.key
        edited=self.edit_counter!=getattr(sys,'edits',0)
        if moved or edited or (self.job is None and now>=self.deadline):
            if moved and self.key is not None:
                self.last_move=now
            changes=getattr(sys,'changes',[])
            patches=[project(*item['pos']) for item in changes if item['dim']==dim]
            sys.changes=[]
            defer = (self.detail.task is not None and not moved and not edited
                     and 0<self.detail.progress<100)
            self.terrain.prepare(dim,now,patches,defer)
            self.edit_counter=getattr(sys,'edits',0)
            layer=self.cave.update(sys.blocks,dim,pos,self.opt['mode'],v.shift,now)
            lights=sys.light if sys.light and sys.light['dim']==dim else None
            hour=(sys.clock.GetTime() or 0)%24000
            night=max(0,min(1,(hour-12000)/1500.0,(24000-hour)/1500.0))
            if self.reader.source is not sys.blocks:
                self.reader=ReadBudget(sys.blocks)
            self.frame=LiveFrame(self.terrain,now,self.atlas,self.reader,sys.biome,lights,pos,dim,v,layer,night)
            self.key=key
            self.job=self.board.start(self.frame)
            self.detail.begin(self.frame,self.unit,defer_flush=True)
            self.deadline=now+1.2
        if moved or now>=self.overlay_time:
            self.overlay_time=now+.12
            try:
                self.overlay(me,foot,now)
                self.poll_long_press(now)
            except Exception as err:
                if not self.overlay_error:
                    print('[DioramaCN] overlay unavailable %r'%err)
                    self.overlay_error=True
        # Bound native misses across both samplers. Coarse covers, overlays
        # and cave detection above are separate synchronous operations.
        self.reader.left=128
        try:
            self.advance(now)
        finally:
            self.reader.left=None
        if now>=self.save_time and (time.time()-now<.005 or now-self.save_time>1):
            self.atlas.flush(1)
            self.save_time=now+.25

    def advance(self,now):
        tbase=time.time()
        reads_before=self.reader.left
        if self.job is not None:
            uv_left=64
            for _ in range(96):
                try:
                    result=next(self.job)
                    if result is ReadPause:
                        break
                    if result:
                        uv_left-=result
                        if uv_left<=0:break
                except StopIteration:
                    self.job=None
                    self.failures=0
                    self.deadline=time.time()+self.next_delay()
                    self.overlay_time=0
                    break
                if self.reader.left<=16 or time.time()-now>=.0008:
                    break
        used=reads_before-self.reader.left if reads_before is not None else 0
        spent=time.time()-tbase
        if used>0 and spent>0:
            sample=spent/used
            if sample<0.002:
                self.read_us=min(0.002,max(2e-6,self.read_us*.7+sample*.3))
        moving = (now - self.last_move) < 0.35 if self.last_move else False
        if self.detail.task is not None and not moving:
            # Let the base map move first, keeping a small read reserve for
            # the HD pass. Use a fresh wall-clock deadline: a phone update
            # can spend longer than the budget before reaching here, and a
            # deadline based on the old start time kept HD at 0/100 forever.
            catchup=self.detail.progress<90
            if self.reader.left:
                cap=int(.0005/max(2e-6,self.read_us))
                cap=max(16,min(48,cap))
                if self.reader.left>cap:
                    self.reader.left=cap
                t=time.time()
                end=t+(.0005 if catchup else (.0004 if self.big else .0003))
                self.detail.step(time.time,end)
            if self.detail.task is None:
                self.overlay_time=0
                self.deadline=time.time()+self.next_delay()
        elif self.detail.dirty:
            # Commit removed tiles before leaving this update, even when no
            # replacement work is queued. Never issue an extra strip flush
            # before the detailed renderer has had its slice.
            self.detail.flush()
        if self.first_paint is None and self.detail.visible:
            self.first_paint=time.time()-self.load_started
        if (self.first_complete is None and self.detail.progress==100 and
                self.first_paint is not None and not self.detail.unknown):
            self.first_complete=time.time()-self.load_started
            print('[DioramaCN] %s firstHD=%.3fs fullHD=%.3fs fold=%d'%(
                'WorldMap' if self.big else 'MapHUD',self.first_paint,self.first_complete,self.detail.fold))

    def scan_entity_list(self, me, foot, rng):
        s = self.sys
        v = self.view
        query = getattr(s.game, 'GetEntitiesInSquareArea', None)
        if callable(query):
            try:
                start, end = radar_bounds(v, foot, rng)
                raw = query(None, start, end)
                if raw is not None:
                    return entity_ids(raw)
            except Exception:
                pass
        span = (v.w + v.h) * SCALES[v.zoom]
        base = min(64, max(32, int(span * .6) + 2))
        radius = min(128, max(base, rng))
        try:
            raw = s.game.GetEntitiesAround(me, radius, {})
        except Exception:
            raw = []
        return entity_ids(raw)

    def scan_radar(self, me, foot, now):
        opt = self.opt
        index = max(0, min(len(RADAR_RANGES) - 1, int(opt.get('radarRangeIndex', 1))))
        rng = RADAR_RANGES[index]
        ids = self.scan_entity_list(me, foot, rng)
        records = []
        seen = set()
        player_ids = set()
        for eid in ids:
            if eid in seen:
                continue
            seen.add(eid)
            if len(seen) > 256:
                break
            if eid == me:
                continue
            try:
                p = self.sys.factory.CreatePos(eid).GetFootPos()
            except Exception:
                p = None
            if not p or len(p) < 3:
                continue
            if abs(p[1] - foot[1]) > rng:
                continue
            try:
                comp = self.sys.factory.CreateEngineType(eid)
                name = (comp.GetEngineTypeStr() or '').split(':')[-1]
                mob = api.GetMinecraftEnum().EntityType.Mob
                if name != 'player' and ((comp.GetEngineType() or 0) & mob) != mob:
                    continue
            except Exception:
                continue
            kind = classify(name)
            if not opt.get(RADAR_OPTIONS.get(kind, ''), 1):
                continue
            face = mob_face(name)
            sprite = ('textures/ui/diorama_face_' + face if face
                      else 'textures/ui/diorama_dot_' + kind)
            records.append((eid, tuple(p), kind, sprite))
            if kind == 'player':
                player_ids.add(eid)
        self.scan = records
        self.scan_dim = self.dim
        self.next_scan = now + SCAN_INTERVAL
        if player_ids:
            self.names_cache = {k: v for k, v in self.names_cache.items() if k in player_ids}
        else:
            self.names_cache = {}
        return records

    def player_label(self, eid, now):
        entry = self.names_cache.get(eid)
        if entry and now < entry[1]:
            return entry[0]
        name = ''
        try:
            maker = getattr(self.sys.factory, 'CreateName', None)
            if callable(maker):
                comp = maker(eid)
                if comp is not None:
                    getter = getattr(comp, 'GetName', None)
                    if callable(getter):
                        name = clean_name(getter())
        except Exception:
            name = ''
        self.names_cache[eid] = (name, now + 2.0)
        return name

    def update_names(self, placed):
        refresh = False
        for n, item in enumerate(placed):
            state = (item['text'], item['w'], item['tx'], item['ty'], item['alpha'])
            if self.name_state.get(n) == state:
                continue
            if n not in self.name_nodes:
                self.name_nodes[n] = (self.ctrl('/map/pname%d' % n),
                                      self.ctrl('/map/pnamebg%d' % n))
            label_node, bg_node = self.name_nodes[n]
            text, w, tx, ty, alpha = state
            if n not in self.name_state:
                label_node.SetVisible(True, False)
                bg_node.SetVisible(True, False)
                refresh = True
            bg_node.SetSize((w + 4, 10))
            bg_node.SetPosition((tx - 2, ty - 1))
            bg_node.asImage().SetSpriteColor((0., 0., 0.))
            bg_node.SetAlpha(.565 * alpha)
            label_node.SetSize((w, 10))
            label_node.SetPosition((tx, ty))
            label_node.asLabel().SetText(text)
            label_node.asLabel().SetTextColor((1., 1., 1.))
            label_node.SetAlpha(alpha)
            self.name_state[n] = state
        for n in list(self.name_state):
            if n < len(placed):
                continue
            del self.name_state[n]
            for node in self.name_nodes[n]:
                node.SetVisible(False, False)
            refresh = True
        if refresh:
            self.UpdateScreen(False)

    def overlay(self,me,foot,now):
        s,v = self.sys,self.view
        rot = s.factory.CreateRot(me).GetRot() or (0,0)
        heading=int(math.floor(rot[1]/45.0+.5))%8
        compass = ('S','SW','W','NW','N','NE','E','SE')[heading]
        arrow=self.ctrl('/map/needle')
        point=icon_pos(v,foot)
        if self.arrow is None or bool(point)!=self.arrow[0]:
            arrow.SetVisible(bool(point))
        if point:
            if self.arrow is None or not self.arrow[0] or self.arrow[1]!=heading:
                arrow.asImage().SetSprite('textures/ui/diorama_arrow%d'%heading)
            if self.arrow is None or point!=self.arrow[2]:
                arrow.SetPosition((point[0]*self.unit-6,point[1]*self.unit-6))
        self.arrow=(bool(point),heading,point)
        zone = (s.biome.GetBiomeName(self.pos) or '?').split(':')[-1] if self.big else ''
        xyz = '%d %d %d'%self.pos
        status=''
        if self.big:
            if self.detail.task is not None and self.detail.progress<100:
                status='HD %d/100'%self.detail.progress
            elif self.detail.progress==100:
                status='HD' if not self.detail.unknown else '部分加载'
            elif self.detail.disabled:
                status='SD'
            elif self.job is not None and self.frame.drawn==self.frame.total:
                status='纹理'
            elif self.job is not None:
                status='%d/100'%(100*self.frame.drawn//max(1,self.frame.total))
            else:
                status='LIVE'
            ver=getattr(s,'versions',('?','?'))[1][:12]
            if self.page==2:
                if self.detail.integral and self.detail.fold>1:status+=' /2'
                if self.first_complete is not None:status+=' %.1fs'%self.first_complete
                status='0.6.0   BE %s   %s'%(ver,status)
            else:
                zone={'plains':'平原','birch_forest':'白桦林','forest':'森林','river':'河流',
                      'deep_ocean':'深海','ocean':'海洋','taiga':'针叶林','desert':'沙漠',
                      'savanna':'热带草原','swamp':'沼泽','jungle':'丛林'}.get(zone,zone[:15])
                status='%s    %s'%(zone,'实时' if status=='LIVE' else status)
        self.label('/status',('%s %s %s'%(compass,xyz,status)).strip())
        if self.big:
            layer={0:'主世界',1:'下界',2:'末地'}.get(self.dim,'D%d'%self.dim)
            if self.frame.scene.cut is not None:
                layer+=' 洞穴 Y=%d'%self.frame.scene.cut
            elif self.dim==1:
                layer+=' 顶视'
            else:
                layer+=' 地表'
            p = self.target()
            aim='跟随' if v.track else ('中心 %d %d %d'%p if p else '未探索')
            text='%s    %s    %s'%(layer,xyz,aim)
            if v.selected is not None and v.selected<len(self.atlas.pins):
                pin = self.atlas.pins[v.selected]
                title = self.atlas.name(pin)
                if title:
                    text = u'%s  %d %d %d'%((title,)+tuple(pin[1:4]))
            self.label('/info',self.notice if now<self.notice_time else text)
            mode_text = '自动' if self.opt['mode']==0 else ('地表' if self.opt['mode']==1 else '洞穴')
            self.label('/mode/title',mode_text)
            if v.selected is not None and 0<=v.selected<len(self.atlas.pins) and self.atlas.pins[v.selected][0]==self.dim:
                self.label('/hide/title',u'隐藏' if self.atlas.visible(self.atlas.pins[v.selected]) else u'显示')
            if self.switches.get('cross')!=v.track:
                self.ctrl('/map/cross').SetVisible(not v.track)
                self.switches['cross']=v.track
        # Draw order of the original map: mobs, then waypoints, then other players.
        active = bool(self.opt['radar']) and any(
            self.opt.get(RADAR_OPTIONS[k], 1) for k in RADAR_OPTIONS)
        if active:
            if now >= self.next_scan or self.scan_dim != self.dim:
                self.scan_radar(me, foot, now)
        else:
            if self.scan:
                self.scan = []
            if not self.opt['radar']:
                self.names_cache = {}
            self.next_scan = 0

        rindex = max(0, min(len(RADAR_RANGES)-1, int(self.opt.get('radarRangeIndex', 1))))
        rng = RADAR_RANGES[rindex]
        mobs = []
        players = []
        if active:
            allow = {'hostile': self.opt.get('radarHostile', 1),
                     'neutral': self.opt.get('radarNeutral', 1),
                     'passive': self.opt.get('radarPassive', 1),
                     'player': self.opt.get('radarPlayers', 1)}
            unit = self.unit
            f0, f1, f2 = foot
            for eid, pos, kind, sprite in self.scan:
                if not allow.get(kind, 1):
                    continue
                dz = pos[1] - f1
                if abs(dz) > rng:
                    continue
                at = icon_pos(v, pos)
                if not at:
                    continue
                fade = max(0., abs(dz)-8)/40.
                alpha = max(.45, 1.-fade)
                d0 = pos[0] - f0
                d2 = pos[2] - f2
                record = dict(role=('player' if kind=='player' else 'mob'),
                              kind=kind, key=eid, eid=eid,
                              at=(at[0]*unit, at[1]*unit), size=10.0,
                              clamped=False, sprite=sprite, color=(1., 1., 1.),
                              text=caret_text(dz), text_color=(1., 1., 1.),
                              alpha=alpha, tip=None,
                              dist=d0**2 + dz**2 + d2**2)
                (players if kind=='player' else mobs).append(record)
        pins = []
        if self.opt['pins']:
            raw_pins = []
            atlas = self.atlas
            meta_cache = self.pin_meta
            pins_list = atlas.pins
            for idx, p in enumerate(pins_list):
                if p[0] != self.dim:
                    continue
                pk = atlas.pin_key(p)
                if pk in atlas.hidden:
                    continue
                name = atlas.names.get(pk, '')
                stored = atlas.initials.get(pk, '')
                cidx = atlas.colors.get(pk)
                mkey = (pk, idx, name, stored, cidx, p[4])
                meta = meta_cache.get(mkey)
                if meta is None:
                    if not isinstance(cidx, int) or not (0 <= cidx < len(PALETTE)):
                        cidx = 11 if p[4] else 0
                    rgb = PALETTE[cidx]
                    color = tuple(c/255. for c in rgb)
                    if p[4]:
                        text = u'\u271d'
                    elif stored:
                        text = stored
                    elif not name:
                        text = str(idx+1)
                    else:
                        out = ''
                        for word in name.split():
                            if word:
                                out += word[0].upper()
                                if len(out) >= 2:
                                    break
                        text = out or str(idx+1)
                    lum = .299*rgb[0] + .587*rgb[1] + .114*rgb[2]
                    text_color = (16/255.,20/255.,24/255.) if lum > 160 else (1.,1.,1.)
                    meta = (name, color, text, text_color)
                    if len(meta_cache) > 256:
                        meta_cache.clear()
                    meta_cache[mkey] = meta
                name, color, text, text_color = meta
                x, y, size, clamped, angle = pin_position(v, p[1:4], self.unit, self.big)
                d0 = p[1] - foot[0]
                d1 = p[2] - foot[1]
                d2 = p[3] - foot[2]
                entry = dict(role='pin', kind='pin', key=idx, idx=idx,
                             selected=(v.selected == idx),
                             at=(x*self.unit, y*self.unit), size=size,
                             clamped=clamped, angle=angle,
                             sprite='textures/ui/diorama_disc', color=color,
                             text=text, text_color=text_color,
                             alpha=1.0, tip=None, name=name,
                             dist=d0**2 + d1**2 + d2**2)
                if clamped:
                    entry['segment'] = pin_segment(v, x, y, self.unit, self.big)
                raw_pins.append(entry)
            groups = {}
            keep = []
            for entry in raw_pins:
                if not entry['clamped']:
                    keep.append(entry)
                    continue
                seg = entry['segment']
                chosen = groups.get(seg)
                if chosen is None:
                    groups[seg] = entry
                else:
                    def rank(e):
                        return (0 if e.get('selected') else 1, e['dist'], e['key'])
                    if rank(entry) < rank(chosen):
                        groups[seg] = entry
            keep.extend(groups.values())
            for entry in keep:
                if entry['clamped']:
                    size = entry['size']
                    angle = entry['angle']
                    ii = int(math.floor(angle/(math.pi/4)+.5)) % 8
                    tip_size = max(6.0, float(int(round(size*0.55+2.0))))
                    tip_center = (entry['at'][0] + math.cos(angle)*size*0.62,
                                  entry['at'][1] + math.sin(angle)*size*0.62)
                    entry['tip'] = ('textures/ui/diorama_pinarrow%d'%ii,
                                    entry['color'], tip_center, tip_size)
                pins.append(entry)
        icons = choose_icons(mobs, pins, players, v.selected, 32)
        index = 0
        refresh = False
        for icon in icons:
            role = icon['role']
            sprite_name = icon['sprite']
            sprite_color = icon['color']
            text = icon['text']
            text_color = icon['text_color']
            alpha = icon['alpha']
            at = icon['at']
            size = icon['size']
            tip = icon['tip']
            state = (role, sprite_name, sprite_color, text, text_color, alpha, at, size, tip)
            previous = self.icon_state.get(index)
            if previous == state:
                index += 1
                continue
            if index not in self.icon_nodes:
                self.icon_nodes[index] = (self.ctrl('/map/m%d' % index),
                                           self.ctrl('/map/face%d' % index),
                                           self.ctrl('/map/tip%d' % index))
            tag, sprite, tipnode = self.icon_nodes[index]
            if previous:
                (prev_role, prev_sprite, prev_sprite_color, prev_text, prev_text_color,
                 prev_alpha, prev_at, prev_size, prev_tip) = previous
            else:
                prev_role = prev_sprite = prev_sprite_color = None
                prev_text = prev_text_color = prev_alpha = prev_at = prev_size = prev_tip = None
            if prev_role != role:
                sprite.SetLayer(ICON_LAYERS[role][0])
                tag.SetLayer(ICON_LAYERS[role][1])
                tipnode.SetLayer(ICON_LAYERS[role][0] - 1)
            if prev_sprite is None:
                sprite.SetVisible(True, False)
                refresh = True
            if prev_sprite != sprite_name:
                sprite.asImage().SetSprite(sprite_name)
            if prev_sprite_color != sprite_color:
                sprite.asImage().SetSpriteColor(sprite_color)
            if prev_size != size:
                sprite.SetSize((size, size))
            if prev_at != at or prev_size != size:
                sprite.SetPosition((at[0]-size/2.0, at[1]-size/2.0))
            if prev_alpha != alpha:
                sprite.SetAlpha(alpha)
            if text:
                if not prev_text:
                    tag.SetVisible(True, False)
                    refresh = True
                if prev_text != text:
                    tag.asLabel().SetText(text)
                if prev_text_color != text_color:
                    tag.asLabel().SetTextColor(text_color)
                if prev_at != at or prev_role != role or prev_size != size or prev_text != text:
                    if role == 'pin':
                        tag.SetPosition((at[0]-8, at[1]-5))
                    else:
                        tag.SetPosition((at[0]-1, at[1]-10))
                if prev_alpha != alpha:
                    tag.SetAlpha(alpha)
            else:
                if prev_text is None:
                    tag.SetVisible(False, False)
                elif prev_text:
                    tag.SetVisible(False, False)
                    refresh = True
            if tip:
                tip_sprite, tip_color, tip_center, tip_size = tip
                if prev_tip is None:
                    tipnode.SetVisible(True, False)
                    refresh = True
                    prev_tip_sprite = prev_tip_color = prev_tip_center = prev_tip_size = None
                else:
                    prev_tip_sprite, prev_tip_color, prev_tip_center, prev_tip_size = prev_tip
                if prev_tip_sprite != tip_sprite:
                    tipnode.asImage().SetSprite(tip_sprite)
                if prev_tip_color != tip_color:
                    tipnode.asImage().SetSpriteColor(tip_color)
                if prev_tip_size != tip_size:
                    tipnode.SetSize((tip_size, tip_size))
                if prev_tip_center != tip_center or prev_tip_size != tip_size:
                    tipnode.SetPosition((tip_center[0]-tip_size/2.0, tip_center[1]-tip_size/2.0))
            else:
                if prev_tip is None and prev_role is None:
                    tipnode.SetVisible(False, False)
                elif prev_tip is not None:
                    tipnode.SetVisible(False, False)
                    refresh = True
            self.icon_state[index] = state
            index += 1
        for n in list(self.icon_state):
            if n < index:
                continue
            del self.icon_state[n]
            for node in self.icon_nodes[n]:
                node.SetVisible(False, False)
            refresh = True
        if self.big:
            eff_zoom = self.unit / float(SCALES[v.zoom])
            candidates = []
            for icon in icons:
                if icon['role'] == 'player':
                    label_text = self.player_label(icon['eid'], now) if active else ''
                    if label_text:
                        candidates.append(dict(text=label_text, priority=1, dist=icon['dist'],
                                               key=icon['key'], px=icon['at'][0], py=icon['at'][1],
                                               below=icon['size']*.75+2, alpha=icon['alpha']))
                elif icon['role'] == 'pin':
                    name = icon.get('name') or ''
                    if name and not icon.get('clamped') and (icon.get('selected') or eff_zoom >= 2):
                        candidates.append(dict(text=name,
                                               priority=0 if icon.get('selected') else 2,
                                               dist=icon['dist'], key=icon['key'],
                                               px=icon['at'][0], py=icon['at'][1],
                                               below=icon['size']/2.0+3, alpha=1.0))
            placed = place_labels(candidates, v.w*self.unit, v.h*self.unit)
            self.update_names(placed)
        if refresh:
            self.UpdateScreen(False)

class WorldMap(MapHUD):
    big = True
