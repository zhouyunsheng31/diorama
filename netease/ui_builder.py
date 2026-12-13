"""Static UI controls avoid repeated allocation on each game tick."""
TEX = 'textures/ui/diorama_white'
BUTTONS = [('close','返回'),('home','居中'),('plus','放大'),('minus','缩小'),
           ('west','←'),('east','→'),('north','↑'),('south','↓'),
           ('mode','自动'),('quality','精细'),('up','层 +4'),('down','层 -4'),
           ('pin','标记'),('next','下一点'),('delete','删除'),('copy','复制'),
           ('grid','区块'),('night','昼夜'),('radar','雷达'),('pins','路标'),
           ('fog','雾效'),('shade','光影'),('danger','暗区'),('hud','小图'),('slime','史莱姆'),('mark','导航'),('paste','粘贴'),('tp','复制TP')]


def node(kind,size,pos=(0,0),**kw):
    return dict(type=kind,size=list(size),offset=list(pos),anchor_from='top_left',
                anchor_to='top_left',**kw)


def label(text,w,h,x=0,y=0,**kw):
    return node('label',(w,h),(x,y),text=text,layer=8,shadow=True,
                font_scale_factor=0.85,text_alignment='center',**kw)


def button(text,x,y,w,h):
    states = []
    for key,color in [('default',[.10,.22,.27]),('hover',[.16,.38,.40]),('pressed',[.13,.51,.47])]:
        states.append({key:node('image',(w,h),texture=TEX,color=color,alpha=1 if text else 0)})
    states.append({'title':label(text,w,h)})
    return node('button',(w,h),(x,y),controls=states,layer=12,
                default_control='default',hover_control='hover',pressed_control='pressed',
                button_mappings=[{'from_button_id':k,'to_button_id':'button.diorama',
                                  'mapping_type':'pressed'} for k in ('button.menu_select','button.menu_ok')])


def screen(big):
    w,h,s = (64,48,4) if big else (40,40,2)
    cells = [{'col%d'%i:node('panel',(s,h*s),(i*s,0),controls=[
        {'p%d@diorama_cn.cell'%j:dict(offset=[0,j*s],size=[s,s],color=[.075,.13,.17])}
        for j in range(h)])} for i in range(w)]
    cells.append({'detail':node('panel',(w*s,h*s),layer=2,visible=False)})
    cells += [{'m%d'%i:label('',16,10,visible=False)} for i in range(32)]
    cells += [{'face%d'%i:node('image',(8,8),texture='textures/ui/diorama_passive',
                              layer=7,visible=False)} for i in range(32)]
    cells.append({'status':label('',w*s,12,0,h*s)})
    if big:
        cells.extend([{'cross':label('+',10,10,123,91)}, {'drag':button('',0,0,256,192)}])
    board = node('panel',(w*s,h*s+12),(4,4),controls=cells)
    children = [{'map':board}]
    if not big:
        board['controls'].insert(0,{'back':node('image',(84,96),(-2,-2),
                                  texture=TEX,color=[.035,.075,.10])})
        for item in cells:
            for name,child in item.items():
                if name.startswith('col'):
                    child['layer']=1
                if name=='status':
                    child['font_scale_factor']=.7
    if big:
        for i,(key,name) in enumerate(BUTTONS):
            children.append({key:button(name,264+40*(i%2),4+14*(i//2),38,13)})
        children.append({'info':label('',202,12,4,208)})
        children.append({'namebox':node('edit_box',(91,14),(210,206),layer=10,
                          max_length=16, text_box_name='diorama_name',text_control='value',
                          controls=[{'bg':node('image',(91,14),texture=TEX,color=[.15,.24,.30])},
                                    {'value':label('',88,13)}])})
        children.append({'rename':button('改名',304,206,38,14)})
        children.insert(0,{'bg':node('image',(346,222),texture=TEX,color=[.035,.075,.10])})
        root = dict(type='panel',size=[346,222],controls=children)
    else:
        children.extend([{'plus':button('+',2,99,22,16)},{'minus':button('-',26,99,22,16)}])
        children.append({'open':button('地图',50,99,36,16)})
        root = dict(type='panel',size=[88,117],anchor_from='top_left',anchor_to='top_left',
                    offset=[4,14],controls=children)
    return dict(type='screen',controls=[{'root':root}],is_modal=big,
                render_only_when_topmost=False,should_steal_mouse=big)


def ui():
    return dict(namespace='diorama_cn',cell=node('image',(3,3),texture=TEX),tile=node('panel',(16,16)),
                Beacon=dict(type='panel',size=[62,14],controls=[{'text':label('*',62,14)}]),
                MapHUD=screen(False),WorldMap=screen(True))
