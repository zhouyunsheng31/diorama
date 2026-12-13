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
    from math import pi,sin,cos
    # Index zero points south, positive yaw turns west.
    a=index*pi/4
    rows=[]
    for j in range(16):
        row=[]
        for i in range(16):
            x,y=i-7.5,j-7.5
            u=x*cos(a)+y*sin(a)
            v=-x*sin(a)+y*cos(a)
            def inside(m):
                return (abs(u)<(5.75-v)*.43+m and v>-2-abs(u)*.52-m and v<6+m)
            if inside(0):
                rgba=(255,249,202,255) if u<0 else (255,180,58,255)
            elif inside(1.2):rgba=(27,30,42,255)
            else:rgba=(0,0,0,0)
            row.append(rgba)
        rows.append(row)
    return png(rows)


def relief():
    def tone(x,y):
        if y==19 or x==47:return 118
        if y==18:return 145
        if y==0 or x==0:return 255
        return 204
    return png([[(tone(x,y),)*3+(255,) for x in range(48)] for y in range(20)])
