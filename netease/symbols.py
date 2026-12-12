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
