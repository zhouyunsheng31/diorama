"""Frozen-world full-resolution bake benchmark; tests terrain only, not FPS.

Run as: python bench_terrain.py [path/to/netease] [repetitions]
Each repeat starts with new scenes and caches. Generated rows include
colour, picking target, emissive flag and alpha before any UI writes.
"""
import gc
import hashlib
import json
from pathlib import Path
import sys
import time
from statistics import median
from types import SimpleNamespace

sys.path.insert(0, str(Path(sys.argv[1] if len(sys.argv)>1 else __file__).resolve().parent
                       if len(sys.argv)<2 else Path(sys.argv[1]).resolve()))
from village import coast, BirchForest
from DioramaScripts.detail import Raster
from DioramaScripts.accelerated import Accelerated


def benchmark(world, size):
    source=BirchForest() if world=='birch' else coast()
    biome=SimpleNamespace(GetBiomeName=lambda p: 'minecraft:birch_forest' if world=='birch' else 'minecraft:plains')
    scene=Accelerated(source,None,False,biome,None,True,True)
    raster=Raster(scene)
    w,h=(160,160) if size=='mini' else (256,192)
    x0,y0=-(w//2),(-348 if world=='birch' else -256) - (h-160)//2
    # Match the in-game origins (including the partially clipped birch edge).
    if world=='birch': y0-=16
    order=sorted(((x,y) for y in range(y0//16*16,y0+h,16) for x in range(x0,x0+w,16)),
                 key=lambda at: ((at[0]+8)**2+(at[1]+8-y0-h//2)**2,at))
    result=[]
    gc.collect()
    start=time.process_time()
    for x,y in order:
        result.append([r for r in raster.tile(x,y,16,16) if r is not None])
    elapsed=time.process_time()-start
    return elapsed,hashlib.sha256(repr(result).encode('ascii')).hexdigest(),len(scene.blocks),len(scene.heights)


if __name__=='__main__':
    for world in ('village','birch'):
        for screen in ('mini','big'):
            values=[benchmark(world,screen) for _ in range(int(sys.argv[2]) if len(sys.argv)>2 else 3)]
            assert len(set(row[1:] for row in values))==1
            print(json.dumps(dict(world=world,screen=screen,seconds=median(v[0] for v in values),
                                  sha256=values[0][1],blocks=values[0][2],heights=values[0][3])),flush=True)
