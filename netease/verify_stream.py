"""Drive the shipping scheduler and read back its visible, clipped controls."""
from pathlib import Path
from types import SimpleNamespace as NS
from test_integration import Integration
from village import coast, BirchForest
import json, tempfile, time
from statistics import mean
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent


def flat(img):
    # Pillow 12 renamed getdata(); old servers still ship Pillow 9.
    fn=getattr(img,'get_flattened_data',None)
    return list(fn() if callable(fn) else img.getdata())



def setup(name,key='MapHUD'):
    g=Integration()
    g.setUp()
    birch=name=='birch'
    g.sys.blocks=BirchForest() if birch else coast()
    pos=[0,92,-16] if birch else [0,68,0]
    g.sys.clock=NS(GetTime=lambda:4000)
    g.sys.biome=NS(GetBiomeName=lambda p:'minecraft:birch_forest' if birch else 'minecraft:plains')
    g.sys.game.GetEntitiesAround=lambda *a:[]
    g.factory.CreatePos=lambda eid:NS(GetFootPos=lambda:tuple(pos))
    h=g.open(key)
    return g,h,pos


def capture(h,require_full=True):
    from PIL import Image
    d=h.detail
    assert not d.disabled
    u=d.ratio
    size=round(h.view.w*h.unit/u),round(h.view.h*h.unit/u)
    out=Image.new('RGBA',size)
    visible=0
    for layer in d.all:
        if not layer.group.visible:continue
        assert layer in d.active.values()
        for node in layer.nodes:
            if not node.visible:continue
            px,py=[round((a+b+c)/u) for a,b,c in zip(d.track.pos,layer.group.pos,node.pos)]
            w,l=[round(n/u) for n in node.size]
            rgb=tuple(round(v*255) for v in (*node.color,node.alpha))
            out.paste(rgb,(px,py,px+w,py+l))
            visible+=1
    if require_full:
        assert d.visible and d.progress==100 and d.task is None and d.panel.visible
        assert out.getextrema()[3]==(255,255),out.getextrema()
    return out,visible


def finish(h):
    # Tests jump the camera between positions; a player who stops moving
    # lets the bounded HD pass resume on the next update.
    h.last_move=0
    start=time.perf_counter()
    calls=0
    first=base=None
    while calls<10000:
        h.last_move=0
        h.step()
        assert not h.detail.disabled
        calls+=1
        elapsed=time.perf_counter()-start
        if first is None and h.detail.visible:first=elapsed
        if base is None and h.job is None:base=elapsed
        if h.job is None and h.detail.task is None and h.detail.progress==100:
            return dict(ms=round(1000*elapsed,1),first_hd_ms=round(first*1000,1),base_ms=round(base*1000,1),updates=calls)
    raise RuntimeError('timeout')


def world_data(source):
    # Materialize the procedural valley, with a margin for indirect lighting.
    if hasattr(source,'data'):
        return source
    data={}
    for x in range(-72,106):
        for z in range(-92,65):
            top=source.GetTopBlockHeight((x,z))
            for y in range(59,top+1):
                p=x,y,z
                name=source.GetBlock(p)[0][10:]
                if name!='air':
                    data[p]=name
    return NS(data=data)


def coverage(h):
    d=h.detail
    if not d.origin or not d.visible or not d.panel.visible:
        return 0.
    x,y=d.origin
    width,height=h.view.w*4,h.view.h*4
    count=0
    for (a,b),layer in d.active.items():
        if layer.group.visible and layer.record[2]:
            count+=max(0,min(a+16,x+width)-max(a,x))*max(0,min(b+16,y+height)-max(b,y))
    return 100*count/(width*height)


def travel(g,h,pos):
    # Reproduce player positions at 30 successive updates per nominal second.
    # Charge overruns against the simulated game clock, never hide a slow tick.
    stamp=time.time()
    left=pos[0]
    samples=[]
    first_full=None
    wall=time.perf_counter
    def clock():
        return stamp+wall()-start
    with patch.object(g.client.time,'time',clock):
        for i in range(180):
            pos[0]=left+(i+1)//5
            start=wall()
            h.step()
            elapsed=wall()-start
            stamp+=max(1/30,elapsed)
            assert not h.detail.disabled and h.ctrl('/map').visible
            share=coverage(h)
            samples.append((share,1000*elapsed))
            if first_full is None and share==100:
                first_full=i+1
        # Save final motion frame before waiting for any background work.
        before,_=capture(h,False)
        assert h.detail.origin[0]==(left+36-h.view.w//2)*4
        start=wall()
        finish(h)
        actual,_=capture(h)
        # Check even the visible part of an incomplete frame against the
        # fully settled terrain. Empty edge pixels belong to the guide layer.
        shown=0
        for a,b in zip(flat(before),flat(actual)):
            if a[3]:
                assert a==b, (a,b)
                shown+=1
    return dict(mean_pct=round(mean(a for a,b in samples),3),
                minimum_pct=round(min(a for a,b in samples),3),
                first_full_update=first_full,last_pct=round(samples[-1][0],3),
                visible_end_pixels=shown,mean_step_ms=round(mean(b for a,b in samples),2),
                max_step_ms=round(max(b for a,b in samples),2)),actual


def verify():
    from compare_java import reference
    from oracle.compile import compile_java
    results={'host':'Offline Python with simulated 3.10 UI, no game or frame pacing in stationary timings',
             'walk':'180 updates, +1 X every 5 updates, loaded terrain, 30 nominal updates/s',
             'inputs':'Same block data and material table as the isolated Java baking methods'}
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        compile_java(folder)
        for name in ('village','birch'):
            stats=results[name]={}
            snapshots={}
            for key,kind in [('MapHUD','mini'),('WorldMap','world')]:
                g,h,pos=setup(name,key)
                info=stats[kind]=finish(h)
                actual,n=capture(h)
                actual.save(ROOT/('v06-'+name+'-'+kind+'.png'))
                info['controls']=n
                info['pixels']=actual.width*actual.height
                info['origin']=list(h.detail.origin)
                assert h.detail.fold==1 and h.view.zoom==2
                snapshots[kind,0]=actual
                info['running'],snapshots[kind,36]=travel(g,h,pos)
                print(name,key,info,flush=True)
                if kind=='world':
                    world=world_data(g.sys.blocks)
                if name=='birch' and kind=='mini':
                    g,h,pos=setup(name,key)
                    stats['cold_running'],cold=travel(g,h,pos)
                    assert cold.tobytes()==snapshots[kind,36].tobytes()
                    print('Cold start in motion',stats['cold_running'],flush=True)
            x,y=stats['world']['origin']
            assert stats['mini']['origin']==[x+48,y+16]
            for offset in (0,36):
                oracle=reference(folder,world,(x+4*offset,y,256,192),None,False,biome='birch_forest' if name=='birch' else 'plains')
                for kind,expected in [('world',oracle),('mini',oracle.crop((48,16,208,176)))]:
                    got=snapshots[kind,offset]
                    delta=sum(a!=b for a,b in zip(flat(got),flat(expected)))
                    stats[kind]['different_pixels_at_x%d'%offset]=delta
                    print(name,kind,offset,'different',delta,flush=True)
                    assert got.size==expected.size and delta==0
            g,h,pos=setup(name)
            finish(h)
            g.click('open')
            b=g.screen
            stats['open_after_hud']=finish(b)
            assert capture(b)[0].tobytes()==snapshots['world',0].tobytes()
            g.click('close')
            stats['return_to_hud']=finish(h)
            assert capture(h)[0].tobytes()==snapshots['mini',0].tobytes()
    (ROOT/'stream_metrics.json').write_text(json.dumps(results,indent=2)+'\n')


if __name__=='__main__':
    verify()
