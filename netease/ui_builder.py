"""Mobile UI. All offsets and sizes are logical Bedrock UI units."""
TEX = 'textures/ui/diorama_white'
INK = [.047,.092,.13]
PANEL = [.076,.15,.19]
TEAL = [.09,.54,.52]
GOLD = [1,.795,.38]
PALE = [.76,.88,.88]
BUTTONS = [('close','返回'),('home','居中'),('plus','+ 放大'),('minus','- 缩小'),
           ('west','西'),('east','东'),('north','北'),('south','南'),
           ('mode','自动'),('quality','纹理'),('up','层 +4'),('down','层 -4'),
           ('pin','新建'),('next','下一个'),('delete','删除'),('copy','复制'),
           ('grid','区块'),('night','昼夜'),('radar','雷达'),('pins','路标'),
           ('fog','雾效'),('shade','光影'),('danger','暗区'),('hud','小图'),
           ('slime','史莱姆'),('mark','导航'),('paste','粘贴'),('tp','复制传送指令'),
           ('hd','原画'),('radarPlayers','玩家'),('radarHostile','敌对'),
           ('radarNeutral','中立'),('radarPassive','被动'),('radarRange','高度'),
           ('viewtab','地图'),('pintab','路标'),('layertab','图层')]


def node(kind,size,pos=(0,0),**kw):
    if kind=='image':
        # A square white texture would otherwise only fill the SHORT side.
        kw.update(keep_ratio=False,fill=True)
    return dict(type=kind,size=list(size),offset=list(pos),anchor_from='top_left',
                anchor_to='top_left',**kw)


def label(text,w,h,x=0,y=0,scale=.85,layer=8,**kw):
    return node('label',(w,h),(x,y),text=text,layer=layer,shadow=True,
                font_scale_factor=scale,text_alignment='center',**kw)


def rect(x,y,w,h,color,layer=0):
    return node('image',(w,h),(x,y),texture=TEX,color=color,layer=layer)


def button(text,x,y,w,h,accent=False,visible=True,switch=False):
    states = []
    base = TEAL if accent else [.20,.34,.41]
    for key,color in [('default',base),('hover',[.22,.58,.60]),('pressed',[.07,.35,.38])]:
        states.append({key:node('image',(w,h),texture='textures/ui/diorama_button',
                                color=color,alpha=1 if text else 0)})
    if switch:
        states.append({'on':rect(1,1,2,h-3,GOLD,3)})
    # Labels are vertically anchored by their actual text line, not the button height.
    states.append({'title':label(text,w,10,0,(h-10)//2,scale=.85)})
    return node('button',(w,h),(x,y),controls=states,layer=12,visible=visible,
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


def sidebar(children):
    names=dict(BUTTONS)
    def add(key,x,y,w,h=19,page=0,accent=False,switch=False):
        children.append({key:button(names[key],x,y,w,h,accent,page==0,switch)})
    children.extend([{'rail':rect(266,4,98,214,PANEL)},
                     {'title':label('方寸世界',59,13,268,9,1.10,color=GOLD)},
                     {'divider':rect(270,49,90,1,[.22,.38,.41])}])
    add('close',329,7,32,17)
    for i,key in enumerate(('viewtab','pintab','layertab')):
        add(key,269+31*i,28,30,18,switch=True)
    for key,x,y in [('west',0,1),('north',1,0),('east',2,1),('south',1,2),('home',1,1)]:
        add(key,269+31*x,78+20*y,30,19,accent=key=='home')
    for key,x in [('plus',269),('minus',316)]:
        add(key,x,54,45,20)
    add('mode',269,141,92,20,accent=True)
    for i,key in enumerate(('up','down','quality','hd')):
        add(key,269+47*(i%2),165+24*(i//2),45,21,switch=i>=2)
    for i,key in enumerate(('pin','next','mark','delete','copy','paste')):
        add(key,269+47*(i%2),54+24*(i//2),45,21,1,key=='pin')
    add('tp',269,126,92,20,1)
    children.append({'namebox':node('edit_box',(92,21),(269,162),layer=10,visible=False,
                     max_length=16,text_box_name='diorama_name',text_control='value',
                     controls=[{'bg':rect(0,0,92,21,INK)},{'value':label('',89,11,1,5)}])})
    children.append({'namehint':label('路标名称',92,11,269,149,visible=False,color=PALE)})
    children.append({'rename':button('保存名称',269,187,92,22,True,False)})
    rows=(('shade','night'),('radar','pins'),('fog','grid'),('slime','danger'),
          ('hud','radarRange'),('radarPlayers','radarHostile'),('radarNeutral','radarPassive'))
    for row,keys in enumerate(rows):
        for col,key in enumerate(keys):
            add(key,269+47*col,52+20*row,45,18,2,switch=key!='radarRange')
    children.append({'legend':label('金色竖线表示开启',94,13,268,195,.77,visible=False,color=GOLD)})


def screen(big):
    w,h,s = (64,48,4) if big else (40,40,2)
    a,b = w*s,h*s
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
    cells += [{'needle':node('image',(12,12),texture='textures/ui/diorama_arrow0',layer=20,visible=False)},
              {'status':label('',a,10,0,b+2,.78 if big else .70,color=PALE)}]
    if big:
        cells.extend([{'cross':label('+',10,10,123,91,visible=False,color=GOLD)},
                      {'drag':button('',0,0,a,b)}])
    board=node('panel',(a,b+12),(6,6) if big else (4,4),controls=cells)
    children=[{'map':board}]
    if big:
        children.append({'info':label('',256,10,6,210,.8,color=GOLD)})
        sidebar(children)
        children.insert(0,{'bg':rect(0,0,368,222,INK)})
        root=dict(type='panel',size=[368,222],anchor_from='center',anchor_to='center',controls=children)
    else:
        children.extend([{'plus':button('+',2,99,22,16)},{'minus':button('-',26,99,22,16)}])
        children.append({'open':button('地图',50,99,36,16,True)})
        root=dict(type='panel',size=[88,117],anchor_from='top_left',anchor_to='top_left',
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
