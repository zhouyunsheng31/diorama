"""Cross-check optimized paths against independent unaccelerated operations."""
import random
import unittest
from test_map import World,river,Scene
from test_integration import Memory,Widget
from DioramaScripts.renderer import SKY_PATH,SUN_PATH,SKY,SUN,JITTER
from DioramaScripts.atlas import Atlas,View
from DioramaScripts.mapping import Frame
from DioramaScripts.strips import Painter,pack


class Slow(Scene):
    def entry(self,x,v,start):
        return start


class Raster(unittest.TestCase):
    def test_skip_air(self):
        rng=random.Random(350)
        w=river()
        for i in range(240):
            w.put(rng.randrange(-20,20),rng.randrange(5,55),rng.randrange(-20,55),
                  rng.choice(['water','glass','stone','planks']))
        fast=Scene(w)
        slow=Slow(w)
        for i in range(1400):
            u,v,y=rng.uniform(-20,20),rng.uniform(-22,22),rng.randrange(-6,33)
            self.assertEqual((fast.ray(u,v,y),fast.hit),(slow.ray(u,v,y),slow.hit))

    def test_moving_columns(self):
        a=Atlas(Memory())
        v=View(14,12)
        w=river()
        columns=[Widget() for _ in range(v.w)]
        for i,col in enumerate(columns):col.pos=(i*3,0)
        parts={}
        q=Painter(lambda k:parts.setdefault(k,Widget()),v.w,v.h,3,24,columns.__getitem__)
        last=None
        x=0
        for move in [0,1,2,-1,-5,4]:
            x+=move
            pos=(x,10,0)
            v.follow(pos)
            f=Frame(a,w,None,None,pos,0,v,('d0_s',None,False))
            q.shift(move)
            for i,j,c in f.render(previous=last):
                if not f.unchanged:
                    q.draw(i,j,f.details.get((i,j),(c,)*3))
            expected=Frame(a,w,None,None,pos,0,v,('d0_s',None,False))
            list(expected.render())
            self.assertEqual(f.buffer,expected.buffer)
            for i in range(v.w):
                slot=q.slots[i]
                self.assertEqual(columns[slot].pos,(3*i,0))
                colors=[]
                for j in range(v.h):
                    colors.extend(expected.details.get((i,j),(expected.buffer[i,j],)*3))
                self.assertEqual(q.cache[slot],pack(colors,24))
            last=f

    def test_limits(self):
        for n,k in [(120,13),(192,16)]:
            colors=[(i,i*83%256,i*77%256) for i in range(n)]
            spans=pack(colors,k)
            self.assertLessEqual(len(spans),k)
            self.assertEqual([i for y,h,c in spans for i in range(y,y+h)],list(range(n)))

    def test_repaint(self):
        ctrl={}
        p=Painter(lambda k:ctrl.setdefault(k,Widget()),1,4,4,4)
        for a in range(2):
            for j in range(4):p.draw(0,j,[(50,40,10)]*4)
            self.assertEqual(p.calls,3)
        self.assertEqual(ctrl[0].size,(4,16))

    def test_static_preview_covers_every_pixel(self):
        from ui_builder import ui
        defs=ui()
        for key,w,h,unit in [('WorldMap',64,48,4),('MapHUD',40,40,2)]:
            root=defs[key]['controls'][0]['root']
            board=next(n['map'] for n in root['controls'] if 'map' in n)
            cols={k:v for row in board['controls'] for k,v in row.items()}
            if key=='MapHUD':
                self.assertEqual(root['anchor_to'],'top_left')
                self.assertLessEqual(root['offset'][1]+root['size'][1],140)
                self.assertIn('back',cols)
            viewport=cols['viewport']
            self.assertTrue(viewport['clips_children'])
            self.assertEqual(viewport['size'],[w*unit,h*unit])
            track=viewport['controls'][0]['track']
            self.assertEqual(len(track['controls']),(w//4+1)*(h//4+1))
            for row in track['controls']:
                tile=next(iter(row.values()))
                self.assertEqual(tile['size'],[unit*4,unit*4])
                for i in range(16):
                    cell=tile['controls'][i]['p%d@diorama_cn.surface'%i]
                    self.assertEqual(cell['offset'],[i//4*unit,i%4*unit])
                    self.assertEqual(cell['size'],[unit,unit])

    def test_thin_surface(self):
        # One projection cell contains two clearly separate colour samples.
        rgb=[(10,20,30)]*4+[(167,121,71)]+[(10,20,30)]*7
        self.assertIn((4,1,(167,121,71)),pack(rgb,3))
