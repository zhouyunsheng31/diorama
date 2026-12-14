"""Build a side-by-side phone test package from the frozen 0.6.0 upload ZIP."""
import argparse
import json
from pathlib import Path
from uuid import UUID, uuid5
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parent
RUNTIME='behavior_pack_diorama/DioramaScripts/stream.py'
MANIFESTS=('behavior_pack_diorama/manifest.json','resource_pack_diorama/manifest.json')
NAMESPACE=UUID('04c2ecdb-8ac4-448e-af58-89d212c0726a')


def package(baseline,output):
    with ZipFile(baseline) as source, ZipFile(output,'w') as target:
        names=source.namelist()
        assert RUNTIME in names and all(p in names for p in MANIFESTS)
        for entry in source.infolist():
            data=source.read(entry)
            if entry.filename==RUNTIME:
                data=(ROOT/'behavior_pack/DioramaScripts/stream.py').read_bytes()
            elif entry.filename in MANIFESTS:
                manifest=json.loads(data)
                header=manifest['header']
                assert header['version']==[0,6,0]
                header['name']+=' (0.6.0 Perf Test)'
                for part in [header]+manifest['modules']:
                    part['uuid']=str(uuid5(NAMESPACE,part['uuid']))
                data=json.dumps(manifest,separators=(',',':')).encode('utf8')
            target.writestr(entry,data)
    with ZipFile(baseline) as a,ZipFile(output) as b:
        assert b.testzip() is None
        assert a.namelist()==b.namelist()
        assert {n for n in a.namelist() if a.read(n)!=b.read(n)}==set(MANIFESTS+(RUNTIME,))
        for n in MANIFESTS:
            before,after=(json.loads(z.read(n)) for z in (a,b))
            assert all(x['uuid']!=y['uuid'] for x,y in zip(
                [before['header']]+before['modules'],[after['header']]+after['modules']))
        print('Verified all unchanged entries, separate test-pack IDs, and CRCs.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline',type=Path)
    parser.add_argument('output',type=Path)
    options=parser.parse_args()
    if options.baseline.resolve()==options.output.resolve():
        parser.error('Refusing to overwrite the original package')
    package(options.baseline,options.output)
