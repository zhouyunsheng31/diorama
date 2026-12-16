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
from DioramaScripts.renderer import project
from DioramaScripts.stream import Stream
from DioramaScripts.atlas import Atlas, View, SCALES, coordinate, parse_pin
from DioramaScripts.live import Board, Terrain, LiveFrame
from DioramaScripts.mapping import layer_info, classify, icon_pos, mob_face

NS = 'DioramaCN'
ACTIONS = ('close','plus','minus','home','mode','up','down','pin','next','delete',
           'copy','grid','night','quality','radar','pins','fog','shade','danger','hud',
           'west','east','north','south','slime','mark','paste','tp','rename','hd','viewtab','pintab','layertab')
TABS = ('viewtab','pintab','layertab')
PAGES = (('home','plus','minus','west','east','north','south','mode','quality','hd','up','down'),
         ('pin','next','mark','delete','copy','paste','tp','rename','namehint','namebox'),
         ('shade','night','radar','pins','fog','grid','slime','danger','hud','legend'))
SWITCHES = ('quality','hd','shade','night','radar','pins','fog','grid','slime','danger','hud')
SYSTEM = None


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
        self.view = View(64,48) if self.big else View(40,40)
        self.unit = 4 if self.big else 2
        # The HUD always follows a locally sampled range, even on a save
        # last opened at a distant atlas-only zoom.
        self.view.zoom = 2 if self.big else min(3,self.opt['zoom'])
        self.labels = {}
        self.page = None
        self.switches = {}
        self.arrow = None
        self.uv = True
        self.health_check = 0
        self.load_started = None
        self.first_paint = None
        self.first_complete = None
        self.board = Board(self)
        if not hasattr(self.sys,'terrain'):
            self.sys.terrain = Terrain()
        self.terrain = self.sys.terrain
        self.map_visible = None
        self.job = self.frame = self.key = self.dim = self.pos = self.drag = None
        self.deadline = self.overlay_time = self.save_time = 0
        self.retry_at = 0
        self.failures = 0
        self.icon_state = {}
        self.icon_nodes = {}
        self.error = False
        self.detail = Stream(self)
        self.edit_counter = 0
        self.button_state = None
        self.overlay_error = False
        self.notice = ''
        self.notice_time = 0
        self.pending = None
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
            self.select_page(0)
        else:
            self.sys.hud=self
        self.visibility()
        print('[DioramaCN] UI ready')

    def select_page(self,page):
        if self.page==page:
            return
        for i,keys in enumerate(PAGES):
            if i==page or i==self.page:
                for name in keys:
                    self.ctrl('/'+name).SetVisible(i==page,False)
            self.ctrl('/'+TABS[i]+'/on').SetVisible(i==page,False)
        self.page=page
        self.overlay_time=0
        self.sync_switches()
        self.UpdateScreen(False)

    def sync_switches(self):
        for key in SWITCHES:
            on=bool(self.opt[key])
            if self.switches.get(key)!=on:
                self.ctrl('/'+key+'/on').SetVisible(on,False)
                self.switches[key]=on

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
        self.drag = (args['TouchPosX'],args['TouchPosY'])

    def move(self,args):
        if self.drag:
            x,y = args['TouchPosX'],args['TouchPosY']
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

    def invalidate(self):
        self.key = self.job = self.frame = None
        self.pending = None
        self.overlay_time = 0

    def action(self,args):
        a = (args.get('AddTouchEventParams') or {}).get('action') or args['ButtonPath'].split('/')[-1]
        if a in TABS:
            self.select_page(TABS.index(a))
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
                    self.atlas.names.pop(self.atlas.pin_key(pins[v.selected]),None)
                    self.atlas.colors.pop(self.atlas.pin_key(pins[v.selected]),None)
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
            p = parse_pin(self.sys.game.GetClipboardContent(),self.dim)
            if p is not None:
                v.selected = self.atlas.add(self.dim,p)
                v.follow(p)
                v.track = False
                self.tell('已导入 %d %d %d'%p)
            else:
                self.tell('请复制当前维度的 Diorama 坐标')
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
        elif a in self.opt:
            self.opt[a] = 1-self.opt[a]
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
                self.label('/map/status','RETRY %d'%self.failures)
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
            self.view.track,self.view.shift,self.view.selected=True,0,None
        if not self.visibility():
            return
        me=api.GetLocalPlayerId()
        foot=sys.factory.CreatePos(me).GetFootPos()
        if not foot:
            return
        now=time.time()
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
            changes=getattr(sys,'changes',[])
            patches=[project(*item['pos']) for item in changes if item['dim']==dim]
            sys.changes=[]
            self.terrain.prepare(dim,now,patches)
            self.edit_counter=getattr(sys,'edits',0)
            layer=layer_info(sys.blocks,dim,pos,self.opt['mode'],v.shift)
            lights=sys.light if sys.light and sys.light['dim']==dim else None
            hour=(sys.clock.GetTime() or 0)%24000
            night=max(0,min(1,(hour-12000)/1500.0,(24000-hour)/1500.0))
            self.frame=LiveFrame(self.terrain,now,self.atlas,sys.blocks,sys.biome,lights,pos,dim,v,layer,night)
            self.key=key
            self.job=self.board.start(self.frame)
            self.detail.begin(self.frame,self.unit,defer_flush=True)
            self.deadline=now+1.2
        if moved or now>=self.overlay_time:
            self.overlay_time=now+.12
            try:
                self.overlay(me,foot,now)
            except Exception as err:
                if not self.overlay_error:
                    print('[DioramaCN] overlay unavailable %r'%err)
                    self.overlay_error=True
        if self.job is not None:
            before=self.frame.drawn
            # Always finish at least one unit; a new origin reuses finished tiles.
            for _ in range(96):
                try:
                    next(self.job)
                except StopIteration:
                    self.job=None
                    self.failures=0
                    self.deadline=time.time()+1.2
                    self.overlay_time=0
                    break
                if time.time()-now>=.014 and (self.frame.drawn!=before or self.frame.drawn==self.frame.total):
                    break
        if self.detail.task is not None:
            # Let the base map move first. Retain in-flight original samples
            # even when the player changes blocks on every update.
            # Spend most of one 30 Hz update on catching up. Once the map
            # is filled, only the moving edge needs the shorter budget.
            catchup=self.detail.progress<90
            end=now+(.027 if catchup else (.022 if self.big else .018))
            # Even if the guide is over budget, take one bounded slice.
            self.detail.step(time.time,end)
            if self.detail.task is None:
                self.overlay_time=0
                self.deadline=time.time()+1.2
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
        if now>=self.save_time and (time.time()-now<.005 or now-self.save_time>1):
            self.atlas.flush(1)
            self.save_time=now+.25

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
        self.label('/map/status',('%s %s %s'%(compass,xyz,status)).strip())
        if self.big:
            layer={0:'主世界',1:'下界',2:'末地'}.get(self.dim,'D%d'%self.dim)
            if self.frame.scene.cut is not None:
                layer+='  Y=%d'%self.frame.scene.cut
            p = self.target()
            aim='跟随玩家' if v.track else ('中心 %d %d %d'%p if p else '未探索')
            text='%s    %g x %g    %s'%(layer,v.w*SCALES[v.zoom],v.h*SCALES[v.zoom],aim)
            if v.selected is not None and v.selected<len(self.atlas.pins):
                pin = self.atlas.pins[v.selected]
                title = self.atlas.name(pin)
                if title:
                    text = u'%s  %d %d %d'%((title,)+tuple(pin[1:4]))
            self.label('/info',self.notice if now<self.notice_time else text)
            self.label('/mode/title',('自动 · '+('洞穴' if self.frame.scene.cut is not None else '地表'),
                                        '地表模式','洞穴模式')[self.opt['mode']])
            if self.switches.get('cross')!=v.track:
                self.ctrl('/map/cross').SetVisible(not v.track)
                self.switches['cross']=v.track
        # Draw order of the original map: mobs, then waypoints, then other players.
        def initials(pin, idx):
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

        def label_colour(rgb):
            lum = .299*rgb[0] + .587*rgb[1] + .114*rgb[2]
            return (16/255.,20/255.,24/255.) if lum > 160 else (1.,1.,1.)

        mobs = []
        players = []
        if self.opt['radar']:
            span = v.w*SCALES[v.zoom] + v.h*SCALES[v.zoom]
            radius = max(32,min(64,int(span*.6)+2))
            entities = s.game.GetEntitiesAround(me,radius,{}) or []
            for eid in entities[:64]:
                if eid==me:
                    continue
                comp = s.factory.CreateEngineType(eid)
                name = (comp.GetEngineTypeStr() or '').split(':')[-1]
                mob = api.GetMinecraftEnum().EntityType.Mob
                if name!='player' and ((comp.GetEngineType() or 0)&mob)!=mob:
                    continue
                p = s.factory.CreatePos(eid).GetFootPos()
                if not p:
                    continue
                dz = p[1]-foot[1]
                if abs(dz) > 32:
                    continue
                kind = classify(name)
                face = mob_face(name)
                sprite = ('textures/ui/diorama_face_'+face if face
                          else 'textures/ui/diorama_dot_'+kind)
                fade = max(0.,abs(dz)-8)/40.
                alpha = max(.45,1.-fade)
                caret = u'\u25b2' if dz>3 else (u'\u25bc' if dz<-3 else '')
                record = (p,'radar',sprite,(1.,1.,1.),caret,(1.,1.,1.),alpha)
                (players if kind=='player' else mobs).append(record)
        pins = []
        if self.opt['pins']:
            for idx,p in enumerate(self.atlas.pins):
                if p[0]!=self.dim:
                    continue
                rgb = self.atlas.color(p)
                color = tuple(c/255. for c in rgb)
                text = u'\u271d' if p[4] else initials(p,idx)
                pins.append((p[1:4],'pin','textures/ui/diorama_disc',color,
                             text,label_colour(rgb),1.))
        icons = mobs + pins + players
        index = 1
        refresh = False
        for pos,role,sprite_name,sprite_color,text,text_color,alpha in icons:
            at = icon_pos(v,pos)
            if not at or index>=32:
                continue
            previous=self.icon_state.get(index)
            state=(role,sprite_name,sprite_color,text,text_color,alpha,at)
            if previous==state:
                index += 1
                continue
            if index not in self.icon_nodes:
                self.icon_nodes[index]=(self.ctrl('/map/m%d'%index),self.ctrl('/map/face%d'%index))
            tag,sprite=self.icon_nodes[index]
            prev_role=previous[0] if previous else None
            prev_sprite=previous[1] if previous else None
            prev_sprite_color=previous[2] if previous else None
            prev_text=previous[3] if previous else None
            prev_text_color=previous[4] if previous else None
            prev_alpha=previous[5] if previous else None
            prev_at=previous[6] if previous else None
            if sprite_name:
                if prev_sprite is None:
                    sprite.SetVisible(True,False)
                    refresh=True
                if prev_sprite!=sprite_name:
                    sprite.asImage().SetSprite(sprite_name)
                if prev_sprite_color!=sprite_color:
                    sprite.asImage().SetSpriteColor(sprite_color)
                if prev_at!=at:
                    sprite.SetPosition((at[0]*self.unit-5,at[1]*self.unit-5))
                if prev_alpha!=alpha:
                    sprite.SetAlpha(alpha)
            elif prev_sprite is not None:
                sprite.SetVisible(False,False)
                refresh=True
            if text:
                if prev_text is None:
                    tag.SetVisible(True,False)
                    refresh=True
                if prev_text!=text:
                    tag.asLabel().SetText(text)
                if prev_text_color!=text_color:
                    tag.asLabel().SetTextColor(text_color)
                if prev_at!=at or prev_role!=role or prev_text!=text:
                    if role=='pin':
                        tag.SetPosition((at[0]*self.unit-8,at[1]*self.unit-5))
                    else:
                        tag.SetPosition((at[0]*self.unit-1,at[1]*self.unit-10))
                if prev_alpha!=alpha:
                    tag.SetAlpha(alpha)
            elif prev_text is not None:
                tag.SetVisible(False,False)
                refresh=True
            self.icon_state[index]=state
            index += 1
        for n in list(self.icon_state):
            if n<index:
                continue
            del self.icon_state[n]
            for node in self.icon_nodes[n]:
                node.SetVisible(False,False)
            refresh=True
        if refresh:
            self.UpdateScreen(False)


class WorldMap(MapHUD):
    big = True
