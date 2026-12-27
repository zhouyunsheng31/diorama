"""Offline checks for the Diorama effect-parity work (radar, waypoints, sharing)."""
import unittest
from types import SimpleNamespace as NS
import test_integration as harness
from test_integration import Memory, Atlas, PALETTE
from DioramaScripts.atlas import RADAR_RANGES
from DioramaScripts.mapping import clean_name, radar_bounds


class RadarParity(unittest.TestCase):
    def setUp(self):
        self.t = t = harness.Integration()
        t.setUp()
        self.positions = {'me': (0, 10, 0)}
        self.entities = {}
        t.sys.game.GetEntitiesAround = lambda *a: []
        t.factory.CreatePos = lambda eid: NS(GetFootPos=lambda: self.positions.get(eid, (0, 10, 0)))
        t.factory.CreateRot = lambda eid: NS(GetRot=lambda: (0, 0))

        def create_engine(eid):
            info = self.entities.get(eid, (None, 'minecraft:zombie', 2))
            return NS(GetEngineTypeStr=lambda: info[1], GetEngineType=lambda: info[2])
        t.factory.CreateEngineType = create_engine
        t.sys.changes = []
        t.sys.edits = 0

    def open_map(self, key='WorldMap'):
        h = self.t.open(key)
        h.pos = (0, 10, 0)
        h.dim = 0
        h.frame = NS(scene=NS(cut=None), drawn=0, total=0, targets={})
        h.view.follow((0, 10, 0))
        h.view.zoom = 2
        return h

    def test_options_persist_and_validate(self):
        store = Memory()
        a = Atlas(store)
        self.assertEqual([a.options[k] for k in
                          ('radarPlayers', 'radarHostile', 'radarNeutral', 'radarPassive', 'radarRangeIndex')],
                         [1, 1, 1, 1, 1])
        a.options['radarRangeIndex'] = 3
        a.options['radarPlayers'] = 0
        a.options['radarNeutral'] = 0
        a.state()
        b = Atlas(store)
        self.assertEqual(b.options['radarRangeIndex'], 3)
        self.assertEqual(b.options['radarPlayers'], 0)
        self.assertEqual(b.options['radarNeutral'], 0)
        self.assertEqual(b.options['radarHostile'], 1)
        bad = Memory()
        bad.SetConfigData('diorama3_state', dict(
            stream=1, options=dict(radarRangeIndex=9, radarHostile=2, radarNeutral=1,
                                   zoom=99, mode=7)), False)
        c = Atlas(bad)
        self.assertEqual(c.options['radarRangeIndex'], 1)
        self.assertEqual(c.options['radarHostile'], 1)
        self.assertEqual(c.options['radarNeutral'], 1)
        self.assertEqual(c.options['zoom'], 2)
        self.assertEqual(c.options['mode'], 0)
        # Old saves without the new keys keep sensible defaults.
        old = Memory()
        old.SetConfigData('diorama3_state', dict(stream=1, options=dict(hd=1, night=1), pins=[]), False)
        d = Atlas(old)
        self.assertEqual(d.options['radarPlayers'], 1)
        self.assertEqual(d.options['radarRangeIndex'], 1)

    def test_choose_icons_priority_and_layers(self):
        from DioramaScripts.client import choose_icons
        def mob(i, kind='passive'):
            return dict(role='mob', kind=kind, key=i, dist=float(100 + i), selected=False)
        # selected waypoint comes first; players retained; near pins before mobs.
        pins = [dict(role='pin', kind='pin', key=0, dist=1.0, selected=False),
                dict(role='pin', kind='pin', key=1, dist=50.0, selected=True)]
        players = [dict(role='player', kind='player', key='p%d' % i, dist=float(i), selected=False)
                   for i in range(4)]
        mobs = [mob(i, 'hostile' if i % 2 else 'passive') for i in range(40)]
        chosen = choose_icons(mobs, pins, players, selected=1, limit=32)
        self.assertEqual(len(chosen), 32)
        roles = [c['role'] for c in chosen]
        # Layer order: all mobs, then pins, then players.
        self.assertEqual(roles, sorted(roles, key=lambda r: {'mob': 0, 'pin': 1, 'player': 2}[r]))
        keys = {(c['role'], c['key']) for c in chosen}
        self.assertIn(('pin', 1), keys)
        self.assertIn(('pin', 0), keys)
        for i in range(4):
            self.assertIn(('player', 'p%d' % i), keys)
        # Hostile mobs are kept before passive ones.
        mob_keys = [c['key'] for c in chosen if c['role'] == 'mob']
        self.assertEqual(len(mob_keys), 26)
        self.assertTrue(all(i in mob_keys for i in range(1, 40, 2)))
        self.assertIn(0, mob_keys)

    def test_slots_use_all_32_and_keep_players_and_selected(self):
        t = self.t
        h = self.open_map()
        mob_ids = ['mob%d' % i for i in range(70)]
        for i, eid in enumerate(mob_ids):
            self.positions[eid] = ((i % 41) - 20, 10, (i % 31) - 15)
            self.entities[eid] = (None, 'minecraft:zombie', 2)
        self.positions['p2'] = (2, 10, 2)
        self.entities['p2'] = (None, 'minecraft:player', 0)
        # Player is deliberately last and past the old 64-id slice.
        t.sys.game.GetEntitiesAround = lambda *a: ['me'] + mob_ids + ['p2']
        t.sys.atlas.add(0, (1, 10, 1))
        t.sys.atlas.add(0, (3, 10, 3))
        h.view.selected = 0
        h.overlay('me', (0, 10, 0), 100.0)
        self.assertEqual(len(h.icon_state), 32)
        self.assertEqual(sorted(h.icon_state), list(range(32)))
        roles = [state[0] for state in h.icon_state.values()]
        self.assertIn('player', roles)
        self.assertIn('pin', roles)
        pin_states = [i for i, s in h.icon_state.items() if s[0] == 'pin']
        self.assertEqual(len(pin_states), 2)
        self.assertIn('textures/ui/diorama_face_player',
                      [s[1] for s in h.icon_state.values() if s[0] == 'player'])
        # Layers are applied to the pooled nodes, not merely slot order.
        self.assertEqual(t.widgets['/root/map/face0'].layer, 7)
        player_slot = next(i for i, s in h.icon_state.items() if s[0] == 'player')
        self.assertEqual(t.widgets['/root/map/face%d' % player_slot].layer, 11)
        self.assertEqual(t.widgets['/root/map/m%d' % player_slot].layer, 12)
        pin_slot = pin_states[0]
        self.assertEqual(t.widgets['/root/map/face%d' % pin_slot].layer, 9)
        self.assertEqual(t.widgets['/root/map/tip%d' % pin_slot].layer, 8)

    def test_kind_toggles_and_vertical_range(self):
        t = self.t
        h = self.open_map()
        self.positions['z'] = (2, 10, 2)
        self.entities['z'] = (None, 'minecraft:zombie', 2)
        self.positions['v'] = (-2, 10, 2)
        self.entities['v'] = (None, 'minecraft:cow', 2)
        self.positions['p2'] = (3, 10, -2)
        self.entities['p2'] = (None, 'minecraft:player', 0)
        t.sys.game.GetEntitiesAround = lambda *a: ['me', 'z', 'v', 'p2']
        h.overlay('me', (0, 10, 0), 100.0)
        kinds = sorted(s[0] for s in h.icon_state.values())
        self.assertEqual(kinds, ['mob', 'mob', 'player'])
        h.opt['radarHostile'] = 0
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 100.1)
        self.assertEqual(sorted(s[0] for s in h.icon_state.values()), ['mob', 'player'])
        h.opt['radarNeutral'] = 0
        h.opt['radarPassive'] = 0
        h.opt['radarPlayers'] = 0
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 100.2)
        self.assertEqual(h.icon_state, {})
        # Vertical range 32 hides dz=33; range 64 shows it.
        h.opt['radarHostile'] = 1
        self.positions['high'] = (2, 43, 28)
        self.entities['high'] = (None, 'minecraft:zombie', 2)
        t.sys.game.GetEntitiesAround = lambda *a: ['me', 'high']
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 100.3)
        self.assertEqual(h.icon_state, {})
        h.opt['radarRangeIndex'] = 2
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 100.4)
        self.assertEqual(len(h.icon_state), 1)
        self.assertEqual(RADAR_RANGES[h.opt['radarRangeIndex']], 64)

    def test_square_area_query_and_scan_throttle(self):
        t = self.t
        h = self.open_map()
        calls = []
        t.sys.game.GetEntitiesInSquareArea = lambda *a: calls.append(('square', a)) or []
        t.sys.game.GetEntitiesAround = lambda *a: calls.append(('around', a)) or []
        h.opt['radarRangeIndex'] = 3
        h.overlay('me', (0, 10, 0), 100.0)
        self.assertEqual(len(calls), 1)
        kind, args = calls[0]
        self.assertEqual(kind, 'square')
        self.assertIsNone(args[0])
        start, end = args[1], args[2]
        for value in start + end:
            self.assertIsInstance(value, int)
        self.assertLessEqual(start[1], 10 - 128 - 4)
        self.assertGreaterEqual(end[1], 10 + 128 + 4)
        self.assertTrue(all(start[i] < end[i] for i in (0, 1, 2)))
        # Moving/view redraws within the scan interval reuse the scan.
        h.overlay('me', (0, 10, 0), 100.05)
        h.overlay('me', (0, 10, 0), 100.19)
        self.assertEqual(len(calls), 1)
        h.overlay('me', (0, 10, 0), 100.21)
        self.assertEqual(len(calls), 2)
        # Fallback path when the square-area query is unavailable.
        t.sys.game.GetEntitiesInSquareArea = None
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 100.5)
        self.assertEqual(calls[-1][0], 'around')
        self.assertGreaterEqual(calls[-1][1][1], 128)

    def test_caret_empty_string_transition(self):
        from DioramaScripts.client import caret_text
        t = self.t
        h = self.open_map()
        self.positions['mob'] = (4, 9, 4)
        self.entities['mob'] = (None, 'minecraft:zombie', 2)
        t.sys.game.GetEntitiesAround = lambda *a: ['me', 'mob']
        h.overlay('me', (0, 10, 0), 100.0)
        tag = t.widgets['/root/map/m0']
        self.assertEqual(tag.text, '')
        self.assertFalse(tag.visible)
        self.positions['mob'] = (4, 15, 4)
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 100.1)
        self.assertEqual(tag.text, u'\u25b2')
        self.assertTrue(tag.visible)
        self.positions['mob'] = (4, 5, 4)
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 100.2)
        self.assertEqual(tag.text, u'\u25bc')
        self.assertTrue(tag.visible)
        self.assertEqual(caret_text(4), u'\u25b2')
        self.assertEqual(caret_text(-4), u'\u25bc')
        self.assertEqual(caret_text(2), '')

    def test_player_names_cached_cleaned_and_overlap(self):
        from DioramaScripts.client import place_labels
        t = self.t
        h = self.open_map()
        self.positions['p2'] = (2, 10, 2)
        self.entities['p2'] = (None, 'minecraft:player', 0)
        t.sys.game.GetEntitiesAround = lambda *a: ['me', 'p2']
        calls = []

        def make_name(eid):
            calls.append(eid)
            return NS(GetName=lambda: u'\u00a7aSteve\u0007\u00a7r')
        t.factory.CreateName = make_name
        h.overlay('me', (0, 10, 0), 100.0)
        self.assertEqual(calls, ['p2'])
        label = t.widgets['/root/map/pname0']
        bg = t.widgets['/root/map/pnamebg0']
        self.assertTrue(label.visible)
        self.assertEqual(label.text, 'Steve')
        self.assertTrue(bg.visible)
        # Cached during the 2 second appearance interval.
        h.overlay('me', (0, 10, 0), 100.5)
        self.assertEqual(len(calls), 1)
        h.next_scan = 0
        h.overlay('me', (0, 10, 0), 102.1)
        self.assertEqual(len(calls), 2)
        # Formatting/control stripping also handles bytes and fallbacks.
        self.assertEqual(clean_name(u'\u00a7lName\u00a7r\u0000'), 'Name')
        self.assertEqual(clean_name(b'Bob\x07'), 'Bob')
        self.assertEqual(clean_name(None), '')
        # Overlap keeps the higher-priority (nearer/selected) label.
        cands = [dict(text=u'近', priority=1, dist=1.0, key=1, px=50, py=50, below=5, alpha=1),
                 dict(text=u'远', priority=2, dist=9.0, key=2, px=52, py=52, below=5, alpha=1)]
        placed = place_labels(cands, 200, 120)
        self.assertEqual([p['text'] for p in placed], [u'近'])
        self.assertGreaterEqual(placed[0]['tx'], 2)
        self.assertLessEqual(placed[0]['tx'] + placed[0]['w'], 198)
        # A label far away still fits inside the borders.
        far = place_labels([dict(text=u'Edge', priority=0, dist=1, key=3, px=1, py=119,
                                 below=5, alpha=1)], 200, 120)
        self.assertEqual(far[0]['tx'], 2)
        self.assertLessEqual(far[0]['ty'], 108)

    def test_radar_bounds_is_bounded(self):
        from DioramaScripts.atlas import View
        v = View(64, 48)
        v.follow((0, 10, 0))
        v.zoom = 10  # very far zoom
        start, end = radar_bounds(v, (0, 10, 0), 128)
        self.assertLessEqual(end[0] - start[0], 2 * 192 + 2)
        self.assertLessEqual(end[2] - start[2], 2 * 192 + 2)


class WaypointParity(unittest.TestCase):
    def setUp(self):
        self.t = t = harness.Integration()
        t.setUp()
        self.positions = {'me': (0, 10, 0)}
        self.entities = {}
        t.sys.game.GetEntitiesAround = lambda *a: []
        t.factory.CreatePos = lambda eid: NS(GetFootPos=lambda: self.positions.get(eid, (0, 10, 0)))
        t.factory.CreateRot = lambda eid: NS(GetRot=lambda: (0, 0))
        t.sys.changes = []
        t.sys.edits = 0
        self.clipboard = None
        t.sys.game.GetClipboardContent = lambda: self.clipboard

        def set_clipboard(text):
            self.clipboard = text
            return True
        t.sys.game.SetClipboardContent = set_clipboard

    def open_map(self, key='WorldMap'):
        h = self.t.open(key)
        h.pos = (0, 10, 0)
        h.dim = 0
        h.frame = NS(scene=NS(cut=None), drawn=0, total=0, targets={})
        h.view.follow((0, 10, 0))
        h.view.zoom = 2
        return h

    def overlay(self, h, now=100.0):
        h.overlay('me', (0, 10, 0), now)

    def test_default_names_colours_death_and_old_data(self):
        a = Atlas(Memory())
        i0 = a.add(0, (1, 2, 3))
        i1 = a.add(0, (4, 5, 6))
        p0, p1 = a.pins[i0], a.pins[i1]
        self.assertEqual(a.name(p0), u'路标 1')
        self.assertEqual(a.name(p1), u'路标 2')
        self.assertIn(a.color_index(p0), range(9))
        self.assertEqual(a.color(p0), PALETTE[a.color_index(p0)])
        death = a.add(0, (7, 8, 9), True)
        pd = a.pins[death]
        self.assertRegex(a.name(pd), u'^死亡 \\d\\d:\\d\\d$')
        self.assertEqual(a.color_index(pd), 11)
        self.assertEqual(a.color(pd), (96, 100, 108))
        explicit = a.add(0, (10, 11, 12), name=u'§aHome\x00', color_index=5)
        pe = a.pins[explicit]
        self.assertEqual(a.name(pe), 'Home')
        self.assertEqual(a.color_index(pe), 5)
        self.assertEqual(a.color(pe), PALETTE[5])
        # Invalid saved colour falls back instead of crashing.
        self.assertEqual(a.color_index([0, 1, 2, 3, 0, 0]), 0)
        self.assertEqual(a.color_index([0, 1, 2, 3, 1, 0]), 11)

    def test_pin_position_edge_clamp(self):
        from DioramaScripts.mapping import pin_position, pin_segment
        from DioramaScripts.atlas import View
        v = View(40, 40)
        v.u = v.v = 0
        v.zoom = 2
        x, y, size, clamped, angle = pin_position(v, (0, 0, 0), 2, False)
        self.assertFalse(clamped)
        self.assertEqual(size, 10.0)
        self.assertAlmostEqual(x, v.screen((0.5, 0, 0.5))[0])
        self.assertAlmostEqual(y, v.screen((0.5, 0, 0.5))[1])
        x, y, size, clamped, angle = pin_position(v, (1000, 0, 0), 2, False)
        self.assertTrue(clamped)
        self.assertAlmostEqual(size, 8.5)
        self.assertAlmostEqual(x, 36.0, places=2)
        self.assertAlmostEqual(angle, 0.0, places=3)
        self.assertTrue(0 <= x <= 40 and 0 <= y <= 40)
        # Fullscreen disc is 14 and clamps with the same inset formula.
        x, y, size, clamped, angle = pin_position(v, (0, 0, 1000), 4, True)
        self.assertTrue(clamped)
        self.assertAlmostEqual(size, 14.0*.85)
        self.assertAlmostEqual(y, 20 + (20 - 2.5), places=2)
        seg1 = pin_segment(v, 36.0, 20.0, 2, False)
        seg2 = pin_segment(v, 36.0, 20.4, 2, False)
        seg3 = pin_segment(v, 20.0, 4.0, 2, False)
        self.assertEqual(seg1, seg2)
        self.assertNotEqual(seg1, seg3)

    def test_edge_arrows_aggregate_selected_and_expose_name_rules(self):
        t = self.t
        h = self.open_map()
        atlas = t.sys.atlas
        atlas.add(0, (1000, 10, 0))   # clamped right (not selected)
        atlas.add(0, (1001, 10, 0))   # same edge segment (selected)
        atlas.add(0, (5, 10, 0))      # inside view
        h.view.selected = 1
        self.overlay(h, 100.0)
        pin_states = [(i, st) for i, st in h.icon_state.items() if st[0] == 'pin']
        # Right-edge pair aggregates to one; inside plus selected edge = 2 icons.
        self.assertEqual(len(pin_states), 2)
        clamped = [st for i, st in pin_states if st[8] is not None]
        self.assertEqual(len(clamped), 1)
        state = clamped[0]
        self.assertAlmostEqual(state[7], 14.0*.85)
        self.assertEqual(state[1], 'textures/ui/diorama_disc')
        tip_sprite, tip_color, tip_center, tip_size = state[8]
        self.assertTrue(tip_sprite.startswith('textures/ui/diorama_pinarrow'))
        self.assertGreaterEqual(tip_size, 6.0)
        slot = next(i for i, st in pin_states if st[8] is not None)
        tw = t.widgets['/root/map/tip%d' % slot]
        self.assertTrue(tw.visible)
        self.assertEqual(tw.sprite, tip_sprite)
        inside = next(st for i, st in pin_states if st[8] is None)
        self.assertAlmostEqual(inside[7], 14.0)
        # Waypoint names: selected or sufficiently zoomed, never while clamped.
        h.view.selected = 1
        self.overlay(h, 100.1)
        # Only the inside pin (name 路标 3) shows; selected clamped pin does not.
        self.assertEqual([v[0] for v in h.name_state.values()], [u'路标 3'])
        # Keep only the inside pin and exercise the zoom/selection name rules.
        atlas.pins = [p for p in atlas.pins if p[1] == 5]
        h.view.selected = 0
        self.overlay(h, 100.2)
        self.assertIn(0, h.name_state)
        self.assertEqual(t.widgets['/root/map/pname0'].text, u'路标 3')
        h.view.selected = None
        self.overlay(h, 100.3)
        self.assertIn(0, h.name_state)  # unclamped + effective zoom >= 2
        h.view.zoom = 4                 # effective zoom 4/4 = 1
        self.overlay(h, 100.4)
        self.assertEqual(h.name_state, {})
        self.assertFalse(t.widgets['/root/map/pname0'].visible)
        h.view.selected = 0             # selected still shows its name
        self.overlay(h, 100.5)
        self.assertIn(0, h.name_state)

    def test_colour_picker_ui_persists(self):
        t = self.t
        h = self.open_map()
        idx = t.sys.atlas.add(0, (2, 10, 2))
        h.view.selected = idx
        t.click('pintab')
        # Selecting a swatch writes colors, state, and moves the on-marker.
        t.click('color5')
        self.assertEqual(t.sys.atlas.colors[t.sys.atlas.pin_key(t.sys.atlas.pins[idx])], 5)
        self.assertTrue(t.widgets['/root/color5/on'].visible)
        self.assertFalse(t.widgets['/root/color0/on'].visible)
        reloaded = Atlas(t.storage)
        self.assertEqual(reloaded.colors[reloaded.pin_key(reloaded.pins[idx])], 5)
        t.click('color15')
        self.assertTrue(t.widgets['/root/color15/on'].visible)
        self.assertFalse(t.widgets['/root/color5/on'].visible)
        # Delete confirmation still needs two clicks and cleans colors/names.
        t.click('delete')
        self.assertEqual(len(t.sys.atlas.pins), 1)
        t.click('delete')
        self.assertEqual(len(t.sys.atlas.pins), 0)
        self.assertEqual(t.sys.atlas.colors, {})

    def test_xaero_text_codec_and_limits(self):
        from DioramaScripts.atlas import (format_xaero, parse_xaero, xaero_encode,
                                          xaero_decode, xaero_color_index, xaero_palette_index,
                                          PALETTE, XAERO_COLORS)
        special = u'家-东_区:1*'
        self.assertEqual(xaero_decode(xaero_encode(special)), special)
        color = PALETTE[5]
        line = format_xaero(special, u'家东', -120, 64, -28, color, 0)
        self.assertTrue(line.startswith('xaero-waypoint:'))
        self.assertLessEqual(len(line), 256)
        self.assertEqual(line.split(':')[0], 'xaero-waypoint')
        parsed = parse_xaero(u'[Player] ' + line)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed['name'], special)
        self.assertEqual(parsed['initials'], u'家东')
        self.assertEqual((parsed['x'], parsed['y'], parsed['z']), (-120, 64, -28))
        self.assertEqual(parsed['dimension'], 0)
        self.assertEqual(parsed['color'], xaero_color_index(color))
        self.assertEqual(parsed['palette'], xaero_palette_index(parsed['color']))
        self.assertIn(parsed['palette'], range(16))
        for dim, tag in ((1, 'the-nether'), (2, 'the-end')):
            shared = parse_xaero(format_xaero('N', 'N', 1, 2, 3, color, dim))
            self.assertEqual(shared['dimension'], dim)
            self.assertIn('Internal-%s-waypoints' % tag,
                          format_xaero('N', 'N', 1, 2, 3, color, dim))
        self.assertIsNone(format_xaero('X', 'X', 1, 2, 3, color, 99))
        # Unknown y formats as ~ and imports as None.
        unknown = parse_xaero(format_xaero('Air', 'A', 8, None, 9, color, 0))
        self.assertIsNone(unknown['y'])
        self.assertIn(':8:~:9:', format_xaero('Air', 'A', 8, None, 9, color, 0))
        # Limits and malformed input.
        self.assertEqual(parse_xaero(u'xaero-waypoint:Home:H:120:64:-28:10:false:0:Internal-overworld-waypoints')['name'],
                         'Home')
        self.assertIsNone(parse_xaero(u'xaero-waypoint:Home:H:30000001:64:0:10:false:0:Internal-overworld-waypoints'))
        self.assertIsNone(parse_xaero(u'xaero-waypoint:Home:H:0:5000:0:10:false:0:Internal-overworld-waypoints'))
        self.assertIsNone(parse_xaero(u'xaero-waypoint:Home:H:0:64:0:16:false:0:Internal-overworld-waypoints'))
        self.assertIsNone(parse_xaero(u'xaero-waypoint:Home:H:0:64:0:10:false:0:Internal-dim%minecraft$overworld-waypoints'))
        self.assertIsNone(parse_xaero(u'xaero-waypoint:' + u'A'*200 + u':H:0:64:0:10:false:0:Internal-overworld-waypoints'))
        self.assertIsNone(parse_xaero(u'not a share line'))
        self.assertIsNone(parse_xaero(u'xaero-waypoint:Home:H:0:64:0:10:false:0:Internal-overworld-waypoints ' + u'x'*2000))
        self.assertIsNone(parse_xaero(None))
        self.assertIsNone(format_xaero('X', 'X', 30000001, 2, 3, color, 0))
        self.assertIsNone(format_xaero('X', 'X', 1, 5000, 3, color, 0))
        # Name sanitising, truncation and initials filtering on import.
        dirty = u'xaero-waypoint:§a' + (u'长'*40) + u':a1b2%3:0:64:0:10:false:0:Internal-overworld-waypoints'
        got = parse_xaero(dirty)
        self.assertEqual(len(got['name']), 32)
        self.assertEqual(got['initials'], 'A1')
        self.assertEqual(xaero_color_index((255, 255, 255)), 15)
        self.assertEqual(xaero_color_index((0, 0, 170)), 1)
        self.assertEqual(XAERO_COLORS[xaero_color_index((0, 0, 170))], (0, 0, 170))
        long_name = '-'*32
        long_line = format_xaero(long_name, 'L', 0, 0, 0, color, 0)
        self.assertIsNotNone(long_line)
        self.assertLessEqual(len(long_line), 256)
        self.assertEqual(parse_xaero(long_line)['name'], long_name)

    def test_share_and_paste_preview_confirm(self):
        from DioramaScripts.atlas import (parse_xaero, PALETTE, xaero_color_index,
                                          xaero_palette_index)
        t = self.t
        h = self.open_map()
        idx = t.sys.atlas.add(0, (5, 10, 5), name=u'家', color_index=3)
        h.view.selected = idx
        t.click('share')
        self.assertTrue(self.clipboard.startswith('xaero-waypoint:'))
        shared = parse_xaero(self.clipboard)
        self.assertEqual((shared['name'], shared['x'], shared['z'], shared['y']),
                         (u'家', 5, 5, 10))
        self.assertEqual(shared['palette'],
                         xaero_palette_index(xaero_color_index(PALETTE[3])))
        # Xaero paste previews first and only adds on the confirming second press.
        self.clipboard = u'xaero-waypoint:Home:H:20:70:-30:12:false:0:Internal-overworld-waypoints'
        before = len(t.sys.atlas.pins)
        t.click('paste')
        self.assertEqual(len(t.sys.atlas.pins), before)
        self.assertIn(u'预览', h.notice)
        self.assertIn('Home', h.notice)
        t.click('paste')
        self.assertEqual(len(t.sys.atlas.pins), before + 1)
        added = t.sys.atlas.pins[-1]
        self.assertEqual(added[:4], [0, 20, 70, -30])
        self.assertEqual(t.sys.atlas.name(added), 'Home')
        self.assertEqual(h.view.selected, len(t.sys.atlas.pins) - 1)
        h.frame = NS(scene=NS(cut=None), drawn=0, total=0, targets={})
        # y=~ previews the current height and uses it when confirmed.
        self.clipboard = u'xaero-waypoint:Air:A:8:~:9:15:false:0:Internal-overworld-waypoints'
        t.click('paste')
        self.assertIn(u'高度未知', h.notice)
        self.assertIn(u'Y=10', h.notice)
        t.click('paste')
        air = t.sys.atlas.pins[-1]
        self.assertEqual(air[:4], [0, 8, 10, 9])
        # Wrong dimension, local bounds and malformed text are rejected.
        count = len(t.sys.atlas.pins)
        for text in (
            u'xaero-waypoint:Nether:N:1:64:1:10:false:0:Internal-the-nether-waypoints',
            u'xaero-waypoint:High:H:1:2000:1:10:false:0:Internal-overworld-waypoints',
            u'xaero-waypoint:Home:H:1:64:1:10:false:0:Internal-overworld-waypoints ' + u'x'*1500,
        ):
            self.clipboard = text
            t.click('paste')
            self.assertEqual(len(t.sys.atlas.pins), count)
            if 'the-nether' in text:
                self.assertIn(u'其他维度', h.notice)
        # Diorama coordinate paste keeps its immediate import behaviour.
        self.clipboard = u'Diorama D0 [1, 2, 3]'
        t.click('paste')
        self.assertEqual(t.sys.atlas.pins[-1][:4], [0, 1, 2, 3])
        # No auto-execute: clipboard commands are never run, only stored.
        self.clipboard = u'/tp @s 1 2 3'
        count = len(t.sys.atlas.pins)
        t.click('paste')
        self.assertEqual(len(t.sys.atlas.pins), count)

    def test_ui_layers_and_palette_source(self):
        from ui_builder import ui, PALETTE as UI_PALETTE
        from DioramaScripts.atlas import PALETTE
        self.assertEqual(UI_PALETTE, PALETTE)
        hud_root = ui()['MapHUD']['controls'][0]['root']['controls']
        hud = next(row['map'] for row in hud_root if 'map' in row)['controls']
        by = {k: v for row in hud for k, v in row.items()}
        self.assertGreater(by['compassN']['layer'], by['needle']['layer'])
        world_root = ui()['WorldMap']['controls'][0]['root']['controls']
        world = next(row['map'] for row in world_root if 'map' in row)['controls']
        wby = {k: v for row in world for k, v in row.items()}
        self.assertGreater(wby['pname0']['layer'], wby['pnamebg0']['layer'])
        self.assertEqual(len([k for k in wby if k.startswith('tip')]), 32)
        self.assertEqual(len([k for k in wby if k.startswith('pname') and not k.startswith('pnamebg')]), 8)


class CaveParity(unittest.TestCase):
    def test_big_cave_and_transparent_roof(self):
        from test_map import World
        from DioramaScripts.mapping import layer_info, cave_observation
        w = World()
        for y in range(20, 26):
            w.put(0, y, 0, 'stone')
        # A tall cave ceiling used to be missed by the old 2..9 window.
        self.assertEqual(layer_info(w, 0, (0, 1, 0), 0, 0), ('d0_c4', 4, False))
        glass = World()
        for y in (3, 4):
            for x in range(-1, 2):
                for z in range(-1, 2):
                    glass.put(x, y, z, 'glass' if y == 3 else 'leaves')
        self.assertEqual(layer_info(glass, 0, (0, 1, 0), 0, 0), ('d0_s', None, False))
        self.assertFalse(cave_observation(glass, 0, (0, 1, 0)))

    def test_neighbour_roof_consensus(self):
        from test_map import World
        from DioramaScripts.mapping import cave_observation
        thin = World()
        thin.put(0, 6, 0, 'stone')
        # One block of stone overhead is not a cave roof.
        self.assertFalse(cave_observation(thin, 0, (0, 1, 0)))
        cave = World()
        for x in (-1, 0, 1):
            for z in (-1, 0, 1):
                for y in range(4, 12):
                    cave.put(x, y, z, 'stone')
        self.assertTrue(cave_observation(cave, 0, (0, 1, 0)))
        # Centre covered, only one of four cardinal neighbours covered -> rejected.
        overhang = World()
        for x, z in ((0, 0), (0, -1)):
            for y in range(4, 12):
                overhang.put(x, y, z, 'stone')
        self.assertFalse(cave_observation(overhang, 0, (0, 1, 0)))

    def test_hysteresis_unknown_manual_and_teleport(self):
        from test_map import World
        from DioramaScripts.mapping import CaveDetector
        cave = World()
        for x in (-1, 0, 1):
            for z in (-1, 0, 1):
                for y in range(4, 12):
                    cave.put(x, y, z, 'stone')
        open_sky = World()
        d = CaveDetector()
        # First covered reading does not flip yet; second one enters the cave.
        self.assertEqual(d.update(cave, 0, (0, 1, 0), 0, 0, now=0)[0], 'd0_s')
        self.assertEqual(d.update(cave, 0, (0, 1, 0), 0, 0, now=1)[0], 'd0_c4')
        # Unknown readings keep the current cave slice.
        unknown = World()
        unknown.GetTopBlockHeight = lambda p: None
        self.assertEqual(d.update(unknown, 0, (0, 1, 0), 0, 0, now=2)[0], 'd0_c4')
        # Needs three consecutive open readings to leave.
        self.assertEqual(d.update(open_sky, 0, (0, 1, 0), 0, 0, now=3)[0], 'd0_c4')
        self.assertEqual(d.update(open_sky, 0, (0, 1, 0), 0, 0, now=4)[0], 'd0_c4')
        self.assertEqual(d.update(open_sky, 0, (0, 1, 0), 0, 0, now=5)[0], 'd0_s')
        # Manual overrides always win.
        self.assertEqual(d.update(open_sky, 0, (0, 1, 0), 2, 4, now=6)[0], 'd0_c8')
        self.assertEqual(d.update(cave, 0, (0, 1, 0), 1, 0, now=7)[0], 'd0_s')
        # Teleporting into a cave starts fresh (no stale old state) and
        # switching dimensions resets the hysteresis.
        d.update(cave, 0, (0, 1, 0), 0, 0, now=8)
        d.update(cave, 0, (0, 1, 0), 0, 0, now=9)
        self.assertEqual(d.update(open_sky, 0, (200, 1, 0), 0, 0, now=10)[0], 'd0_s')
        # Unknown block reads inside a tall column are also unknown.
        partial = World()
        partial.put(0, 20, 0, 'stone')
        partial.GetBlock = lambda p: None
        from DioramaScripts.mapping import column_covered
        self.assertIsNone(column_covered(partial, 0, 1, 0))


if __name__ == '__main__':
    unittest.main()


class FogParity(unittest.TestCase):
    def test_palettes_world_anchor_and_time(self):
        from DioramaScripts import fog
        surf = fog.sample_point(0, 0, 4.0, False, False, 0.0, unit=4, known=0.0)
        self.assertGreater(surf[0], 170)
        self.assertGreaterEqual(surf[2], surf[0])
        self.assertLess(surf[2], 255)
        cave = fog.sample_point(0, 0, 4.0, True, False, 0.0, unit=4, known=0.0)
        self.assertLess(max(cave), 100)
        self.assertGreaterEqual(cave[2], cave[0])
        # Deterministic, world-anchored, and slow drift over time.
        a = fog.sample_point(100.5, -42.25, 4.0, False, False, 0.0, unit=4, known=0.0)
        b = fog.sample_point(100.5, -42.25, 4.0, False, False, 0.0, unit=4, known=0.0)
        self.assertEqual(a, b)
        later = fog.sample_point(100.5, -42.25, 4.0, False, False, 300.0, unit=4, known=0.0)
        self.assertNotEqual(a, later)
        other = fog.sample_point(0.0, 0.0, 4.0, False, False, 0.0, unit=4, known=0.0)
        self.assertNotEqual(a, other)
        # Two layers fast mode is still in the same palette.
        fast = fog.sample_point(0, 0, 4.0, False, True, 0.0, unit=4, known=0.0)
        self.assertGreater(fast[0], 170)
        self.assertLess(fast[2], 255)

    def test_soft_edge_rounding_and_cave_tunnel(self):
        from DioramaScripts import fog
        surface = fog.FogField(32, 24, 0, 0, 4.0, False, False, 10.0, unit=4)
        for y in range(6, 18):
            for x in range(8, 24):
                surface.mark(x, y)
        near_edge = surface.color(7, 12)
        deep = surface.color(0, 0)
        self.assertLess(sum(near_edge), sum(deep))
        # Corners of a small known block are rounded off on the surface.
        small = fog.FogField(16, 16, 0, 0, 4.0, False, False, 10.0, unit=4)
        cave_small = fog.FogField(16, 16, 0, 0, 4.0, True, False, 10.0, unit=4)
        for field in (small, cave_small):
            for y in range(6, 9):
                for x in range(6, 9):
                    field.mark(x, y)
            field._build_soft()
        self.assertLess(small.soft[6 * 16 + 6], cave_small.soft[6 * 16 + 6])
        self.assertEqual(cave_small.grid[6 * 16 + 6], 1)
        # A one-cell cave tunnel stays solid; cave fog does not erode it.
        tunnel = fog.FogField(32, 24, 0, 0, 4.0, True, False, 10.0, unit=4)
        for x in range(4, 28):
            tunnel.mark(x, 12)
        tunnel._build_soft()
        self.assertGreater(tunnel.soft[12 * 32 + 16], 0.3)
        self.assertLess(sum(tunnel.color(16, 13)), sum(deep) + 20)

    def test_soft_cache_matches_fresh_build(self):
        from DioramaScripts import fog
        def build():
            field = fog.FogField(32, 24, 0, 0, 4.0, False, False, 10.0, unit=4)
            for y in range(6, 18):
                for x in range(8, 24):
                    field.mark(x, y)
            field._build_soft()
            return field
        fog._SOFT_CACHE.clear()
        a = build()
        first = list(a.soft)
        b = build()
        self.assertIs(a.soft, b.soft)
        fog._SOFT_CACHE.clear()
        c = build()
        self.assertEqual(first, c.soft)
        c.mark(0, 0)
        c.soft = None
        c._build_soft()
        self.assertEqual(len(c.soft), 32 * 24)

    def test_live_unknown_fog_and_switch(self):
        t = harness.Integration()
        t.setUp()
        base = t.sys.blocks
        class Partial(object):
            def GetTopBlockHeight(self, p):
                x, z = p
                if -46 <= x <= 4 and -40 <= z <= 8:
                    return base.GetTopBlockHeight(p)
                return None
            def GetBlock(self, p):
                return base.GetBlock(p)
        t.sys.blocks = Partial()
        h = t.open('MapHUD')
        h.view.follow((0, 1, 0))
        # Render the base map (no HD dependency).
        for _ in range(400):
            h.step()
            if h.job is None:
                break
        unknown = [(i, j) for i in range(h.view.w) for j in range(h.view.h)
                   if h.frame.cell(i, j)[1] is None]
        known = [(i, j) for i in range(h.view.w) for j in range(h.view.h)
                 if h.frame.cell(i, j)[1] is not None]
        self.assertTrue(unknown)
        self.assertTrue(known)
        for i, j in unknown[:20]:
            rgb, hit, tex = h.frame.cell(i, j)
            self.assertIsNone(hit)
            self.assertGreater(rgb[0], 150)
            self.assertGreaterEqual(rgb[2], rgb[0])
        self.assertTrue(h.frame.fog_anim)
        self.assertLess(h.next_delay(), 0.7)
        # Turning fog off keeps the unknown area a neutral dark cover.
        h.opt['fog'] = 0
        h.invalidate()
        for _ in range(400):
            h.step()
            if h.job is None:
                break
        from DioramaScripts import fog
        for i, j in unknown[:20]:
            self.assertEqual(h.frame.cell(i, j), (fog.DARK, None, 0))
        self.assertFalse(h.frame.fog_anim)
        self.assertEqual(h.next_delay(), 1.2)


class WaypointExtras(unittest.TestCase):
    def setUp(self):
        self.t = t = harness.Integration()
        t.setUp()
        self.positions = {'me': (0, 10, 0)}
        t.factory.CreatePos = lambda eid: NS(GetFootPos=lambda: self.positions.get(eid, (0, 10, 0)))
        t.factory.CreateRot = lambda eid: NS(GetRot=lambda: (0, 0))
        t.sys.game.GetEntitiesAround = lambda *a: []
        t.sys.changes = []
        t.sys.edits = 0
        self.clipboard = None
        t.sys.game.GetClipboardContent = lambda: self.clipboard
        def set_clipboard(text):
            self.clipboard = text
            return True
        t.sys.game.SetClipboardContent = set_clipboard

    def open_map(self, key='WorldMap'):
        h = self.t.open(key)
        h.pos = (0, 10, 0)
        h.dim = 0
        h.frame = NS(scene=NS(cut=None), drawn=0, total=0, targets={})
        h.view.follow((0, 10, 0))
        h.view.zoom = 2
        return h

    def test_custom_initials_persist_and_share(self):
        from DioramaScripts.atlas import parse_xaero
        t = self.t
        h = self.open_map()
        # Xaero paste confirmation stores the shared initials (max 2, upper).
        self.clipboard = u'xaero-waypoint:Home:xy1:5:10:5:3:false:0:Internal-overworld-waypoints'
        t.click('paste')
        self.clipboard = u'xaero-waypoint:Home:xy1:5:10:5:3:false:0:Internal-overworld-waypoints'
        t.click('paste')
        self.assertEqual(len(t.sys.atlas.pins), 1)
        pin = t.sys.atlas.pins[0]
        self.assertEqual(t.sys.atlas.stored_initials(pin), 'XY')
        h.frame = NS(scene=NS(cut=None), drawn=0, total=0, targets={})
        h.view.selected = 0
        h.overlay('me', (0, 10, 0), 100.0)
        state = [s for s in h.icon_state.values() if s[0] == 'pin'][0]
        self.assertEqual(state[3], 'XY')
        # Renaming keeps custom initials; they survive a reload.
        t.sys.atlas.rename(pin, u'我的家')
        reloaded = Atlas(t.storage)
        self.assertEqual(reloaded.stored_initials(pin), 'XY')
        self.assertEqual(reloaded.name(pin), u'我的家')
        h.overlay('me', (0, 10, 0), 100.1)
        t.click('share')
        shared = parse_xaero(self.clipboard)
        self.assertEqual(shared['initials'], 'XY')
        self.assertEqual(shared['name'], u'我的家')
        # Deleting cleans the stored initials.
        h.frame = NS(scene=NS(cut=None), drawn=0, total=0, targets={})
        t.click('delete')
        t.click('delete')
        self.assertEqual(t.sys.atlas.pins, [])
        self.assertEqual(t.sys.atlas.initials, {})

    def test_hide_toggle_persists_and_skips_overlay(self):
        t = self.t
        h = self.open_map()
        idx = t.sys.atlas.add(0, (2, 10, 2))
        h.view.selected = idx
        t.click('pintab')
        h.overlay('me', (0, 10, 0), 100.0)
        self.assertTrue(any(s[0] == 'pin' for s in h.icon_state.values()))
        self.assertTrue(t.widgets['/root/hide'].visible)
        t.click('hide')
        self.assertFalse(t.sys.atlas.visible(t.sys.atlas.pins[idx]))
        self.assertEqual(t.widgets['/root/hide/title'].text, u'显示')
        self.assertEqual(Atlas(t.storage).hidden, {t.sys.atlas.pin_key(t.sys.atlas.pins[idx])})
        h.overlay('me', (0, 10, 0), 100.1)
        self.assertFalse(any(s[0] == 'pin' for s in h.icon_state.values()))
        t.click('hide')
        self.assertTrue(t.sys.atlas.visible(t.sys.atlas.pins[idx]))
        self.assertEqual(t.widgets['/root/hide/title'].text, u'隐藏')
        h.overlay('me', (0, 10, 0), 100.2)
        self.assertTrue(any(s[0] == 'pin' for s in h.icon_state.values()))
        # Hidden state is cleaned on delete; old saves without it still load.
        old = Memory()
        old.SetConfigData('diorama3_state', dict(stream=1, pins=[[0, 2, 10, 2, 0]]), False)
        a = Atlas(old)
        self.assertTrue(a.visible(a.pins[0]))
        t.sys.atlas.set_visible(t.sys.atlas.pins[idx], False)
        h.frame = NS(scene=NS(cut=None), drawn=0, total=0, targets={})
        t.click('delete')
        t.click('delete')
        self.assertEqual(t.sys.atlas.hidden, set())

    def test_layout_shared_and_long_press_waypoint(self):
        from DioramaScripts.layout import Layout
        from unittest.mock import patch
        L = Layout(True)
        self.assertEqual((L.view_w, L.view_h, L.unit), (64, 48, 4))
        self.assertEqual(L.map_rect(), (L.map_x, L.map_y, 256, 192))
        self.assertEqual(L.touch_cell(0, 0), (0, 0))
        self.assertEqual(L.touch_cell(L.map_w - 1, L.map_h - 1), (63, 47))
        self.assertIsNone(L.touch_cell(-1, 5))
        self.assertIsNone(L.touch_cell(1, L.map_h))
        small = Layout(False)
        self.assertEqual((small.view_w, small.view_h, small.unit), (40, 40, 2))
        t = self.t
        h = self.open_map()
        t.click('tools')
        self.assertTrue(h.drawer_open)
        h.overlay('me', (0, 10, 0), 100.0)
        h.frame.targets[(h.view.w // 2, h.view.h // 2)] = (1, 10, 1)
        cx, cy = (h.view.w // 2) * h.unit + 2, (h.view.h // 2) * h.unit + 2
        with patch.object(t.client.time, 'time', return_value=100.0):
            h.down(dict(TouchPosX=cx, TouchPosY=cy))
        h.poll_long_press(100.2)
        self.assertEqual(t.sys.atlas.pins, [])
        h.poll_long_press(100.5)
        self.assertEqual(len(t.sys.atlas.pins), 1)
        self.assertEqual(t.sys.atlas.pins[0][:4], [0, 1, 10, 1])
        # Moving past 6 logical units turns the gesture into a drag.
        with patch.object(t.client.time, 'time', return_value=101.0):
            h.down(dict(TouchPosX=40, TouchPosY=40))
            h.move(dict(TouchPosX=60, TouchPosY=60))
        h.poll_long_press(102.0)
        self.assertEqual(len(t.sys.atlas.pins), 1)
        h.release({})
        self.assertIsNone(h.press)
