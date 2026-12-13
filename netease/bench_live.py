"""Measure first draw and walking with mock ModSDK, without engine/layout time.

Run with no arguments to measure this checkout. Pass an extracted netease
directory as the first argument to run its implementation using the same inputs.
"""
import os
import sys
import json
import io
import gc
import time
from contextlib import redirect_stdout
from statistics import median
from unittest.mock import patch
from contextlib import ExitStack


def measure(name, count):
    a=Integration()
    a.setUp()
    w=a.sys.blocks=coast()
    pos=[0,68,0]
    a.factory.CreatePos=lambda eid:NS(GetFootPos=lambda:tuple(pos) if eid=='me' else (6,65,4))
    a.sys.clock=NS(GetTime=lambda:4000)
    a.open(name)
    calls=[0,0]
    with ExitStack() as mocks:
        def record(fn,idx):
            def counted(obj,*args,**kwargs):
                calls[idx]+=1
                return fn(obj,*args,**kwargs)
            return counted
        if count:
            for cls,keys,idx in [(type(w),('GetTopBlockHeight','GetBlock'),0),
                                 (Widget,('SetPosition','SetSize','SetSpriteUV','SetSpriteColor','SetAlpha'),1)]:
                for key in keys:
                    if hasattr(cls,key):
                        mocks.enter_context(patch.object(cls,key,record(getattr(cls,key),idx)))
        def draw():
            calls[:]=[0,0]
            start=time.perf_counter()
            a.render()
            return [(time.perf_counter()-start)*1000]+calls[:]
        cold=draw()
        walk=[]
        for i in range(12):
            pos[0]+=1
            walk.append(draw())
        return [cold,[sum(v)/len(walk) for v in zip(*walk)]]


def profile(name):
    totals=measure(name,True)
    times=[]
    for _ in range(5):
        gc.collect()
        times.append(measure(name,False))
    return {stage:dict(ms=round(median(sample[i][0] for sample in times),2),
                       block_and_height_reads=round(totals[i][1],2),
                       geometry_color_uv_alpha_writes=round(totals[i][2],2))
            for i,stage in enumerate(('cold','mean_step_12_east'))}


if __name__=='__main__':
    if len(sys.argv)>1:
        sys.path.insert(0,os.path.abspath(sys.argv[1]))
    from test_integration import Integration,NS,Widget
    from village import coast
    from build import NAME
    with redirect_stdout(io.StringIO()):
        result={name:profile(name) for name in ('MapHUD','WorldMap')}
    print(json.dumps({NAME:result},indent=2))
