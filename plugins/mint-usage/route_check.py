"""Local model labels, never a claim about which backend served a request."""
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import date


_THREAD = re.compile(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}')
_PROVIDER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}')
_EFFORTS = {'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'ultra', 'max', 'persistent'}
_ERRORS = (OSError, RuntimeError, sqlite3.Error, ValueError, TypeError)
# Only expose recognisable model tokens. Arbitrary deployment names, paths,
# account labels and free-form aliases are deliberately not sent to the UI.
_FAMILY = re.compile(
    r'(?:gpt-?\d{1,2}(?:\.\d{1,2})?o?|o\d{1,2}|codex|chatgpt-\d{1,2}o?'
    r'|claude|gemini|deepseek|qwen\d?|kimi|glm|grok|llama)'
    r'(?:-(?:\d{1,2}(?:\.\d{1,2})?|\d{1,3}b|v\d(?:\.\d)?|r\d|k\d|oss|mini'
    r'|nano|pro|codex|spark|max|chat|latest|preview|turbo|plus|flash|lite|astra|sol|luna|terra'
    r'|sonnet|haiku|opus|reasoner|thinking|instruct|coder)){0,6}'
)
_STAMP = re.compile(r'-(20\d\d)(-?)(\d\d)\2(\d\d)$')


def _label(raw):
    if not isinstance(raw, str) or len(raw) > 96 or not raw.isascii():
        return None
    text = raw.strip(' ').lower()
    text = re.sub(r'^(?:models/)?(?:openai[/:])?', '', text)
    # Reject control characters even if a suffix looks like a real snapshot.
    if not re.fullmatch(r'[a-z0-9.-]{1,80}', text):
        return None
    stamp = _STAMP.search(text)
    base = text
    if stamp:
        try:
            date(int(stamp[1]), int(stamp[3]), int(stamp[4]))
        except ValueError:
            return None
        base = text[:stamp.start()]
    return text if _FAMILY.fullmatch(base) else None


def _compare(asked, recorded):
    if not asked or not recorded:
        return None
    if asked == recorded:
        return True
    # An unversioned model can be resolved to a specific snapshot. Two
    # explicitly different snapshots must still show up in history.
    a, b = _STAMP.search(asked), _STAMP.search(recorded)
    if a and b and a[0].replace('-', '') != b[0].replace('-', ''):
        return False
    return _STAMP.sub('', asked) == _STAMP.sub('', recorded)


@contextmanager
def _read(path):
    uri = path.resolve(strict=True).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=.4)) as conn:
        conn.execute('PRAGMA query_only=ON')
        conn.execute('PRAGMA trusted_schema=OFF')
        conn.execute('BEGIN')
        yield conn


def _fields(conn, table, *names):
    # Only the hard-coded names below are used as SQL identifiers. Support
    # old databases where one of the pair of columns did not yet exist.
    present = {row[0] for row in conn.execute('SELECT name FROM pragma_table_info(?)', (table,))}
    if not present:
        raise ValueError('table unavailable')
    return ','.join(
        f"CASE WHEN typeof({n})='text' AND length(CAST({n} AS BLOB))<=96 THEN {n} END"
        if n in present else 'NULL' for n in names
    )


def provider_matches(sid, home, cli_provider):
    """Compare to an already-resolved CLI default. Never expose either ID."""
    if not isinstance(sid, str) or not _THREAD.fullmatch(sid):
        return None
    if not isinstance(cli_provider, str) or not _PROVIDER.fullmatch(cli_provider):
        return None
    try:
        with _read(home / 'state_5.sqlite') as conn:
            row = conn.execute('SELECT model_provider FROM threads WHERE id=?', (sid.lower(),)).fetchone()
        if row and isinstance(row[0], str) and _PROVIDER.fullmatch(row[0]):
            return row[0] == cli_provider
    except _ERRORS:
        pass
    return None


def inspect_route(sid, home, db):
    """Read this thread's current selection and last 12 successful Codex requests."""
    result = dict(model=None, effort=None, rows=[], compared=0, different=0,
                  status='unknown', reason='未识别当前对话。')
    if not isinstance(sid, str) or not _THREAD.fullmatch(sid):
        return result
    sid = sid.lower()
    try:
        with _read(home / 'state_5.sqlite') as conn:
            fields = _fields(conn, 'threads', 'model', 'reasoning_effort')
            row = conn.execute(f'SELECT {fields} FROM threads WHERE id=?', (sid,)).fetchone()
        if row:
            result['model'] = _label(row[0])
            result['effort'] = row[1] if row[1] in _EFFORTS else None
    except _ERRORS:
        pass  # History is independent of the current selection.

    try:
        with _read(db) as conn:
            fields = _fields(conn, 'proxy_request_logs', 'request_model', 'model')
            rows = conn.execute(f'''SELECT {fields}, created_at
                FROM proxy_request_logs
                WHERE session_id=? AND app_type='codex'
                  AND status_code>=200 AND status_code<300
                  AND typeof(created_at)='integer' AND created_at BETWEEN 0 AND 99999999999
                ORDER BY created_at DESC, rowid DESC LIMIT 12''', (sid,)).fetchall()
    except _ERRORS:
        result['reason'] = '暂时无法读取 CC Switch 的请求记录。'
        return result
    for request_model, model, at in rows:
        asked, recorded = _label(request_model), _label(model)
        match = _compare(asked, recorded)
        result['rows'].append(dict(asked=asked, recorded=recorded, at=at, match=match))
        if match is not None:
            result['compared'] += 1
            result['different'] += int(not match)
    n, d = result['compared'], result['different']
    if not rows:
        result['reason'] = '本次对话暂无成功请求记录。'
    elif not n:
        result['reason'] = '没有同时包含两个可识别模型名的记录。'
    elif d:
        result.update(status='different', reason=f'{n} 笔可比记录中有 {d} 笔名称不同，可能是别名或版本映射。')
    else:
        result.update(status='same', reason=f'{n} 笔可比记录的模型名一致，兼容日期后缀。')
    return result
