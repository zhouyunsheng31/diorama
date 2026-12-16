"""Build-time UI definition for the device probe build."""
from ui_builder import node, label, rect, button, INK, GOLD, PALE

W, H = 320, 230


def _doll_window(x, y, w, h):
    return node('panel', (w, h), (x, y), clips_children=True, allow_clipping=True,
                enable_scissor_test=True, controls=[
                    {'doll': node('custom', (w, h), (0, 0),
                                  renderer='netease_paper_doll_renderer',
                                  enable_scissor_test=True)},
                    {'fallback': label('', w, h, 0, 0, scale=.75, layer=5,
                                       color=[1, 1, 1])},
                ])


def _image_probe(x, y):
    return node('image', (16, 16), (x, y), texture='textures/ui/diorama_white',
                bilinear=False, pixel_perfect=True,
                allow_debug_missing_texture=False)


def build_probe_ui():
    children = [
        {'bg': rect(0, 0, W, H, [.035, .065, .085], layer=0, alpha=.96)},
        {'title': label('Diorama 真机诊断探针（默认关闭）', 230, 12, 6, 3, .8,
                        layer=32, align='left', color=GOLD)},
        {'close': button('返回', W - 36, 2, 30, 14, layer=33)},
        {'local_panel': _doll_window(8, 26, 16, 16)},
        {'local_label': label('本地', 40, 10, 4, 44, .62, align='left', color=PALE)},
        {'full_panel': _doll_window(30, 22, 40, 60)},
        {'full_label': label('本地全身', 48, 10, 26, 84, .62, align='left', color=PALE)},
        {'doll_status': label('纸娃娃 RenderEntity 探测：本地+远程（裁剪窗）', 156, 24,
                              160, 24, .6, align='left', color=PALE)},
        {'face_title': label('SetSpriteUV 生物脸裁剪（左：裁剪，右：路径）', 146, 10,
                             8, 54, .62, align='left', color=GOLD)},
        {'light_title': label('光照矩阵 GetBlockLightLevel', 154, 10, 160, 54, .62,
                              align='left', color=GOLD)},
        {'light_status': label('尚未收到服务器光照数据', 154, 30, 160, 66, .52,
                               align='left', color=PALE)},
        {'light_detail': label('', 154, 34, 160, 98, .5, align='left', color=PALE)},
        {'rule_title': label('Xaero 公平模式系统消息探测', 154, 10, 160, 138, .62,
                             align='left', color=GOLD)},
    ]
    for i in range(4):
        x = 78 + 20 * i
        children.append({'r%d_panel' % i: _doll_window(x, 26, 16, 16)})
        children.append({'r%d_label' % i: label('远程%d' % (i + 1), 20, 10, x - 2, 44,
                                                .55, align='left', color=PALE)})
    # 2 columns x 5 rows of face probes (probe.FACE_PROBES has 9 entries).
    for i in range(9):
        col, row = i % 2, i // 2
        x = 8 if col == 0 else 80
        y = 68 + 19 * row
        children.append({'face%d' % i: _image_probe(x, y)})
        children.append({'face%d_label' % i: label('', 52, 10, x + 18, y + 2, .5,
                                                   align='left', color=[1, 1, 1])})
    children.extend([
        {'face_refresh': button('重测贴图', 8, 164, 62, 17, layer=32)},
        {'doll_refresh': button('重绘纸娃娃', 74, 164, 62, 17, layer=32)},
        {'rule_fair': button('公平模式', 160, 150, 74, 16, layer=32)},
        {'rule_reset': button('重置', 238, 150, 74, 16, layer=32)},
        {'rule_nether': button('下界豁免', 160, 168, 74, 16, layer=32)},
        {'rule_nominimap': button('禁小地图', 238, 168, 74, 16, layer=32)},
        {'rule_status': label('公平模式=False 下界豁免=False 禁地图=False', 304, 11,
                              8, 188, .58, align='left', color=PALE)},
        {'rule_events': label('事件日志：—', 304, 11, 8, 201, .55, align='left', color=PALE)},
        {'note': label('系统消息事件可能收不到；自定义事件 ProbeSystemText 会显示最近文本。结果看 [DioramaProbe] 日志与截图。',
                       304, 11, 8, 214, .5, align='left', color=PALE)},
    ])
    probe = dict(type='screen', controls=[{
        'root': dict(type='panel', size=[W, H], anchor_from='center', anchor_to='center',
                     controls=children)}],
        is_modal=True, render_only_when_topmost=False, should_steal_mouse=True)
    hud_root = dict(type='panel', size=[54, 18], anchor_from='top_right',
                    anchor_to='top_right', offset=[-4, 4], controls=[
                        {'probe_open': button('探针', 0, 0, 54, 18, True, layer=12)}])
    hud = dict(type='screen', controls=[{'root': hud_root}], is_modal=False,
               render_only_when_topmost=False, should_steal_mouse=False)
    return dict(namespace='diorama_probe', Probe=probe, ProbeHUD=hud)
