"""특별 시간표: 시험 기간처럼 평소 시간표 대신 쓰는 날.

설정 special_days = [{'name', 'from', 'to', 'bell': [['1', '08:50-10:00'], ...], 'lunch': '12:40-13:40',
                      'days': {'YYYY-MM-DD': {'1': '3-12 자율(수업)'}}, 'src': {'YYYY-MM-DD': 쪽지번호}}]
- 기간 안의 평일은 평소 수업을 빼고 여기 적힌 교시·배정만 고정 시간으로 본다.
- 그날 배정이 비어 있으면 받은 쪽지의 감독시간표(xlsx)에서 내 이름 줄을 찾아 채운다 (AI 를 쓰지 않는다).
  src 는 자동으로 채운 날의 표시. 선생님이 고친 날은 src 가 없어서 덮어쓰지 않는다.
"""
import datetime as dt
import re
import time

import coolmsg
import localfiles

_TRIED = {}      # 날짜 → 마지막으로 감독표를 찾아본 때
RETRY = 180
_ROLE = {'정': '정감독', '부': '부감독', '복도': '복도감독', '시험': '내 과목 시험'}


def find(date: dt.date, s: dict) -> dict | None:
    if date.weekday() > 4:
        return None
    d = date.isoformat()
    return next((x for x in s.get('special_days') or [] if x['from'] <= d <= x['to']), None)


def parse_duty(path: str, name: str, date: dt.date) -> dict | None:
    """감독시간표 엑셀에서 그 날짜 시트의 내 배정 {'1': '3-12 자율(수업)'}. 그 날짜 표가 아니거나 이름이 없으면 None."""
    import openpyxl
    day = re.compile(rf'(?<!\d)0?{date.month}\s*월\s*0?{date.day}\s*일')
    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        for ws in wb.worksheets:
            rows = [[re.sub(r'\s+', ' ', str(c)).strip() if c is not None else '' for c in r] for r in ws.iter_rows(values_only=True)]
            if not (day.search(ws.title) or any(day.search(c) for r in rows[:3] for c in r)):
                continue
            head = []
            for r in rows:
                if any(re.fullmatch(r'\d교시', c) for c in r):
                    head = r
                    continue
                if not head or name not in [c.replace(' ', '') for c in r]:
                    continue
                n = [c.replace(' ', '') for c in r].index(name)
                out, cur = {}, ''
                for i in range(n + 1, len(head)):
                    if '교사' in head[i]:
                        break        # 옆 사람 표로 넘어감
                    m = re.fullmatch(r'(\d)교시', head[i])
                    cur = m[1] if m else cur
                    if cur and i < len(r) and r[i]:
                        out[cur] = (out.get(cur, '') + ' ' + _ROLE.get(r[i], r[i])).strip()
                return out
    finally:
        wb.close()
    return None


def fill_duty(date: dt.date) -> None:
    """특별 시간표 날의 배정이 비었거나 자동으로 채운 것이면, 새로 온 감독시간표를 찾아 반영한다."""
    s = coolmsg.load_settings()
    sp, d = find(date, s), date.isoformat()
    if not sp or not s.get('my_name') or (d in sp['days'] and d not in sp['src']) or time.time() - _TRIED.get(d, 0) < RETRY:
        return
    _TRIED[d] = time.time()
    con = coolmsg.connect()
    try:
        files = coolmsg.find_files(con, '감독', None, (date - dt.timedelta(days=7)).isoformat(), 40)
        files = [f for f in files if f['box'] == 'recv' and '감독' in f['file'] and f['file'].lower().endswith('.xlsx')]
        for f in sorted(files, key=lambda x: x['msg_id'], reverse=True):
            if f['msg_id'] <= sp['src'].get(d, 0):
                break
            m = coolmsg.get_message(con, f['msg_id'], 'recv') or {}
            a = (m.get('files') or [])
            path = localfiles.locate(a[f['idx']], 'recv', s.get('download_dir') or '') if f['idx'] < len(a) else ''
            duty = parse_duty(path, s['my_name'], date) if path else None
            if duty is None:
                continue
            s = coolmsg.load_settings()     # 찾는 사이 설정이 바뀌었을 수 있다
            sp = find(date, s)
            if sp and not (d in sp['days'] and d not in sp['src']):
                sp['days'][d], sp['src'][d] = duty, f['msg_id']
                coolmsg.save_settings({'special_days': s['special_days']})
            return
    finally:
        con.close()
