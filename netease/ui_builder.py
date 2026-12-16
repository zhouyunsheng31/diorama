"""Mobile UI. All offsets and sizes are logical Bedrock UI units."""
import os
import sys
_PACK = os.path.join(os.path.dirname(os.path.abspath(__file__)),'behavior_pack')
if _PACK not in sys.path:
    sys.path.insert(0,_PACK)
from DioramaScripts.atlas import PALETTE
from DioramaScripts.layout import Layout, TOP_BAR, BOTTOM_BAR

TEX = 'textures/ui/diorama_white' 
INK = [.047,.092,.13]
PANEL = [.076,.15,.19]
TEAL = [.09,.54,.52]
GOLD = [1,.795,.38]
PALE = [.76,.88,.88]
BAR = [0,0,0]
BUTTONS = [('close','返回'),('home','居中'),('plus','+'),('minus','-'),
           ('west','西'),('east','东'),('north','北'),('south','南'),
           ('mode','自动'),('quality','纹理'),('lite','轻量模式'),('up','层+'),('down','层-'),
           ('pin','新建'),('next','下一个'),('delete','删除'),('copy','复制'),
           ('grid','区块'),('night','昼夜'),('radar','雷达'),('pins','路标'),
           ('fog','雾效'),('shade','光影'),('danger','暗区'),('hud','小图'),
           ('slime','史莱姆'),('mark','导航'),('paste','粘贴'),('tp','传送指令'),
           ('share','分享码'),('hd','原画'),('radarPlayers','玩家'),('radarHostile','敌对'),
           ('radarNeutral','中立'),('radarPassive','被动'),('radarRange','高度'),
           ('hide','隐藏'),('tools','工具'),('rename','保存名称'),
           ('viewtab','地图'),('pintab','路标'),('layertab','图层')] + [('color%d'%i,'') for i in range(16)]


def node(kind,size,pos=(0,0),**kw):
    if kind=='image':
        # A square white texture would otherwise only fill the SHORT side.
        kw.update(keep_ratio=False,fill=True)
    return dict(type=kind,size=list(size),offset=list(pos),anchor_from='top_left',
                anchor_to='top_left',**kw)


def label(text,w,h,x=0,y=0,scale=.85,layer=8,align='center',**kw):
    return node('label',(w,h),(x,y),text=text,layer=layer,shadow=True,
                font_scale_factor=scale,text_alignment=align,**kw)


def rect(x,y,w,h,color,layer=0,alpha=1,visible=True):
    extra={}
    if alpha!=1:
        extra['alpha']=alpha
    if not visible:
        extra['visible']=False
    return node('image',(w,h),(x,y),texture=TEX,color=color,layer=layer,**extra)


def button(text,x,y,w,h,accent=False,visible=True,switch=False,layer=12):
    states = []
    base = TEAL if accent else [.20,.34,.41]
    for key,color in [('default',base),('hover',[.22,.58,.60]),('pressed',[.07,.35,.38])]:
        states.append({key:node('image',(w,h),texture='textures/ui/diorama_button',
                                color=color,alpha=1 if text else 0)})
    if switch:
        states.append({'on':rect(1,1,2,h-3,GOLD,3)})
    # Labels are vertically anchored by their actual text line, not the button height.
    states.append({'title':label(text,w,10,0,(h-10)//2,scale=.78)})
    return node('button',(w,h),(x,y),controls=states,layer=layer,visible=visible,
                default_control='default',hover_control='hover',pressed_control='pressed',
                button_mappings=[{'from_button_id':k,'to_button_id':'button.diorama',
                                  'mapping_type':'pressed'} for k in ('button.menu_select','button.menu_ok')])


def viewport(w,h,s):
    grid=[]
    for idx in range((w//4+1)*(h//4+1)):
        cells=[{'p%d@diorama_cn.surface'%k:dict(offset=[k//4*s,k%4*s],size=[s,s])}
               for k in range(16)]
        cells.append({'cover':rect(0,0,s*4,s*4,PANEL,1)})
        grid.append({'g%d'%idx:node('panel',(4*s,4*s),(-64,-64),controls=cells)})
    return node('panel',(w*s,h*s),layer=1,clips_children=True,allow_clipping=True,
                enable_scissor_test=True,controls=[
                    {'track':node('panel',(3*w*s,3*h*s),enable_scissor_test=True,controls=grid)}])


def swatch(rgb,x,y,w=8,h=8):
    def img(color):
        return node('image',(w,h),texture=TEX,color=color,alpha=1)
    base=[c/255. for c in rgb]
    states=[{'default':img(base),'hover':img([min(1,c+.12) for c in base]),
             'pressed':img([max(0,c-.15) for c in base])},
            {'on':node('panel',(w,h),layer=3,visible=False,controls=[
                {'t':rect(0,0,w,1,[1,1,1],1)},{'b':rect(0,h-1,w,1,[1,1,1],1)},
                {'l':rect(0,0,1,h,[1,1,1],1)},{'r':rect(w-1,0,1,h,[1,1,1],1)}])},
            {'title':label('',w,8,0,0,scale=.5)}]
    return node('button',(w,h),(x,y),controls=states,layer=42,visible=False,
                default_control='default',hover_control='hover',pressed_control='pressed',
                button_mappings=[{'from_button_id':k,'to_button_id':'button.diorama',
                                  'mapping_type':'pressed'} for k in ('button.menu_select','button.menu_ok')])


def quick_strip(children,L):
    names=dict(BUTTONS)
    x,w=L.quick_x,L.quick_w
    y=L.map_y+3
    for key in ('plus','minus','home','mode','up','down','tools'):
        children.append({key:button(names[key],x,y,w,18,accent=key in ('home','tools'),
                                    layer=44)})
        y+=20


def drawer(children,L):
    names=dict(BUTTONS)
    dx,dy,dw,dh=L.drawer_x,L.drawer_y,L.drawer_w,L.drawer_h
    ix,iw=dx+4,dw-8
    children.append({'drawerbg':rect(dx,dy,dw,dh,[.035,.065,.085],layer=40,alpha=.94,visible=False)})
    for i,key in enumerate(('viewtab','pintab','layertab')):
        children.append({key:button(names[key],ix+42*i,dy+3,40,18,accent=False,
                                    visible=False,switch=True,layer=42)})
    y0=dy+24
    col1,col2,w=ix,ix+66,58
    def add(key,x,y,w=w,h=18,page=0,accent=False,switch=False):
        children.append({key:button(names[key],x,y,w,h,accent,False,switch,layer=42)})
    # Page 0: view / directions
    add('west',col1,y0,accent=False)
    add('east',col2,y0)
    add('north',col1,y0+20)
    add('south',col2,y0+20)
    add('quality',col1,y0+42,switch=True)
    add('hd',col2,y0+42,switch=True)
    add('lite',col1,y0+62,w=124,switch=True)
    # Page 1: waypoints
    for row,(a,b) in enumerate((('pin','next'),('mark','delete'),('copy','paste'),
                                ('tp','share'),('hide','rename'))):
        add(a,col1,y0+20*row,accent=(a=='pin'))
        add(b,col2,y0+20*row)
    children.append({'namehint':label('路标名称',iw,9,ix,y0+101,scale=.72,align='left',
                                      visible=False,color=PALE,layer=42)})
    children.append({'namebox':node('edit_box',(iw,17),(ix,y0+111),layer=42,visible=False,
                     max_length=32,text_box_name='diorama_name',text_control='value',
                     controls=[{'bg':rect(0,0,iw,17,INK)},{'value':label('',iw-4,10,2,3,scale=.72,align='left')}])})
    for i in range(16):
        children.append({'color%d'%i:swatch(PALETTE[i],ix+20+10*(i%4),y0+130+9*(i//4))})
    # Page 2: layers and radar
    rows=(('shade','night'),('radar','pins'),('fog','grid'),('slime','danger'),
          ('hud','radarRange'),('radarPlayers','radarHostile'),('radarNeutral','radarPassive'))
    for row,keys in enumerate(rows):
        for col,key in enumerate(keys):
            add(key,col1 if col==0 else col2,y0+19*row,switch=key!='radarRange')
    children.append({'legend':label('金色竖线表示开启',iw,12,ix,y0+137,scale=.7,
                                    align='left',visible=False,color=GOLD,layer=42)})


def screen(big):
    L=Layout(big)
    w,h,s=L.view_w,L.view_h,L.unit
    a,b=w*s,h*s
    cells=[{'back':rect(-2,-2,a+4,b+15,INK)},
           {'keyline':rect(-1,-1,a+2,b+2,[.42,.68,.66])},
           {'ocean':rect(0,0,a,b,PANEL)},
           {'viewport':viewport(w,h,s)},
           {'detail':node('panel',(a,b),layer=3,visible=False,clips_children=True,allow_clipping=True,
                           controls=[{'track':node('panel',(a*3,b*3),enable_scissor_test=True)}])}]
    cells += [{'m%d'%i:label('',16,10,visible=False)} for i in range(32)]
    cells += [{'face%d'%i:node('image',(10,10),texture='textures/ui/diorama_dot_passive',
                              layer=7,visible=False)} for i in range(32)]
    cells += [{'tip%d'%i:node('image',(8,8),texture='textures/ui/diorama_pinarrow0',
                              layer=8,visible=False)} for i in range(32)]
    if big:
        cells += [{'pnamebg%d'%i:node('image',(40,10),texture=TEX,color=[0,0,0],alpha=.565,
                                      layer=13,visible=False)} for i in range(8)]
        cells += [{'pname%d'%i:label('',40,10,0,0,.75,layer=14,visible=False,color=[1,1,1])}
                  for i in range(8)]
    if not big:
        cells += [{'compassN':label('N',10,10,a//2-5,0,.75,layer=21,color=[1,.42,.42])},
                  {'compassS':label('S',10,10,a//2-5,b-9,.75,layer=21,color=[1,1,1])},
                  {'compassW':label('W',10,10,1,b//2-5,.75,layer=21,color=[1,1,1])},
                  {'compassE':label('E',10,10,a-11,b//2-5,.75,layer=21,color=[1,1,1])}]
    cells += [{'needle':node('image',(12,12),texture='textures/ui/diorama_arrow0',layer=20,visible=False)}]
    if big:
        cells.extend([{'cross':label('+',10,10,123,91,visible=False,color=GOLD)},
                      {'drag':button('',0,0,a,b)}])
    board=node('panel',(a,b),(L.map_x,L.map_y),controls=cells)
    if big:
        children=[{'bg':rect(0,0,L.root_w,L.root_h,INK,layer=0)},
                  {'map':board},
                  {'topbar':rect(0,0,L.root_w,TOP_BAR,BAR,layer=30,alpha=.565)},
                  {'bottombar':rect(0,L.bottom_y,L.root_w,BOTTOM_BAR,BAR,layer=30,alpha=.565)},
                  {'info':label('',L.root_w-40,10,4,2,.72,layer=32,align='left',color=[1,1,1])},
                  {'status':label('',L.root_w-8,10,4,L.bottom_y+2,.72,layer=32,align='left',color=PALE)},
                  {'close':button('返回',L.root_w-34,1,30,12,layer=33)}]
        quick_strip(children,L)
        drawer(children,L)
        root=dict(type='panel',size=[L.root_w,L.root_h],anchor_from='center',anchor_to='center',
                  controls=children)
    else:
        children=[{'map':board},
                  {'status':label('',a,10,L.map_x,L.map_y+b+2,.70,color=PALE)}]
        children.extend([{'plus':button('+',2,99,22,16)},{'minus':button('-',26,99,22,16)}])
        children.append({'open':button('地图',50,99,36,16,True)})
        root=dict(type='panel',size=[L.root_w,L.root_h],anchor_from='top_left',anchor_to='top_left',
                  offset=[4,14],controls=children)
    return dict(type='screen',controls=[{'root':root}],is_modal=big,
                render_only_when_topmost=False,should_steal_mouse=big)


def ui():
    return dict(namespace='diorama_cn',cell=node('image',(3,3),texture=TEX),
                surface=node('image',(4,4),texture='textures/ui/diorama_terrain',
                             uv=[0,0],uv_size=[4,4],bilinear=False),
                tile=node('panel',(16,16)),
                Beacon=dict(type='panel',size=[62,14],controls=[{'text':label('*',62,14)}]),
                MapHUD=screen(False),WorldMap=screen(True))


def packed_ui():
    """Use Bedrock UI inheritance to parse each 4x4 layout just once."""
    defs=ui()
    for name,template in [('MapHUD','hud_block'),('WorldMap','map_block')]:
        root=defs[name]['controls'][0]['root']
        children=next(row['map'] for row in root['controls'] if 'map' in row)
        viewport=next(row['viewport'] for row in children['controls'] if 'viewport' in row)
        track=viewport['controls'][0]['track']
        groups=track['controls']
        defs[template]=groups[0]['g0']
        refs=[]
        for row in groups:
            key,group=next(iter(row.items()))
            assert group==defs[template]
            refs.append({key+'@diorama_cn.'+template:{}})
        track['controls']=refs
    return defs
