# -*- coding: utf-8 -*-
"""Claude 에 쿨메신저 커넥터와 스킬을 등록한다 (install.ps1 이 부른다).

  python -I setup_claude.py            등록 (여러 번 실행해도 됨)
  python -I setup_claude.py --remove   등록한 것만 지우기

- 커넥터: claude_desktop_config.json 의 mcpServers 에 coolmessenger 한 줄만 넣는다 (다른 설정은 그대로, 바꾸기 전 백업)
- 스킬: 사용자 폴더의 .claude/skills/coolmessenger/SKILL.md (직접 만든 스킬이 있으면 건드리지 않는다)
- 채팅용 스킬: 직접 올릴 수 있게 coolmessenger-skill.zip 을 만들어 둔다
"""
import glob
import json
import os
import shutil
import sys
import zipfile

APP = os.path.dirname(os.path.abspath(__file__))
BOT = os.path.dirname(APP)
NAME = 'coolmessenger'
SERVER = os.path.join(APP, 'mcp_server.py')
OLD_SERVER = os.path.join(BOT, 'mcp_server.py')   # 폴더 정리 전 위치
MARK = '<!-- coolmessenger-dashboard 설치 프로그램이 만든 파일 (다시 설치하면 새로 고쳐집니다) -->'


def config_paths() -> list[str]:
    """Claude 데스크톱 앱 설정 파일. 스토어 방식으로 설치된 앱은 패키지 폴더 안에 따로 있을 수 있다."""
    local, roaming = os.environ.get('LOCALAPPDATA', ''), os.environ.get('APPDATA', '')
    pkgs = glob.glob(os.path.join(glob.escape(local), 'Packages', 'Claude_*'))
    dirs = [d for d in (os.path.join(p, 'LocalCache', 'Roaming', 'Claude') for p in pkgs) if os.path.isdir(d)]
    main = os.path.join(roaming, 'Claude')
    if os.path.isdir(main):
        dirs.append(main)
    elif pkgs and not dirs:      # 앱은 있는데 아직 한 번도 열지 않은 경우
        os.makedirs(main)
        dirs.append(main)
    return [os.path.join(d, 'claude_desktop_config.json') for d in dirs]


def _write(path: str, text: str):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    os.replace(tmp, path)


def _ours(entry) -> bool:
    return isinstance(entry, dict) and any(
        os.path.normcase(str(a)) in (os.path.normcase(SERVER), os.path.normcase(OLD_SERVER)) for a in entry.get('args') or [])


def connector(path: str, remove=False) -> str:
    cfg = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8-sig') as f:
            text = f.read()
        cfg = json.loads(text) if text.strip() else {}
    servers = cfg.get('mcpServers', {}) if isinstance(cfg, dict) else None
    if not isinstance(servers, dict):
        raise ValueError('설정 파일 모양이 예상과 다릅니다')
    old = servers.get(NAME)
    if remove:
        if not _ours(old):
            return '지울 커넥터가 없습니다'
        del servers[NAME]
    else:
        new = {**(old if isinstance(old, dict) else {}), 'command': sys.executable, 'args': ['-I', SERVER]}
        if new == old:
            return '커넥터가 이미 연결되어 있습니다'
        cfg['mcpServers'] = {**servers, NAME: new}
    if os.path.exists(path):
        shutil.copy2(path, path + '.coolmessenger.bak')
    _write(path, json.dumps(cfg, ensure_ascii=False, indent=2) + '\n')
    return '커넥터를 지웠습니다' if remove else '커넥터를 연결했습니다'


def skill(remove=False) -> str:
    root = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(os.path.expanduser('~'), '.claude')
    path = os.path.join(root, 'skills', NAME, 'SKILL.md')
    old = None
    if os.path.exists(path):
        with open(path, encoding='utf-8-sig') as f:
            old = f.read()
    if old is not None and MARK not in old:
        return '직접 만든 coolmessenger 스킬이 있어 그대로 두었습니다'
    if remove:
        if old is None:
            return '지울 스킬이 없습니다'
        os.remove(path)
        try:
            os.rmdir(os.path.dirname(path))   # 비어 있을 때만 지워진다
        except OSError:
            pass
        return '스킬을 지웠습니다'
    with open(os.path.join(BOT, 'skills', 'code', NAME, 'SKILL.md'), encoding='utf-8') as f:
        text = f.read()
    text = text.replace('{MARK}', MARK).replace('{PY}', sys.executable).replace('{BOT}', BOT)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    _write(path, text)
    return '스킬을 새로 고쳤습니다' if old is not None else '스킬을 설치했습니다'


def chat_zip() -> str:
    out = os.path.join(BOT, 'coolmessenger-skill.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(BOT, 'skills', 'chat', NAME, 'SKILL.md'), NAME + '/SKILL.md')
    return '채팅용 스킬 파일: ' + out


def main() -> int:
    remove, bad = '--remove' in sys.argv[1:], 0

    def run(fn, *a):
        nonlocal bad
        try:
            print('  ' + fn(*a))
        except Exception as e:  # noqa: BLE001  하나가 안 돼도 나머지는 계속
            bad = 1
            print(f'  [실패] {e}')
    paths = config_paths()
    for p in paths:
        run(connector, p, remove)
    if not paths and not remove:
        bad = 1
        print('  Claude 데스크톱 앱을 찾지 못해 커넥터는 연결하지 않았습니다. 앱 설치 후 install.bat 을 다시 실행해 주세요.')
    run(skill, remove)
    if not remove:
        run(chat_zip)
    return bad


if __name__ == '__main__':
    sys.exit(main())
