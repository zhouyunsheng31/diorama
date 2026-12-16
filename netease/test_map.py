import sys, unittest, types, json, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'behavior_pack'))
from DioramaScripts.renderer import Scene, pixels, project, FOG
from build import build, NAME, ROOT


class World:
    def __init__(self):
        self.data = {}
        self.top = {}

    def put(self,x,y,z,name):
        self.data[x,y,z] = name
        self.top[x,z] = max(self.top.get((x,z),0),y)

    def GetBlock(self,p):
        return ('minecraft:'+self.data.get(p,'grass_block' if p[1]<=0 else 'air'),0)

    def GetTopBlockHeight(self,p):
        return self.top.get(p,0)


def river():
    w = World()
    for x in range(-32,33):
        for z in range(-32,33):
            if abs(x)<=5:
                for y in range(1,4):
                    w.put(x,y,z,'water')
            else:
                for y in range(1,5):
                    w.put(x,y,z,'grass_block')
        for z in range(-1,2):
            if abs(x)<=8:
                w.put(x,9-max(0,abs(x)-4),z,'planks')
                if abs(x)==4 and abs(z)==1:
                    w.put(x,10,z,'log')
            if abs(x)==4:
                for y in range(1,9):
                    w.put(x,y,z,'stone')
    for x in range(-16,-8):
        for z in range(-10,-2):
            for y in range(5,15):
                w.put(x,y,z,'glass' if y in (10,11) and x in (-14,-11) and z==-3 else ('brick' if y in (6,13) else 'stone'))
            if (x in (-16,-9) or z in (-10,-3)) and (x+z)%2:
                w.put(x,15,z,'stone')
    for cx,cz in [(10,7),(16,5),(13,-5),(-13,9),(-9,14),(16,13)]:
        for y in range(5,10):
            w.put(cx,y,cz,'log')
        for x in range(-2,3):
            for z in range(-2,3):
                for y in range(9,13-max(abs(x),abs(z))):
                    w.put(cx+x,y,cz+z,'leaves')
    return w


class Tests(unittest.TestCase):
    def test_projection(self):
        self.assertLess(project(3,8,1)[1],project(3,2,1)[1])
        self.assertEqual(project(-3,4,1)[0],-3)

    def test_bridge(self):
        w=World()
        for z in range(-10,11):
            w.put(0,1,z,'water')
        before=Scene(w)
        under=project(0.5,2,0.5)
        deck=project(0.5,7,0.5)
        water=before.ray(*under,4)
        self.assertGreater(water[2],water[0])
        w.put(0,6,0,'planks')
        after=Scene(w)
        self.assertEqual(after.ray(*under,4),water)
        self.assertEqual(after.ray(*deck,4),(187,147,89))

    def test_shadows(self):
        w=World()
        w.put(-1,1,0,'stone')
        self.assertLess(Scene(w).shade(0,0,0,False,'grass_block')[1],168)

    def test_unknown(self):
        w=World()
        w.GetTopBlockHeight=lambda p:None
        self.assertEqual(Scene(w).ray(-1,0,0),FOG)

    def test_pack(self):
        build()
        with zipfile.ZipFile(ROOT/NAME) as z:
            self.assertIsNone(z.testzip())
            ui=json.loads(z.read('resource_pack/ui/diorama_cn.json'))
            controls=ui['MapHUD']['controls'][0]['root']['controls'][0]['map']['controls']
            names=set(k for row in controls for k in row)
            self.assertTrue({'back','viewport','needle','detail'}.issubset(names))
            root_names=set(k for row in ui['MapHUD']['controls'][0]['root']['controls'] for k in row)
            self.assertIn('status',root_names)
            for path in z.namelist():
                if path.endswith('.py'):
                    compile(z.read(path),path,'exec')

if __name__=='__main__':
    unittest.main()
