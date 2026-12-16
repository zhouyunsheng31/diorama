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


def pin_arrow(index):
    """16x16 waypoint edge pointer for eight screen angles (0 points right)."""
    from math import pi,sin,cos,radians
    angle=index*pi/4
    dx,dy=cos(angle),sin(angle)
    px,py=-dy,dx
    def inside(x,y,tip,back,wide):
        ax,ay=dx*tip,dy*tip
        bx,by=-dx*back+px*wide,-dy*back+py*wide
        cx,cy=-dx*back-px*wide,-dy*back-py*wide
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
            acc=[0,0,0]; cov=0; outline=0
            for sy in range(ss):
                for sx in range(ss):
                    x=(i+(sx+.5)/ss)-7.5
                    y=(j+(sy+.5)/ss)-7.5
                    if inside(x,y,6.3,2.9,4.1):
                        cov+=1
                        if inside(x,y,5.0,2.0,2.8):
                            acc[0]+=255;acc[1]+=255;acc[2]+=255
                        else:
                            outline+=1
                    else:
                        pass
            if cov:
                if outline and outline==cov:
                    row.append((16,20,24,235))
                else:
                    o=outline
                    w=cov-o
                    r=(16*o+255*w)//cov
                    g=(20*o+255*w)//cov
                    b=(24*o+255*w)//cov
                    row.append((r,g,b,int(255*cov/(ss*ss))))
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
_DARK = (16,20,24,255)
FRAME_DARK = (16,20,24)


def _load_faces():
    """8x8 mob faces cut from Minecraft 26.3 entity textures by MobFaces' rectangles."""
    import base64, json, os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'faces.json')) as f:
        data = json.load(f)['faces']
    out = {}
    for key, spec in data.items():
        out[key] = (spec['kind'], base64.b64decode(spec['rgba']))
    return out


FACES_DATA = _load_faces()


def face_png(kind, pixels):
    """10x10 tile: 1px kind frame plus the 8x8 face (dark frame for the player)."""
    frame = FRAME_DARK if kind == 'player' else KIND_COLORS[kind]
    img = [[_DARK for _ in range(10)] for _ in range(10)]
    for x in range(10):
        img[0][x] = img[9][x] = frame + (255,)
        img[x][0] = img[x][9] = frame + (255,)
    for y in range(8):
        for x in range(8):
            i = (y*8 + x)*4
            img[y+1][x+1] = tuple(pixels[i:i+4])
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
                row.append((16,20,24,235,))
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
    for key,(kind,pixels) in FACES_DATA.items():
        out['diorama_face_'+key]=face_png(kind,pixels)
    for kind in KIND_COLORS:
        out['diorama_dot_'+kind]=dot_png(kind)
    out['diorama_disc']=disc_png()
    return out
