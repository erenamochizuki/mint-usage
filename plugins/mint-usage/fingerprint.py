"""Model identity signals. Only an explicit mint_probe call may start a model run."""
import atexit
import copy
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from route_check import inspect_route, provider_matches, _label, _STAMP
try:
    import tomllib
except ImportError:
    tomllib = None

HERE = Path(__file__).resolve().parent
BANK = HERE/'dubias'/'unified_bank.json'
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
LOCK = threading.RLock()
JOBS = {}
ACTIVE = {'running','scoring','checking','stopping'}
COST = '3-independent-samples'
class ProbeError(Exception):
    pass

def _load_bank():
    try:
        raw = json.loads(BANK.read_text(encoding='utf8'))
        return {m['id']:m['display_name'] for m in raw['models']}, raw['built_at'][:10]
    except (OSError, ValueError, KeyError, TypeError):
        return {}, ''

NAMES, BUILT = _load_bank()
def canonical(model):
    if not model:
        return None
    ident = _STAMP.sub('',model)
    return ident if ident in NAMES else None

def executable(name):
    if name=='codex' and os.name=='nt':
        try:
            root=Path(os.environ['LOCALAPPDATA'])/'OpenAI'/'Codex'/'bin'
            candidates=[x for x in [root/'codex.exe',*root.glob('*/codex.exe')] if x.is_file()]
            if candidates:return str(max(candidates,key=lambda x:x.stat().st_mtime_ns))
        except (KeyError,OSError):pass
    exe = shutil.which(name+'.exe' if os.name=='nt' else name)
    if exe and Path(exe).is_absolute():
        return str(Path(exe))
    return None

def local_node():
    # The scoring subprocess only needs the platform runtime, not provider configuration.
    env = {k:v for k,v in os.environ.items() if k.upper() in {'PATH','SYSTEMROOT','TEMP','TMP','WINDIR','USERPROFILE','HOME','LOCALAPPDATA'}}
    return env

def sdk(action, samples=None):
    node = executable('node')
    if not node:
        raise ProbeError('本地评分需要 Node.js 22 或更高版本。')
    try:
        proc = subprocess.run([node,str(HERE/'score.mjs')],cwd=HERE,env=local_node(),creationflags=HIDDEN,
            input=json.dumps({'action':action,'samples':samples},ensure_ascii=False).encode(),
            capture_output=True,timeout=22,check=True)
        return json.loads(proc.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):
        raise ProbeError('评分引擎不可用。请检查 Node.js 22+ 和插件内的 Dubias 数据。') from None

def assess(result, model):
    used = result.get('used',0)
    base = {'used':used, 'counts':result.get('counts',[]),'ranks':[],'verdict':'uncertain','lead':None}
    def done(msg,v='uncertain'):
        return dict(base,verdict=v,note=msg)
    if result.get('decision')=='not_model':
        return done('数字排列不符合参考样本的特征，无法评分。')
    if used!=3 or result.get('decision')!='scored':
        return done('需要三组有效数字。样本过短、格式有误或生成失败。')
    rows=result.get('rows',[])
    if len(rows)<2 or not result.get('calibrated'):
        return done('这批样本没有可用的库内置信度。')
    for r in rows:
        if (r.get('model') not in NAMES or type(r.get('prob')) not in (int,float)
            or not math.isfinite(r['prob']) or not 0<=r['prob']<=1):
            return done('参考库和评分结果不匹配。')
    target=canonical(model)
    for i,r in enumerate(rows):
        if i<3 or r['model']==target:
            base['ranks'].append(dict(rank=i+1,label=NAMES[r['model']],p=r['prob'],target=r['model']==target))
    best=rows[0]['model']
    prob=rows[0]['prob']
    base['lead']=prob-rows[1]['prob']
    if not target or not any(r['model']==target for r in rows):
        return done('参考库没有当前型号，只展示最接近的候选。')
    if prob<=.95 and base['lead']<.50:
        return done('前两名差距不足 50 个百分点，暂时分不清。')
    if best==target:
        return done('当前型号在参考库中排第一。仍无法验证实际推理档位。','match')
    return done('本批样本更像另一个候选。建议用相同设置复测，排除别名或线路波动。','mismatch')

def config(home):
    if not tomllib:
        raise ProbeError('自动抽测需 Python 3.11+，也可以粘贴数字离线比对。')
    try:
        path=home/'config.toml'
        if path.is_file() and path.stat().st_size>2_000_000:
            raise ValueError()
        cfg=tomllib.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}
        if cfg.get('profile'):
            raise ProbeError('检测到独立配置档案，无法确认默认线路。请使用离线比对。')
        provider=cfg.get('model_provider','openai')
        ids=list(cfg.get('mcp_servers',{}))
        if not isinstance(provider,str) or any(not re.fullmatch(r'[a-zA-Z0-9_-]{1,128}',n) for n in ids):
            raise ValueError()
        return provider,ids
    except (OSError,ValueError,TypeError):
        raise ProbeError('无法核对本机 Codex 的默认线路。') from None

def setup(sid,home,route,*,check_provider=True):
    if not NAMES or not (HERE/'dubias'/'shared_detector.bin').is_file():
        raise ProbeError('请重新安装含有完整指纹库的插件。')
    if not route['model'] or not route['effort']:
        raise ProbeError('缺少当前型号或推理档位。可用离线比对。')
    if not canonical(route['model']):
        raise ProbeError('参考库未收录当前型号，可离线查看相近候选。')
    if not executable('node'):
        raise ProbeError('评分需要 Node.js 22 或更高版本。')
    cli=executable('codex')
    if not cli:
        raise ProbeError('未找到 Codex 命令行程序。可用离线比对。')
    if not tomllib:raise ProbeError('CLI 抽测需要 Python 3.11+。可粘贴数字评分。')
    if not check_provider:return
    provider,ids=config(home)
    if provider_matches(sid,home,provider) is not True:
        raise ProbeError('默认服务商与会话记录不一致或无法确认，已暂停抽测。')
    return cli,provider,ids

def public(job):
    if not job:return None
    return copy.deepcopy(job['view'])

def inspect(sid,home,db):
    route=inspect_route(sid,home,db)
    block=''
    try:setup(sid,home,route,check_provider=False)
    except ProbeError as exc:block=str(exc)
    with LOCK:
        job=JOBS.get(sid)
        info=public(job)
    route.update(bankSize=len(NAMES),bankDate=BUILT,available=bool(canonical(route['model'])),blocked=block,
                 job=info,canScore=bool(executable('node') and NAMES))
    return route

def switches(cli):
    try:
        p=subprocess.run([cli,'exec','--help'],capture_output=True,timeout=9,creationflags=HIDDEN,check=True)
    except (OSError,subprocess.SubprocessError):
        raise ProbeError('本机 Codex 命令行程序不可用。') from None
    if not all(flag in p.stdout for flag in (b'--ephemeral',b'--no-subagents',b'--no-read-memories',b'--effort')):
        raise ProbeError('本机 CLI 不支持隔离抽测，请更新 Codex 或使用粘贴比对。')

def command(cli,model,effort,provider,ids):
    if _label(model)!=model or not canonical(model):
        raise ProbeError('型号无法比对。')
    settings=['model_provider='+json.dumps(provider),'model_reasoning_effort='+json.dumps(effort),
        'web_search="disabled"','project_doc_max_bytes=0','features.shell_tool=false',
        'features.plugins=false','features.apps=false','features.memories=false',
        'features.multi_agent=false','features.multi_agent_v2=false','features.hooks=false','features.shell_snapshot=false','check_for_update_on_startup=false']
    settings += ['mcp_servers.'+key+'.enabled=false' for key in ids]
    return [cli,'exec','--json','--ephemeral','--sandbox','read-only','--skip-git-repo-check',
            '--color','never','--model',model,'--effort',effort,'--no-subagents','--no-read-memories',*[x for pair in (('-c',a) for a in settings) for x in pair],'-']

def parse_output(out,err,code):
    if b'fallback metadata' in err.lower() or b'fallback metadata' in out.lower():
        raise ProbeError('CLI 无法识别目标型号的元数据，已停止，避免误用默认档位。')
    answer=''
    complete=False
    failure=bool(code)
    for line in out.splitlines():
        if not line.strip():continue
        try:
            e=json.loads(line)
            kind=e.get('type')
            if kind=='turn.completed':complete=True
            if kind=='turn.failed':failure=True
            if kind in ('item.started','item.completed'):
                item=e['item']
                if item['type'] not in ('agent_message','reasoning','error'):
                    raise ProbeError('检测到额外工具活动，已中止本批抽测。')
                if kind=='item.completed' and item['type']=='agent_message':
                    answer=item.get('text','')
        except (ValueError,KeyError,AttributeError,TypeError):
            raise ProbeError('无法解析 Codex 终端的响应。') from None
    if failure or not complete or not isinstance(answer,str) or not answer:
        msg=(err+out[-1400:]).lower()
        if b'429' in msg or b'quota' in msg or b'rate_limit' in msg:
            raise ProbeError('服务商限流或额度不足，未继续抽测。')
        if b'401' in msg or b'login' in msg or b'authentication' in msg:
            raise ProbeError('本机 Codex 无法连接当前账户，请核对登录状态。')
        if b'effort' in msg or b'model_not_found' in msg:
            raise ProbeError('当前线路不支持该型号或推理档位。')
        raise ProbeError('Codex 未返回完整样本，请检查本机 CLI 和当前线路。')
    return numbers(answer)

def numbers(text):
    if not isinstance(text,str) or len(text)>12000:
        raise ProbeError('请每组仅保留一条整数回答。')
    text=re.sub(r'^\s*```(?:json|text|csv)?\s*|\s*```\s*$','',text,flags=re.I).strip()
    if not text or not re.fullmatch(r'[0-9\s,;，；、\[\]]+',text):
        raise ProbeError('样本含有其他文字。请只保留 1 到 355 的整数序列。')
    seq=re.findall('[0-9]+',text)
    if not 80<=len(seq)<=600 or any(len(x)>3 or not 1<=int(x)<=355 for x in seq):
        raise ProbeError('每组需要 80 至 600 个整数，数值在 1 到 355 之间。')
    return ','.join(str(int(x)) for x in seq)

def update(job,**fields):
    with LOCK:
        if job['stop'].is_set():raise ProbeError('已停止抽测。')
        job['view'].update(fields)

def sample(job,cmd,prompt):
    with tempfile.TemporaryDirectory(prefix='mint-probe-') as folder:
        with LOCK:
            if job['stop'].is_set():raise ProbeError('已停止。')
            process=subprocess.Popen(cmd,cwd=folder,creationflags=HIDDEN,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            job['child']=process
        try:
            try:out,err=process.communicate(prompt.encode('utf8'),timeout=180)
            except subprocess.TimeoutExpired:
                process.kill();process.communicate()
                raise ProbeError('本组等待超过 180 秒，已停止抽测。')
        finally:
            with LOCK:job['child']=None
        if job['stop'].is_set():raise ProbeError('已停止。')
        return parse_output(out,err,process.returncode)

def worker(sid,home,db,job,offline):
    v=job['view']
    try:
        if offline is None:
            questions=sdk('challenges')['questions']
            if len(questions)!=3 or len({q['expected_count'] for q in questions})!=3:
                raise ProbeError('题组不完整，请检查参考库。')
            outputs=[]
            for i,q in enumerate(questions):
                route=inspect_route(sid,home,db)
                cfg=setup(sid,home,route)
                if (route['model'],route['effort'])!=(v['model'],v['effort']) or cfg[1]!=job['provider']:
                    raise ProbeError('本次对话的型号、档位或服务商已改变，已停止。')
                if not i:
                    cli=cfg[0]
                    switches(cli)
                elif cli!=cfg[0]:
                    raise ProbeError('检测到 CLI 版本切换，已停止。')
                cmd=command(cfg[0],v['model'],v['effort'],*cfg[1:])
                update(job,state='running',step=i+1)
                text=sample(job,cmd,q['prompt'])
                if text.count(',')+1<max(80,math.ceil(.55*q['expected_count'])):
                    raise ProbeError('回答中的有效整数太少，已停止本批，未自动重试。')
                outputs.append({'text':text,'expected_count':q['expected_count']})
                update(job,done=i+1)
        else:outputs=offline
        if len({o['text'] for o in outputs})<3:
            raise ProbeError('发现完全相同的序列，需使用三次独立生成的回答。')
        update(job,state='scoring')
        result=assess(sdk('score',outputs),v['model'])
        update(job,state='done',result=result,finished=int(time.time()))
    except Exception as exc:
        with LOCK:
            if job['stop'].is_set():
                v.update(state='cancelled',message='抽测已停止，已发送的请求仍可能计费。')
            else:
                v.update(state='error',message=str(exc) if isinstance(exc,ProbeError) else '本机抽测未完成，请检查 CLI 和评分组件。')

@contextmanager
def guard():
    # A nonblocking, system-scoped single-flight guard for panels in different processes.
    root=Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir())/'MintPanel'
    root.mkdir(parents=True,exist_ok=True)
    with (root/'probe.lock').open('a+b') as f:
        try:
            f.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:raise ProbeError('已有一批抽测正在进行，请等待结束。') from None
        yield

def run(sid,home,db,job,manual):
    try:
        with guard():worker(sid,home,db,job,manual)
    except (OSError,ProbeError) as e:
        with LOCK:job['view'].update(state='error',message=str(e) if isinstance(e,ProbeError) else '无法建立本地抽测锁。')

def start(sid,home,db,args,manual=False):
    route=inspect_route(sid,home,db)
    samples=None
    provider=None
    if manual:
        raw=args['samples']
        if not isinstance(raw,list) or len(raw)!=3:raise ValueError()
        samples=[]
        for line in raw:
            text=numbers(line)
            length=text.count(',')+1
            if not 165<=length<=355:
                raise ProbeError('每组请粘贴约 300 个整数，至少 165 个，至多 355 个。')
            samples.append({'text':text,'expected_count':length})
    else:
        if args.get('confirm')!=COST or args.get('model')!=route['model'] or args.get('effort')!=route['effort']:
            raise ProbeError('请刷新后重新确认当前型号、推理档位和抽测费用。')
        _,provider,_=setup(sid,home,route)
    with LOCK:
        if any(j['view']['state'] in ACTIVE for j in JOBS.values()):
            raise ProbeError('请等待上一次检测结束。')
        if len(JOBS)>24:JOBS.pop(next(iter(JOBS)))
        view=dict(state='checking',mode='paste' if manual else 'cli',done=0,step=0,started=int(time.time()),
                  model=route['model'],effort=route['effort'] if not manual else None)
        job=JOBS[sid]=dict(view=view,stop=threading.Event(),child=None,provider=provider)
        threading.Thread(target=run,args=(sid,home,db,job,samples),daemon=True).start()
        return public(job)

def status(sid,stop=False):
    with LOCK:
        job=JOBS.get(sid)
        if stop and job and job['view']['state'] in ACTIVE:
            job['stop'].set()
            job['view']['state']='stopping'
            proc=job['child']
            if proc is not None and proc.poll() is None:
                try:proc.kill()
                except OSError:pass
        return public(job)
def cleanup():
    with LOCK:
        for sid in list(JOBS):status(sid,True)
atexit.register(cleanup)
