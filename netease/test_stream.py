"""Check the live original-resolution path without a Java runtime or Pillow."""
import unittest
from random import Random
from unittest.mock import patch
from verify_stream import setup, finish
from test_integration import Widget, Atlas, Memory
from test_map import river
from village import coast, BirchForest
from DioramaScripts.fidelity import FineScene
from DioramaScripts.accelerated import Accelerated, RowBaker
from DioramaScripts.detail import Raster
from DioramaScripts.renderer import project
from DioramaScripts.detail import EDGE
from DioramaScripts.stream import Layer
from types import SimpleNamespace


class Streaming(unittest.TestCase):
    def test_reexposed_pool_cell_keeps_exact_geometry_and_alpha(self):
        def create(*a):
            node=Widget()
            node.alpha=1.0
            return node
        h=SimpleNamespace(CreateChildControl=create)
        layer=Layer(Widget())
        rows=[[None]*EDGE for _ in range(EDGE)]
        rows[0][0]=(100,170,90,120)
        rows[0][2]=(102,48,92,89)
        list(layer.draw(h,rows,1,1))
        saved=[(n.pos,n.size,n.color,n.alpha) for n in layer.nodes]
        rows[0][2]=None
        list(layer.draw(h,rows,1,1))
        self.assertFalse(layer.nodes[1].visible)
        rows[0][2]=(102,48,92,89)
        with patch.object(Widget,'SetAlpha',side_effect=AssertionError('redundant alpha')), \
             patch.object(Widget,'SetSize',side_effect=AssertionError('redundant size')):
            list(layer.draw(h,rows,1,1))
        self.assertEqual(saved,[(n.pos,n.size,n.color,n.alpha) for n in layer.nodes])
        self.assertTrue(layer.nodes[1].visible)

    def test_acceleration_matches_individual_rays(self):
        rand=Random(23)
        for scene,height in [(river(),6),(coast(),65),(BirchForest(),99)]:
            a,b=FineScene(scene),Accelerated(scene)
            for _ in range(160):
                u=rand.randrange(-110,110)*.25
                v=(rand.randrange(-94,94)+round(project(0,height,0)[1]*4))*.25
                old,new=a.pixel(u,v),b.pixel(u,v)
                self.assertEqual(old[0],new[0])
                self.assertEqual(old[2:],new[2:])
                self.assertAlmostEqual(old[1],new[1],8)

    def test_column_baker_matches_row_baker_per_tile(self):
        # Every pixel, hit, bit and outline row of whole 16x16 tiles must be
        # identical between the column path and the legacy row path.
        cases=[(river(),[(-16,-16),(0,0),(16,32)]),
               (coast(),[(-128,-272),(-112,-272),(-128,-256),(0,0)]),
               (BirchForest(),[(-80,-364),(-64,-364),(-80,-348)])]
        for source,tiles in cases:
            old=Raster(RowBaker(source,None,False,None,None,True,True))
            new=Raster(Accelerated(source,None,False,None,None,True,True))
            for x,y in tiles:
                a=[r for r in old.tile(x,y,16,16) if r is not None]
                b=[r for r in new.tile(x,y,16,16) if r is not None]
                self.assertEqual(a,b,(x,y))

    def test_quick_switch_keeps_legacy_scene(self):
        from DioramaScripts import accelerated
        from unittest.mock import patch
        g,h,pos=setup('village')
        h.view.zoom=0
        finish(h)
        self.assertIsInstance(h.detail.scene().scene,Accelerated)
        with patch.object(accelerated,'QUICK',False):
            g,h,pos=setup('village')
            h.view.zoom=0
            finish(h)
            self.assertIsInstance(h.detail.scene().scene,RowBaker)

    def test_migrate_once(self):
        storage=Memory()
        storage.SetConfigData('diorama3_state',dict(options=dict(hd=0,night=1),pins=[[0,1,2,3,0]]),False)
        a=Atlas(storage)
        self.assertEqual((a.options['hd'],a.options['night']),(1,0))
        a.options['hd']=0
        a.state()
        self.assertEqual(Atlas(storage).options['hd'],0)
        self.assertEqual(Atlas(storage).pins,[[0,1,2,3,0]])

    def test_retain_rebase_turn_and_teleport(self):
        g,h,pos=setup('village')
        h.view.zoom=0
        finish(h)
        d=h.detail
        for x in (-1,-2,-3,-5,-8,-12,-11,19,18):
            old=dict(d.active)
            old_plane=h.frame.name
            pos[0]=x
            finish(h)
            for key in old.keys() & d.requested:
                if old_plane==h.frame.name:
                    self.assertIs(old[key],d.active[key])
                else:
                    self.assertEqual(d.retained,0)
            for key in d.requested:
                layer=d.active[key]
                self.assertTrue(layer.group.visible and layer.record[2])
                actual=tuple(a+b for a,b in zip(d.track.pos,layer.group.pos))
                self.assertEqual(actual,tuple((a-b)*d.ratio for a,b in zip(key,d.origin)))
        g.click('minus')
        finish(h)
        self.assertTrue(d.visible)

    def test_stationary_slow_pass_outlives_cache_ttl_but_not_edits(self):
        g,h,pos=setup('village')
        h.view.zoom=0
        finish(h)
        d=h.detail
        at=next(iter(d.requested))
        raw,_=d.keys(at)
        record=d.active[at].record
        d.task=True  # Other tiles still baking on a slow client.
        h.frame.now=record[0]+1
        d.begin(h.frame,h.unit)
        self.assertIs(d.bank.tiles.get(raw),record)
        self.assertEqual(d.progress,100)
        # A new pass must check current time and refresh stale data.
        d.begin(h.frame,h.unit)
        self.assertNotIn(raw,d.bank.tiles)
        self.assertLess(d.progress,100)
        finish(h)
        d.task=True
        d.bank.change([(at[0]*.25,at[1]*.25)])
        d.begin(h.frame,h.unit)
        self.assertNotIn(raw,d.bank.tiles)
        self.assertLess(d.progress,100)

    def test_returning_tile_reuses_checked_native_layout(self):
        g,h,pos=setup('village')
        finish(h)
        d=h.detail
        at=next(iter(d.requested))
        raw,identity=d.keys(at)
        layer=d.active.pop(at)
        layer.hide()
        d.park(layer)
        # A warm round trip needs neither repaints nor native size readbacks.
        with patch.object(Layer,'draw',side_effect=AssertionError('cache miss')), \
             patch.object(Widget,'GetSize',side_effect=AssertionError('repeated validation')):
            list(d.tile(at,raw,identity))
            d.flush()
        self.assertIs(d.active[at],layer)
        self.assertTrue(layer.visible)
        self.assertTrue(layer.record[2])

    def test_parked_tile_refuses_replaced_raw_record(self):
        g,h,pos=setup('village')
        finish(h)
        d=h.detail
        at=next(iter(d.requested))
        raw,identity=d.keys(at)
        layer=d.active.pop(at)
        layer.hide()
        d.park(layer)
        previous=layer.record
        new=d.bank.put(raw,previous[1],d.frame.now)
        self.assertIsNot(previous,new)
        list(d.tile(at,raw,identity))
        d.flush()
        self.assertIs(d.active[at].record,new)
        self.assertEqual(d.active[at].reuse_key,(identity,id(new),d.ratio))

    def test_fractional_ui_rounding(self):
        g,h,pos=setup('village')
        with patch.object(Widget,'GetSize',lambda n:tuple(round(x) for x in n.size)):
            finish(h)
            self.assertTrue(h.detail.integral)
            self.assertEqual(h.detail.fold,2)
            self.assertTrue(h.detail.visible and not h.detail.disabled)

    def test_no_child_support_keeps_guide(self):
        g,h,pos=setup('village')
        h.view.zoom=0
        h.CreateChildControl=lambda *args:None
        g.render()
        for _ in range(40):
            if h.detail.disabled:break
            h.step()
        self.assertTrue(h.detail.disabled)
        self.assertTrue(h.ctrl('/map').visible)
        self.assertIsNotNone(h.frame.cell(20,20)[1])


class StreamWrites(unittest.TestCase):
    def test_unchanged_redraw_skips_native_writes(self):
        writes=[]
        class Counting(Widget):
            def __init__(self):
                Widget.__init__(self); self.alpha=1.0
            def __getattribute__(self,name):
                if name in ('SetPosition','SetSize','SetSpriteColor','SetAlpha','SetVisible'):
                    writes.append(name)
                return Widget.__getattribute__(self,name)
        h=SimpleNamespace(CreateChildControl=lambda *a: Counting())
        layer=Layer(Widget())
        rows=[[None]*EDGE for _ in range(EDGE)]
        rows[0][0]=(100,170,90,120)
        rows[0][2]=(102,48,92,89)
        self.assertEqual(len(list(layer.draw(h,rows,1,1))),2)
        writes[:]=[]
        # Identical state: no engine call and no slice consumed.
        self.assertEqual(list(layer.draw(h,rows,1,1)),[])
        self.assertEqual(writes,[])
        rows[0][2]=(102,48,92,89)
        rows[0][2]=(103,48,92,89)
        self.assertTrue(len(list(layer.draw(h,rows,1,1)))>=1)
        self.assertIn('SetSpriteColor',writes)

    def test_same_tile_redraw_reuses_cell_geometry(self):
        g,h,pos=setup('village')
        finish(h)
        d=h.detail
        at=next(iter(d.requested))
        raw,identity=d.keys(at)
        layer=d.active[at]
        # New record for the same world tile (e.g. TTL refresh).
        new=d.bank.put(raw,layer.record[1],d.frame.now)
        layer.record=None
        layer.reuse_key=None
        layer.hide()
        d.active.pop(at)
        d.park(layer)
        with patch.object(Widget,'GetSize',side_effect=AssertionError('geometry changed')):
            for count in d.tile(at,raw,identity):
                pass
            d.flush()
        self.assertIs(d.active[at],layer)
        self.assertTrue(layer.visible)
