"""Run with python -I -B -X utf8 tests/test_route.py. Fixtures only."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'plugins'/'mint-usage'))
import route_check as route

SID = '01234567-89ab-4cde-9fab-0123456789ab'
OTHER = '01234567-89ab-4cde-9fab-0123456789ac'


class RouteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='中文 # ', dir=HERE)
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / 'state_5.sqlite'
        self.db = self.home / 'cc-switch.db'

    def write(self, path, sql, *params):
        with closing(sqlite3.connect(path)) as con, con:
            con.execute(sql, params)

    def start(self):
        self.write(self.state, 'CREATE TABLE threads(id TEXT PRIMARY KEY, model, reasoning_effort, model_provider, title, rollout_path)')
        self.write(self.state, 'INSERT INTO threads VALUES(?,?,?,?,?,?)', SID, 'gpt-5.4', 'xhigh', 'private.test', 'private title', '/private/log')
        self.write(self.state, 'INSERT INTO threads VALUES(?,?,?,?,?,?)', OTHER, 'o3', 'low', 'other', '', '')
        self.write(self.db, 'CREATE TABLE proxy_request_logs(session_id TEXT, app_type TEXT, status_code INTEGER, request_model, model, created_at INTEGER, request_body)')

    def log(self, asked='o3', model='o3', at=100, sid=SID, app='codex', status=200):
        self.write(self.db, 'INSERT INTO proxy_request_logs VALUES(?,?,?,?,?,?,?)',
                   sid, app, status, asked, model, at, 'private prompt')

    def check(self, sid=SID):
        data = route.inspect_route(sid, self.home, self.db)
        self.assertEqual(set(data), {'model', 'effort', 'rows', 'compared', 'different', 'status', 'reason'})
        self.assertLessEqual(len(data['rows']), 12)
        for row in data['rows']:
            self.assertEqual(set(row), {'asked', 'recorded', 'at', 'match'})
            self.assertIs(type(row['at']), int)
        text = json.dumps(data, ensure_ascii=False)
        for private in (SID, OTHER, str(self.home), 'private', '密钥', 'file://', '://', 'sk-'):
            self.assertNotIn(private, text)
        return data

    def test_uuid_before_any_io(self):
        with patch.object(route, '_read', side_effect=AssertionError('unexpected IO')):
            for sid in (None, b'', True, 42, SID + '\n', SID + ' ', 'x' * 36, SID.replace('-', ''), '{' + SID + '}', OTHER + "' OR 1"):
                self.assertEqual(self.check(sid)['status'], 'unknown')
                self.assertIsNone(route.provider_matches(sid, self.home, 'default'))

    def test_no_db_creation_or_leaked_errors(self):
        self.assertEqual(self.check()['status'], 'unknown')
        self.assertIsNone(route.provider_matches(SID, self.home, 'default'))
        self.assertEqual(list(self.home.iterdir()), [])
        self.state.write_bytes(b'broken' * 512)
        self.db.write_bytes(b'broken' * 512)
        self.assertEqual(self.check()['status'], 'unknown')

    def test_projection_is_readonly(self):
        self.start()
        self.log()
        baseline = {p.name: p.read_bytes() for p in self.home.iterdir()}
        accessed = set()
        connect = sqlite3.connect

        def read(source, **kwargs):
            self.assertIn('?mode=ro', source)
            self.assertTrue(kwargs['uri'])
            con = connect(source, **kwargs)

            def audit(action, table, column, *_):
                if action == sqlite3.SQLITE_READ and table in ('threads', 'proxy_request_logs'):
                    accessed.add(column)
                return sqlite3.SQLITE_OK
            con.set_authorizer(audit)
            return con

        with patch.object(sqlite3, 'connect', read):
            self.assertEqual(self.check()['status'], 'same')
        self.assertTrue({'request_model', 'model', 'reasoning_effort', 'created_at'} <= accessed)
        self.assertFalse({'title', 'request_body', 'rollout_path', 'model_provider'} & accessed)
        self.assertEqual(baseline, {p.name: p.read_bytes() for p in self.home.iterdir()})

    def test_includes_old_difference_and_never_compares_current(self):
        self.start()
        self.log('o3', 'o3-mini', 1)
        self.log('openai/GPT-5.1', 'gpt-5.1-2026-01-01', 2)
        self.log(None, 'o3', 3)
        self.log('gpt-5.1', 'gpt-5.1', 3)
        result = self.check(SID.upper())
        self.assertEqual((result['model'], result['effort']), ('gpt-5.4', 'xhigh'))
        self.assertEqual((result['status'], result['compared'], result['different']), ('different', 3, 1))
        self.assertEqual([row['match'] for row in result['rows']], [True, None, True, False])
        self.assertEqual([row['at'] for row in result['rows']], [3, 3, 2, 1])
        self.assertEqual(result['rows'][1], dict(asked=None, recorded='o3', at=3, match=None))

    def test_filter_sort_and_limit(self):
        self.start()
        self.assertEqual(self.check()['rows'], [])
        self.log('o3', 'o3-mini', 0)
        for i in range(1, 13):
            self.log(at=i, status=299)
        self.log(at=50, sid=OTHER)
        self.log(at=60, app='claude')
        self.log(at=70, status=300)
        self.log(at=80, status=199)
        for bad in (-1, None, 'not-a-time', 10**15, 1.5):
            self.log(at=bad)
        result = self.check()
        self.assertEqual([r['at'] for r in result['rows']], list(range(12, 0, -1)))
        self.assertEqual((result['status'], result['compared'], result['different']), ('same', 12, 0))

    def test_effort_and_unsafe_identifiers(self):
        self.start()
        self.write(self.state, 'UPDATE threads SET model=?, reasoning_effort=?', 'file:///private', 'private')
        for raw in (None, 42, b'o3', 'sk-private', 'private/gpt-5', 'gpt-5.4-private', 'gpt-5.4\n',
                    'gpt-5.4-2026-02-30', 'gpt-5-密钥', '<script>', 'o3' + ' ' * 1000, 'o3\x00'):
            self.log(raw, raw)
        result = self.check()
        self.assertIsNone(result['model'])
        self.assertIsNone(result['effort'])
        self.assertEqual(result['status'], 'unknown')
        self.assertEqual(result['compared'], 0)
        self.assertEqual(result['rows'], [dict(asked=None, recorded=None, at=100, match=None)] * 12)

    def test_named_models_and_efforts(self):
        self.start()
        for name, effort in [('gpt-6.3-astra', 'ultra'), ('gpt-6.2-astra', 'max'),
                             ('gpt-6-sol', 'persistent'), ('gpt-6-luna', 'xhigh'),
                             ('gpt-5.6-terra', 'high')]:
            self.write(self.state, 'UPDATE threads SET model=?, reasoning_effort=?', name, effort)
            self.log(name, name + '-2026-12-01')
            result = self.check()
            self.assertEqual((result['model'], result['effort']), (name, effort))
            self.assertEqual(result['rows'][0]['match'], True)
        self.log('gpt-6.2-astra', 'gpt-6.3-astra')
        self.assertEqual(self.check()['different'], 1)

    def test_normalization_keeps_distinct_versions(self):
        self.start()
        cases = [
            ('GPT-5-CODEX', 'openai/gpt-5-codex', True),
            ('openai:gpt-5.4', 'gpt-5.4-2026-01-03', True),
            ('models/gpt-5.4-20260301', 'gpt-5.4-2026-03-01', True),
            ('gpt-5.4-20260302', 'gpt-5.4-2026-03-01', False),
            ('claude-3-5-sonnet-20241022', 'claude-3-5-sonnet', True),
            ('gpt-5', 'gpt-5.1', False),
            ('gpt-5.4', 'gpt-5.4-mini', False),
            ('gpt-5-codex', 'gpt-5', False),
            ('o4-mini', None, None),
        ]
        for i, (a, b, _) in enumerate(cases):
            self.log(a, b, i)
        self.assertEqual([r['match'] for r in self.check()['rows']], [c[2] for c in reversed(cases)])

    def test_old_schema_or_missing_state(self):
        self.write(self.state, 'CREATE TABLE threads(id,model)')
        self.write(self.state, 'INSERT INTO threads VALUES(?,?)', SID, 'gpt-4o')
        self.write(self.db, 'CREATE TABLE proxy_request_logs(session_id,app_type,status_code,model,created_at)')
        self.write(self.db, 'INSERT INTO proxy_request_logs VALUES(?,?,?,?,?)', SID, 'codex', 200, 'o3', 55)
        result = self.check()
        self.assertEqual(result['model'], 'gpt-4o')
        self.assertIsNone(result['effort'])
        self.assertEqual(result['status'], 'unknown')
        self.assertEqual(result['rows'], [dict(asked=None, recorded='o3', at=55, match=None)])
        self.assertIsNone(route.provider_matches(SID, self.home, 'x'))
        self.state.unlink()
        self.write(self.db, 'ALTER TABLE proxy_request_logs ADD COLUMN request_model')
        self.write(self.db, 'UPDATE proxy_request_logs SET request_model=?', 'o3')
        self.assertEqual(self.check()['status'], 'same')
        self.assertFalse(self.state.exists())

    def test_provider_is_opaque_and_three_valued(self):
        self.start()
        for provider, expected in [('private.test', True), ('Private.test', False), ('other', False),
                                   (None, None), ('', None), ('https://private', None)]:
            self.assertIs(route.provider_matches(SID, self.home, provider), expected)
        self.assertIs(route.provider_matches(OTHER, self.home, 'other'), True)
        self.write(self.state, 'UPDATE threads SET model_provider=NULL')
        self.assertIsNone(route.provider_matches(SID, self.home, 'other'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
