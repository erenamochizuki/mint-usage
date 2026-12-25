"""JSON-RPC over stdio. Local MCP App with opt-in CLI sampling."""
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from usage import snapshot, THREAD
import fingerprint as fp

URI = 'ui://mint-usage/panel-v130.html'
MIME = 'text/html;profile=mcp-app'
VERSION = '1.3.0'
APP = {'name':'mint-usage','title':'薄荷用量','version':VERSION}
SCHEMA = {'type':'object','properties':{},'additionalProperties':False}
READ = {'readOnlyHint':True,'destructiveHint':False,'idempotentHint':True,'openWorldHint':False}
TOOLS = [
    {'name':'mint_panel','title':'薄荷用量','description':'查看本次对话的 Token 和 CC Switch 费用估算。',
     'inputSchema':SCHEMA,'annotations':READ,
     '_meta':{'ui':{'resourceUri':URI,'visibility':['app']},'openai/ui':{'entrypoints':[{'type':'thread'}]}}},
    {'name':'mint_refresh','title':'刷新用量','description':'只读更新当前面板的统计，按需查找本地上下文事件。',
     'inputSchema':dict(SCHEMA,properties={'context':{'type':'boolean'}}), 'annotations':READ,
     '_meta':{'ui':{'visibility':['app']}}},
    {'name':'mint_pats','title':'摸头计数','description':'查看本机摸头次数，或为本次摸头增加一次计数。',
     'inputSchema':dict(SCHEMA,properties={'action':{'type':'string','enum':['get','pat']}},required=['action']),
     'annotations':dict(READ,readOnlyHint=False,idempotentHint=False),
     '_meta':{'ui':{'visibility':['app']}}}
]
def app_tool(name, title, description, props, required, read=False, external=False):
    TOOLS.append({'name':name,'title':title,'description':description,
        'inputSchema':dict(SCHEMA,properties=props,required=required),
        'annotations':dict(READ,readOnlyHint=read,idempotentHint=read,openWorldHint=external),
        '_meta':{'ui':{'visibility':['app']}}})

app_tool('mint_probe','确认抽测模型','通过本机 Codex CLI 发起三次独立数字采样，消耗服务商用量。只在手动确认后使用。',
    {'confirm':{'type':'string','enum':[fp.COST]},'model':{'type':'string','maxLength':96},
     'effort':{'type':'string','maxLength':24}},['confirm','model','effort'],external=True)
app_tool('mint_probe_status','抽测进度','只读查询本面板的独立抽测进度和最近结果。',{},[],read=True)
app_tool('mint_probe_stop','停止抽测','停止本对话正在进行的指纹抽测。',{},[])
app_tool('mint_compare','本地指纹比对','只对手动粘贴的三组数字评分，不向模型发起请求。',
    {'samples':{'type':'array','items':{'type':'string','maxLength':12000},'minItems':3,'maxItems':3}},['samples'])
RESOURCE = {'uri':URI,'name':'mint-panel','title':'薄荷用量','mimeType':MIME}


def beijing_date():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def pat_counts(action):
    # Store a single aggregate shared by all panels. No chat, account or event IDs.
    root = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData'/'Local')
    path = root/'MintPanel'/'pats.sqlite3'
    if action == 'get':
        row = None
        if path.is_file():
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pats'").fetchone():
                    row = db.execute("SELECT total, today, day FROM pats WHERE id=1").fetchone()
        day = beijing_date()
        total, today, last_day = row or (0, 0, day)
        return {'total':total, 'today':today if day == last_day else 0, 'date':day}
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        day = beijing_date()
        db.execute('''CREATE TABLE IF NOT EXISTS pats (
            id INTEGER PRIMARY KEY CHECK(id=1), total INTEGER NOT NULL,
            today INTEGER NOT NULL, day TEXT NOT NULL)''')
        db.execute('''INSERT INTO pats(id, total, today, day) VALUES(1, 1, 1, ?)
            ON CONFLICT(id) DO UPDATE SET total=total+1,
            today=CASE WHEN day=excluded.day THEN today+1 ELSE 1 END, day=excluded.day''', (day,))
        total, today = db.execute('SELECT total, today FROM pats WHERE id=1').fetchone()
    return {'total':total, 'today':today, 'date':day}


def handle(method,params):
    if method=='initialize':
        version=params.get('protocolVersion')
        if version not in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25'):
            version='2025-11-25'
        return {'protocolVersion':version,'capabilities':{'tools':{},'resources':{}},'serverInfo':APP}
    if method=='ping':return {}
    if method=='tools/list':return {'tools':TOOLS}
    if method=='resources/list':return {'resources':[RESOURCE]}
    if method=='resources/templates/list':return {'resourceTemplates':[]}
    if method=='prompts/list':return {'prompts':[]}
    if method=='resources/read':
        if params.get('uri') not in (URI,'ui://mint-usage/panel-v121.html','ui://mint-usage/panel-v120.html','ui://mint-usage/panel-v112.html','ui://mint-usage/panel-v111.html','ui://mint-usage/panel-v11.html'): raise ValueError('resource')
        meta={'ui':{'prefersBorder':False,'csp':{'connectDomains':[],'resourceDomains':[]}}}
        return {'contents':[{'uri':params['uri'],'mimeType':MIME,'text':(HERE/'panel.html').read_text(encoding='utf-8-sig'),'_meta':meta}]}
    if method=='tools/call':
        name=params.get('name')
        args=params.get('arguments',{})
        if name=='mint_pats':
            if not isinstance(args,dict) or set(args)!={'action'} or args['action'] not in ('get','pat'):
                raise ValueError('arguments')
            return {'content':[], '_meta':{'pats':pat_counts(args['action'])}}
        sid=(params.get('_meta') or {}).get('threadId')
        home=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')
        database=Path.home()/'.cc-switch'/'cc-switch.db'
        probe_keys={'mint_probe':{'model','effort','confirm'},'mint_compare':{'samples'},
                    'mint_probe_stop':set(),'mint_probe_status':set()}
        if name in probe_keys:
            if not isinstance(args,dict) or set(args)!=probe_keys[name]:
                raise ValueError('arguments')
            try:
                if not isinstance(sid,str) or not THREAD.fullmatch(sid):
                    raise fp.ProbeError('请从当前聊天的侧面板重新打开薄荷用量。')
                sid=sid.lower()
                if name in ('mint_probe_status','mint_probe_stop'):
                    job=fp.status(sid,stop=name=='mint_probe_stop')
                else:
                    job=fp.start(sid,home,database,args,manual=name=='mint_compare')
                payload={'job':job}
            except fp.ProbeError as exc:
                payload={'error':str(exc)}
            return {'content':[], '_meta':{'fingerprint':payload}}
        if (name not in ('mint_panel','mint_refresh') or not isinstance(args,dict) or
            (args and name=='mint_panel') or set(args)-{'context'} or type(args.get('context',False)) is not bool):
            raise ValueError('arguments')
        data=snapshot(sid,home,database,context=args.get('context',False))
        if data.get('status')=='ok':
            data['route']=fp.inspect(sid.lower(),home,database)
        # Never put personal metering in the model-facing text.
        return {'content':[{'type':'text','text':'薄荷用量面板已打开。'}], '_meta':{'usage':data}}
    raise LookupError(method)


def serve():
    for line in sys.stdin.buffer:
        message={'jsonrpc':'2.0','id':None}
        try:
            request=json.loads(line)
            if not isinstance(request,dict): raise ValueError('not an object')
            if 'id' not in request: continue
            message['id']=request['id']
            message['result']=handle(request.get('method'),request.get('params') or {})
        except (ValueError,AttributeError,TypeError):
            message['error']={'code':-32602,'message':'Invalid parameters'}
        except LookupError:
            message['error']={'code':-32601,'message':'Method not found'}
        except Exception:
            message['error']={'code':-32603,'message':'Local panel unavailable'}
        sys.stdout.buffer.write((json.dumps(message,ensure_ascii=False,allow_nan=False)+'\n').encode('utf8'))
        sys.stdout.buffer.flush()


if __name__=='__main__':
    try:serve()
    finally:fp.cleanup()
