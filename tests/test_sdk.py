"""Offline Dubias score.mjs conformance test, Python 3.10+ and Node 22+.

From the repository root, use
with python -I -B tests/test_sdk.py path/to/analyze.json [--score path/to/score.mjs].
The upstream fixture is an input only. No API credentials or model calls.
"""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from urllib.parse import quote


HERE = Path(__file__).resolve().parent
DEFAULT_FIXTURE = HERE / '1-sdk-conformance-analyze.json'
FIXTURE = DEFAULT_FIXTURE
SCORE = None


def locate_bridge():
    for root in (HERE, HERE.parent):
        for parent in (root / 'MintPanel', root):
            for folder in (parent / 'plugins' / 'mint-usage', parent):
                path = folder / 'score.mjs'
                if path.is_file():
                    return path
    raise FileNotFoundError('Pass --score pointing to the local score.mjs')


class OfflineBridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not FIXTURE.is_file() and __name__ != '__main__':
            raise unittest.SkipTest('Provide the upstream fixture to test_sdk.py')
        cls.cases = json.loads(FIXTURE.read_text(encoding='utf-8-sig'))['cases']
        cls.bridge = SCORE or locate_bridge()
        # Do not inherit NODE_OPTIONS, API keys, provider settings or proxy env.
        cls.env = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR') if k in os.environ}
        node = shutil.which('node')
        if not node:
            raise RuntimeError('Node.js 22+ is required')
        version = subprocess.check_output([node, '--version'], env=cls.env, timeout=10)
        major, minor, *_ = map(int, version.decode().strip().lstrip('v').split('.'))
        if major < 22:
            raise RuntimeError('Node.js 22+ is required')
        # Local bank + binary only. Also block fetch on older Node releases
        # whose permission model does not restrict network access yet.
        block_fetch = "globalThis.fetch=()=>{throw Error('network disabled in offline test')}"
        cls.command = [node, '--permission' if (major, minor) >= (22, 13) else '--experimental-permission',
                       '--allow-fs-read=' + str(cls.bridge.parent),
                       '--import=data:text/javascript,' + quote(block_fetch, safe=''), str(cls.bridge)]

    def invoke(self, payload):
        proc = subprocess.run(self.command, cwd=self.bridge.parent, env=self.env, timeout=30,
                              input=json.dumps(payload, allow_nan=False).encode('utf8'), capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode('utf8', 'replace')[:500])
        return json.loads(proc.stdout)

    def test_challenges(self):
        questions = self.invoke({'action': 'challenges'})['questions']
        self.assertEqual(len(questions), 3)
        self.assertEqual(len({q['id'] for q in questions}), 3)
        self.assertEqual(len({q['expected_count'] for q in questions}), 3)
        for i, q in enumerate(questions, 1):
            self.assertTrue(q['id'].startswith(f'probe-{i}-'))
            self.assertIs(type(q['expected_count']), int)
            self.assertIn(q['expected_count'], range(292, 333))
            self.assertIsInstance(q['prompt'], str)
            self.assertIn(str(q['expected_count']), q['prompt'])

    def test_all_non_strict_cases(self):
        tally = Counter()
        ranked = probabilities = 0
        for case in self.cases:
            # score.mjs invokes analyze() without the opt-in strict mode.
            if case['strict'] is not False:
                continue
            with self.subTest(case=case['name']):
                ref = case['expected']
                actual = self.invoke({'action': 'score', 'samples': case['outputs']})
                self.assertEqual(actual['decision'], ref['decision'])
                self.assertEqual(actual['used'], ref['used_outputs'])
                self.assertIs(actual['calibrated'], ref['probability_status'] == 'reference_calibrated')
                self.assertEqual(actual['counts'], [d['parsed_numbers'] for d in ref['diagnostics']])
                rows = actual['rows']
                self.assertEqual([r['model'] for r in rows], [x['model'] for x in ref['results']])
                if ref['decision'] in ('unscorable', 'not_model'):
                    self.assertEqual(rows, [])
                    self.assertFalse(actual['calibrated'])
                else:
                    self.assertTrue(rows)
                    self.assertEqual(rows[0]['model'], ref['prediction'])
                for row, expected in zip(rows, ref['results']):
                    p, target = row['prob'], expected['probability']
                    if target is None:
                        self.assertIsNone(p)
                        continue
                    self.assertIn(type(p), (int, float))
                    self.assertTrue(0 <= p <= 1 and math.isclose(p, target, rel_tol=1e-9, abs_tol=1e-25),
                                    f"{row['model']}: expected {target!r}, received {p!r}")
                    probabilities += 1
                if actual['calibrated']:
                    self.assertAlmostEqual(math.fsum(r['prob'] for r in rows), 1.0, places=10)
                if ref['decision'] == 'partial':
                    self.assertFalse(actual['calibrated'])
                    self.assertTrue(all(r['prob'] is None for r in rows))
                tally[ref['decision']] += 1
                ranked += len(rows)
        self.assertTrue({'scored', 'partial', 'not_model', 'unscorable'} <= tally.keys(),
                        f'Missing conformance coverage: {dict(tally)}')
        print(f'{sum(tally.values())} non-strict cases {dict(tally)}, {ranked} ranked entries, '
              f'{probabilities} numeric probabilities, {len(self.cases)-sum(tally.values())} strict cases skipped')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', type=Path, nargs='?', default=DEFAULT_FIXTURE)
    parser.add_argument('--score', type=Path, help='path to score.mjs (default: auto-detect)')
    args = parser.parse_args()
    FIXTURE = args.fixture.resolve(strict=True)
    SCORE = args.score.resolve(strict=True) if args.score else None
    unittest.main(argv=[sys.argv[0]], verbosity=2)
