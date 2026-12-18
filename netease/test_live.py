"""Exercise the real mobile scheduler through a mock NetEase screen and clock."""
import unittest
from unittest.mock import patch
from itertools import count
from types import SimpleNamespace as NS
import test_integration as harness
from ui_builder import ui, packed_ui
from village import BirchForest
from test_map import World
from DioramaScripts.live import MIST
from DioramaScripts import fog


class Mobile(unittest.TestCase):
    def setUp(self):
        self.t=t=harness.Integration()
        t.setUp()
        self.pos=[-40,99,-16]
        self.yaw=0
        t.sys.blocks=BirchForest()
        t.sys.biome=NS(GetBiomeName=lambda p:'minecraft:birch_forest')
        t.factory.CreatePos=lambda eid:NS(GetFootPos=lambda:tuple(self.pos))
        t.factory.CreateRot=lambda eid:NS(GetRot=lambda:(0,self.yaw))
        t.sys.clock=NS(GetTime=lambda:4000)
        t.sys.game.GetEntitiesAround=lambda *a:[]
        t.sys.changes=[]
        t.sys.edits=0

    def verify_view(self,h,complete=True):
        """Validate world-to-slot mapping AND actual screen-space transform."""
        f=h.frame
        self.assertTrue(h.ctrl('/map').visible)
        self.assertEqual(f.pos,tuple(self.pos))
        self.assertEqual(f.name,'d0_s')
        cols,rows=f.view.w//4+1,f.view.h//4+1
        tx0,ty0=h.board.track.pos
        for i in range(f.view.w):
            x=f.x0+i
            for j in range(f.view.h):
                y=f.y0+j
                idx=(x//4)%cols+(y//4)%rows*cols
                slot=h.board.slots[idx]
                gx,gy=slot.node.pos
                self.assertEqual((tx0+gx+x%4*h.unit,ty0+gy+y%4*h.unit),(i*h.unit,j*h.unit))
                self.assertEqual(slot.identity,(f.name,f.view.zoom,x//4,y//4))
                if not complete and slot.covered:
                    self.assertGreater(getattr(slot.cover,'alpha',1),0)
                    self.assertTrue(hasattr(slot.cover,'color'))
                    continue
                self.assertFalse(slot.covered)
                self.assertEqual(slot.cover.alpha,0)
                rgb,hit,tex=f.cell(i,j)
                self.assertIsNotNone(hit)
                img=slot.cells[x%4*4+y%4]
                self.assertEqual(img.color,tuple(c/255 for c in rgb))
                if complete and h.uv:
                    self.assertEqual(getattr(img,'uv',(0,0)),(tex%4*4,tex//4*4))

    def test_slow_frame_sprint_turn_and_teleport(self):
        t=self.t
        h=t.open('MapHUD')
        ticker=count()
        # A clock that exceeds the work budget on the first cell every time.
        with patch.object(t.client.time,'time',side_effect=lambda:1000+next(ticker)*.006):
            for k in range(55):
                self.pos[:]=[-40+k if k<32 else 160-k,99,-16+2*k]
                self.yaw=k*45
                h.step()
                self.assertIsNotNone(h.job)
                self.assertTrue(h.ctrl('/map').visible)
                self.assertTrue(h.ctrl('/map/needle').visible)
                self.assertTrue(h.ctrl('/map/needle').sprite.endswith('arrow%d'%(k%8)))
                self.assertEqual(h.frame.pos,tuple(self.pos))
                # No 16-cell minimum: even a teleported view must have
                # complete opaque covers and a resumable first sample.
                self.assertTrue(h.frame.drawn or h.board.partial is not None)
                if k==0:
                    self.assertEqual(h.frame.drawn,0)
                    self.assertLessEqual(len(h.board.partial[3]),1)
                    self.assertIsNone(h.detail.work)
                if k in (0,16,31,32,54):self.verify_view(h,False)
            t.render()
            self.verify_view(h)
            h.ctrl('/map').visible=False
            h.health_check=0
            h.step()
            self.assertTrue(h.ctrl('/map').visible)

    def test_hud_survives_close_and_respects_switch(self):
        t=self.t
        h=t.open('MapHUD')
        t.render()
        widgets=t.widgets
        for k in range(6):
            t.click('open')
            h.step()
            self.assertFalse(h.ctrl('/map').visible)
            t.render()
            if k in (2,3):
                t.click('layertab')
                t.click('hud')
            self.pos[0]+=4
            t.click('close')
            self.assertEqual(h.ctrl('/map').visible,k!=2)
            self.assertTrue(h.ctrl('/open').visible)
            t.screen,t.widgets=h,widgets
            t.render()
            if k!=2:self.verify_view(h)

    def test_negative_coordinates_wrap_and_rebase(self):
        t=self.t
        h=t.open('MapHUD')
        for x,z in [(-40,-16),(-39,-16),(-1,-1),(0,0),(1,1),(76,-94),(-312,254)]:
            self.pos[:]=[x,99,z]
            t.render()
            self.verify_view(h)
            if x==-39:self.assertGreaterEqual(h.frame.reused,1440)
            self.assertIsNotNone(h.target())

    def test_zoom_out_still_samples_edges(self):
        t=self.t
        t.sys.atlas.options['zoom']=9
        h=t.open('MapHUD')
        t.render()
        t.click('minus')
        t.render()
        self.assertEqual(h.view.zoom,3)
        self.verify_view(h)
        t.click('open')
        t.render()
        t.click('minus')
        t.render()
        self.verify_view(t.screen)

    def test_unavailable_then_loaded(self):
        t=self.t
        h=t.open('MapHUD')
        engine=t.sys.blocks
        t.sys.blocks=NS(GetTopBlockHeight=lambda p:None,GetBlock=lambda p:None)
        with patch.object(t.client.time,'time',return_value=100):
            t.render()
            self.assertTrue(h.ctrl('/map').visible)
            rgb,hit,tex=h.frame.cell(20,20)
            self.assertIsNone(hit)
            self.assertEqual(tex,0)
            self.assertGreater(rgb[0],180)
            self.assertLess(rgb[2]-rgb[0],30)
            self.assertTrue(h.frame.fog_anim)
        t.sys.blocks=engine
        with patch.object(t.client.time,'time',return_value=102):
            t.render()
            self.verify_view(h)

    def test_deferred_texture_pass_survives_interrupt(self):
        t=self.t
        h=t.open('MapHUD')
        ticker=count()
        # A single cell yield exceeds the preview budget, including on
        # the very last tile. No UV write may share that update.
        with patch.object(t.client.time,'time',side_effect=lambda:1000+next(ticker)*.016):
            h.step()
            for _ in range(h.frame.total*24):
                if h.frame.drawn==h.frame.total:break
                h.step()
            self.assertEqual(h.frame.drawn,h.frame.total)
            self.assertFalse(any(hasattr(n,'uv') for n in t.widgets.values()))
            h.step()
            self.assertTrue(any(hasattr(n,'uv') for n in t.widgets.values()))
            self.pos[0]+=3
            t.render()
            self.verify_view(h)

    def test_optional_texture_failure_keeps_colors(self):
        t=self.t
        h=t.open('MapHUD')
        with patch.object(harness.Widget,'SetSpriteUV',side_effect=RuntimeError('no UV')):
            t.render()
        self.assertFalse(h.uv)
        self.verify_view(h)

    def test_device_ready_and_optional_lite_preset(self):
        t=self.t
        factory=NS(CreateBlockInfo=lambda _:t.sys.blocks,CreateGame=lambda _:t.sys.game,
                   CreateBiome=lambda _:t.sys.biome,CreateTime=lambda _:t.sys.clock,
                   CreateConfigClient=lambda _:t.storage)
        with patch.multiple(t.api,create=True,GetLevelId=lambda:'level',
                            GetEngineCompFactory=lambda:factory,RegisterUI=lambda *a:None,
                            CreateUI=lambda *a:None):
            t.client.MapClient.ready(t.sys,{})
            t.sys.factory=t.factory
            h=t.open('WorldMap')
            h.step()
            self.assertEqual((h.opt['hd'],h.opt['quality']),(1,1))
            t.click('tools')
            t.click('lite')
            t.render()
            self.assertTrue(h.ctrl('/lite/on').visible)
            self.assertIsNone(h.detail.task)
            self.assertFalse(h.detail.visible)
            self.assertEqual((h.opt['hd'],h.opt['quality']),(0,1))
            self.assertIsNone(h.frame.guide)
            t.client.MapClient.ready(t.sys,{})
            self.assertEqual([t.sys.atlas.options[k] for k in ('hd','quality')],[0,1])
            t.sys.factory=t.factory
            h=t.open('WorldMap')
            h.step()
            t.click('lite')
            h.step()
            self.assertFalse(h.ctrl('/lite/on').visible)
            self.assertEqual((h.opt['hd'],h.opt['quality']),(1,1))
            self.assertIsNotNone(h.frame.guide)

    def test_native_limits_even_with_frozen_clock(self):
        h=self.t.open('MapHUD')
        counts=[0,0,0]
        def counted(fn,index):
            def call(*args):
                counts[index]+=1
                return fn(*args)
            return call
        w=self.t.sys.blocks
        w.GetTopBlockHeight=counted(w.GetTopBlockHeight,0)
        w.GetBlock=counted(w.GetBlock,0)
        create=h.CreateChildControl
        def child(template,*args):
            if template=='diorama_cn.cell':counts[1]+=1
            return create(template,*args)
        h.CreateChildControl=child
        with patch.object(self.t.client.time,'time',return_value=100), \
             patch.object(harness.Widget,'SetSpriteUV',counted(harness.Widget.SetSpriteUV,2)):
            for i in range(700):
                counts[:]=[0,0,0]
                h.step()
                # The first update also samples synchronous covers and roof.
                if i:self.assertLessEqual(counts[0],128)
                self.assertLessEqual(counts[1],32)
                self.assertLessEqual(counts[2],64)
                if h.job is None and h.detail.visible:break
            self.assertTrue(h.detail.visible)
            self.verify_view(h)

    def test_stream_default_in_both_views(self):
        t=self.t
        h=t.open('MapHUD')
        t.render()
        self.assertEqual(h.opt['hd'],1)
        for _ in range(32):
            if h.detail.active:break
            h.step()
        self.assertTrue(h.detail.active)
        bank=h.detail.bank
        t.click('open')
        t.render()
        b=t.screen
        self.assertIs(b.detail.bank,bank)
        for _ in range(32):
            if b.detail.progress:break
            b.step()
        self.assertGreater(b.detail.progress,0)
        self.pos[0]+=1
        b.step()
        self.assertIsNotNone(b.detail.task)
        self.assertFalse(b.detail.disabled)
        t.click('hd')
        t.render()
        self.assertEqual(b.opt['hd'],0)
        self.assertFalse(b.detail.panel.visible)
        t.click('close')
        h.step()
        self.assertIsNone(h.detail.task)
        self.assertFalse(h.detail.panel.visible)

    def test_edit_invalidates_shared_terrain(self):
        t=self.t
        w=t.sys.blocks=World()
        self.pos[:]=[0,1,0]
        h=t.open('MapHUD')
        t.render()
        before=h.frame.cell(20,20)
        x,y,z=before[1]
        w.put(x,y,z,'lava')
        t.client.MapClient.edit(t.sys,dict(dim=0,pos=[x,y,z]))
        t.render()
        self.assertNotEqual(h.frame.cell(20,20)[0],before[0])
        self.assertIsNotNone(h.frame.cell(20,20)[1])
        self.assertEqual(h.terrain.bank.revision,2)
        self.verify_view(h)

    def test_phone_read_latency_does_not_stall_hd(self):
        # On a phone a single native read can push wall time past the
        # update budget before the detail pass is reached. The stale
        # start-time deadline used to keep HD at 0/100 forever.
        t=self.t; src=t.sys.blocks
        class Clock: now=1000.0
        c=Clock()
        oh,ob=src.GetTopBlockHeight,src.GetBlock
        def gh(p): c.now+=0.0001; return oh(p)
        def gb(p): c.now+=0.0001; return ob(p)
        src.GetTopBlockHeight,src.GetBlock=gh,gb
        try:
            with patch('time.time',side_effect=lambda:c.now):
                h=t.open('MapHUD')
                nxt=c.now
                for _ in range(320):
                    c.now=max(c.now,nxt); t0=c.now
                    h.step(); dt=c.now-t0
                    nxt=t0+max(1/30.0,dt)
                self.assertGreater(h.detail.progress,0)
        finally:
            src.GetTopBlockHeight,src.GetBlock=oh,ob

    def test_follow_on_foot_under_the_canopy(self):
        t=self.t
        w=t.sys.blocks
        h=t.open('MapHUD')
        underneath=0
        for x in range(-47,-28):
            y=w.ground(x,-16)+1
            self.pos[:]=[x,y,-16]
            if w.GetTopBlockHeight((x,-16))>y+4:
                underneath+=1
            t.render()
            self.assertEqual(h.frame.name,'d0_s')
            self.assertTrue(h.ctrl('/map').visible)
        self.assertGreater(underneath,3)
        self.verify_view(h)

    def test_stationary_hd_defers_live_refresh_until_pass_done_or_45s(self):
        from DioramaScripts.live import Terrain
        t=Terrain()
        t.prepare(0,0.0,[],False)
        t.heights[(1,2)]=5
        t.until=9.0
        t.prepare(0,9.0,[],True)
        self.assertEqual(t.heights[(1,2)],5)
        self.assertEqual(t.defer_since,9.0)
        t.prepare(0,53.9,[],True)
        self.assertEqual(t.heights[(1,2)],5)
        t.prepare(0,54.1,[],True)
        self.assertEqual(t.heights,{})
        # A moved/edited frame (defer=False) still refreshes immediately.
        t.heights[(3,4)]=7
        t.until=0.0
        t.prepare(0,60.0,[],False)
        self.assertEqual(t.heights,{})

    def test_templates_expand_as_designed(self):
        import json
        plain=ui()
        packed=packed_ui()
        def expand(n,defs):
            out=dict(n)
            if 'controls' in out:
                out['controls']=[]
                for row in n['controls']:
                    key,spec=next(iter(row.items()))
                    k,_,ref=key.partition('@')
                    if ref:
                        ns,control=ref.split('.')
                        self.assertEqual(ns,defs['namespace'])
                        spec=dict(defs[control],**spec)
                    out['controls'].append({k:expand(spec,defs)})
            return out
        for name in ('MapHUD','WorldMap'):
            self.assertEqual(expand(plain[name],plain),expand(packed[name],packed))
        self.assertLess(len(json.dumps(packed)),len(json.dumps(plain))//3)

    def test_board_pages_and_image_sizes(self):
        defs=ui()
        def check(spec):
            if spec.get('type')=='image':
                self.assertIs(spec['keep_ratio'],False)
                self.assertIs(spec['fill'],True)
            for child in spec.get('controls',[]):
                for v in child.values():check(v)
        for key in ('WorldMap','MapHUD','surface','cell'):check(defs[key])
        from DioramaScripts.layout import Layout
        L=Layout(True)
        root=defs['WorldMap']['controls'][0]['root']
        children={k:n for row in root['controls'] for k,n in row.items()}
        self.assertEqual(root['size'],[L.root_w,L.root_h])
        map_pos=children['map']['offset']
        self.assertEqual(map_pos,[L.map_x,L.map_y])
        self.assertEqual(children['map']['size'],[L.map_w,L.map_h])
        # Full-width translucent black bars and a right-side quick strip.
        for key,y in (('topbar',0),('bottombar',L.bottom_y)):
            bar=children[key]
            self.assertEqual(bar['size'],[L.root_w,14])
            self.assertEqual(bar['offset'],[0,y])
            self.assertEqual(bar['color'],[0,0,0])
            self.assertEqual(bar['alpha'],.565)
        for key in ('plus','minus','home','mode','up','down','tools'):
            self.assertIn(key,children)
            x,y=children[key]['offset']
            self.assertTrue(x>=L.map_x+L.map_w and x+children[key]['size'][0]<=L.root_w)
        t=self.t
        h=t.open('WorldMap')
        # Drawer starts closed; the tools button toggles it.
        self.assertFalse(h.drawer_open)
        for key in ('viewtab','pintab','layertab','drawerbg','pin','west'):
            self.assertFalse(h.ctrl('/'+key).visible,key)
        t.click('tools')
        self.assertTrue(h.drawer_open)
        self.assertTrue(h.ctrl('/drawerbg').visible)
        self.assertTrue(h.ctrl('/viewtab').visible)
        self.assertTrue(h.ctrl('/west').visible)
        self.assertFalse(h.ctrl('/pin').visible)
        for i,tab in enumerate(t.client.TABS):
            t.click(tab)
            self.assertEqual(h.page,i)
            occupied=set()
            allowed=set(t.client.TABS[i:i+1]) | {'drawerbg'} | set(t.client.PAGES[i])
            for k in t.client.PAGES[i]:
                n=children[k]
                x,y=n['offset']
                w,height=n['size']
                self.assertTrue(L.drawer_x<=x and x+w<=L.drawer_x+L.drawer_w,k)
                self.assertTrue(L.drawer_y<=y and y+height<=L.drawer_y+L.drawer_h,k)
                rect={(a,b) for a in range(x,x+w) for b in range(y,y+height)}
                self.assertFalse(rect & occupied,k)
                occupied.update(rect)
                self.assertTrue(h.ctrl('/'+k).visible,k)
            for j,other in enumerate(t.client.TABS):
                self.assertEqual(h.ctrl('/'+other+'/on').visible,i==j)
            self.assertTrue(h.ctrl('/'+tab+'/on').visible)
        t.click('tools')
        self.assertFalse(h.drawer_open)
        self.assertFalse(h.ctrl('/drawerbg').visible)
