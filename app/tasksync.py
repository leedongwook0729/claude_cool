# -*- coding: utf-8 -*-
"""쿨메신저 할 일 ↔ 구글 태스크 완료 표시 맞추기 (1 대 1).

연결된 짝마다 '마지막으로 같았던 상태'를 적어 두고(tasksync.json), 그 뒤에 바뀐 쪽을 다른 쪽에 옮긴다.
한 번도 같았던 적이 없는 짝은 어느 쪽이 맞는지 알 수 없으므로 건드리지 않는다.
"""
import json
import os
import threading
import time

import coolmsg

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tasksync.json')
_LOCK = threading.Lock()
_TOUCHED = {}        # 항목 key → 앱에서 방금 체크한 때 (그 전에 받아 온 구글 목록으로 되돌리지 않도록)
_LAST_START = 0.0


def links() -> dict:
    """{구글 태스크 id: 쿨메신저 항목 key}. 한 태스크에는 한 항목만."""
    out = {}
    for k, v in coolmsg.load_registered().items():
        g = v.get('task')
        if isinstance(g, str) and g != 'dup':
            out.setdefault(g, k)
    return out


def dup_links() -> dict:
    """{구글 태스크 id: [그 태스크와 같은 일로 본 쿨메신저 항목 key, ...]} (일괄·자동 등록에서 '이미 있음'으로 건너뛴 것)."""
    out = {}
    for k, v in coolmsg.load_registered().items():
        g = v.get('dup_of')
        if v.get('task') == 'dup' and isinstance(g, str) and g:
            out.setdefault(g, []).append(k)
    return out


def touch(key: str):
    _TOUCHED[key] = time.time()


def touch_gid(gid: str):
    k = links().get(gid)
    if k:
        touch(k)


def _load() -> dict:
    try:
        with open(FILE, encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _save(d: dict):
    tmp = FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f)
    os.replace(tmp, FILE)


def set_base(key: str, done: bool):
    with _LOCK:
        d = _load()
        d[key] = done
        _save(d)


def sync_due(tasks: list, started: float) -> bool:
    """이어진 할 일의 날짜를 구글 것으로 맞춘다 (구글에서 날짜를 바꾸면 앱의 목록·브리핑·추천도 따라간다)."""
    link, moved, up = links(), coolmsg.load_moved(), {}
    for t in tasks:
        k = link.get(t['id'])
        if not k or not t.get('due') or _TOUCHED.get(k, 0) >= started - 1:
            continue
        if t['due'] != (moved.get(k) or k.split('|', 1)[-1]):
            up[k] = t['due']
    return bool(up) and coolmsg.set_moved(up)


def sync(tasks: list, started: float, push) -> bool:
    """tasks: 방금 받은 구글 태스크 [{id, done}], started: 받기 시작한 때, push(id, done): 구글에 쓰기.
    앱 쪽 완료 표시를 바꿨으면 True. 구글 쪽은 tasks 의 done 도 함께 고친다."""
    global _LAST_START
    with _LOCK:
        if started < _LAST_START:      # 더 새로운 목록으로 이미 맞췄다
            return False
        _LAST_START = started
        base, done, link, dups = _load(), coolmsg.load_done(), links(), dup_links()
        before, changed = dict(base), False
        for t in tasks:
            for k in [link.get(t['id'])] + dups.get(t['id'], []):
                if not k or _TOUCHED.get(k, 0) >= started - 1:
                    continue
                app, goog = k in done, t['done']
                if app == goog:
                    base[k] = app
                elif k not in base and goog and k not in link.values():
                    # 처음 이어진 중복 항목: 구글에서 이미 끝낸 일이면 앱도 완료로
                    coolmsg.set_done(k, True)
                    base[k], changed = True, True
                elif k in base:
                    if base[k] != goog:     # 구글에서 바뀜 → 앱에
                        coolmsg.set_done(k, goog)
                        base[k], changed = goog, True
                    else:                   # 앱에서 바뀌었는데 구글에 못 전한 것 → 구글에
                        try:
                            push(t['id'], app)
                        except Exception:  # noqa: BLE001  다음에 다시
                            continue
                        t['done'] = base[k] = app
        if base != before:
            _save(base)
        return changed
