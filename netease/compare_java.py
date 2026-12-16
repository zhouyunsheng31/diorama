"""Run the unmodified Java baking methods and the shipping Python code on identical data."""
from pathlib import Path
import tempfile,subprocess,json
from PIL import Image
from village import coast
from oracle.compile import compile_java
from DioramaScripts.fidelity import material,emission,kind,effective_rgb
from panel_test import control_output
ROOT=Path(__file__).resolve().parent


def flat(img):
    fn=getattr(img,'get_flattened_data',None)
    return list(fn() if callable(fn) else img.getdata())



def reference(folder,world,area,cut,roof,biome=None):
    def rgb(c):
        return c[0]*65536+c[1]*256+c[2]
    keys=['air','stone']+sorted(set(world.data.values())-{'air','stone'})
    ids={name:i for i,name in enumerate(keys)}
    lines=[(*area,cut if cut is not None else -2147483648,121 if roof else -1,len(keys))]
    lines.extend((kind(n),rgb(effective_rgb(n,False,biome)),rgb(effective_rgb(n,True,biome)),emission(n)) for n in keys)
    lines.extend((*p,ids[n]) for p,n in world.data.items())
    data='\n'.join(' '.join(map(str,r)) for r in lines).encode()
    raw=subprocess.check_output(['java','-cp',str(folder),'dev.diorama.bake.Reference'],input=data)
    return Image.frombytes('RGBA',area[2:],raw)


def compare(folder,world,area,cut=None,roof=False,name='coast'):
    ref=reference(folder,world,area,cut,roof)
    actual,count=control_output(world,area,cut,roof)
    for img,label in [(ref,'java'),(actual,'cn')]:
        img.save(ROOT/('v04-'+name+'-'+label+'.png'))
    err=[tuple(abs(i-j) for i,j in zip(a,b)) for a,b in zip(flat(ref),flat(actual))]
    result=dict(rectangles=count,pixels=len(err),identical=sum(max(row)==0 for row in err),
                max_error=max(map(max,err)),mae=sum(map(sum,err))/(len(err)*4))
    print(name,result,flush=True)
    return result


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        compile_java(folder)
        world=coast()
        results={'coast':compare(folder,world,(-128,-272,256,192))}
        for x in range(-8,9):
            for z in range(-12,13):
                for y in range(67,71):world.put(x,y,z,'stone')
                if abs(z)==1:
                    world.put(x,64,z,['glass','red_stained_glass','poppy','water','lava'][x%5])
        results['cave']=compare(folder,world,(-32,-195,64,48),70,False,'cave')
        results['glass']=compare(folder,world,(-32,-195,64,48),67,False,'glass')
        for x in range(-20,21):
            for z in range(-30,86):
                for y in range(113,123):world.put(x,y,z,'bedrock')
                if z in (-8,1,2):world.put(x,72,z,'lava')
        results['nether']=compare(folder,world,(-32,-195,64,48),None,True,'nether')
        (ROOT/'parity.json').write_text(json.dumps(results,indent=2))
