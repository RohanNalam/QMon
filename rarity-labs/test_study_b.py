"""Tests for the Study B helpers and the site's group-coverage payload (no network, no archive needed)."""
import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

import server
from study_b import entities, milestones, signals
from study_b.stats import block_stats


class EntityTests(unittest.TestCase):
    def test_number_key_ignores_zeros_and_totals(self):
        self.assertEqual(entities.number_key('004/102'), entities.number_key('4'))
        self.assertEqual(entities.number_key('SWSH061'), entities.number_key('SWSH61'))
        self.assertNotEqual(entities.number_key('14/102'), entities.number_key('41/102'))

    def test_generation_boundaries(self):
        self.assertEqual(entities.generation(151), 1)
        self.assertEqual(entities.generation(152), 2)
        self.assertEqual(entities.generation(1025), 9)
        self.assertIsNone(entities.generation(1026))

    def test_tokens_fold_accents_and_apostrophes(self):
        self.assertEqual(entities.tokens("Pokémon Farfetch'd"), ['pokemon', 'farfetchd'])


class StatisticsTests(unittest.TestCase):
    def test_sign_flip_floor(self):
        diff = -np.ones(168)                      # 12 blocks, every one favours the model
        lo, hi, p = block_stats(diff, reps=200)
        self.assertAlmostEqual(p, 2/2**12)
        self.assertLess(hi, 0)

    def test_holm_floor_matches_planning_constant(self):
        k = milestones.FLOOR[12]
        self.assertLessEqual(2/2**k, .05/12)
        self.assertGreater(2/2**(k-1), .05/12)

    def test_power_days_scale_with_effect(self):
        rng = np.random.default_rng(1)
        d = rng.normal(-1e-3, 5e-4, 168)
        sd, need = milestones.needed(d, 14)
        self.assertGreater(need['half'], need['observed'])


class SignalTests(unittest.TestCase):
    def test_each_signal_has_one_family(self):
        families = {s['family'] for s in signals.SIGNALS}
        self.assertEqual(families, {'attention', 'sentiment', 'intention'})
        names = [s['name'] for s in signals.SIGNALS]
        self.assertEqual(len(names), len(set(names)))


class GroupCoverageTests(unittest.TestCase):
    def test_missing_file_gives_empty_list(self):
        self.assertEqual(server.group_coverage(Path(tempfile.gettempdir())/'no-such-subgroups.csv'), [])

    def test_keeps_only_test_period_rhm_with_coverage(self):
        fields = ['period', 'h', 'factor', 'group', 'model', 'cases', 'coverage']
        rows = [dict(period='test', h='7', factor='rarity', group='Promo', model='RHM', cases='10', coverage='0.79'),
                dict(period='validation', h='7', factor='rarity', group='Promo', model='RHM', cases='10', coverage='0.8'),
                dict(period='test', h='7', factor='rarity', group='Promo', model='XGB', cases='10', coverage=''),
                dict(period='test', h='7', factor='events', group='direct pulse', model='RHM', cases='5', coverage='0.7')]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'subgroups.csv'
            with path.open('w', newline='', encoding='utf8') as f:
                w = csv.DictWriter(f, fields)
                w.writeheader()
                w.writerows(rows)
            out = server.group_coverage(path)
        self.assertEqual(out, [dict(h=7, factor='rarity', group='Promo', cases=10, coverage=0.79)])


if __name__ == '__main__':
    unittest.main()
