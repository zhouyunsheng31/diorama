"""Optional build-time face averages from a local Java resource pack or client JAR."""
from pathlib import Path
import io,sys,zipfile,re
from PIL import Image


def avg(im):
    im=im.convert('RGBA')
    weight=0
    values=[0.,0.,0.]
    for y in range(min(im.height,im.width)):
        for x in range(im.width):
            rgba=im.getpixel((x,y))
            if rgba[3]<26:
                continue
            weight+=rgba[3]
            for i in range(3):
                c=rgba[i]/255
                values[i]+=rgba[3]*(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4)
    def encode(v):
        return int(.5+255*(12.92*v if v<=.0031308 else 1.055*v**(1/2.4)-.055))
    return tuple(encode(v/weight) for v in values) if weight else None


def extract(filename):
    with zipfile.ZipFile(filename) as z:
        data={}
        for entry in z.infolist():
            m=re.fullmatch('assets/minecraft/textures/block/([a-z0-9_]+)\\.png',entry.filename)
            if not m or entry.file_size>16777216:continue
            with Image.open(io.BytesIO(z.read(entry))) as image:
                if max(image.size)>4096:continue
                color=avg(image)
                if color:data[m[1]]=color
        return data


if __name__=='__main__':
    colors=extract(sys.argv[1])
    if not colors:raise SystemExit('No Java block textures found')
    (Path(__file__).parent/'behavior_pack/DioramaScripts/face_table.py').write_text(
        '# Generated face averages, no images.\nFACES = '+repr(dict(sorted(colors.items())))+'\n')
    print(len(colors),'face averages')
