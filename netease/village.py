"""Deterministic test world at sea level, built from ordinary block names."""
from math import sin,cos
from test_map import World


class Coast(World):
    def GetBlock(self,p):
        x,y,z=p
        return 'minecraft:'+self.data.get(p,'stone' if y<=58 else 'air'),0
    def GetTopBlockHeight(self,p):
        return self.top.get(p,58)


def coast():
    w=Coast()
    def box(x1,x2,y1,y2,z1,z2,name):
        for x in range(x1,x2+1):
            for z in range(z1,z2+1):
                for y in range(y1,y2+1):
                    w.put(x,y,z,name)
    for x in range(-43,45):
        for z in range(-45,49):
            d=abs(x-2*sin(z*.16)-z*.12)
            bank=5.5+1.3*sin(.21*z)
            if d<bank:
                bed=59+int(3.8*d/bank)
                w.put(x,bed,z,'sand')
                for y in range(bed+1,64):w.put(x,y,z,'water')
            else:
                h=64+min(max(0,int((d-bank)/3)),int(2+sin(.23*x)+cos(z*.28)))
                for y in range(59,h):w.put(x,y,z,'dirt')
                w.put(x,h,z,'sand' if d-bank<1.1 else 'grass_block')
    for x in range(-28,29):
        for z in range(0,4):
            if abs(x)>8:
                w.put(x,max(65,w.top[x,z]),z,'dirt' if (x+z)%4 else 'gravel')
            else:
                h=70-max(0,abs(x)-4)
                w.put(x,h,z,'oak_planks')
                if z in (0,3) and x%3==0:w.put(x,h+1,z,'spruce_log')
                if x in (-5,5):
                    box(x,x,59,h-1,z,z,'stone_bricks')
    for x,z,roof in [(-20,-10,'red_terracotta'),(14,-13,'warped_planks'),(19,10,'bricks'),(-14,14,'spruce_planks')]:
        box(x-4,x+4,62,67,z-3,z+3,'stone_bricks')
        box(x-4,x+4,68,72,z-3,z+3,'birch_planks')
        for dx in (-4,0,4):
            box(x+dx,x+dx,68,72,z+3,z+3,'spruce_log')
        for dx in (-3,2):
            box(x+dx,x+dx+1,69,70,z+3,z+3,'light_blue_concrete')
        for dz in range(-4,5):
            box(x-5,x+5,73,77-abs(dz),z+dz,z+dz,roof)
        box(x+2,x+2,76,78,z+1,z+1,'stone_bricks')
    box(-12,-7,61,78,-6,-1,'stone_bricks')
    for y in (68,74,78):box(-13,-6,y,y,-7,0,'cobblestone')
    for i in range(4):
        box(-13+i,-6-i,79+2*i,80+2*i,-7+i,-i,'blue_concrete')
    box(-10,-10,87,90,-4,-4,'oak_log')
    box(-9,-7,89,90,-4,-4,'red_wool')
    for y in (70,75):
        for x in (-11,-8):
            box(x,x,y,y+1,-1,-1,'black_concrete')
    for x,z in [(-25,12),(-26,-18),(-9,22),(-21,18),(10,19),(12,13),
                (23,18),(26,-17),(26,-5),(-19,9),(-24,7),(8,-5),(19,-7),
                (-16,-19),(5,-20),(-12,-22),(20,-25),(-20,-27),(8,-26)]:
        box(x,x,64,73,z,z,'spruce_log')
        for i in range(6):
            r=(5-i)//2
            box(x-r,x+r,71+i,71+i,z-r,z+r,'spruce_leaves' if z<0 else 'oak_leaves')
    return w


class BirchForest:
    """Synthetic river valley. Irregular foliage over air exercises gaps."""
    def ground(self,x,z):
        river=abs(x-10-8*sin(z*.135)-3*cos(z*.31))
        return min(94+int(3*sin(x*.3)+2*cos(z*.24)),
                   81+int(river+.9*sin(z*.62)+1.8*cos(x*.32)))

    def tree(self,x,z):
        a,b=(x+4)//8,(z+4)//8
        seed=(a*73856093 ^ b*19349663) & 0xffff
        cx,cz=8*a+seed%3-1,8*b+(seed//31)%3-1
        dx,dz=abs(x-cx),abs(z-cz)
        if seed%6==1 or max(dx,dz)>2 or (dx+dz==4 and seed%2):
            return 0,False
        ground=self.ground(cx,cz)
        if ground<91:return 0,False
        return ground+7+seed%5-max(dx,dz)//2-(dx+dz)//3, not (dx or dz)

    def GetTopBlockHeight(self,p):
        x,z=p
        return max(self.tree(x,z)[0],self.ground(x,z),88)

    def GetBlock(self,p):
        x,y,z=p
        base=self.ground(x,z)
        top,trunk=self.tree(x,z)
        name='air'
        if y<=base:
            name=('sand' if base<=89 else 'grass_block') if y==base else 'dirt'
        elif y<=88:
            name='water'
        elif top and y<=top:
            if y>top-3:name='birch_leaves'
            elif trunk:name='birch_log'
        return 'minecraft:'+name,0
