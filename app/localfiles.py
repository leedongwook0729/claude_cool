# -*- coding: utf-8 -*-
"""쪽지 첨부파일을 이 PC에서 찾아 연다.

쿨메신저 DB에는 첨부의 이름·크기·보낸 사람 PC의 경로만 있고 파일 자체는 없다.
- 받은 첨부: 쿨메신저가 내려받는 폴더(레지스트리 GetFile\\DownPath, 설정에서 바꿀 수 있음)에서 이름·크기로 찾는다.
  같은 파일을 여러 번 받아 생긴 '이름 (1).hwp' 도 같은 파일로 본다.
- 보낸 첨부: 내 PC의 원래 위치(origin_dir)에 아직 있으면 그 파일.
파일은 읽기만 하고 옮기거나 지우지 않는다.
"""
import os
import re
import threading
import time

REG_KEY = r'Software\Jiransoft\CoolMsg50\Option\GetFile'
_IDX = {'dir': None, 't': 0.0, 'map': {}, 'n': 0}
_LOCK = threading.Lock()
TTL = 60          # 폴더 목록을 다시 읽는 간격(초)
MAX_DEPTH = 2     # 하위 폴더는 2단계까지만


def detect_dir() -> str:
    """쿨메신저 설정에 저장된 첨부파일 받는 폴더. 없으면 ''."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
            v, _ = winreg.QueryValueEx(k, 'DownPath')
        v = os.path.expandvars(str(v or '')).strip()
        return v if v and os.path.isdir(v) else ''
    except OSError:
        return ''


def download_dir(override: str = '') -> str:
    if override and os.path.isdir(override):
        return override
    return detect_dir()


_DUP = re.compile(r'\s*\(\d+\)$')    # '이름 (1)' → '이름'


def _norm(name: str) -> str:
    stem, ext = os.path.splitext(name)
    return (_DUP.sub('', stem) + ext).lower()


def _index(d: str) -> dict:
    with _LOCK:
        if _IDX['dir'] == d and time.time() - _IDX['t'] < TTL:
            return _IDX['map']
        mp, n = {}, 0
        base = d.rstrip('\\/').count(os.sep)
        for root, dirs, files in os.walk(d):
            if root.count(os.sep) - base >= MAX_DEPTH:
                dirs[:] = []
            for f in files:
                p = os.path.join(root, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                mp.setdefault(_norm(f), []).append((p, st.st_size, st.st_mtime))
                n += 1
        _IDX.update(dir=d, t=time.time(), map=mp, n=n)
        return mp


def folder_info(override: str = '') -> dict:
    d = download_dir(override)
    if d:
        _index(d)
    return {'dir': d, 'detected': detect_dir(), 'files': _IDX['n'] if d else 0}


def locate(f: dict, box: str, override: str = '', verify: bool = True) -> str:
    """첨부 하나({name,size,origin_dir})의 이 PC 경로. 못 찾으면 ''.
    verify=False 는 목록 표시용: 1분 안에 만든 폴더 목록을 믿고 파일을 다시 확인하지 않는다(빠름)."""
    name = f.get('name') or ''
    if not name:
        return ''
    if box == 'send' and f.get('origin_dir'):
        p = os.path.join(f['origin_dir'], name)
        if os.path.isfile(p):
            return p
    d = download_dir(override)
    if not d:
        return ''
    cands = _index(d).get(_norm(name), [])
    if not cands:
        return ''
    same = [c for c in cands if c[1] == f.get('size')]
    pick = max(same or cands, key=lambda c: c[2])      # 크기가 같은 것 우선, 그중 최근 것
    return pick[0] if not verify or os.path.isfile(pick[0]) else ''


def open_path(p: str, reveal: bool = False):
    import subprocess
    if reveal:
        subprocess.Popen(['explorer', '/select,', os.path.normpath(p)])
    else:
        os.startfile(p)   # noqa: S606  (기본 프로그램으로 열기: 한글·엑셀 등)


def _pick(kind: str, initial: str, title: str) -> str:
    """Windows 기본 고르기 창(폴더 또는 .md·.txt 파일). 취소하면 ''."""
    import subprocess
    import sys
    fn = ('f.askdirectory(initialdir=sys.argv[1] or None,title=sys.argv[2])' if kind == 'dir' else
          'f.askopenfilename(initialdir=sys.argv[1] or None,title=sys.argv[2],filetypes=[("문서","*.md *.txt"),("모든 파일","*.*")])')
    code = ('import tkinter as t,tkinter.filedialog as f,sys;r=t.Tk();r.withdraw();r.attributes("-topmost",1);'
            f'print({fn} or "")')
    exe = sys.executable.replace('pythonw.exe', 'python.exe')
    p = subprocess.run([exe, '-I', '-c', code, initial or '', title], capture_output=True, text=True, encoding='utf-8',
                       timeout=600, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return os.path.normpath(p.stdout.strip()) if p.stdout.strip() else ''


def pick_folder(initial: str = '', title: str = '첨부파일 받는 폴더 고르기') -> str:
    """폴더 고르기 창을 띄우고 고른 경로를 돌려준다. 취소하면 ''."""
    return _pick('dir', initial, title)


def pick_file(initial: str = '', title: str = '파일 고르기') -> str:
    return _pick('file', initial, title)
