"""Small original radar pictograms encoded as monochrome or RGB PNGs."""
import struct
import zlib

FACES = {
    'passive': ['........','.o....o.','.oooooo.','.o.oo.o.','.oooooo.','..o..o..','..oooo..','........'],
    'neutral': ['...oo...','..oooo..','.oooooo.','.o.oo.o.','.oooooo.','..o..o..','...oo...','........'],
    'hostile': ['o......o','oo....oo','oooooooo','o..oo..o','oo.oo.oo','oooooooo','.o.oo.o.','.oooooo.'],
    'player':  ['..oooo..','.oooooo.','.o.oo.o.','.oooooo.','..oooo..','...oo...','.oooooo.','oooooooo']
}
COLORS = {'passive':(107,238,145),'hostile':(255,89,79),'neutral':(255,208,84),'player':(85,202,255)}


def png(rows):
    def chunk(tag, data):
        return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
    buf = b''.join(b'\0'+bytes(v for pixel in row for v in pixel) for row in rows)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',len(rows[0]),len(rows),8,6,0,0,0))
            +chunk(b'IDAT',zlib.compress(buf))+chunk(b'IEND',b''))


def symbol(key):
    return png([[COLORS[key]+(255,) if v=='o' else (14,23,29,235) for v in row] for row in FACES[key]])


def terrain():
    # Neutral luminance masks, four texels across one projected terrain cell.
    # Colour comes from the actual world sample. Keep texel steps subtle.
    masks = [
        ('9999','9999','9999','9999'), ('8998','9789','8978','7887'),
        ('8999','9989','9999','9899'), ('8998','8888','9988','8889'),
        ('9998','8988','8899','8888'), ('9999','8888','9999','8888'),
        ('6777','7777','7787','6666'), ('7999','9899','9989','9997'),
        ('9999','9999','9999','7777'), ('6999','6999','6999','6999'),
        ('9995','9995','9995','9995'), ('9999','9999','8888','5555'),
        ('8888','8889','8888','8888'), ('7787','7876','6767','6666'),
        ('9989','7878','7787','6666'), ('9899','9979','7998','9989')]
    def pixel(x,y):
        index,rotation=(y//4*4+x//4)%16,y//16
        i,j=x%4,y%4
        if index in (3,12):
            i,j=(i+rotation)%4,(j+rotation//2)%4
        else:
            for _ in range(rotation):i,j=3-j,i
        if y>=64:
            mask=y//4*4+x//4-64
            ink=(x%4==0 and mask&1) or (x%4==3 and mask&2) or (y%4==0 and mask&4) or (y%4==3 and mask&8)
            return ((158 if ink else 255),)*3+(255,)
        v=int(masks[index][j][i])
        return (255-(9-v)*(14 if index in (2,3,4,5,12) else 23),)*3+(255,)
    return png([[pixel(x,y) for x in range(16)] for y in range(128)])


def pointer(index):
    # Original Diorama player marker: white arrow with blue inner arrow and dark
    # outline, projected with the tilted camera (yaw 0 points south).
    from math import pi,sin,cos,radians
    sinpitch=sin(radians(50))
    yaw=index*pi/4
    dx=-sin(yaw)
    dy=cos(yaw)*sinpitch
    length=(dx*dx+dy*dy)**.5
    dx/=length
    dy/=length
    px,py=-dy,dx
    layers=[(3.8*.55,(63,169,245,255)),(3.8,(255,255,255,255)),(4.6,(16,20,24,224))]
    def triangle(x,y,ax,ay,bx,by,cx,cy):
        d1=(x-bx)*(ay-by)-(ax-bx)*(y-by)
        d2=(x-cx)*(by-cy)-(bx-cx)*(y-cy)
        d3=(x-ax)*(cy-ay)-(cx-ax)*(y-ay)
        neg=(d1<0) or (d2<0) or (d3<0)
        pos=(d1>0) or (d2>0) or (d3>0)
        return not (neg and pos)
    rows=[]
    ss=3
    for j in range(16):
        row=[]
        for i in range(16):
            acc=[0,0,0]; cov=0
            for sy in range(ss):
                for sx in range(ss):
                    x=(i+(sx+.5)/ss)-7.5
                    y=(j+(sy+.5)/ss)-7.5
                    chosen=None
                    for size,color in layers:
                        # Original Markers.arrow polygon: tip, right wing, notch, left wing.
                        tipx,tipy=dx*size,dy*size
                        rx,ry=-dx*size*.75+px*size*.7,-dy*size*.75+py*size*.7
                        lx,ly=-dx*size*.75-px*size*.7,-dy*size*.75-py*size*.7
                        nx,ny=-dx*size*.35,-dy*size*.35
                        if triangle(x,y,tipx,tipy,rx,ry,nx,ny) or triangle(x,y,tipx,tipy,lx,ly,nx,ny):
                            chosen=color;break
                    if chosen:
                        acc[0]+=chosen[0];acc[1]+=chosen[1];acc[2]+=chosen[2];cov+=1
            if cov:
                row.append((acc[0]//cov,acc[1]//cov,acc[2]//cov,int(255*cov/(ss*ss))))
            else:
                row.append((0,0,0,0))
        rows.append(row)
    return png(rows)


def relief():
    def tone(x,y):
        if y==19 or x==47:return 118
        if y==18:return 145
        if y==0 or x==0:return 255
        return 204
    return png([[(tone(x,y),)*3+(255,) for x in range(48)] for y in range(20)])


# Original Diorama radar kind colours (ARGB -> RGB), used for frames, dots and labels.
KIND_COLORS = {'passive':(98,217,107),'neutral':(242,193,78),'hostile':(239,75,75),'player':(255,255,255)}

# 6x6 faces placed in a 10x10 tile: 1px kind-coloured frame, 1px dark mat, 6x6 face.
# Keys follow the original MobFaces list; unknown mobs use the coloured dot fallback.
_DARK = (16,20,24,255)
_MOB_SPECS = {
    'zombie': ('hostile', {'b':(88,132,70),'e':(22,34,28),'m':(32,48,34)},
        ('bbbbbb','bbbbbb','beb b e b'.replace(' ',''),'bbbbbb','bmmmmb','bbbbbb')),
    'skeleton': ('hostile', {'b':(208,208,204),'e':(34,34,34),'m':(62,62,60)},
        ('bbbbbb','bbbbbb','beebee','bbbbbb','bmbbmb','bbbbbb')),
    'creeper': ('hostile', {'b':(84,161,68),'p':(18,26,20)},
        ('bbbbbb','bbbbbb','ppbbpp','bppppb','bbppbb','bbbbbb')),
    'spider': ('hostile', {'b':(52,42,38),'e':(224,42,42),'m':(20,16,16)},
        ('bbbbbb','bbbbbb','bebebe','bbbbbb','bmbmbm','bbbbbb')),
    'cave_spider': ('hostile', {'b':(34,60,70),'e':(224,42,42),'m':(16,20,24)},
        ('bbbbbb','bbbbbb','bebebe','bbbbbb','bmbmbm','bbbbbb')),
    'enderman': ('neutral', {'b':(22,22,30),'e':(186,132,240),'m':(40,30,56)},
        ('bbbbbb','bbbbbb','bebbb e'.replace(' ',''),'bbbbbb','bbbbbb','bbbbbb')),
    'witch': ('hostile', {'b':(186,198,160),'e':(30,30,34),'p':(88,42,142),'m':(48,32,60)},
        ('pppppp','pbbbbp','bebebm','bbbbbb','bmmmmb','bbbbbb')),
    'blaze': ('hostile', {'b':(210,152,46),'e':(255,224,92),'m':(112,70,22)},
        ('bbbbbb','bebebe','bbbbbb','bmmmmb','bbbbbb','bbbbbb')),
    'piglin': ('neutral', {'b':(236,166,156),'e':(28,24,24),'n':(196,116,108),'m':(78,44,42)},
        ('bbbbbb','bbbbbb','bebbe b'.replace(' ',''),'bbnnbb','bbnnbb','bbbbbb')),
    'villager': ('passive', {'b':(188,148,112),'e':(232,232,232),'p':(54,42,32),'n':(162,114,82)},
        ('bbbbbb','bppppb','bebbeb','bbnnbb','bbnnbb','bbbbbb')),
    'illager': ('hostile', {'b':(186,154,128),'e':(44,44,44),'p':(72,50,38),'n':(148,104,78)},
        ('pppppp','bpp ppb'.replace(' ',''),'bebbeb','bbnnbb','bbnnbb','bbbbbb')),
    'ravager': ('hostile', {'b':(104,88,80),'e':(214,54,44),'n':(70,58,54),'m':(32,28,26)},
        ('bbbbbb','bbbbbb','bebebe','bbbbbb','bnnnnb','bmmmmb')),
    'iron_golem': ('neutral', {'b':(198,198,192),'e':(210,58,44),'n':(150,150,146),'m':(96,98,96)},
        ('bbbbbb','bebbbe','bbbbbb','bbnnbb','bbnnbb','bbbbbb')),
    'cow': ('passive', {'b':(112,76,52),'w':(232,226,214),'e':(24,24,24),'n':(214,160,150),'m':(70,44,40)},
        ('wbwwwb','bbbbbb','bebebw','bbnnbb','bbnnbb','bbbbbb')),
    'pig': ('passive', {'b':(238,172,172),'e':(30,26,26),'n':(214,132,138),'m':(156,88,96)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbnnbb','bbbbbb')),
    'sheep': ('passive', {'b':(236,232,224),'e':(28,28,28),'n':(198,164,150),'m':(134,110,100)},
        ('bbbbbb','bbbbbb','bebebe','bbbbbb','bbnnbb','bbbbbb')),
    'chicken': ('passive', {'b':(240,240,236),'e':(24,24,24),'n':(244,194,58),'r':(206,62,54),'m':(60,50,38)},
        ('bbbbbb','bbbbbb','bebebe','bbnnbb','bbrrbb','bbbbbb')),
    'wolf': ('neutral', {'b':(158,158,158),'e':(26,26,26),'n':(40,40,42),'m':(80,80,80)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bmmmmb','bbbbbb')),
    'cat': ('passive', {'b':(224,154,82),'w':(242,234,220),'e':(48,120,58),'n':(226,128,138),'m':(96,62,40)},
        ('bbbbbb','bbbbbb','beebbe','bbnnbb','bwbbwb','bbbbbb')),
    'fox': ('passive', {'b':(228,132,56),'w':(244,238,228),'e':(28,24,22),'n':(36,30,28),'m':(88,50,32)},
        ('bbbbbb','bbbbbb','bebbbe','bwnnwb','bbmmbb','bbbbbb')),
    'rabbit': ('passive', {'b':(226,218,204),'e':(196,58,58),'n':(228,168,170),'m':(126,106,94)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbmmbb','bbbbbb')),
    'polar_bear': ('passive', {'b':(238,240,238),'e':(26,26,28),'n':(40,38,38),'m':(92,90,90)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbmmbb','bbbbbb')),
    'panda': ('passive', {'b':(244,244,240),'k':(28,28,30),'e':(244,244,240),'n':(42,40,42)},
        ('bbbbbb','bbbbbb','kekkek','bbnnbb','bbbbbb','bbbbbb')),
    'bee': ('passive', {'b':(242,200,52),'k':(32,28,22),'e':(30,28,24),'m':(90,66,26)},
        ('bbbbbb','bkkbkk','bebbbe','bbbbbb','bkkkkb','bbbbbb')),
    'horse': ('passive', {'b':(132,94,66),'e':(26,22,20),'n':(94,66,48),'m':(54,38,28)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbnnbb','bbbbbb')),
    'llama': ('passive', {'b':(214,194,166),'e':(30,26,24),'n':(174,148,120),'m':(104,84,66)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbnnbb','bbbbbb')),
    'goat': ('neutral', {'b':(224,220,206),'e':(32,30,28),'n':(164,150,132),'h':(96,88,76)},
        ('hbbbbh','bbbbbb','bebbbe','bbnnbb','bbbbbb','bbbbbb')),
    'turtle': ('passive', {'b':(92,156,86),'e':(24,32,22),'n':(124,172,100),'m':(54,88,50)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbmmbb','bbbbbb')),
    'squid': ('passive', {'b':(84,106,178),'e':(24,26,40),'t':(122,150,220),'m':(42,52,96)},
        ('bbbbbb','bbbbbb','bebbbe','bbttbb','btbbtb','bbbbbb')),
    'axolotl': ('passive', {'b':(236,160,186),'e':(30,26,32),'p':(206,104,142),'m':(132,72,92)},
        ('pbbbbp','bbbbbb','bebbbe','bbppbb','bbmmbb','bbbbbb')),
    'frog': ('passive', {'b':(116,164,68),'e':(26,30,22),'n':(156,188,90),'m':(62,88,40)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbbbbb','bbbbbb')),
    'camel': ('passive', {'b':(220,184,128),'e':(28,24,20),'n':(182,146,100),'m':(110,84,58)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbnnbb','bbbbbb')),
    'sniffer': ('passive', {'b':(170,116,90),'e':(30,24,22),'n':(124,78,62),'g':(100,138,80),'m':(62,42,36)},
        ('gbbbbg','bbbbbb','bebbbe','bbnnbb','bmmmmb','bbbbbb')),
    'allay': ('passive', {'b':(112,176,232),'e':(28,34,58),'n':(176,216,248),'m':(54,86,134)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbbbbb','bbbbbb')),
    'bat': ('passive', {'b':(112,82,68),'e':(30,24,22),'m':(56,40,36)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bmmmmb','bbbbbb')),
    'parrot': ('passive', {'b':(214,58,54),'e':(28,26,24),'n':(238,196,66),'g':(72,160,80),'m':(92,40,32)},
        ('gbbbbg','bbbbbb','bebbbe','bbnnbb','bbmmbb','bbbbbb')),
    'dolphin': ('passive', {'b':(126,154,190),'e':(24,26,32),'n':(158,184,208),'m':(70,92,120)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbbbbb','bbbbbb')),
    'fish': ('passive', {'b':(124,160,192),'e':(26,28,30),'n':(168,194,216),'m':(70,94,118)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bbnnbb','bbbbbb')),
    'strider': ('passive', {'b':(158,62,86),'e':(28,18,24),'n':(190,96,112),'m':(92,34,48)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbbbbb','bbbbbb')),
    'hoglin': ('hostile', {'b':(166,104,96),'e':(28,22,22),'n':(214,146,142),'m':(74,42,40),'t':(232,222,208)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','btmmtb','bbbbbb')),
    'slime': ('passive', {'b':(112,196,98),'e':(38,76,38),'m':(36,72,36)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bmmmmb','bbbbbb')),
    'magma_cube': ('hostile', {'b':(84,36,28),'e':(255,142,42),'m':(28,14,12)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bmmmmb','bbbbbb')),
    'ghast': ('hostile', {'b':(236,236,232),'e':(224,54,64),'m':(102,102,102)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bmmmmb','bbbbbb')),
    'guardian': ('hostile', {'b':(98,160,158),'e':(232,86,64),'n':(64,118,120),'m':(40,76,82)},
        ('bbbbbb','bbbbbb','beneeb','bbbbbb','bbmmbb','bbbbbb')),
    'shulker': ('hostile', {'b':(134,88,150),'e':(232,224,232),'m':(72,44,86)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bmmmmb','bbbbbb')),
    'silverfish': ('hostile', {'b':(164,168,170),'e':(26,26,28),'m':(84,86,88)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bbmmbb','bbbbbb')),
    'phantom': ('hostile', {'b':(62,88,124),'e':(126,224,248),'m':(34,48,72)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bbmmbb','bbbbbb')),
    'warden': ('hostile', {'b':(38,64,72),'e':(112,234,224),'n':(68,102,110),'m':(20,34,42)},
        ('bbbbbb','bbbbbb','bebbbe','bbnnbb','bbbbbb','bbbbbb')),
    'wither': ('hostile', {'b':(42,42,46),'e':(230,230,236),'m':(16,16,18)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bmmmmb','bbbbbb')),
    'ender_dragon': ('hostile', {'b':(28,24,40),'e':(190,116,236),'m':(60,44,78)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bmmmmb','bbbbbb')),
    'breeze': ('hostile', {'b':(124,152,206),'e':(176,224,255),'m':(60,80,120)},
        ('bbbbbb','bbbbbb','bebbbe','bbbbbb','bbmmbb','bbbbbb')),
}

# Aliases: entity name -> face key
MOB_ALIASES = {
    'husk':'zombie','drowned':'zombie','zombie_villager':'zombie',
    'stray':'skeleton','wither_skeleton':'skeleton','bogged':'skeleton',
    'piglin_brute':'piglin','zombified_piglin':'piglin',
    'wandering_trader':'villager','vindicator':'illager','evoker':'illager','pillager':'illager',
    'mooshroom':'cow','cave_spider':'cave_spider',
    'glow_squid':'squid','elder_guardian':'guardian',
    'zoglin':'hoglin','mule':'horse','donkey':'horse',
    'tropical_fish':'fish','cod':'fish','salmon':'fish','pufferfish':'fish',
    'vex':'allay','endermite':'silverfish',
}


def mob_face_png(kind, palette, rows):
    frame=KIND_COLORS[kind]
    img=[[(0,0,0,0) for _ in range(10)] for _ in range(10)]
    for y in range(10):
        for x in range(10):
            if x==0 or y==0 or x==9 or y==9:
                img[y][x]=frame+(255,)
            else:
                img[y][x]=_DARK
    for j,row in enumerate(rows):
        for i,ch in enumerate(row):
            if ch=='.':
                continue
            rgb=palette.get(ch)
            if rgb is None:
                raise ValueError('unknown face colour %r in %s'%(ch,rows))
            img[2+j][2+i]=rgb+(255,)
    return png(img)


def player_face_png():
    # Default player face: brown hair, skin, eyes, mouth, dark square frame.
    skin=(198,152,118); hair=(86,62,42); eye=(42,42,58); mouth=(134,84,70); white=(236,236,236)
    rows=('hhhhhh','hhhhhh','hsshsh','sessse','ssssss','smmmmb'.replace('b','s'))
    img=[[(0,0,0,0) for _ in range(10)] for _ in range(10)]
    for y in range(10):
        for x in range(10):
            if x==0 or y==0 or x==9 or y==9:
                img[y][x]=(16,20,24,235)
            else:
                img[y][x]=(16,20,24,255)
    pal={'h':hair,'s':skin,'e':eye,'m':mouth,'w':white}
    for j,row in enumerate(rows):
        for i,ch in enumerate(row):
            img[2+j][2+i]=pal[ch]+(255,)
    return png(img)


def dot_png(kind):
    import math
    col=KIND_COLORS[kind]
    rows=[]
    for y in range(10):
        row=[]
        for x in range(10):
            d=math.hypot(x-4.5,y-4.5)
            if d<=3.2:
                row.append(col+(255,))
            elif d<=4.35:
                row.append((16,20,24,235))
            else:
                row.append((0,0,0,0))
        rows.append(row)
    return png(rows)


def disc_png():
    import math
    rows=[]
    for y in range(10):
        row=[]
        for x in range(10):
            d=math.hypot(x-4.5,y-4.5)
            if d<=3.3:
                row.append((255,255,255,255))
            elif d<=4.5:
                row.append((16,20,24,240))
            else:
                row.append((0,0,0,0))
        rows.append(row)
    return png(rows)


def face_textures():
    out={}
    for key,(kind,palette,rows) in _MOB_SPECS.items():
        out['diorama_face_'+key]=mob_face_png(kind,palette,rows)
    out['diorama_face_player']=player_face_png()
    for kind in KIND_COLORS:
        out['diorama_dot_'+kind]=dot_png(kind)
    out['diorama_disc']=disc_png()
    return out
