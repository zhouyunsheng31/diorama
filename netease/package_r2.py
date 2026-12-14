"""Build the 0.6.0 dual-map R2 side-by-side test ZIP from the published ZIP."""
import argparse
import json
from pathlib import Path
from uuid import UUID,uuid5
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
PYROOT=HERE/'behavior_pack'/'DioramaScripts'
RUNTIME='behavior_pack_diorama/DioramaScripts/'
MANIFESTS=('behavior_pack_diorama/manifest.json','resource_pack_diorama/manifest.json')
NAMESPACE=UUID('b56896ca-2fac-44ad-a784-94dc51d72e22')


def package(baseline,output):
    changed=set()
    with ZipFile(baseline) as source,ZipFile(output,'w') as target:
        names=source.namelist()
        assert all(n in names for n in MANIFESTS)
        assert {n[len(RUNTIME):] for n in names if n.startswith(RUNTIME) and n.endswith('.py')} == {
            p.name for p in PYROOT.glob('*.py')}
        for entry in source.infolist():
            n=entry.filename
            orig=data=source.read(entry)
            if n.startswith(RUNTIME) and n.endswith('.py'):
                data=(PYROOT/n[len(RUNTIME):]).read_bytes()
            elif n in MANIFESTS:
                m=json.loads(data)
                assert m['header']['version']==[0,6,0]
                m['header']['name']+=' (0.6.0 R2 Perf Test)'
                for part in [m['header']]+m['modules']:
                    part['uuid']=str(uuid5(NAMESPACE,part['uuid']))
                data=json.dumps(m,separators=(',',':')).encode()
            if orig!=data:
                changed.add(n)
            target.writestr(entry,data)
    with ZipFile(baseline) as a,ZipFile(output) as b:
        assert b.testzip() is None and a.namelist()==b.namelist()
        assert changed=={n for n in a.namelist() if a.read(n)!=b.read(n)}
        assert changed.issuperset(MANIFESTS) and 'behavior_pack_diorama/DioramaScripts/stream.py' in changed
        for n in MANIFESTS:
            orig,now=(json.loads(z.read(n)) for z in (a,b))
            assert all(x['uuid']!=y['uuid'] for x,y in zip(
                [orig['header']]+orig['modules'],[now['header']]+now['modules']))
        print('Verified:', ', '.join(sorted(changed)))


if __name__=='__main__':
    cmd=argparse.ArgumentParser(description=__doc__)
    cmd.add_argument('base',type=Path)
    cmd.add_argument('output',type=Path)
    a=cmd.parse_args()
    if a.base.resolve()==a.output.resolve():
        cmd.error('Cannot overwrite the published reference ZIP')
    package(a.base,a.output)
