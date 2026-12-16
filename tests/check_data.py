"""Regression checks for the catalog's statistical boundaries. No third-party packages."""
from copy import deepcopy
from pathlib import Path
import math
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build

metadata = build.load(build.DATA / 'catalog.json')
points = [build.load(f) for f in sorted((build.DATA / 'points').glob('*.json'))]
tables = [build.load(f) for f in sorted((build.DATA / 'tables').glob('*.json'))]
context = build.load(build.DATA / 'context.json')


def validate(variants):
    build.validate(variants, metadata['withdrawn'], tables, context, metadata['basis'])


class CatalogChecks(unittest.TestCase):
    def test_snapshot(self):
        validate(points)

    def test_median_of_ratios(self):
        sample = {'pairs': [
            {'order':'AB', 'a':100, 'b':110, 'cpu':-3},
            {'order':'BA', 'a':200, 'b':180}]}
        result = build.stats(sample)
        self.assertAlmostEqual(result['pct'], 0)
        self.assertAlmostEqual(result['ab'], 10)
        self.assertAlmostEqual(result['ba'], -10)
        self.assertEqual(result['pos'], 1)
        self.assertIsNone(result['lpct'])
        self.assertEqual(result['cpu'], -3)
        self.assertNotAlmostEqual(result['b']/result['a'], 1)

    def test_reject_bad_data(self):
        def duplicate(p):
            item = deepcopy(p['S01']['rows'][0]['pairs'][0])
            item['ref'] = '  '+item['ref']+' '
            p['S02']['rows'][0]['pairs'].append(item)

        negative_cases = {
            'identity': lambda p: p['p11'].update(identity={}),
            'reference': duplicate,
            'empty condition': lambda p: p['p11']['rows'][0].update(model=None),
            'CPU floor': lambda p: p['S13']['rows'][0]['pairs'][0].update(cpu=-101),
            'secondary timing': lambda p: p['p12r']['rows'][0]['pairs'][0].update(p99=math.nan),
            'repeated width': lambda p: p['B'].update(cpu_widths=['W1','W1']),
            'missing auxiliary source': lambda p: p['p09s'].pop('primary_table'),
            'wrong auxiliary row': lambda p: p['p01k'].update(primary_rows=[1]),
            'retired component': lambda p: p['p12r']['members'].append('p02b'),
            'repeated component': lambda p: p['p12r']['members'].append('p11'),
            'recursive membership': lambda p: p['p11'].update(members=['p12r']),
            'recommendation on CPU data': lambda p: p['p09s'].update(decision='采用',decision_scope='W8'),
            'contradictory scope': lambda p: p['p12r'].update(decision='不采用')
        }
        for reason, mutate in negative_cases.items():
            with self.subTest(reason=reason):
                subject = deepcopy(points)
                mutate({p['id']:p for p in subject})
                with self.assertRaises(ValueError):
                    validate(subject)


if __name__ == '__main__':
    unittest.main()
