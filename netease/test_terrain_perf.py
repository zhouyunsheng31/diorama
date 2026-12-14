"""Regression checks for the full-quality terrain fast paths."""
import random
import unittest
from unittest.mock import patch

from test_map import World
from village import coast
from DioramaScripts.accelerated import Accelerated
from DioramaScripts.fidelity import DISPLAY, display, lum, AA, FineScene


class TerrainPerf(unittest.TestCase):
    def test_display_keeps_original_rounding(self):
        rand=random.Random(23)
        for _ in range(4096):
            rgb=tuple(rand.uniform(-.25,1.25) for _ in range(3))
            light=lum(rgb)
            self.assertEqual(display(rgb),tuple(
                DISPLAY[max(0,min(4095,int((light+(v-light)*1.35)*1.16*4095)))]
                for v in rgb))

    def test_one_shared_entry_per_sample_row(self):
        scene=Accelerated(coast())
        for py in (-289,-288,-287,-257,-256,-255,-225,-224,-223):
            expected=[scene.entry(-3,(py+dy)*.25,scene.max_y) for dx,dy in AA]
            self.assertEqual(len(set(expected)),1)
            with patch.object(scene,'entry',wraps=scene.entry) as entry:
                samples=scene.row(-3,py)
                self.assertEqual(entry.call_count,1)
            fine=FineScene(scene.source)
            for x,sample in enumerate(samples):
                ref=fine.pixel(-3+x*.25,py*.25)
                self.assertEqual(sample[0],ref[0])
                self.assertEqual(sample[2:],ref[2:])
                self.assertAlmostEqual(sample[1],ref[1],8)

    def test_unloaded_column_is_not_air(self):
        scene=Accelerated(World())
        scene.source.GetTopBlockHeight=lambda loc:None
        self.assertIsNone(scene.beam(1,-64,66))
        self.assertIsNone(scene.beam(1,-64,66))
