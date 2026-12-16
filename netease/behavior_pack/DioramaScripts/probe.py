# -*- coding: utf-8 -*-
"""Device-only diagnostic probes for DioramaCN.

This module is inert in the normal pack (probe_config.ENABLED is False and
modMain does not register its systems). The probe build registers a small HUD
button and a Probe screen that exercises the uncertain ModSDK 3.10 paths:

* NeteasePaperDoll RenderEntity on the local player and visible remote players
  (clipping windows, skin/join/leave events, failure fallback);
* image SetSprite / SetSpriteUV / SetSpriteUVSize on Bedrock entity textures
  (creeper, zombie, cow variants, cat, wolf, spider TGA, missing texture);
* server GetBlockLightLevel (and optional sky/block light methods) at a 3x3
  matrix plus vertical column, with block names and world time;
* reception of Xaero fair-play system/chat codes on the client.

Nothing here claims a probe has passed until it has run on a phone. Every
engine call is wrapped and logged with the [DioramaProbe] prefix.
"""
import time

try:
    import mod.client.extraClientApi as api
except Exception:
    api = None

NS = 'DioramaCN'
FAIR_PLAY = u'\u00a7f\u00a7a\u00a7i\u00a7r\u00a7x\u00a7a\u00a7e\u00a7r\u00a7o'
RESET = u'\u00a7r\u00a7e\u00a7s\u00a7e\u00a7t\u00a7x\u00a7a\u00a7e\u00a7r\u00a7o'
NETHER_ALLOWED = u'\u00a7x\u00a7a\u00a7e\u00a7r\u00a7o\u00a7m\u00a7m\u00a7n\u00a7e\u00a7t\u00a7h\u00a7e\u00a7r\u00a7i\u00a7s\u00a7f\u00a7a\u00a7i\u00a7r'
NO_MINIMAP = u'\u00a7n\u00a7o\u00a7m\u00a7i\u00a7n\u00a7i\u00a7m\u00a7a\u00a7p'

RULE_CODES = (('fair', FAIR_PLAY), ('reset', RESET),
              ('nether', NETHER_ALLOWED), ('nominimap', NO_MINIMAP))

# Bedrock v1.21.130 face candidates from the research report.
FACE_PROBES = (
    ('creeper', 'textures/entity/creeper/creeper', (8, 8, 8, 8)),
    ('zombie', 'textures/entity/zombie/zombie', (8, 8, 8, 8)),
    ('cow', 'textures/entity/cow/cow_v2', (6, 6, 8, 8)),
    ('cow_warm', 'textures/entity/cow/cow_warm', (6, 6, 8, 8)),
    ('cow_cold', 'textures/entity/cow/cow_cold', (6, 6, 8, 8)),
    ('cat', 'textures/entity/cat/white', (5, 5, 5, 4)),
    ('wolf', 'textures/entity/wolf/wolf', (4, 4, 6, 6)),
    ('spider', 'textures/entity/spider/spider', (40, 12, 8, 8)),
    ('missing', 'textures/entity/does/not_exist', (0, 0, 8, 8)),
)

# Screen control paths shared with probe_ui.py.
DOLL_SLOTS = (
    ('local', '/root/local_panel/doll', '/root/local_panel/fallback'),
    ('full', '/root/full_panel/doll', '/root/full_panel/fallback'),
    ('r0', '/root/r0_panel/doll', '/root/r0_panel/fallback'),
    ('r1', '/root/r1_panel/doll', '/root/r1_panel/fallback'),
    ('r2', '/root/r2_panel/doll', '/root/r2_panel/fallback'),
    ('r3', '/root/r3_panel/doll', '/root/r3_panel/fallback'),
)

CLIENT = None
SERVER = None

STARTS = {}


def log(text):
    try:
        print('[DioramaProbe] ' + str(text))
    except Exception:
        pass


def text_of(args):
    if isinstance(args, bytes):
        try:
            return args.decode('utf8', 'ignore')
        except Exception:
            return ''
    if isinstance(args, str):
        return args
    if isinstance(args, dict):
        for key in ('message', 'Message', 'text', 'Text', 'content', 'Content',
                    'msg', 'Msg', 'chat', 'line'):
            if key in args:
                value = text_of(args[key])
                if value:
                    return value
        return u' '.join(text_of(v) for v in args.values())
    if isinstance(args, (list, tuple)):
        return u' '.join(text_of(v) for v in args)
    return u''


def parse_rules(text, state=None):
    """Update a ServerRules-like client state from one message string."""
    state = dict(state or {'fair': False, 'nether': False, 'nominimap': False})
    text = text_of(text)
    if RESET in text:
        state.update(fair=False, nether=False, nominimap=False)
    if FAIR_PLAY in text:
        state['fair'] = True
    if NETHER_ALLOWED in text:
        state['nether'] = True
    if NO_MINIMAP in text:
        state['nominimap'] = True
    return state


def rule_matches(text):
    text = text_of(text)
    return [name for name, code in RULE_CODES if code in text]


def light_points(pos):
    """3x3 at head height, vertical column above and one below."""
    x, y, z = int(pos[0]), int(pos[1]), int(pos[2])
    points = []
    for dz in (-1, 0, 1):
        for dx in (-1, 0, 1):
            points.append(('grid_%d_%d' % (dx, dz), (x + dx, y + 1, z + dz)))
    points.append(('above2', (x, y + 2, z)))
    points.append(('above3', (x, y + 3, z)))
    points.append(('below', (x, y - 1, z)))
    return points


def format_light_short(data):
    if not data:
        return u'尚未收到服务器光照数据'
    grid = data.get('grid') or []
    rows = []
    for r in range(3):
        chunk = grid[r * 3:(r + 1) * 3]
        rows.append(u' '.join(str(v) for v in chunk))
    return u't=%s pos=%s dim=%s  [%s]' % (
        data.get('time'), data.get('pos'), data.get('dim'), u' / '.join(rows))


def format_light_detail(data):
    if not data:
        return u''
    parts = []
    for key in ('above2', 'above3', 'below'):
        if key in data:
            parts.append(u'%s=%s' % (key, data[key]))
    if data.get('sky_api'):
        parts.append(u'sky=' + u' '.join(str(v) for v in (data.get('sky') or [])[:9]))
    if data.get('light_api'):
        parts.append(u'bl=' + u' '.join(str(v) for v in (data.get('blocklight') or [])[:9]))
    blocks = data.get('blocks') or {}
    if blocks:
        parts.append(u'blocks:' + u','.join(u'%s=%s' % (k, blocks[k]) for k in sorted(blocks)))
    return u' | '.join(parts)


def format_light(data):
    return format_light_short(data) + (u' | ' + format_light_detail(data)
                                       if format_light_detail(data) else u'')


def doll_plan(local_id, player_ids, max_remote=4):
    """Return ordered entity ids for the local/remote paper-doll slots."""
    remote = []
    for pid in player_ids or []:
        if pid and pid != local_id and pid not in remote:
            remote.append(pid)
    return local_id, remote[:max_remote]


def _player_name(eid):
    try:
        factory = api.GetEngineCompFactory()
        for maker in ('CreateName', 'CreatePlayer'):
            fn = getattr(factory, maker, None)
            if callable(fn):
                comp = fn(eid)
                if comp is not None:
                    getter = getattr(comp, 'GetName', None)
                    if callable(getter):
                        name = getter()
                        if name:
                            return str(name)
    except Exception:
        pass
    return str(eid)


def _initials(name):
    out = ''
    for word in str(name).split():
        if word:
            out += word[0].upper()
            if len(out) >= 2:
                break
    return out or str(name)[:2]


def render_doll(control, entity_id, scale=2.6, depth=-40, yaw=180.0):
    """Call RenderEntity on one custom control; never raises."""
    if control is None:
        return False, 'no-control'
    try:
        as_doll = getattr(control, 'asNeteasePaperDoll', None)
        if not callable(as_doll):
            return False, 'no-paper-doll-accessor'
        doll = as_doll()
        if doll is None:
            return False, 'no-paper-doll'
        render = getattr(doll, 'RenderEntity', None)
        if not callable(render):
            return False, 'no-RenderEntity'
        params = {'entity_id': entity_id, 'scale': float(scale),
                  'render_depth': float(depth), 'init_rot_y': float(yaw)}
        try:
            ok = render(params)
        except TypeError:
            ok = render(**params)
        return bool(ok), 'ok' if ok else 'false'
    except Exception as exc:
        return False, 'error:%r' % (exc,)


def apply_face(image, path, rect):
    """Set sprite + UV window on an image control; never raises."""
    steps = []
    try:
        if image is None:
            return False, 'no-control'
        if callable(getattr(image, 'SetSprite', None)):
            image.SetSprite(path)
            steps.append('sprite')
        if callable(getattr(image, 'SetSpriteUV', None)):
            image.SetSpriteUV((rect[0], rect[1]))
            steps.append('uv')
        if callable(getattr(image, 'SetSpriteUVSize', None)):
            image.SetSpriteUVSize((rect[2], rect[3]))
            steps.append('uvsize')
        return True, '+'.join(steps) or 'no-methods'
    except Exception as exc:
        return False, 'error:%r' % (exc,)


class ProbeClient(api.GetClientSystemCls() if api is not None else object):
    def __init__(self, namespace, systemName):
        global CLIENT
        try:
            super(ProbeClient, self).__init__(namespace, systemName)
        except Exception:
            pass
        CLIENT = self
        self.screen = None
        self.factory = None
        self.level = None
        self.rules = {'fair': False, 'nether': False, 'nominimap': False}
        self.events = {}
        self.players = {}
        self.generation = 0
        self.doll_state = {}
        self.last_light = None
        self.last_rule_text = ''
        self.rule_events = []
        self.next_light = 0
        self.next_doll = 0
        self.last_face = []
        self._events = []
        self._subscribe()

    def _listen(self, ns, sysname, event, fn):
        try:
            self.ListenForEvent(ns, sysname, event, self, fn)
            self._events.append((ns, sysname, event, fn))
            self.events[event] = True
            return True
        except Exception as exc:
            self.events[event] = 'error:%r' % (exc,)
            return False

    def _subscribe(self):
        engine = None
        try:
            engine = (api.GetEngineNamespace(), api.GetEngineSystemName())
        except Exception:
            pass
        if engine:
            pairs = (('UiInitFinished', self.ready),
                     ('AddPlayerCreatedClientEvent', self.on_player_created),
                     ('UpdatePlayerSkinClientEvent', self.on_skin),
                     ('RemovePlayerAOIClientEvent', self.on_remove),
                     ('AddEntityClientEvent', self.on_entity),
                     ('RemoveEntityClientEvent', self.on_entity_removed))
            for event, fn in pairs:
                self._listen(engine[0], engine[1], event, fn)
            # Probe candidate system/chat hooks; unknown names simply fail.
            for event in ('ClientChatEvent', 'ChatEvent', 'TextNotifyClientEvent',
                          'SystemMessageEvent', 'ServerChatEvent'):
                self._listen(engine[0], engine[1], event, self.on_message)
        self._listen(NS, 'ProbeServer', 'ProbeLight', self.on_light)
        self._listen(NS, 'ProbeServer', 'ProbeSystemText', self.on_message)
        self._listen(NS, 'ProbeServer', 'ProbeRuleResult', self.on_message)

    def ready(self, args=None):
        self.factory = api.GetEngineCompFactory()
        self.level = api.GetLevelId()
        for key, cls, definition in (
                ('Probe', 'DioramaScripts.probe.ProbeScreen', 'diorama_probe.Probe'),
                ('ProbeHUD', 'DioramaScripts.probe.ProbeHUD', 'diorama_probe.ProbeHUD')):
            try:
                api.RegisterUI(NS, key, cls, definition)
            except Exception as exc:
                log('RegisterUI %s failed: %r' % (key, exc))
        try:
            api.CreateUI(NS, 'ProbeHUD', {'isHud': 1})
        except Exception as exc:
            log('CreateUI ProbeHUD failed: %r' % (exc,))
        log('ready; events=%r' % (self.events,))

    def open_probe(self):
        try:
            api.PushScreen(NS, 'Probe')
            return True
        except Exception as exc:
            log('PushScreen Probe failed: %r' % (exc,))
            return False

    def on_player_created(self, args):
        eid = self._arg(args, ('playerId', 'id', 'entityId'))
        self.generation += 1
        log('AddPlayerCreated %r gen=%d' % (eid, self.generation))
        self.invalidate_dolls()

    def on_skin(self, args):
        eid = self._arg(args, ('playerId', 'id', 'entityId'))
        self.generation += 1
        log('UpdatePlayerSkin %r gen=%d' % (eid, self.generation))
        if eid:
            self.players[eid] = self.players.get(eid, {'eid': eid})
            self.players[eid]['skin_generation'] = self.generation
        self.invalidate_dolls()

    def on_remove(self, args):
        eid = self._arg(args, ('playerId', 'id', 'entityId'))
        self.players.pop(eid, None)
        self.generation += 1
        log('RemovePlayerAOI %r' % (eid,))
        self.invalidate_dolls()

    def on_entity(self, args):
        eid = self._arg(args, ('id', 'entityId', 'entity_id'))
        info = {'eid': eid,
                'type': self._arg(args, ('engineTypeStr', 'identifier', 'type')),
                'is_baby': self._arg(args, ('isBaby', 'baby'))}
        if eid:
            self.players[eid] = info
        log('AddEntityClient %r' % (info,))

    def on_entity_removed(self, args):
        eid = self._arg(args, ('id', 'entityId', 'entity_id'))
        self.players.pop(eid, None)

    def _arg(self, args, keys):
        if isinstance(args, dict):
            for key in keys:
                if key in args:
                    return args[key]
        return None

    def invalidate_dolls(self):
        self.doll_state = {}

    def on_message(self, args):
        text = text_of(args)
        matches = rule_matches(text)
        self.rule_events.append({'text': text[:120], 'matches': matches})
        if len(self.rule_events) > 20:
            self.rule_events = self.rule_events[-20:]
        if matches:
            self.rules = parse_rules(text, self.rules)
            self.last_rule_text = text[:120]
            log('rule message %r -> %r' % (text[:80], self.rules))
            self.refresh_rule_label()
        else:
            log('message event %r (no rule code)' % (text[:80],))

    def on_light(self, args):
        self.last_light = args if isinstance(args, dict) else {'raw': args}
        log('light %s' % format_light(self.last_light))
        self.refresh_light_label()

    def request_rulemessage(self, code):
        try:
            self.NotifyToServer('ProbeSendRule', {'code': code})
            log('requested rule system message %s' % code)
        except Exception as exc:
            log('NotifyToServer ProbeSendRule failed: %r' % (exc,))

    def screen_ready(self, screen):
        self.screen = screen
        self.test_faces(screen)
        self.refresh_rule_label()
        self.refresh_light_label()

    def ctrl(self, path):
        if self.screen is None:
            return None
        try:
            return self.screen.GetBaseUIControl(path)
        except Exception:
            return None

    def refresh_rule_label(self):
        ctrl = self.ctrl('/root/rule_status')
        if ctrl is None:
            return
        try:
            text = u'公平模式=%s 下界豁免=%s 禁地图=%s' % (
                self.rules.get('fair'), self.rules.get('nether'), self.rules.get('nominimap'))
            if self.last_rule_text:
                text += u' | 最近: ' + self.last_rule_text
            ctrl.asLabel().SetText(text)
        except Exception:
            pass
        events = self.ctrl('/root/rule_events')
        if events is not None:
            try:
                recent = self.rule_events[-2:]
                summary = []
                for item in recent:
                    tag = ','.join(item.get('matches') or []) or '-'
                    summary.append(u'%s:%s' % (tag, (item.get('text') or '')[:42]))
                events.asLabel().SetText(u'事件日志：' + (u' / '.join(summary) if summary else u'—'))
            except Exception:
                pass

    def refresh_light_label(self):
        ctrl = self.ctrl('/root/light_status')
        if ctrl is not None:
            try:
                ctrl.asLabel().SetText(format_light_short(self.last_light))
            except Exception:
                pass
        ctrl = self.ctrl('/root/light_detail')
        if ctrl is not None:
            try:
                ctrl.asLabel().SetText(format_light_detail(self.last_light))
            except Exception:
                pass

    def test_faces(self, screen):
        results = []
        for index, (name, path, rect) in enumerate(FACE_PROBES):
            image_path = '/root/face%d' % index
            label_path = '/root/face%d_label' % index
            try:
                image = screen.GetBaseUIControl(image_path)
                label = screen.GetBaseUIControl(label_path)
            except Exception:
                image = label = None
            ok, detail = apply_face(image, path, rect)
            results.append((name, ok, detail))
            if label is not None:
                try:
                    label.asLabel().SetText(u'%s %s' % (name, 'ok' if ok else detail))
                except Exception:
                    pass
            log('face %s path=%s rect=%r ok=%s %s' % (name, path, rect, ok, detail))
        self.last_face = results

    def update(self, now=None):
        """Called from ProbeScreen.Update; throttle light requests and dolls."""
        now = time.time() if now is None else now
        if now >= self.next_light:
            self.next_light = now + 1.5
            try:
                self.NotifyToServer('ProbeNeedLight', {})
            except Exception as exc:
                log('NotifyToServer ProbeNeedLight failed: %r' % (exc,))
        if now >= self.next_doll:
            self.next_doll = now + 0.5
            self.refresh_dolls(now)

    def visible_players(self):
        ids = []
        try:
            getter = getattr(api, 'GetPlayerList', None)
            if callable(getter):
                ids = list(getter() or [])
        except Exception:
            ids = []
        local = None
        try:
            local = api.GetLocalPlayerId()
        except Exception:
            pass
        for eid in self.players:
            if eid not in ids:
                ids.append(eid)
        if local and local not in ids:
            ids.insert(0, local)
        return local, ids

    def refresh_dolls(self, now=None):
        screen = self.screen
        if screen is None:
            return
        local, ids = self.visible_players()
        local_id, remote = doll_plan(local, ids, 4)
        # Local head + local full body + up to four remote heads.
        wanted = [('local', local_id, 2.8, '/root/local_label'),
                  ('full', local_id, 1.1, '/root/full_label')]
        for i, eid in enumerate(remote):
            wanted.append(('r%d' % i, eid, 2.8, '/root/r%d_label' % i))
        for slot, path, fallback_path in DOLL_SLOTS:
            entry = next((w for w in wanted if w[0] == slot), None)
            try:
                fallback = screen.GetBaseUIControl(fallback_path)
            except Exception:
                fallback = None
            try:
                control = screen.GetBaseUIControl(path)
            except Exception:
                control = None
            if entry is None:
                if slot in self.doll_state:
                    del self.doll_state[slot]
                try:
                    if control is not None:
                        control.SetVisible(False, False)
                    if fallback is not None:
                        fallback.SetVisible(False, False)
                except Exception:
                    pass
                continue
            _, eid, scale, label_path = entry
            if not eid:
                continue
            identity = (eid, self.generation)
            previous = self.doll_state.get(slot)
            if previous and previous.get('identity') == identity:
                if previous.get('ok'):
                    continue
                if now is not None and now - previous.get('time', 0) < 5.0:
                    continue
            ok, detail = render_doll(control, eid, scale=scale)
            self.doll_state[slot] = {'identity': identity, 'ok': ok, 'detail': detail,
                                     'eid': eid, 'time': now}
            name = _player_name(eid)
            try:
                if control is not None:
                    control.SetVisible(bool(ok), False)
                if fallback is not None:
                    fallback.SetVisible(not ok, False)
                    fallback.asLabel().SetText('' if ok else _initials(name))
            except Exception:
                pass
            try:
                label = screen.GetBaseUIControl(label_path)
                label.asLabel().SetText(u'%s %s' % (name[:10], 'ok' if ok else detail))
            except Exception:
                pass
            log('doll slot=%s eid=%r name=%r scale=%s ok=%s detail=%s gen=%d' % (
                slot, eid, name, scale, ok, detail, self.generation))

    def Destroy(self):
        global CLIENT
        if CLIENT is self:
            CLIENT = None
        for ns, sysname, event, fn in self._events:
            try:
                self.UnListenForEvent(ns, sysname, event, self, fn)
            except Exception:
                pass


class ProbeHUD(api.GetScreenNodeCls() if api is not None else object):
    def Create(self):
        try:
            self.ctrl = self.GetBaseUIControl('/root/probe_open')
            button = self.ctrl.asButton()
            button.AddTouchEventParams({'isSwallow': True, 'action': 'probe'})
            button.SetButtonTouchUpCallback(self.clicked)
        except Exception as exc:
            log('ProbeHUD Create failed: %r' % (exc,))

    def clicked(self, args):
        if CLIENT is not None:
            CLIENT.open_probe()


class ProbeScreen(api.GetScreenNodeCls() if api is not None else object):
    def Create(self):
        try:
            close = self.GetBaseUIControl('/root/close').asButton()
            close.AddTouchEventParams({'isSwallow': True, 'action': 'close'})
            close.SetButtonTouchUpCallback(self.action)
            for key in ('rule_fair', 'rule_reset', 'rule_nether', 'rule_nominimap'):
                button = self.GetBaseUIControl('/root/' + key).asButton()
                button.AddTouchEventParams({'isSwallow': True, 'action': key})
                button.SetButtonTouchUpCallback(self.action)
            for key in ('face_refresh', 'doll_refresh'):
                button = self.GetBaseUIControl('/root/' + key).asButton()
                button.AddTouchEventParams({'isSwallow': True, 'action': key})
                button.SetButtonTouchUpCallback(self.action)
        except Exception as exc:
            log('ProbeScreen Create buttons failed: %r' % (exc,))
        if CLIENT is not None:
            CLIENT.screen_ready(self)
            CLIENT.refresh_dolls(time.time())
        log('ProbeScreen created')

    def action(self, args):
        action = (args.get('AddTouchEventParams') or {}).get('action') or ''
        if action == 'close':
            try:
                api.PopScreen()
            except Exception:
                pass
        elif action == 'face_refresh':
            if CLIENT is not None:
                CLIENT.test_faces(self)
        elif action == 'doll_refresh':
            if CLIENT is not None:
                CLIENT.invalidate_dolls()
                CLIENT.refresh_dolls(time.time())
        elif action.startswith('rule_'):
            if CLIENT is not None:
                CLIENT.request_rulemessage(action[5:])

    def Update(self):
        if CLIENT is not None:
            CLIENT.update()

    def Destroy(self):
        if CLIENT is not None and CLIENT.screen is self:
            CLIENT.screen = None


# ---- server side --------------------------------------------------------

class ProbeServer(api.GetServerSystemCls() if api is not None else object):
    def __init__(self, namespace, systemName):
        global SERVER
        try:
            super(ProbeServer, self).__init__(namespace, systemName)
        except Exception:
            pass
        SERVER = self
        self.factory = None
        self.blocks = None
        self.level = None
        self._events = []
        try:
            self.factory = api.GetEngineCompFactory()
            self.level = api.GetLevelId()
            self.blocks = self.factory.CreateBlockInfo(self.level)
        except Exception as exc:
            log('server init failed: %r' % (exc,))
        for event, fn in (('ProbeNeedLight', self.need_light),
                          ('ProbeSendRule', self.send_rule)):
            try:
                self.ListenForEvent(NS, 'ProbeClient', event, self, fn)
                self._events.append((event, fn))
            except Exception as exc:
                log('server listen %s failed: %r' % (event, exc))

    def _player_of(self, args):
        if isinstance(args, dict):
            for key in ('__playerId', 'playerId', 'id'):
                if args.get(key):
                    return args[key]
        return None

    def _block_name(self, pos, dim):
        try:
            # Some builds accept (pos, dim), others only pos on the server.
            for call in (lambda: self.blocks.GetBlockNew(pos, dim),
                         lambda: self.blocks.GetBlockNew(pos)):
                raw = call()
                if isinstance(raw, dict):
                    name = raw.get('name') or raw.get('identifier')
                    if name:
                        return str(name) + ':' + str(raw.get('aux', raw.get('states', 0)))
                elif isinstance(raw, (list, tuple)) and raw:
                    return str(raw[0]) + ':' + str(raw[1] if len(raw) > 1 else 0)
                elif isinstance(raw, str) and raw:
                    return raw
        except Exception:
            pass
        return None

    def _read(self, method, pos, dim):
        try:
            fn = getattr(self.blocks, method, None)
            if not callable(fn):
                return None
            level = fn(pos, dim)
            if level is not None and 0 <= level <= 15:
                return int(level)
        except Exception:
            pass
        return None

    def sample_light(self, player):
        data = {'pos': list(player), 'time': None, 'dim': None,
                'grid': [None] * 9, 'blocks': {}, 'sky_api': False, 'light_api': False}
        pos_comp = self.factory.CreatePos(player)
        foot = pos_comp.GetFootPos() if pos_comp else None
        if not foot:
            return data
        x, y, z = foot[0], foot[1], foot[2]
        data['pos'] = [x, y, z]
        dim = 0
        try:
            dim = self.factory.CreateDimension(player).GetEntityDimensionId()
        except Exception:
            pass
        if dim is None or dim == -1:
            return data
        data['dim'] = dim
        try:
            clock = self.factory.CreateTime(self.level)
            data['time'] = clock.GetTime() if clock else None
        except Exception:
            pass
        grid = []
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                grid.append(self._read('GetBlockLightLevel', (x + dx, y + 1, z + dz), dim))
        data['grid'] = grid
        data['above2'] = self._read('GetBlockLightLevel', (x, y + 2, z), dim)
        data['above3'] = self._read('GetBlockLightLevel', (x, y + 3, z), dim)
        data['below'] = self._read('GetBlockLightLevel', (x, y - 1, z), dim)
        data['blocks'] = {
            'foot': self._block_name((x, y, z), dim),
            'head': self._block_name((x, y + 1, z), dim),
            'above': self._block_name((x, y + 2, z), dim),
        }
        sky = getattr(self.blocks, 'GetBlockSkyLight', None)
        if callable(sky):
            data['sky_api'] = True
            data['sky'] = [self._read('GetBlockSkyLight', (x + dx, y + 1, z + dz), dim)
                           for dz in (-1, 0, 1) for dx in (-1, 0, 1)]
        light = getattr(self.blocks, 'GetBlockLight', None)
        if callable(light):
            data['light_api'] = True
            data['blocklight'] = [self._read('GetBlockLight', (x + dx, y + 1, z + dz), dim)
                                  for dz in (-1, 0, 1) for dx in (-1, 0, 1)]
        return data

    def need_light(self, args):
        player = self._player_of(args)
        if not player or self.factory is None or self.blocks is None:
            return
        data = self.sample_light(player)
        log('server light %r' % (data,))
        try:
            self.NotifyToClient(player, 'ProbeLight', data)
        except Exception as exc:
            log('NotifyToClient ProbeLight failed: %r' % (exc,))

    def send_rule(self, args):
        player = self._player_of(args)
        if not player:
            return
        code = (args or {}).get('code', 'fair')
        text = dict((k, v) for k, v in RULE_CODES).get(code, FAIR_PLAY)
        sent = []
        msg = None
        try:
            maker = getattr(self.factory, 'CreateMsg', None)
            if callable(maker):
                msg = maker(self.level)
        except Exception:
            msg = None
        if msg is not None:
            for method in ('NotifyOneMessage', 'SendMsgToPlayer', 'SendSystemMessage'):
                fn = getattr(msg, method, None)
                if callable(fn):
                    try:
                        ok = fn(player, text)
                        sent.append((method, ok))
                    except Exception as exc:
                        sent.append((method, 'error:%r' % (exc,)))
        # Always also send a custom event so the client has a known baseline.
        try:
            self.NotifyToClient(player, 'ProbeSystemText',
                                {'message': text, 'via': 'custom-event'})
            sent.append(('NotifyToClient', True))
        except Exception as exc:
            sent.append(('NotifyToClient', 'error:%r' % (exc,)))
        log('server send_rule code=%s sent=%r' % (code, sent))
        try:
            self.NotifyToClient(player, 'ProbeRuleResult',
                                {'message': 'server tried code=%s sent=%r' % (code, sent)})
        except Exception:
            pass

    def Destroy(self):
        global SERVER
        if SERVER is self:
            SERVER = None
        for event, fn in self._events:
            try:
                self.UnListenForEvent(NS, 'ProbeClient', event, self, fn)
            except Exception:
                pass
