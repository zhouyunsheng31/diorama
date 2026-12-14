"""Compare visible RGBA hashes and native UI work using a deterministic clock.

Usage: python bench_ui_states.py /path/to/exact-branch/netease
Output is host-only; this is not a device frame-rate benchmark.
"""
import sys,hashlib,json,contextlib,io
from pathlib import Path
from collections import Counter
from unittest.mock import patch
runtime = Path(sys.argv[1]).resolve(strict=True)
assert (runtime/'verify_stream.py').is_file()
sys.path.insert(0,str(runtime))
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
    virtual=[100.0]
    def tick():
        virtual[0]+=.0002
        return virtual[0]
    with contextlib.ExitStack() as x,x.enter_context(contextlib.redirect_stdout(io.StringIO())):
        x.enter_context(patch.object(g.client.time,'time',tick))
        for n in ('SetPosition','SetSize','SetSpriteColor','SetAlpha','SetVisible','GetPosition','GetSize'):
            x.enter_context(patch.object(Widget,n,count(n,getattr(Widget,n))))
        h.CreateChildControl=count('CreateChildControl',h.CreateChildControl)
        old=h.UpdateScreen
        def update(sync):
            calls['flushSync' if sync else 'flushAsync']+=1
            return old(sync)
        h.UpdateScreen=update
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
