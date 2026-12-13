"""Reconstruct the actual control stream, including repeated tile moves."""
from types import SimpleNamespace
from PIL import Image
from test_integration import Widget,Memory,Atlas,Frame,View
from DioramaScripts.detail import Detail


class Control(Widget):
    def GetPosition(self):return self.pos
    def GetSize(self):return self.size
    def SetAlpha(self,a):
        self.alpha=a


class Screen:
    def __init__(self):
        self.controls={}
        self.root=Control()

    def ctrl(self,key):
        return self.root

    def UpdateScreen(self,sync):
        pass

    def CreateChildControl(self,template,key,parent,refresh):
        return self.controls.setdefault((parent,key),Control())


def control_output(world,area,cut=None,roof=False):
    x,y,w,h=area
    screen=Screen()
    a=Atlas(Memory())
    v=View(w//4,h//4)
    v.u,v.v=(x+w//2)/4,(y+h//2)/4
    f=Frame(a,world,None,None,(0,68,0),1 if roof else 0,v,('test',cut,roof))
    layer=Detail(screen)
    layer.begin(f,4,0,False)
    for _ in layer.task:
        pass
    assert layer.progress==100 and screen.root.visible
    img=Image.new('RGBA',(w,h))
    count=0
    for group,nodes in layer.pool:
        if not group.visible:continue
        for node in nodes:
            if not node.visible:continue
            px,py=[int(a+b) for a,b in zip(group.pos,node.pos)]
            rw,rh=map(int,node.size)
            c=tuple(round(v*255) for v in (*node.color,node.alpha))
            img.paste(c,(px,py,px+rw,py+rh))
            count+=1
    return img,count
