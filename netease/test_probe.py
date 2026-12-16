"""Offline checks for the device probe build and pure probe helpers."""
import json
import os
import sys
import types
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'behavior_pack'))
import DioramaScripts.probe as probe
from build import build, ROOT, NAME


class FakeLabel(object):
    def __init__(self):
        self.text = ''

    def asLabel(self):
        return self

    def SetText(self, text):
        self.text = text


class FakeImage(object):
    def __init__(self, fail=None):
        self.calls = []
        self.fail = fail or {}

    def SetSprite(self, path):
        if 'sprite' in self.fail:
            raise RuntimeError('sprite failed')
        self.calls.append(('sprite', path))

    def SetSpriteUV(self, pos):
        if 'uv' in self.fail:
            raise RuntimeError('uv failed')
        self.calls.append(('uv', pos))

    def SetSpriteUVSize(self, size):
        if 'uvsize' in self.fail:
            raise RuntimeError('uvsize failed')
        self.calls.append(('uvsize', size))


class FakeDoll(object):
    def __init__(self, result=True, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def RenderEntity(self, params):
        self.calls.append(params)
        if self.error:
            raise self.error
        return self.result


class FakeNode(object):
    def __init__(self, doll):
        self.doll = doll

    def asNeteasePaperDoll(self):
        return self.doll


class ProbeTests(unittest.TestCase):
    def test_rule_codes_and_parse(self):
        self.assertEqual(probe.rule_matches('hello'), [])
        self.assertEqual(probe.rule_matches(u'xx ' + probe.FAIR_PLAY + u' yy'), ['fair'])
        state = probe.parse_rules(u'a' + probe.FAIR_PLAY + u'b')
        self.assertTrue(state['fair'])
        self.assertFalse(state['nether'])
        state = probe.parse_rules(u'x' + probe.NETHER_ALLOWED + u'y', state)
        self.assertTrue(state['nether'])
        state = probe.parse_rules(u'z' + probe.NO_MINIMAP, state)
        self.assertTrue(state['nominimap'])
        state = probe.parse_rules(u'q' + probe.RESET, state)
        self.assertEqual(state, {'fair': False, 'nether': False, 'nominimap': False})
        # dict/list event payloads are searched too
        self.assertEqual(probe.rule_matches({'message': u'ok ' + probe.FAIR_PLAY}), ['fair'])
        self.assertEqual(probe.text_of(b'abc'), 'abc')

    def test_light_helpers(self):
        points = dict(probe.light_points((10, 64, -3)))
        self.assertEqual(len(points), 12)
        self.assertEqual(points['grid_0_0'], (10, 65, -3))
        self.assertEqual(points['grid_-1_1'], (9, 65, -2))
        self.assertEqual(points['above2'], (10, 66, -3))
        self.assertEqual(points['below'], (10, 63, -3))
        data = {'time': 6000, 'pos': [10, 64, -3], 'dim': 0,
                'grid': [1, 2, 3, 4, 5, 6, 7, 8, 9],
                'above2': 0, 'above3': 0, 'below': 1,
                'sky_api': True, 'sky': [1] * 9,
                'blocks': {'foot': 'minecraft:stone:0'}}
        short = probe.format_light_short(data)
        self.assertIn('6000', short)
        self.assertIn('1 2 3 / 4 5 6 / 7 8 9', short)
        detail = probe.format_light_detail(data)
        self.assertIn('sky=', detail)
        self.assertIn('foot=minecraft:stone:0', detail)
        self.assertIn('尚未', probe.format_light_short(None))

    def test_doll_plan_and_render_fallback(self):
        local, remotes = probe.doll_plan('me', ['me', 'b', 'a', 'b', 'c', 'd', 'e'], 4)
        self.assertEqual(local, 'me')
        self.assertEqual(remotes, ['b', 'a', 'c', 'd'])
        ok, detail = probe.render_doll(None, 'me')
        self.assertFalse(ok)
        self.assertEqual(detail, 'no-control')
        node = FakeNode(FakeDoll(True))
        ok, detail = probe.render_doll(node, 'p1', scale=2.0)
        self.assertTrue(ok)
        self.assertEqual(detail, 'ok')
        self.assertEqual(node.doll.calls[0]['entity_id'], 'p1')
        self.assertEqual(node.doll.calls[0]['scale'], 2.0)
        node = FakeNode(FakeDoll(False))
        ok, detail = probe.render_doll(node, 'p2')
        self.assertFalse(ok)
        self.assertEqual(detail, 'false')
        node = FakeNode(FakeDoll(True, RuntimeError('boom')))
        ok, detail = probe.render_doll(node, 'p3')
        self.assertFalse(ok)
        self.assertIn('error:', detail)

    def test_apply_face_and_failures(self):
        img = FakeImage()
        ok, detail = probe.apply_face(img, 'textures/entity/cow/cow_v2', (6, 6, 8, 8))
        self.assertTrue(ok)
        self.assertEqual(detail, 'sprite+uv+uvsize')
        self.assertEqual(img.calls, [('sprite', 'textures/entity/cow/cow_v2'),
                                     ('uv', (6, 6)), ('uvsize', (8, 8))])
        ok, detail = probe.apply_face(FakeImage({'uv': 1}), 'p', (0, 0, 8, 8))
        self.assertFalse(ok)
        self.assertIn('error:', detail)
        ok, detail = probe.apply_face(None, 'p', (0, 0, 8, 8))
        self.assertFalse(ok)

    def test_server_sample_light(self):
        from types import SimpleNamespace as NS
        server = probe.ProbeServer.__new__(probe.ProbeServer)
        server.level = 0
        server.factory = NS(
            CreatePos=lambda pid: NS(GetFootPos=lambda: (10, 64, -3)),
            CreateDimension=lambda pid: NS(GetEntityDimensionId=lambda: 0),
            CreateTime=lambda level: NS(GetTime=lambda: 6000))
        calls = []
        server.blocks = NS(
            GetBlockLightLevel=lambda pos, dim: (calls.append(pos), 7)[1],
            GetBlockNew=lambda pos, dim: {'name': 'minecraft:stone', 'aux': 0},
            GetBlockSkyLight=lambda pos, dim: 5)
        data = server.sample_light('me')
        self.assertEqual(data['pos'], [10, 64, -3])
        self.assertEqual(data['dim'], 0)
        self.assertEqual(data['time'], 6000)
        self.assertEqual(len(data['grid']), 9)
        self.assertEqual(len(calls), 12)
        self.assertEqual(data['grid'][4], 7)
        self.assertEqual(data['above2'], 7)
        self.assertEqual(data['below'], 7)
        self.assertTrue(data['sky_api'])
        self.assertEqual(data['sky'], [5] * 9)
        self.assertEqual(data['blocks']['foot'], 'minecraft:stone:0')
        # Unknown/unloaded values become None, never a false zero.
        server.blocks = NS(GetBlockLightLevel=lambda pos, dim: None,
                           GetBlockNew=lambda pos, dim: None)
        data = server.sample_light('me')
        self.assertEqual(data['grid'], [None] * 9)
        self.assertIsNone(data['blocks']['foot'])

    def test_build_normal_and_probe_pack(self):
        normal = build()
        with zipfile.ZipFile(normal) as z:
            self.assertIn('behavior_pack/DioramaScripts/probe_config.py', z.namelist())
            cfg = z.read('behavior_pack/DioramaScripts/probe_config.py').decode()
            self.assertIn('ENABLED = False', cfg)
            self.assertNotIn('resource_pack/ui/diorama_probe.json', z.namelist())
            defs = json.loads(z.read('resource_pack/ui/_ui_defs.json'))
            self.assertEqual(defs['ui_defs'], ['ui/diorama_cn.json'])
        temp = 'DioramaCN-probe-test.zip'
        try:
            path = build(probe=True, name=temp)
            with zipfile.ZipFile(path) as z:
                cfg = z.read('behavior_pack/DioramaScripts/probe_config.py').decode()
                self.assertIn('ENABLED = True', cfg)
                defs = json.loads(z.read('resource_pack/ui/_ui_defs.json'))
                self.assertIn('ui/diorama_probe.json', defs['ui_defs'])
                ui = json.loads(z.read('resource_pack/ui/diorama_probe.json'))
                self.assertIn('Probe', ui)
                self.assertIn('ProbeHUD', ui)
                self.assertEqual(ui['namespace'], 'diorama_probe')
                text = json.dumps(ui)
                self.assertIn('netease_paper_doll_renderer', text)
                for name in ('local_panel', 'full_panel', 'r0_panel', 'face0',
                             'face8', 'rule_fair', 'rule_status', 'light_status'):
                    self.assertIn(name, text)
                for name in z.namelist():
                    if name.endswith('.py'):
                        compile(z.read(name), name, 'exec')
                    if name.endswith('.json'):
                        json.loads(z.read(name))
        finally:
            try:
                os.unlink(ROOT / temp)
            except OSError:
                pass


if __name__ == '__main__':
    unittest.main()
