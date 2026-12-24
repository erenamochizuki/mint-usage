"""Register or remove this local marketplace using the Codex CLI."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MARKET = 'mint-local'
PLUGIN = 'mint-usage@mint-local'
CLI = shutil.which('codex.exe') or os.getenv('CODEX_APP_RUNTIME_CLI_PATH')


def codex(*args):
    if not CLI or not Path(CLI).is_file():
        raise RuntimeError('未找到 Codex CLI。请确认 codex.exe 可以运行。')
    r = subprocess.run([CLI, 'plugin', *args, '--json'], cwd=ROOT, capture_output=True,
                       encoding='utf-8', errors='replace', timeout=50)
    if r.returncode:
        raise RuntimeError('Codex 未能完成操作。' + r.stderr.strip()[:360])
    return json.loads(r.stdout)


def register_pet():
    source = ROOT/'pet'/'gpt-niang'
    home = Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')
    dest = home/'pets'/'gpt-niang'
    if dest.exists():
        if not all((dest/name).is_file() and (dest/name).read_bytes()==(source/name).read_bytes()
                   for name in ('pet.json','spritesheet.webp')):
            print('已有同名的自定义宠物，已保留你的版本。')
        return
    dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(source,dest)
    print('已添加原生 GPT 娘。请在设置里的宠物列表中刷新并选择她。')


def run(action):
    if action not in ('install','remove'):
        raise RuntimeError('请通过安装或卸载文件启动。')
    has_market = False
    for group in codex('marketplace','list')['marketplaces']:
        if group['name'] == MARKET:
            if not Path(group['root']).exists() or not Path(group['root']).samefile(ROOT):
                raise RuntimeError('已有其他目录注册为 mint-local。请使用原目录卸载，未修改其他配置。')
            has_market = True
    installed = []
    if has_market:
        installed = codex('list','--marketplace',MARKET)['installed']
    has_plugin = any(p['pluginId']==PLUGIN for p in installed)
    if action=='install':
        if sys.version_info<(3,10):
            raise RuntimeError('需要 Python 3.10 或更高版本。')
        if not (ROOT/'plugins/mint-usage/panel.html').is_file() or not (ROOT/'.agents/plugins/marketplace.json').is_file():
            raise RuntimeError('文件不完整。请先将压缩包完整解压。')
        if not has_market:
            codex('marketplace','add',str(ROOT))
        try:
            codex('add',PLUGIN)
            active = codex('list','--marketplace',MARKET)['installed']
            if not any(p['pluginId']==PLUGIN and p.get('enabled') for p in active):
                raise RuntimeError('插件尚未启用，请在客户端的插件管理中启用薄荷用量。')
        except Exception:
            if not has_market and not codex('list','--marketplace',MARKET)['installed']:
                codex('marketplace','remove',MARKET)
            raise
        register_pet()
        print('薄荷用量已安装并启用。请保留本文件夹。\n重启客户端后，在一条聊天的右侧面板中选择「薄荷用量」。')
    else:
        if has_plugin:
            codex('remove',PLUGIN)
        if has_market and not any(p['pluginId']!=PLUGIN for p in installed):
            codex('marketplace','remove',MARKET)
        print('薄荷用量已卸载。原生 GPT 娘已保留。重启客户端后生效。')


if __name__=='__main__':
    try:
        run(sys.argv[1] if len(sys.argv)==2 else '')
    except (OSError,RuntimeError,ValueError,KeyError,subprocess.TimeoutExpired) as exc:
        print('操作未完成。',exc,file=sys.stderr)
        sys.exit(1)
