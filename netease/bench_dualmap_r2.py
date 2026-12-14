"""Reproduce settled pixels and count mock engine calls across v0.6.0 variants."""
import contextlib,hashlib,io,json,sys
from collections import Counter
from unittest.mock import patch

sys.path.insert(0,sys.argv[1])
from verify_stream import setup,finish,capture
from test_integration import Widget

def run(scene,screen):
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        g,h,p=setup(scene,screen)
        counts=Counter()
        def count(name,f):
            def invoke(*a,**kw):
                counts[name]+=1
                return f(*a,**kw)
            return invoke
        for n in ['SetPosition','SetSize','SetSpriteColor','SetAlpha','SetVisible','GetPosition','GetSize']:
            stack.enter_context(patch.object(Widget,n,count(n,getattr(Widget,n))))
        h.CreateChildControl=count('CreateChildControl',h.CreateChildControl)
        original=h.UpdateScreen
        def flush(sync):
            counts['SyncFlush' if sync else 'AsyncFlush']+=1
            return original(sync)
        h.UpdateScreen=flush
        result=[]
        x,y,z=p
        for dx,dz in [(0,0),(6,0),(12,0),(18,0),(24,0),(30,0),(36,0),(36,5),(30,5),(18,5),(6,0),(0,0)]:
            counts.clear()
            p[:]=[x+dx,y,z+dz]
            finish(h)
            image,controls=capture(h)
            result.append(dict(sha256=hashlib.sha256(image.tobytes()).hexdigest(),controls=controls,calls=dict(counts)))
        return result

print(json.dumps({scene+'/'+screen:run(scene,screen)
                  for scene in ('village','birch') for screen in ('MapHUD','WorldMap')},sort_keys=True))
