# -*- coding: utf-8 -*-
"""할일 탭의 '새로 올라온 항목' 초록 점.

처음 켠 때(base) 이후에 생긴 것만 새 항목으로 보고, 누르면 seen 에 적어 다시 보이지 않게 한다 (이 PC에만).
- 쿨메신저 항목: 쪽지를 받은 때, 또는 캘린더·태스크에 등록한 때(added)
- 구글 캘린더 일정: 구글이 알려 주는 만든 때 (반복 일정은 묶음 하나로)
- 구글 태스크: 만든 때를 알려 주지 않아, 전에 본 적 없는 id 면 새 항목
"""
import datetime as dt
import json
import os
import threading

FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'newmarks.json')
_LOCK = threading.RLock()


def _now() -> str:
    return dt.datetime.now().isoformat(timespec='seconds')


def _load() -> dict:
    try:
        with open(FILE, encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        d = {'base': _now(), 'known': None, 'added': {}, 'seen': {}}
        _save(d)
        return d


def _save(d: dict):
    tmp = FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, FILE)


def _local(s: str) -> str:
    """'2026-11-30T01:02:03.000Z'(구글, UTC) · '2026/11/30 10:02:03'(쿨메신저) → 같은 모양의 한국 시각"""
    s = (s or '').strip()
    if s.endswith('Z'):
        try:
            t = dt.datetime.fromisoformat(s[:19]).replace(tzinfo=dt.timezone.utc).astimezone()
        except (ValueError, OSError):
            return ''
        return t.replace(tzinfo=None).isoformat(timespec='seconds')
    return s[:19].replace('/', '-').replace(' ', 'T')


def note_added(keys, again=False):
    """캘린더·태스크에 새로 등록한 쿨메신저 항목. again: 전에 눌러 본 항목이라도 다시 표시 (직접 등록)."""
    with _LOCK:
        d = _load()
        for k in keys:
            d['added'][k] = _now()
            if again:
                d['seen'].pop(k, None)
        _save(d)


def note_tasks(tasks: list):
    """구글 태스크 목록을 받아 온 김에 처음 보는 id 를 적는다 (맨 처음에는 모두 '본 것'으로)."""
    with _LOCK:
        d = _load()
        first = d['known'] is None
        known = set(d['known'] or [])
        fresh = [t for t in tasks if t['id'] not in known]
        if not fresh and not first:
            return
        if not first:
            for t in fresh:
                if not t['done']:
                    d['added']['gt:' + t['id']] = _now()
        d['known'] = sorted(known | {t['id'] for t in fresh})
        _save(d)


def see(ids):
    with _LOCK:
        d = _load()
        for i in ids:
            d['seen'][str(i)[:300]] = _now()
        _save(d)


def mark_todos(items) -> list:
    items = list(items)
    with _LOCK:
        d = _load()
    for t in items:
        t['isnew'] = (not t['done'] and t['key'] not in d['seen']
                      and (t['key'] in d['added'] or _local(t['received']) > d['base']))
    return items


def mark_google(res: dict) -> dict:
    """캐시에 든 결과는 그대로 두고 isnew 를 붙인 사본을 돌려준다."""
    if res.get('state') != 'ready':
        return res
    with _LOCK:
        d = _load()
    seen, added = d['seen'], d['added']
    return {**res,
            'events': [{**e, 'isnew': 'g:' + e['nid'] not in seen and _local(e['created']) > d['base']}
                       for e in res['events']],
            'tasks': [{**t, 'isnew': not t['done'] and 'gt:' + t['id'] in added and 'gt:' + t['id'] not in seen}
                      for t in res['tasks']]}
