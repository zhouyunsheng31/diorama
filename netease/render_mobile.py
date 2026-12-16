"""Offline UI test renderer. Reads the generated resource pack and live widget writes."""
import io, json, zipfile, os
from functools import lru_cache
from PIL import Image,ImageChops,ImageDraw,ImageFont
from build import build,ROOT,NAME
from test_integration import Integration,NS
from village import coast
S=3
NEAREST=getattr(getattr(Image,'Resampling',Image),'NEAREST',Image.NEAREST)

def render(run,path):
    with zipfile.ZipFile(ROOT/NAME) as z:
        layout=json.loads(z.read('resource_pack/ui/diorama_cn.json'))
        assets={name[14:-4]:Image.open(io.BytesIO(z.read(name))).convert('RGBA')
                for name in z.namelist() if name.endswith('.png')}
    @lru_cache(20)
    def font(px):
        return ImageFont.truetype(os.getenv('MAP_FONT','/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'),px,index=2)
    @lru_cache(1000)
    def texture(asset,uv,uv_size,w,h):
        src=assets[asset]
        if uv_size:
            a,b=uv
            src=src.crop((a,b,a+uv_size[0],b+uv_size[1]))
        return src.resize((w,h),NEAREST)
    def visit(spec,key,canvas,x,y,clip):
        ctrl=run.widgets[key]
        if not ctrl.__dict__.get('visible',spec.get('visible',True)):
            return
        w,h=[round(S*a) for a in getattr(ctrl,'size',spec['size'])]
        if key!='/root':
            dx,dy=getattr(ctrl,'pos',spec.get('offset',(0,0)))
            x+=round(dx*S)
            y+=round(dy*S)
        if spec.get('clips_children'):clip=x,y,x+w,y+h
        if key=='/root/map/detail':
            from verify_stream import capture
            bitmap,_=capture(run.screen,False)
            canvas.alpha_composite(bitmap.resize((w,h),NEAREST),(x,y))
            return
        if x+w<=clip[0] or y+h<=clip[1] or x>=clip[2] or y>=clip[3]:return
        color=tuple(round(c*255) for c in getattr(ctrl,'color',spec.get('color',(1,1,1))))
        if spec['type']=='image':
            alpha=getattr(ctrl,'alpha',spec.get('alpha',1))
            if alpha<=0:return
            asset=getattr(ctrl,'sprite',spec['texture'])
            uv=tuple(getattr(ctrl,'uv',spec.get('uv',(0,0))))
            source=texture(asset,uv,tuple(spec.get('uv_size',())),w,h)
            tinted=ImageChops.multiply(source,Image.new('RGBA',(w,h),color+(round(alpha*255),)))
            a,b=max(x,clip[0]),max(y,clip[1])
            canvas.alpha_composite(tinted,(a,b),(a-x,b-y,min(w,clip[2]-x),min(h,clip[3]-y)))
        if spec['type']=='label':
            text=ctrl.text or spec['text']
            if text:
                dr=ImageDraw.Draw(canvas)
                ft=font(round(9.8*S*spec.get('font_scale_factor',1)))
                a,b,c,d=dr.textbbox((0,0),text,font=ft)
                align=spec.get('text_alignment','center')
                if align=='left':
                    start=(x+2,y+(h-d-b)//2)
                elif align=='right':
                    start=(x+w-c-2,y+(h-d-b)//2)
                else:
                    start=(x+(w-c-a)//2,y+(h-d-b)//2)
                dr.text((start[0]+1,start[1]+2),text,font=ft,fill='#081722')
                dr.text(start,text,font=ft,fill=color)
        stack=[]
        for row in spec.get('controls',[]):
            for title,sub in row.items():
                if title in ('hover','pressed'):continue
                k,_,base=title.partition('@')
                if base: sub=dict(layout[base.split('.')[-1]],**sub)
                child=run.widgets.get(key+'/'+k)
                stack.append((getattr(child,'layer',sub.get('layer',0)),k,sub))
        for _,k,sub in sorted(stack,key=lambda e:e[0]):
            visit(sub,key+'/'+k,canvas,x,y,clip)
    root=layout['WorldMap' if run.screen.big else 'MapHUD']['controls'][0]['root']
    w,h=(v*S for v in root['size'])
    img=Image.new('RGBA',(w,h),(12,24,31,0))
    visit(root,'/root',img,0,0,(0,0,w,h))
    img.save(path)

if __name__=='__main__':
    from verify_stream import finish
    build()
    game=Integration()
    game.setUp()
    game.sys.blocks=coast()
    game.sys.clock=NS(GetTime=lambda:4000)
    game.sys.versions=('3.10','1.21.130.0')
    game.sys.biome=NS(GetBiomeName=lambda p:'minecraft:plains')
    game.factory.CreatePos=lambda eid:NS(GetFootPos=lambda:(0,68,0) if eid=='me' else (12,65,5))
    game.factory.CreateRot=lambda eid:NS(GetRot=lambda:(0,135))
    for name in ('MapHUD','WorldMap'):
        h=game.open(name)
        finish(h)
        h.overlay('me',(0,68,0),1)
        render(game,ROOT/('v06-'+name+'.png'))
        if h.big:
            game.click('layertab')
            h.overlay('me',(0,68,0),1)
            render(game,ROOT/'v06-layers.png')
    from village import BirchForest
    game.setUp()
    game.sys.blocks=BirchForest()
    game.sys.clock=NS(GetTime=lambda:4000)
    game.sys.biome=NS(GetBiomeName=lambda p:'minecraft:birch_forest')
    game.factory.CreatePos=lambda eid:NS(GetFootPos=lambda:(0,92,-16) if eid=='me' else (12,90,-14))
    game.factory.CreateRot=lambda eid:NS(GetRot=lambda:(0,180))
    h=game.open('WorldMap')
    finish(h)
    h.overlay('me',(0,92,-16),1)
    render(game,ROOT/'v06-birch.png')
    import fog_preview
    fog_preview.render(ROOT/'v06-fog.png')
