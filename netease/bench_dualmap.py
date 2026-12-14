"""Compare visible RGBA hashes and ModSDK calls over both maps on two scenes.

Usage: python bench_dualmap.py /path/to/exact-branch/netease
Output is host-only; this is not a device frame-rate benchmark.
"""
import sys,hashlib,json,contextlib,io
from collections import Counter
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
from verify_stream import setup,finish,capture
from test_integration import Widget
result={}
for world in ('village','birch'):
 for screen in ('MapHUD','WorldMap'):
    with contextlib.redirect_stdout(io.StringIO()):
        g,h,p=setup(world,screen)
    calls=Counter()
    def count(n,f):
        def wrapped(*a,**kw):
            calls[n]+=1
            return f(*a,**kw)
        return wrapped
    with contextlib.ExitStack() as x,x.enter_context(contextlib.redirect_stdout(io.StringIO())):
        for n in ('SetPosition','SetSize','SetSpriteColor','SetAlpha','SetVisible'):
            x.enter_context(patch.object(Widget,n,count(n,getattr(Widget,n))))
        def stage():
            ms=finish(h)['ms']
            im,controls=capture(h)
            m=dict(ms=ms,hash=hashlib.sha256(im.tobytes()).hexdigest(),controls=controls,writes=dict(calls))
            calls.clear()
            return m
        stages=[stage()]
        for dx,dz in [(6,0),(12,0),(18,0),(24,0),(30,0),(36,0),(36,5),(30,5),(18,5),(6,0),(0,0)]:
            p[:]=[dx,92 if world=='birch' else 68,dz+(-16 if world=='birch' else 0)]
            stages.append(stage())
        result[world+'/'+screen]=stages
print(json.dumps(result))
