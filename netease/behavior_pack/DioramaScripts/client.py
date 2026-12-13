# -*- coding: utf-8 -*-
import math
import time
import mod.client.extraClientApi as api
from DioramaScripts.renderer import project
from DioramaScripts.detail import Detail
from DioramaScripts.atlas import Atlas, View, SCALES, coordinate, parse_pin
from DioramaScripts.mapping import Frame, layer_info, classify, icon_pos

NS = 'DioramaCN'
ACTIONS = ('close','plus','minus','home','mode','up','down','pin','next','delete',
           'copy','grid','night','quality','radar','pins','fog','shade','danger','hud',
           'west','east','north','south','slime','mark','paste','tp','rename')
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
        self.full = None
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
        print('[DioramaCN] 0.4.2 target=3.10 engine=%s minecraft=%s'%self.versions)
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
        self.hud = api.CreateUI(NS,'MapHUD',{'isHud':1})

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
        self.view.zoom = 2 if self.big else self.opt['zoom']
        self.last,self.labels = {},{}
        self.cells = {}
        self.job = self.frame = self.key = self.dim = self.pos = self.drag = None
        self.deadline = self.overlay_time = self.save_time = 0
        self.retry_at = 0
        self.failures = 0
        self.icon_state = {}
        self.error = False
        self.detail = Detail(self)
        self.edit_counter = 0
        self.button_state = None
        self.ctrl_ready = False
        self.overlay_error = False
        self.notice = ''
        self.notice_time = 0
        self.pending = None
        self.profile = 0
        self.fresh_until = 0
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
        self.ctrl('/map').SetVisible(False)
        print('[DioramaCN] UI ready')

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
        self.detail.reset()
        self.view.pan(dx,dy)
        self.pending = None
        self.overlay_time = 0
        # An in-progress frame is tied to its original origin.
        if self.job is not None:
            self.invalidate()

    def release(self,args):
        self.drag = None

    def invalidate(self):
        self.detail.reset()
        self.key = self.job = self.frame = None
        self.pending = None
        self.overlay_time = 0

    def action(self,args):
        a = (args.get('AddTouchEventParams') or {}).get('action') or args['ButtonPath'].split('/')[-1]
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
            v.zoom = max(0,min(len(SCALES)-1,v.zoom+(-1 if a=='plus' else 1)))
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
        self.atlas.state()
        self.invalidate()

    def target(self):
        if self.frame:
            return self.frame.targets.get((self.view.w//2,self.view.h//2))

    def Destroy(self):
        if getattr(self,'sys',None) and self.big:
            self.sys.full = None
            self.atlas.flush(8)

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
            self.last.clear()
            self.cells.clear()
            self.job = self.key = self.frame = None
            self.deadline = self.fresh_until = 0
            self.overlay_time = 0
            try:
                self.detail.reset(True)
                self.label('/map/status','RETRY %d'%self.failures)
            except Exception:
                pass

    def paint(self,i,j,c):
        # Preview geometry is fixed in JSON. Never depend on runtime resizing.
        key = j*self.view.w+i
        if self.last.get(key)==c:
            return
        if key not in self.cells:
            self.cells[key] = self.ctrl('/map/col%d/p%d'%(i,j)).asImage()
        self.cells[key].SetSpriteColor(tuple(channel/255.0 for channel in c))
        self.last[key] = c

    def step(self):
        sys = self.sys
        if not self.big:
            state = (not sys.full, bool(self.opt['hud']))
            if self.button_state != state:
                if not all(state):
                    self.ctrl('/map').SetVisible(False)
                self.ctrl('/open').SetVisible(state[0])
                for name in ('plus','minus'):
                    self.ctrl('/'+name).SetVisible(state[0] and state[1])
                self.button_state = state
        if not self.big and (sys.full or not self.opt['hud']):
            if self.frame is not None:
                self.invalidate()
            return
        if self.edit_counter!=getattr(sys,'edits',0):
            self.detail.reset(True)
            self.edit_counter=sys.edits
        dim = sys.game.GetCurrentDimension()
        if dim!=self.dim:
            if self.dim is not None:
                self.ctrl_ready = True
            self.detail.reset(True)
            self.dim = dim
            self.last.clear()
            self.invalidate()
            self.pos = None
            self.view.track,self.view.shift,self.view.selected = True,0,None
            self.ctrl('/map').SetVisible(False)
        if dim==-1:
            return
        me = api.GetLocalPlayerId()
        foot = sys.factory.CreatePos(me).GetFootPos()
        if not foot:
            return
        pos = self.pos = coordinate(foot)
        now = time.time()
        if now>=self.save_time:
            self.atlas.flush(2)
            self.save_time = now+0.35
        v = self.view
        if self.job is not None and v.track and max(abs(pos[k]-self.frame.pos[k]) for k in range(3))>16:
            self.invalidate()
            self.ctrl('/map').SetVisible(False)
        if self.job is None:
            if v.track:
                v.follow(pos)
                # Align nearby views to a common raster so walking reuses old pixels.
                scale = SCALES[v.zoom]
                if scale<=1:
                    v.v = round(v.v/scale)*scale
            key = (dim,v.u,v.v,v.zoom,pos[1],v.shift)
            changes = getattr(sys,'changes',[])
            sys.changes = []
            patches = [project(*item['pos']) for item in changes if item['dim']==dim]
            if self.key!=key or patches or (now>=self.deadline and self.detail.task is None):
                layer = layer_info(sys.blocks,dim,pos,self.opt['mode'],v.shift)
                lights = sys.light if sys.light and sys.light['dim']==dim else None
                hour = (sys.clock.GetTime() or 0)%24000
                night = max(0,min(1,(hour-12000)/1500.0,(24000-hour)/1500.0))
                old = self.frame
                if self.key!=key or patches:
                    self.detail.reset(bool(patches))
                self.frame = Frame(self.atlas,sys.blocks,sys.biome,lights,pos,dim,v,layer,night)
                partial = (patches and self.key==key and now<self.deadline and old and
                           old.name==layer[0] and old.lighting==self.frame.lighting and old.night==self.frame.night)
                if partial:
                    self.frame.targets,self.frame.unknown = old.targets,old.unknown
                    self.frame.buffer = old.buffer
                    self.frame.details = old.details
                reuse = old if (not patches and self.key!=key and now<self.fresh_until) else None
                self.job,self.key,self.started = self.frame.render(patches if partial else None,reuse),key,now
                self.fresh = not partial and not reuse
        if now>=self.overlay_time:
            self.overlay_time = now+0.25
            try:
                self.overlay(me,foot,now)
            except Exception as err:
                if not self.overlay_error:
                    print('[DioramaCN] overlay unavailable %r'%err)
                    self.overlay_error = True
        if self.job is None:
            if self.detail.task is not None:
                self.detail.step(time.time)
                if not self.detail.task:
                    self.deadline = now+4
                return
            if self.frame and self.opt['fog'] and self.frame.unknown:
                i = self.profile%v.w
                if any((i,j) in self.frame.unknown for j in range(v.h)):
                    for j in range(v.h):
                        c = self.frame.buffer[i,j]
                        if (i,j) in self.frame.unknown:
                            b = int(5*math.sin(now+i*.18+j*.12))
                            c = (64+b,76+b,91+b)
                        self.paint(i,j,c)
                self.profile += 1
            return
        for _ in range(768):
            pixel = next(self.job,None)
            if pixel is None:
                self.job = None
                self.failures = 0
                if self.fresh:
                    self.fresh_until = time.time()+(4 if self.big else 2)
                self.deadline = self.fresh_until
                self.ctrl('/map').SetVisible(True)
                self.detail.begin(self.frame,self.unit,now,False)
                print('[DioramaCN] frame %.3fs'% (time.time()-self.started))
                break
            self.paint(*pixel)
            if pixel[1]==v.h-1 and not self.ctrl_ready:
                self.ctrl('/map').SetVisible(True)
                self.ctrl_ready = True
            if time.time()-now>=0.003:
                break

    def overlay(self,me,foot,now):
        s,v = self.sys,self.view
        rot = s.factory.CreateRot(me).GetRot() or (0,0)
        compass = ('S','SW','W','NW','N','NE','E','SE')[int(math.floor(rot[1]/45.0+.5))%8]
        zone = (s.biome.GetBiomeName(self.pos) or '?').split(':')[-1] if self.big else ''
        xyz = '%d %d %d'%self.pos
        status = ('HD %d%%'%self.detail.progress if self.detail.task else ('HD' if self.detail.progress==100 else zone))
        if self.job is not None:
            status = '%d%%'%(100*len(self.frame.buffer)//(v.w*v.h))
        elif self.detail.disabled:
            status = 'SD'
        elif self.detail.task is None and not self.detail.progress:
            status = 'SD' if self.big else ''
        if self.big:
            versions = getattr(s,'versions',('?','?'))
            status = '0.4.2 %s %s %s'%(versions[1][:12],status,zone[:15])
        self.label('/map/status',('%s %s %s'%(compass,xyz,status)).strip())
        if self.big:
            layer = self.frame.name if self.frame else ''
            p = self.target()
            text = 'D%d  %s  %g x %g  %s'%(self.dim,layer,v.w*SCALES[v.zoom],v.h*SCALES[v.zoom],
                       ('%d %d %d'%p) if p else '...')
            if v.selected is not None and v.selected<len(self.atlas.pins):
                pin = self.atlas.pins[v.selected]
                title = self.atlas.name(pin)
                if title:
                    text = u'%s  %d %d %d'%((title,)+tuple(pin[1:4]))
            self.label('/info',self.notice if now<self.notice_time else text)
            self.label('/mode/title',('自动','地表','洞穴')[self.opt['mode']])
            for key,name in [('slime','史莱姆'),('grid','区块'),('night','昼夜'),('quality','精细'),('radar','雷达'),
                             ('pins','路标'),('fog','雾效'),('shade','光影'),('danger','暗区'),('hud','小图')]:
                self.label('/'+key+'/title',name+(' +' if self.opt[key] else ' -'))
        icons = [(foot,'@',(1,.65,.15),None)]
        if self.opt['pins']:
            for idx,p in enumerate(self.atlas.pins):
                if p[0]==self.dim:
                    icons.append((p[1:4],'X' if p[4] else str(idx+1),(1,.3,.25) if p[4] else (.4,.94,1),None))
        if self.opt['radar']:
            entities = s.game.GetEntitiesAround(me,32,{}) or []
            for eid in entities[:48]:
                if eid==me:
                    continue
                comp = s.factory.CreateEngineType(eid)
                name = (comp.GetEngineTypeStr() or '').split(':')[-1]
                mob = api.GetMinecraftEnum().EntityType.Mob
                if name!='player' and ((comp.GetEngineType() or 0)&mob)!=mob:
                    continue
                p = s.factory.CreatePos(eid).GetFootPos()
                if p:
                    color = {'player':(.3,.75,1),'hostile':(1,.2,.2),'passive':(.4,1,.45),
                             'neutral':(1,.87,.2)}[classify(name)]
                    dz = p[1]-foot[1]
                    icons.append((p,('^' if dz>4 else ('v' if dz<-4 else '')),color,classify(name)))
        index = 0
        for pos,name,color,face in icons:
            at = icon_pos(v,pos)
            if not at or index>=32:
                continue
            tag = self.ctrl('/map/m%d'%index)
            sprite = self.ctrl('/map/face%d'%index)
            state=(face,name,color,at)
            if self.icon_state.get(index)==state:
                index += 1
                continue
            sprite.SetVisible(bool(face))
            if face:
                sprite.asImage().SetSprite('textures/ui/diorama_'+face)
                sprite.SetPosition((at[0]*self.unit-4,at[1]*self.unit-4))
            tag.SetVisible(bool(name))
            tag.SetPosition((at[0]*self.unit-8,at[1]*self.unit-(12 if face else 5)))
            tag.asLabel().SetText(name)
            tag.asLabel().SetTextColor(color)
            self.icon_state[index]=state
            index += 1
        for n in list(self.icon_state):
            if n<index:
                continue
            del self.icon_state[n]
            self.ctrl('/map/m%d'%n).SetVisible(False)
            self.ctrl('/map/face%d'%n).SetVisible(False)


class WorldMap(MapHUD):
    big = True
