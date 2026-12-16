"""Build a paired NetEase development pack with no third-party dependencies."""
import json, zipfile
from symbols import FACES, png, symbol, terrain, pointer, pin_arrow, relief, face_textures
from pathlib import Path
ROOT = Path(__file__).resolve().parent
NAME = 'DioramaCN-0.6.0.zip'


from ui_builder import packed_ui

def build():
    with zipfile.ZipFile(ROOT/NAME,'w',zipfile.ZIP_DEFLATED) as out:
        for file in sorted((ROOT/'behavior_pack/DioramaScripts').glob('*.py')):
            out.write(file,file.relative_to(ROOT))
        for pack, kind, uid, mid in [
            ('behavior_pack','data','21621937-b938-479b-b4e4-633e33cc9871','932ae8f0-7703-43c7-a2f2-d7d912f4cf42'),
            ('resource_pack','resources','a705aaef-8854-46aa-a53f-4aadf62cdcc9','31f5d249-1a48-49ea-b725-f4e78f12d1bd')]:
            header = dict(name='Diorama CN '+kind,description='Oblique Atlas',
                          uuid=uid,version=[0,6,0],min_engine_version=[1,18,0])
            module = dict(type=kind,uuid=mid,version=[0,6,0])
            out.writestr(pack+'/manifest.json',json.dumps(dict(format_version=2,header=header,modules=[module])))
        out.writestr('resource_pack/ui/_ui_defs.json',json.dumps(dict(ui_defs=['ui/diorama_cn.json'])))
        out.writestr('resource_pack/ui/diorama_cn.json',json.dumps(packed_ui(),separators=(',',':')))
        out.writestr('resource_pack/textures/ui/diorama_white.png',png([[(255,255,255,255)]]))
        out.writestr('resource_pack/textures/ui/diorama_terrain.png',terrain())
        out.writestr('resource_pack/textures/ui/diorama_button.png',relief())
        for i in range(8):
            out.writestr('resource_pack/textures/ui/diorama_arrow%d.png'%i,pointer(i))
            out.writestr('resource_pack/textures/ui/diorama_pinarrow%d.png'%i,pin_arrow(i))
        for key in FACES:
            out.writestr('resource_pack/textures/ui/diorama_'+key+'.png',symbol(key))
        for name,data in face_textures().items():
            out.writestr('resource_pack/textures/ui/'+name+'.png',data)
        out.write(ROOT.parent/'LICENSE','LICENSE')


if __name__ == '__main__':
    build()
