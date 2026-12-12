"""Run once per revision in a fresh interpreter. The pack directory is argument 1."""
import sys,json,time,statistics
from pathlib import Path
from types import SimpleNamespace
from test_map import river
sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'behavior_pack'))
for key in list(sys.modules):
    if key.startswith('DioramaScripts'):
        del sys.modules[key]
from DioramaScripts.atlas import Atlas,View
from DioramaScripts.mapping import Frame
try:
    from DioramaScripts.strips import Painter
except ImportError:
    Painter=None


class Node:
    def asImage(self):return self
    def SetSize(self,v):pass
    def SetPosition(self,v):pass
    def SetVisible(self,v):pass
    def SetSpriteColor(self,v):pass


class Count:
    def __init__(self,w):
        self.w=w
        self.h=self.b=0
    def GetBlock(self,p):
        self.b+=1
        return self.w.GetBlock(p)
    def GetTopBlockHeight(self,p):
        self.h+=1
        return self.w.GetTopBlockHeight(p)


def draw(world,pos,zoom,quality,w=64,h=48):
    src=Count(world)
    a=Atlas(SimpleNamespace(GetConfigData=lambda *a:None,SetConfigData=lambda *a:True))
    a.options['quality']=quality
    v=View(w,h)
    v.follow(pos)
    v.zoom=zoom
    unit=4 if w==64 else 3
    if Painter:
        painter=Painter(lambda key:Node(),w,h,unit,16 if w==64 else 13,lambda i:Node())
    tic=time.perf_counter()
    f=Frame(a,src,None,None,pos,0,v,('d0_s',None,False))
    for i,j,c in f.render():
        if Painter:
            painter.draw(i,j,f.details.get((i,j),(c,)*unit))
        else:
            Node().SetSpriteColor(tuple(n/255. for n in c))
    ms=(time.perf_counter()-tic)*1000
    calls=painter.calls if Painter else w*h
    count=len(painter.controls) if Painter else w*h
    first=(ms,src.h,src.b,count,calls)
    img=None
    if len(sys.argv)>3:
        from PIL import Image
        img=Image.new('RGB',(w*unit,h*unit))
        for i in range(w):
            strips=painter.cache[painter.slots[i]] if Painter else [(j*unit,unit,f.buffer[i,j]) for j in range(h)]
            for y,height,c in strips:
                img.paste(c,(i*unit,y,(i+1)*unit,y+height))
    # Shift by exactly one block to the east after the first render.
    src.h=src.b=0
    v.follow((pos[0]+1,pos[1],pos[2]))
    tic=time.perf_counter()
    shifted=Frame(a,src,None,None,(pos[0]+1,pos[1],pos[2]),0,v,('d0_s',None,False))
    writes=0
    if Painter:
        painter.shift(int(1./[.25,.5,1][zoom]))
    for i,j,c in shifted.render(previous=f):
        if Painter and shifted.unchanged:
            continue
        if Painter:
            painter.draw(i,j,shifted.details.get((i,j),(c,)*unit))
        elif f.buffer.get((i,j))!=c:
            Node().SetSpriteColor(tuple(n/255. for n in c))
            writes+=1
    pan_ms=(time.perf_counter()-tic)*1000
    if Painter:
        writes=painter.calls-calls
    return first+(pan_ms,src.h,src.b,writes),img


if __name__=='__main__':
    w=river()
    stats={}
    for name,pos,zoom,q,width,h in [('river',(0,10,0),2,1,64,48),('detail',(-7,11,-2),1,1,64,48),
                                  ('hud',(0,10,0),2,0,40,40),('hudFine',(0,10,0),2,1,40,40),('coast',(0,68,0),2,1,64,48),('close',(-8,73,0),1,1,64,48)]:
        if name=="coast":
            from village import coast
            w=coast()
        rows=[]
        for _ in range(int(sys.argv[2])):
            data,img=draw(w,pos,zoom,q,width,h)
            rows.append(data)
        stats[name]=dict(zip(['ms','heights','blocks','painted','writes','pan_ms','pan_heights','pan_blocks','pan_writes'],
                       [round(statistics.median(r),2) for r in zip(*rows)]))
        if img:img.resize((img.width*3,img.height*3),0).save(sys.argv[3]+'-'+name+'.png')
    print(json.dumps(stats,indent=2))
