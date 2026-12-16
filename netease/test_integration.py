import unittest, types, sys, json
from test_map import river, World, Scene
from DioramaScripts.atlas import Atlas, View, SCALES, PALETTE
from DioramaScripts.mapping import Frame, layer_info, classify
from ui_builder import ui, BUTTONS
from types import SimpleNamespace as NS


class Memory:
    def __init__(self):
        self.data = {}
    def GetConfigData(self,key,global_):
        assert not global_
        return json.loads(self.data.get(key,'{}'))
    def SetConfigData(self,key,data,global_):
        assert not global_
        self.data[key] = json.dumps(data)
        return True


class Logic(unittest.TestCase):
    def test_negative_cache(self):
        storage = Memory()
        a = Atlas(storage)
        a.put('d0_s',-1.5,-34.5,(120,31,10),-55)
        a.flush(999)
        b = Atlas(storage)
        for s in SCALES:
            self.assertEqual(b.read('d0_s',-1.5,-34.5,s),((120,31,10),-55))
        self.assertIsNone(b.read('d1_n',-1.5,-34.5,1))
        self.assertIsNone(b.read('d0_c22',-1.5,-34.5,1))
        self.assertIsNone(b.read('d0_s',1,34.5,1))

    def test_radar_faces_and_pin_palette(self):
        from DioramaScripts.mapping import mob_face
        self.assertEqual(mob_face('zombie'),'zombie')
        self.assertEqual(mob_face('drowned'),'drowned')
        self.assertEqual(mob_face('husk'),'husk')
        self.assertEqual(mob_face('zombie_villager'),'zombie_villager')
        self.assertEqual(mob_face('tiger'),None)
        self.assertEqual(mob_face('slime'),None)
        self.assertEqual(mob_face('wither_skeleton'),'wither_skeleton')
        self.assertEqual(mob_face('piglin_brute'),'piglin_brute')
        self.assertEqual(mob_face('player'),'player')
        self.assertIsNone(mob_face('unknown_creature'))
        a = Atlas(Memory())
        a.add(0,(2,3,4))
        a.add(0,(-3,2,4),True)
        self.assertEqual(a.color(a.pins[0]),PALETTE[a.colors[a.pin_key(a.pins[0])]])
        self.assertEqual(a.color(a.pins[1]),(96,100,108))

    def test_death(self):
        a = Atlas(Memory())
        a.add(0,(2,3,4))
        a.add(0,(-3,2,4),True)
        a.add(0,(1,3,4),True)
        a.add(1,(2,3,4),True)
        self.assertEqual(len(Atlas(a.config).pins),4)

    def test_cave(self):
        w=World()
        for y in range(4,12):
            for z in range(-18,19):
                w.put(0,y,z,'stone')
        self.assertEqual(layer_info(w,0,(0,1,0),0,0),('d0_c4',4,False))
        s=Scene(w,cut=6)
        s.ray(.5,0,1)
        self.assertEqual(s.hit[1],0)
        r=Scene(w,roof=True)
        w.put(0,120,101,'bedrock')
        r.ray(.5,0,1)
        self.assertLess(r.hit[1],120)

    def test_light(self):
        c=Scene(World(),cut=5)
        a=c.shade(0,0,0,False,'stone')
        c.lights=dict(pos=[0,1,0],light=[15]*49)
        self.assertGreater(c.shade(0,0,0,False,'stone')[0],a[0])

    def test_radar(self):
        self.assertEqual([classify(x) for x in ('zombie','wolf','cow','player')],
                         ['hostile','neutral','passive','player'])

    def test_panning(self):
        v=View(40,40)
        v.follow((-1,72,-14))
        v.pan(3,2)
        self.assertEqual(v.screen((-1,72,-14)),(17,18))

    def test_cached_frame(self):
        v=View(4,4)
        v.follow((0,1,0))
        a=Atlas(Memory())
        a.options['quality']=1
        f=Frame(a,World(),None,None,(0,1,0),0,v,('d0_s',None,False))
        before=list(f.render())
        self.assertEqual(f.hits,16)
        after=Frame(a,None,None,None,(500,1,500),0,v,('d0_s',None,False))
        self.assertEqual(before,list(after.render()))


class Widget:
    visible = True
    def __init__(self): self.text=''
    def asTextEditBox(self): return self
    def GetEditText(self): return self.text
    def asButton(self): return self
    def asImage(self): return self
    def asLabel(self): return self
    def AddTouchEventParams(self,a): self.args=a
    def SetButtonTouchUpCallback(self,fn): self.fn=fn
    def SetButtonTouchDownCallback(self,fn): self.down=fn
    def SetButtonTouchMoveCallback(self,fn): self.move=fn
    def SetButtonTouchCancelCallback(self,fn): self.cancel=fn
    def SetVisible(self,b,forceUpdate=True): self.visible=b
    def GetVisible(self):return self.visible
    def SetAlpha(self,a): self.alpha=a
    def SetSpriteUV(self,p): self.uv=p
    def GetSize(self):return self.size
    def GetPosition(self):return self.pos
    def SetSize(self,p): self.size=p
    def SetPosition(self,p): self.pos=p
    def SetText(self,t): self.text=t
    def SetTextColor(self,c): self.color=c
    def SetSprite(self,s): self.sprite=s
    def SetSpriteColor(self,c): self.color=c
    def SetLayer(self,layer,*args): self.layer=layer


def controls(spec):
    widgets={}
    def visit(p,n):
        for row in n.get('controls',[]):
            for k,child in row.items():
                path=p+'/'+k.split('@')[0]
                widgets[path]=Widget()
                visit(path,child)
    visit('',spec)
    return widgets


class Integration(unittest.TestCase):
    def setUp(self):
        for name in ['mod','mod.client','mod.client.extraClientApi','mod.server','mod.server.extraServerApi']:
            sys.modules.setdefault(name,types.ModuleType(name))
        self.api=api=sys.modules['mod.client.extraClientApi']
        api.GetClientSystemCls=api.GetScreenNodeCls=lambda:object
        api.GetLocalPlayerId=lambda:'me'
        api.GetMinecraftEnum=lambda:NS(EntityType=NS(Mob=2))
        api.PushScreen=lambda ns,key:self.open(key)
        api.PopScreen=lambda:self.screen.Destroy()
        import DioramaScripts.client as client
        self.client=client
        self.dim=0
        self.storage=Memory()
        self.factory=factory=NS(CreatePos=lambda eid:NS(GetFootPos=lambda:(0,10,0) if eid=='me' else (4,9,4)),
                   CreateRot=lambda eid:NS(GetRot=lambda:(0,90)),
                   CreateDimension=lambda eid:NS(GetEntityDimensionId=lambda:0),
                   CreateEngineType=lambda eid:NS(GetEngineTypeStr=lambda:'minecraft:zombie',GetEngineType=lambda:2))
        self.sys=client.SYSTEM=NS(navigate=lambda p:None,destination=None,atlas=Atlas(self.storage),light=None,blocks=river(),factory=factory,
            biome=NS(GetBiomeName=lambda p:'minecraft:plains'),clock=NS(GetTime=lambda:15000),full=None,
            game=NS(GetEntitiesAround=lambda *a:['me','mob'],GetCurrentDimension=lambda:self.dim,
                    GetClipboardContent=lambda:None,SetClipboardContent=lambda t:True))

    def open(self,name):
        self.screen=s=getattr(self.client,name)()
        self.widgets=controls(ui()[name])
        s.UpdateScreen=lambda sync:None
        children={}
        def create(template,key,parent,refresh):
            k=parent,key
            if k not in children:
                children[k]=Widget()
                children[k].alpha=1
            return children[k]
        s.CreateChildControl=create
        s.GetBaseUIControl=self.widgets.__getitem__
        s.Create()
        return s

    def click(self,k):
        b=self.widgets['/root/'+k]
        b.fn(dict(AddTouchEventParams=b.args,ButtonPath='/root/'+k))

    def render(self):
        for _ in range(5000):
            self.screen.step()
            if self.screen.job is None:
                return
        self.fail('render timeout')

    def painted(self,screen):
        # Count covered visible cells, not the larger pool around the clip.
        return sum(screen.frame.cell(i,j) is not None for i in range(screen.view.w)
                   for j in range(screen.view.h))

    def test_navigation(self):
        hud=self.open('MapHUD')
        self.render()
        self.assertEqual(self.painted(hud),1600)
        self.assertEqual(self.widgets['/root/map/face0'].sprite,'textures/ui/diorama_face_zombie')
        self.click('open')
        self.render()
        self.assertEqual(self.painted(self.screen),3072)
        self.click('pin')
        self.widgets['/root/namebox'].text='石桥'
        self.click('rename')
        self.assertEqual(Atlas(self.storage).name(self.sys.atlas.pins[0]),'石桥')
        self.click('copy')
        self.click('next')
        self.click('delete')
        self.assertEqual(len(self.sys.atlas.pins),1)
        self.click('delete')
        self.assertEqual(len(self.sys.atlas.pins),0)
        for key,_ in BUTTONS:
            if key not in ('close','pin','delete','copy','next'):
                self.click(key)
        b=self.widgets['/root/map/drag']
        b.down(dict(TouchPosX=12,TouchPosY=20))
        b.move(dict(TouchPosX=4,TouchPosY=12))
        self.assertFalse(self.screen.view.track)
        self.click('close')
        self.assertIsNone(self.sys.full)

    def test_preview_without_runtime_resize(self):
        for name in ('MapHUD','WorldMap'):
            hud=self.open(name)
            def reject(*args):
                self.fail('preview changed cell geometry')
            for path,node in self.widgets.items():
                if '/viewport/' in path:
                    node.SetSize=reject
                    if '/p' in path:
                        node.SetPosition=reject
            self.render()
            hud.view.pan(1,0)
            hud.view.track=False
            self.render()
            self.assertEqual(self.painted(hud),hud.view.w*hud.view.h)
            for i in range(hud.view.w):
                for j in range(hud.view.h):
                    x,y=hud.frame.x0+i,hud.frame.y0+j
                    slot=(x//4)%(hud.view.w//4+1)+(y//4)%(hud.view.h//4+1)*(hud.view.w//4+1)
                    node=self.widgets['/root/map/viewport/track/g%d/p%d'%(slot,x%4*4+y%4)]
                    rgb,_,tex=hud.frame.cell(i,j)
                    self.assertEqual(node.color,tuple(c/255.0 for c in rgb))
                    self.assertEqual(getattr(node,'uv',(0,0)),(4*(tex%4),4*(tex//4)))

    def test_reset(self):
        hud=self.open('MapHUD')
        self.render()
        self.dim=-1
        hud.step()
        self.assertFalse(self.widgets['/root/map'].visible)
        self.assertIsNone(hud.frame)
        self.dim=1
        self.render()
        self.assertEqual(hud.frame.name,'d1_n')

    def test_retry_after_transient_failure(self):
        h=self.open('MapHUD')
        step=h.step
        def fail():
            raise RuntimeError('not loaded')
        h.step=fail
        h.Update()
        self.assertGreater(h.retry_at,0)
        self.assertFalse(h.error)
        h.step=step
        h.retry_at=0
        h.Update()
        self.render()
        self.assertEqual(h.failures,0)
        self.assertEqual(self.painted(h),1600)

    def test_sdk310_readout(self):
        self.sys.versions=('3.10','1.21.130')
        h=self.open('WorldMap')
        self.render()
        self.click('layertab')
        h.overlay('me',(0,10,0),100)
        label=self.widgets['/root/map/status'].text
        self.assertIn('1.21.130',label)
        self.assertIn('HD',label)
        self.assertIn('0.6.0',label)

    def test_unknown_light_is_not_dark(self):
        s=Scene(World(),lights=dict(pos=[0,11,0],light=[-1]*49))
        self.assertFalse(s.dark(0,10,0))
        s.lights['light'][24]=0
        self.assertTrue(s.dark(0,10,0))
        s.lights['light'][24]=15
        self.assertEqual(s.glow(0,11,0),1)

    def test_server(self):
        api=sys.modules['mod.server.extraServerApi']
        api.GetServerSystemCls=lambda:object
        api.GetPlayerList=lambda:['me']
        from DioramaScripts.server import MapServer
        server=MapServer.__new__(MapServer)
        server.ticks,server.index=0,0
        server.factory=self.factory
        server.blocks=NS(GetBlockLightLevel=lambda p,d:7)
        sent=[]
        server.NotifyToClient=lambda *a:sent.append(a)
        for i in range(15):server.tick({})
        server.died({'id':'me'})
        self.assertEqual(len(sent[0][2]['light']),49)
        self.assertEqual(sent[0][2]['pos'],[0,11,0])
        server.blocks.GetBlockLightLevel=lambda p,d:None
        self.assertEqual(server.read_light((0,11,0),0),-1)
        self.client.MapClient.death(self.sys,sent[1][2])
        self.assertEqual(self.sys.atlas.pins,[[0,0,10,0,1]])


class More(unittest.TestCase):
    def test_slime(self):
        from DioramaScripts.mapping import slime_chunk
        self.assertEqual([i for i in range(12) if slime_chunk(0,i)],[4,6,9])

    def test_parse(self):
        from DioramaScripts.atlas import parse_pin
        self.assertEqual(parse_pin('Diorama D1 [-50, 0, 1]',1),(-50,0,1))
        for msg in ['Diorama D0 [1,2,3]','Diorama D1 [0, 10000, 3]','hello',None,'Diorama D1 [1,2,x]']:
            self.assertIsNone(parse_pin(msg,1))

    def test_edit(self):
        v=View(40,40)
        v.follow((0,1,0))
        a=Atlas(Memory())
        f=Frame(a,World(),None,None,(0,1,0),0,v,('d0_s',None,False))
        w=World()
        w.put(0,1,0,'lava')
        full=Frame(a,w,None,None,(0,1,0),0,v,('d0_s',None,False))
        result={(i,j):rgb for i,j,rgb in f.render()}
        change=Frame(a,w,None,None,(0,1,0),0,v,('d0_s',None,False))
        patch=list(change.render([(0,0)]))
        self.assertLess(len(patch),1600)
        result.update({(i,j):rgb for i,j,rgb in patch})
        self.assertEqual(result,{(i,j):rgb for i,j,rgb in full.render()})

    def test_zoom(self):
        a=Atlas(Memory())
        v=View(8,8)
        v.follow((0,1,0))
        for idx,zoom in enumerate(SCALES):
            v.zoom=idx
            f=Frame(a,World(),None,None,(0,1,0),0,v,('d0_s',None,False))
            self.assertEqual(len(list(f.render())),64)

    def test_reuse(self):
        a=Atlas(Memory())
        v=View(10,10)
        v.follow((0,1,0))
        def frame():
            return Frame(a,World(),None,None,(0,1,0),0,v,('d0_s',None,False))
        old=frame()
        list(old.render())
        v.pan(1,0)
        moved=frame()
        self.assertEqual(list(moved.render(previous=old)),list(frame().render()))
        self.assertEqual(moved.reused,90)
        self.assertEqual(moved.hits,10)

    def test_water_depth(self):
        colors=[]
        for length in [1,6]:
            w=World()
            for z in range(-15,16):
                for y in range(1,length+1):w.put(0,y,z,'water')
            colors.append(Scene(w).ray(.5,0,4))
        self.assertLess(colors[1][0],colors[0][0])

    def test_night(self):
        a=Atlas(Memory())
        a.options['night']=1
        v=View(3,3)
        v.follow((0,1,0))
        def image(n):
            return list(Frame(a,World(),None,None,(0,1,0),0,v,('d0_s',None,False),n).render())
        self.assertLess(image(1)[0][2][1], image(0)[0][2][1])
        a.options['night']=0
        self.assertEqual(image(1),image(0))

    def test_assets(self):
        import zipfile,struct
        from build import build,ROOT,NAME
        build()
        with zipfile.ZipFile(ROOT/NAME) as pack:
            ids=set()
            for filename in pack.namelist():
                raw=pack.read(filename)
                if filename.endswith('.json'):
                    spec=json.loads(raw)
                    if filename.endswith('manifest.json'):
                        ids.add(spec['header']['uuid'])
                        ids.add(spec['modules'][0]['uuid'])
                if filename.endswith('.png'):
                    self.assertEqual(raw[:8],b'\x89PNG\r\n\x1a\n')
                    self.assertIn(struct.unpack('>II',raw[16:24]),[(1,1),(8,8),(10,10),(16,16),(16,128),(48,20)])
            self.assertEqual(len(ids),4)
            self.assertIn('behavior_pack/DioramaScripts/modMain.py',pack.namelist())
