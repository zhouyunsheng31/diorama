"""Build the NetEase upload ZIP using the repository's platform checks."""
import sys
import tempfile
from zipfile import ZipFile
from build import ROOT, NAME, build

sys.path.insert(0, str(ROOT.parent / 'china-modsdk' / 'tools'))
import package_upload as platform_pack


def review():
    build()
    with tempfile.TemporaryDirectory() as tmp, ZipFile(ROOT / NAME) as src:
        src.extractall(tmp)
        from pathlib import Path
        base = Path(tmp)
        for kind, pack in [('behavior', 'behavior_pack'), ('resource', 'resource_pack')]:
            parent = base / (pack + 's')
            parent.mkdir()
            (base / pack).rename(parent / ('diorama_' + pack))
        platform_pack.MOD_ROOT = str(base / 'behavior_packs')
        platform_pack.RES_ROOT = str(base / 'resource_packs')
        entities = base / 'behavior_packs/diorama_behavior_pack/entities'
        entities.mkdir()
        (entities / 'LICENSE.txt').write_bytes(src.read('LICENSE'))
        report = platform_pack.Report()
        path = platform_pack.build(tmp, report)
        if not path:
            raise ValueError(report.errors)
        target = ROOT / NAME.replace('.zip', '-upload.zip')
        with ZipFile(path) as z:
            assert z.testzip() is None
            assert {n.split('/')[0] for n in z.namelist()} == {
                'behavior_pack_diorama', 'resource_pack_diorama'}
            for n in src.namelist():
                dest = ('behavior_pack_diorama/entities/LICENSE.txt' if n == 'LICENSE'
                        else n.replace('/', '_diorama/', 1))
                assert z.read(dest) == src.read(n)
        target.write_bytes(Path(path).read_bytes())
        print(target)


if __name__ == '__main__':
    review()
