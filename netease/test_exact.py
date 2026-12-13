import unittest
from test_map import World
from DioramaScripts.fidelity import FineScene,display,LINEAR,outline
from DioramaScripts.detail import rectangles,tiles
from DioramaScripts.renderer import canonical
from test_integration import Memory,Atlas,View,Frame


class Tests(unittest.TestCase):
    def test_variant(self):
        self.assertEqual(canonical('wool',11),'blue_wool')
        self.assertEqual(canonical('log',9),'spruce_log')

    def test_one_pixel_edges(self):
        self.assertEqual(list(rectangles([[1,1,None],[1,1,3]])),[(0,0,2,2,1),(2,1,1,1,3)])

    def test_depth(self):
        self.assertEqual(outline(((100,150,200),2),[(None,0)]),(62,93,124))
        self.assertEqual(outline(((100,150,200),1.5),[(None,0)]),(100,150,200))

    def test_gamma(self):
        self.assertEqual(display([LINEAR[128]]*3),(137,137,137))

    def test_unloaded_horizon(self):
        w=World()
        w.GetTopBlockHeight=lambda p:0 if abs(p[1])<=32 else None
        self.assertIsNotNone(FineScene(w).pixel(0,0))

    def test_tiles(self):
        seen=[]
        for x,y,w,h in tiles(-9,-11,38,34):
            seen.extend((i,j) for i in range(x,x+w) for j in range(y,y+h))
        self.assertEqual(sorted(seen),[(i,j) for i in range(-9,29) for j in range(-11,23)])

    def test_overlay(self):
        from DioramaScripts.detail import Detail
        from test_integration import Widget
        class Node(Widget):
            def SetAlpha(self,v):self.a=v
        class UI:
            def ctrl(self,p):return Node()
            def CreateChildControl(self,*args):return Node()
            def UpdateScreen(self,sync):pass
        w=World()
        f=Frame(Atlas(Memory()),w,None,None,(0,1,0),0,View(2,2),('d0_s',None,False))
        d=Detail(UI())
        d.begin(f,4,10,False)
        list(d.task)
        self.assertEqual(d.progress,100)
        self.assertTrue(d.panel.visible)
        self.assertTrue(d.cache)
        d.reset(True)
        self.assertFalse(d.panel.visible)
        self.assertFalse(d.cache)

    def test_detail_falls_back_on_ignored_resize(self):
        from DioramaScripts.detail import Detail
        from panel_test import Screen,Control
        class Fixed(Control):
            def GetSize(self):return (3,3)
        class UI(Screen):
            def CreateChildControl(self,*args):return Fixed()
        f=Frame(Atlas(Memory()),World(),None,None,(0,1,0),0,View(2,2),('d0_s',None,False))
        d=Detail(UI())
        d.begin(f,4,10,False)
        while d.task:
            d.step(lambda:0)
        self.assertTrue(d.disabled)
        self.assertFalse(d.panel.visible)

    def test_sdk310_batch_layout(self):
        from DioramaScripts.detail import Detail
        from panel_test import Screen,Control
        class Deferred(Control):
            def SetSize(self,s): self.pending=s
            def GetSize(self): return getattr(self,'current',(0,0))
        class Engine(Screen):
            sync_count=0
            def CreateChildControl(self,t,k,parent,refresh):
                assert not refresh
                return self.controls.setdefault((parent,k),Deferred())
            def UpdateScreen(self,sync):
                assert sync
                self.sync_count+=1
                for node in self.controls.values():
                    node.current=node.pending
        ui=Engine()
        d=Detail(ui)
        f=Frame(Atlas(Memory()),World(),None,None,(0,1,0),0,View(4,4),('d0_s',None,False))
        d.begin(f,2,10,False)
        while d.task:
            before=ui.sync_count
            d.step(lambda:0)
            self.assertLessEqual(ui.sync_count-before,1)
        self.assertGreater(ui.sync_count,0)
        self.assertFalse(d.disabled)
        self.assertEqual(d.progress,100)

    def test_changed_cave_light_invalidates_hd(self):
        from DioramaScripts.detail import Detail
        from panel_test import Screen
        d=Detail(Screen())
        f=lambda level:Frame(Atlas(Memory()),World(),None,dict(pos=[0,1,0],light=[level]*49),
                             (0,1,0),0,View(2,2),('d0_c4',4,False))
        d.begin(f(0),2,10,False)
        list(d.task)
        old=d.key
        d.begin(f(15),2,11,False)
        self.assertNotEqual(old,d.key)
        list(d.task)
        self.assertEqual(len(d.cache),8)
