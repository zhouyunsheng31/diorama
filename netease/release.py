"""Package and compare the clean-room rebuild with the installable pair."""
import pathlib, subprocess, sys, tempfile, zipfile
from build import ROOT, NAME

def tests(root):
    return subprocess.run([sys.executable,'-m','unittest','-v'],cwd=root,check=True,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT).stdout

if __name__=='__main__':
    (ROOT/'TESTS.txt').write_bytes(tests(ROOT))
    src=ROOT.parent/'DioramaCN-source-0.6.0.zip'
    files=list(ROOT.glob('*.py'))+list((ROOT/'behavior_pack/DioramaScripts').glob('*.py'))
    files+=list(ROOT.glob('CN02base*.png'))+list(ROOT.glob('CN03*.png'))+[ROOT/'metrics.json',ROOT/'README.md',ROOT/'TESTS.txt']
    files+=list((ROOT/'oracle').glob('*.py'))+list((ROOT/'oracle').glob('*.java'))
    files+=[ROOT/'faces.json',ROOT/'parity.json',ROOT/'live_metrics.json']+list(ROOT.glob('v05-*.png'))
    files+=[ROOT/'stream_metrics.json']+list(ROOT.glob('v06-*.png'))
    files+=[ROOT.parent/'china-modsdk/tools/package_upload.py']
    files+=[p for p in ROOT.glob('v04-*.png') if 'sample' not in p.name]
    base=ROOT.parent/'src/main/java/dev/diorama'
    files+=[base/(k+'.java') for k in ('Projection','MapStyle','bake/TileBaker','bake/TileKey','bake/TileImage','bake/Mipmaps')]
    with zipfile.ZipFile(src,'w',zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT.parent/'LICENSE','LICENSE')
        for p in files:
            z.write(p,p.relative_to(ROOT.parent))
    with tempfile.TemporaryDirectory() as d:
        with zipfile.ZipFile(src) as z:
            assert not z.testzip()
            z.extractall(d)
        path=pathlib.Path(d)/'netease'
        print(tests(path).decode()[-300:])
        with zipfile.ZipFile(path/NAME) as a,zipfile.ZipFile(ROOT/NAME) as b:
            assert a.namelist()==b.namelist()
            assert all(a.read(f)==b.read(f) for f in b.namelist())
            print('verified',len(a.namelist()))
