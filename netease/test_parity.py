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


if __name__ == '__main__':
    unittest.main()
