"""Read only local usage counters. Never infer the active chat from timestamps."""
import json
import re
import sqlite3
import time
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path

THREAD = re.compile(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')
FIELDS = ('fresh','read','write','output')
DB_ERRORS = (OSError, sqlite3.Error, TypeError, ValueError, OverflowError, InvalidOperation)


def read_db(path):
    conn = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=.4)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only=ON')
    conn.execute('PRAGMA trusted_schema=OFF')
    return conn


def positive(value):
    return type(value) is int and 0 < value < 2**53


def read_event(home, raw_path, sid):
    """Only parse matching usage events, with a hard cap on the bytes scanned."""
    if not raw_path or not isinstance(raw_path, str):
        return None
    path = Path(raw_path).resolve(strict=True)
    if not path.name.endswith('-' + sid + '.jsonl') or not path.name.startswith('rollout-'):
        return None
    if not any(path.is_relative_to(home.resolve()/name) for name in ('sessions','archived_sessions')):
        return None
    if not path.is_file():
        return None
    with path.open('rb') as f:
        offset = max(0, f.seek(0,2) - 2*1024*1024)
        f.seek(offset)
        lines = f.read(2*1024*1024).splitlines()[int(offset>0):]
    ctx = {'used':None,'limit':None,'windows':[]}
    for line in reversed(lines):
        if len(line)>65536 or b'"token_count"' not in line[:200] or b'"event_msg"' not in line[:120]:
            continue
        try:
            e = json.loads(line)
            if e.get('type') != 'event_msg' or e['payload']['type'] != 'token_count':
                continue
            p = e['payload']
            info = p.get('info') or {}
            used = (info.get('last_token_usage') or {}).get('total_tokens')
            limit = info.get('model_context_window')
            if not ctx['limit'] and positive(used) and positive(limit):
                ctx.update(used=used, limit=limit)
            if not ctx['windows']:
                rates = p.get('rate_limits') or {}
                for key in ('primary','secondary'):
                    row = rates.get(key) or {}
                    percent = row.get('used_percent')
                    minutes, reset = row.get('window_minutes'),row.get('resets_at')
                    if (positive(minutes) and positive(reset) and reset<1e11 and
                        type(percent) in (int,float) and 0<=percent<=100):
                        ctx['windows'].append(dict(minutes=minutes,used=percent,reset=reset))
            if ctx['limit'] and ctx['windows']:
                break
        except (ValueError,KeyError,TypeError,AttributeError,RecursionError):
            continue
    return ctx if ctx['limit'] or ctx['windows'] else None


def item(row):
    raw, read, write, out = (max(0,int(row[k] or 0)) for k in ('input_tokens','cache_read_tokens','cache_creation_tokens','output_tokens'))
    # Same cases as CC Switch 4.0.42, services/sql_helpers.rs.
    deduction = {0:read,1:read+write,2:0}.get(row['input_token_semantics'] or 0,0)
    fresh = raw-deduction if raw >= deduction else raw
    try:
        price = Decimal(str(row['total_cost_usd']))
        if not price.is_finite() or price<=0 or price.adjusted() not in range(-30,20):
            price = None
    except InvalidOperation:
        price = None
    model = str(row['model'] or '未知模型')[:80]
    # Avoid returning anything other than a model slug from this field.
    if not re.fullmatch(r'[\w./:@()+ -]{1,80}',model):
        model = '其他模型'
    ts = int(row['created_at'])
    if not 0 <= ts < 10**11:
        raise ValueError('timestamp')
    return dict(fresh=fresh,read=read,write=write,output=out,ts=ts,model=model,price=price,
                ms=row['latency_ms'] if positive(row['latency_ms']) else None)


class Sum:
    def __init__(self):
        self.counts = dict.fromkeys(FIELDS,0)
        self.cost = Decimal(0)
        self.unpriced = self.n = self.ts = 0

    def add(self,entry):
        for k in FIELDS:
            self.counts[k] += entry[k]
        self.n += 1
        self.ts = max(self.ts,entry['ts'])
        if entry['price'] is None:
            self.unpriced += 1
        else:
            self.cost += entry['price']

    def data(self):
        if not self.n:
            return None
        return dict(self.counts,n=self.n,ts=self.ts,total=sum(self.counts.values()),
                    cost=format(self.cost,'f') if self.n>self.unpriced else None,unpriced=self.unpriced)


def billing(path,sid,now):
    start = ((now+28800)//86400)*86400-28800
    chat,today,last = Sum(),Sum(),None
    models,sessions = {},set()
    with closing(read_db(path)) as conn:
        conn.execute('BEGIN')
        cols = {r[1] for r in conn.execute("PRAGMA table_info('proxy_request_logs')")}
        sem = 'input_token_semantics' if 'input_token_semantics' in cols else '0 AS input_token_semantics'
        first = 'first_token_ms' if 'first_token_ms' in cols else 'NULL AS first_token_ms'
        sql = f'''SELECT session_id,model,created_at,input_tokens,output_tokens,cache_read_tokens,
                  cache_creation_tokens,total_cost_usd,latency_ms,{sem},{first}
                  FROM proxy_request_logs WHERE app_type='codex' AND status_code>=200 AND status_code<300 AND '''
        for row in conn.execute(sql+'session_id=? ORDER BY created_at DESC, rowid DESC',(sid,)):
            v=item(row)
            chat.add(v)
            if last is None:
                first_ms = row['first_token_ms']
                speed = None
                if positive(first_ms) and v['ms'] and v['ms']>first_ms and v['output']:
                    speed = round(1000*max(0,v['output']-1)/(v['ms']-first_ms),1) if v['output']>1 else None
                last=dict(chat.data(),model=v['model'],ms=v['ms'],speed=speed)
        for row in conn.execute(sql+'created_at>=? AND created_at<?',(start,start+86400)):
            v=item(row)
            today.add(v)
            if row['session_id']:
                sessions.add(row['session_id'])
            key=v['model']
            if key not in models:
                models[key]=Sum()
            models[key].add(v)
    daily=today.data()
    if daily:
        daily['sessions']=len(sessions)
        daily['models']=[dict(s.data(),model=k) for k,s in sorted(models.items(),key=lambda pair:-pair[1].n)[:32]]
    return dict(chat=chat.data(),today=daily,last=last,billing='ok')


def snapshot(sid,home,db,now=None,context=False):
    if not isinstance(sid,str) or not THREAD.fullmatch(sid):
        return {'status':'no_thread'}
    sid=sid.lower()
    now=int(time.time() if now is None else now)
    result=dict(status='ok',now=now,live=None,chat=None,today=None,last=None,context=None,billing='missing')
    try:
        with closing(read_db(home/'state_5.sqlite')) as conn:
            cols = 'tokens_used,rollout_path' if context else 'tokens_used'
            row = conn.execute(f'SELECT {cols} FROM threads WHERE id=?',(sid,)).fetchone()
            if row and (positive(row[0]) or row[0]==0):
                result['live']=row[0]
            if context and row:
                result['context']=read_event(home,row[1],sid)
    except DB_ERRORS:
        pass
    try:
        if db.is_file():
            result.update(billing(db,sid,now))
    except DB_ERRORS:
        result['billing']='unavailable'
    return result
