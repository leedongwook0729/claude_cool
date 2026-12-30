# -*- coding: utf-8 -*-
"""제출 이력: 내가 보낸 쪽지의 첨부(원래 경로)를, 그 쪽지가 답한 받은 쪽지(요청)와 묶는다.

보낸 쪽지 본문의 'OOO님이 보낸글 >>YYYY/MM/DD HH:MM:SS' 인용으로 어떤 요청에 대한 답인지 찾는다.
내년에 비슷한 요청이 오면 "작년 이 요청에 이 파일을 냈다"를 바로 찾을 수 있다.
"""
from __future__ import annotations

import os
import re

import coolmsg

QUOTE_HEAD = re.compile(r'(\S+?)님이 보낸글\s*>>\s*(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)')
_CACHE = {'sig': None, 'items': []}


def build(con) -> list[dict]:
    """[{sent_date, to, files:[{name, path, exists}], req:{id, date, from, title, summary}|None}] 최신순."""
    sig = con.execute('PRAGMA database_list').fetchone()[2]
    if _CACHE['sig'] == sig:
        return _CACHE['items']
    rows = con.execute("SELECT MessageKey, SendDate, Receiver, FilePath, MessageText, Title FROM tbl_send "
                       "WHERE FilePath<>'' AND (DeletedDate IS NULL OR DeletedDate='') ORDER BY SendDate DESC").fetchall()
    items = []
    for r in rows:
        files = []
        for f in coolmsg.parse_files(r['FilePath']):
            p = os.path.join(f['origin_dir'], f['name']) if f['origin_dir'] else ''
            files.append({'name': f['name'], 'path': p, 'exists': bool(p) and os.path.isfile(p)})
        req = None
        m = QUOTE_HEAD.search(r['MessageText'] or '')
        if m:
            q = con.execute('SELECT MessageKey, ReceiveDate, Sender, Title FROM tbl_recv WHERE ReceiveDate LIKE ? LIMIT 1',
                            (m.group(2) + '%',)).fetchone()
            if q:
                req = {'id': q['MessageKey'], 'date': q['ReceiveDate'][:19],
                       'from': coolmsg.parse_people(q['Sender'])[:1] and coolmsg.parse_people(q['Sender'])[0],
                       'title': (q['Title'] or '').strip()}
        items.append({'sent_id': r['MessageKey'], 'sent_date': (r['SendDate'] or '')[:19],
                      'to': coolmsg.parse_people(r['Receiver']), 'title': (r['Title'] or '').strip(),
                      'files': files, 'req': req})
    _CACHE.update(sig=sig, items=items)
    return items


def sent_names(con) -> dict:
    """내가 보낸 적 있는 파일 이름(소문자) → {date, req_title}. 과거 자료 찾기 가산점용.
    원래 경로는 예전 PC·iCloud 폴더라 대부분 없으므로 이름으로 맞춘다."""
    out = {}
    for it in build(con):
        for f in it['files']:
            out.setdefault(f['name'].lower(), {'date': it['sent_date'],
                                               'req_title': (it['req'] or {}).get('title', '')})
    return out


if __name__ == '__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    con = coolmsg.connect()
    items = build(con)
    linked = [i for i in items if i['req']]
    print(f'보낸 첨부 쪽지 {len(items)}건, 요청과 연결 {len(linked)}건, '
          f"아직 남아 있는 파일 {sum(f['exists'] for i in items for f in i['files'])}개")
    for i in linked[:8]:
        print(i['sent_date'][:10], '←', i['req']['from'], i['req']['title'][:30], '|', ', '.join(f['name'][:30] for f in i['files']))
