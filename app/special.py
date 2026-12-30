"""특별 시간표: 시험 기간처럼 평소 시간표 대신 쓰는 날.

설정 special_days = [{'name', 'from', 'to', 'bell': [['1', '08:50-10:00'], ...], 'lunch': '12:40-13:40',
                      'days': {'YYYY-MM-DD': {'1': '3-12 자율(수업)'}}, 'src': {'YYYY-MM-DD': 쪽지번호}}]
- 기간 안의 평일은 평소 수업을 빼고 여기 적힌 교시·배정만 고정 시간으로 본다.
- auto() 가 받은 감독시간표(xlsx)·타종표(hwp)와 캘린더를 보고 기간·교시·내 배정을 스스로 채운다 (AI 를 쓰지 않는다).
  bell_src 는 교시 시각을 읽어 온 타종표 쪽지번호(손으로 고치면 없어진다), auto 는 스스로 만든 기간.
  src 는 자동으로 채운 날의 표시. 선생님이 고친 날은 src 가 없어서 덮어쓰지 않는다.
"""
import datetime as dt
import json
import os
import re
import time

import coolmsg
import localfiles

STATE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'special_state.json')   # 스스로 만든 날 (지운 뒤 다시 만들지 않게)
_TRIED = {}      # 날짜 → 마지막으로 쪽지를 찾아본 때
_PARSED = {}
NOTE = {}        # 날짜 → 화면에 덧붙일 말 (첨부를 받아 달라 등)
RETRY = 120
_EXAM = re.compile(r'정기\s*시험|정기\s*고사|지필\s*평가|중간\s*고사|기말\s*고사')
_NOT_EXAM = re.compile(r'준비|원안|출제|대비|제출|결과|성적|이의|연수|마감|회의|협의')
_ROLE = {'정': '정감독', '부': '부감독', '복도': '복도감독', '시험': '내 과목 시험', '자': '자율'}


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
                if sum(bool(re.search(r'\d교시$', c)) for c in r) > 1:
                    head = r
                    continue
                if not head or name not in [c.replace(' ', '') for c in r]:
                    continue
                n = [c.replace(' ', '') for c in r].index(name)
                out, cur = {}, ''
                for i in range(n + 1, len(head)):
                    if '교사' in head[i]:
                        break        # 옆 사람 표로 넘어감
                    m = re.search(r'(\d)교시$', head[i])
                    cur = m[1] if m else cur
                    if cur and i < len(r) and r[i]:
                        out[cur] = (out.get(cur, '') + ' ' + _ROLE.get(r[i], r[i])).strip()
                return out
    finally:
        wb.close()
    return None


def parse_bell(text: str) -> tuple[list, tuple | None]:
    """시험 타종표 글자 → ([['1', '08:50-10:00'], ...], 적용 기간). 교시마다 입실 예비령부터 종료령까지."""
    bell, cur, times = [], '', []

    def flush():
        if cur and len(times) > 1 and cur not in [r[0] for r in bell]:
            bell.append([cur, f'{times[0]}-{times[-1]}'])
    for line in text.splitlines():
        m = re.match(r'\s*(\d)\s*교시', line)
        if m:
            flush()
            cur, times = m[1], []
        if cur:
            times += [t.zfill(5) for t in re.findall(r'\d{1,2}:\d{2}', line)]
            if '종료령' in line:
                flush()
                cur = ''
    flush()
    m = re.search(r'(\d{1,2})\.(\d{1,2})\s*\(.\)\s*[~∼-]\s*(\d{1,2})\.(\d{1,2})', text[:200])
    return (bell if len(bell) > 1 else []), (tuple(int(x) for x in m.groups()) if m else None)


def _state() -> dict:
    try:
        with open(STATE_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _files(con, word: str, since: dt.date, exts: tuple, s: dict) -> list:
    """받은 쪽지 첨부 중 이름에 word 가 든 것 (새것 먼저) [(쪽지번호, 이 PC 경로 또는 '', 받은 날)]."""
    out = []
    for f in coolmsg.find_files(con, word, None, since.isoformat(), 60):
        if f['box'] != 'recv' or word not in f['file'] or not f['file'].lower().endswith(exts):
            continue
        a = (coolmsg.get_message(con, f['msg_id'], 'recv') or {}).get('files') or []
        if f['idx'] < len(a):
            out.append((f['msg_id'], localfiles.locate(a[f['idx']], 'recv', s.get('download_dir') or ''), f['date'][:10].replace('/', '-')))
    return sorted(out, reverse=True)


def _duty_in(path: str, s: dict, date: dt.date):
    key = (path, os.path.getmtime(path), s['my_name'], date)
    if key not in _PARSED:
        try:
            _PARSED[key] = parse_duty(path, s['my_name'], date)
        except Exception:  # noqa: BLE001  깨진 파일
            _PARSED[key] = None
    return _PARSED[key]


def auto(date: dt.date, google=None) -> bool:
    """시험 기간을 스스로 알아채 특별 시간표를 만들고, 교시 시각과 내 배정을 채운다. 바뀐 것이 있으면 True.
    - 시험인지: 그날 감독시간표(xlsx)가 왔거나, 캘린더에 그날 정기시험이 있고 최근 타종표가 왔을 때
    - 손으로 고친 것(bell_src·src 가 없는 것)은 덮어쓰지 않고, 지운 기간은 다시 만들지 않는다."""
    d = date.isoformat()
    if date.weekday() > 4 or time.time() - _TRIED.get(d, 0) < RETRY:
        return False
    _TRIED[d] = time.time()
    s = coolmsg.load_settings()
    if not s.get('my_name'):
        return False
    con = coolmsg.connect()
    try:
        sheets = _files(con, '감독', date - dt.timedelta(days=7), ('.xlsx',), s)
        bells = _files(con, '타종', date - dt.timedelta(days=14), ('.hwp', '.hwpx'), s)
    finally:
        con.close()
    found = next(((n, x) for n, p, _ in sheets if p for x in [_duty_in(p, s, date)] if x is not None), None)
    bell, span, bell_id = [], None, 0
    for n, p, _ in bells:
        if p:
            import matcher
            bell, span = parse_bell(matcher.doc_text(p))
            if bell:
                bell_id = n
                break

    s = coolmsg.load_settings()     # 읽는 사이 설정이 바뀌었을 수 있다
    sp, st, changed = find(date, s), _state(), False
    if not sp and d not in st.get('made', []):
        last, name = date, ''
        if google:      # 캘린더의 시험 일정이 이어지는 마지막 날까지
            try:
                ev = google(d, (date + dt.timedelta(days=7)).isoformat()).get('events') or []
            except Exception:  # noqa: BLE001
                ev = []
            days = {e['due']: e['title'] for e in ev if not e.get('time') and _EXAM.search(e['title']) and not _NOT_EXAM.search(e['title'])}
            name, x = days.get(d, ''), date
            while name and (x.weekday() > 4 or x.isoformat() in days):
                last = x if x.weekday() < 5 else last
                x += dt.timedelta(days=1)
        if span:        # 타종표에 적힌 기간이 있으면 그 안에서만
            try:
                a, b = dt.date(date.year, span[0], span[1]), dt.date(date.year, span[2], span[3])
                last = max(date, min(last, b))
                if not a <= date <= b:
                    bell, bell_id = [], 0
            except ValueError:
                pass
        if found or (name and bells):
            if not bell:    # 타종표가 없으면 평소 일과표의 시각으로
                row = (s.get('bell') or {}).get('tt' if date.weekday() in (1, 3) else 'mwf') or []
                bell = [[re.sub(r'\D', '', r[0]), r[1]] for r in row if '점심' not in r[0]]
            prev = next((x for x in s['special_days'] if x.get('auto') and x['bell'] == bell
                         and 0 < (date - dt.date.fromisoformat(x['to'])).days <= 4), None)
            if prev:
                prev['to'] = last.isoformat()
            else:
                s['special_days'].append({'name': name or '정기시험', 'from': d, 'to': last.isoformat(), 'bell': bell, 'lunch': _lunch(bell) if bell_id else '',
                                          'days': {}, 'src': {}, 'bell_src': bell_id or 1, 'auto': True})
            made = [(date + dt.timedelta(days=i)).isoformat() for i in range((last - date).days + 1)]
            tmp = STATE_FILE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'made': (st.get('made', []) + made)[-60:]}, f)
            os.replace(tmp, STATE_FILE)
            sp, changed = find(date, s), True
    NOTE.pop(d, None)
    if sp:
        if sp.get('bell_src') and bell_id > sp['bell_src']:      # 바뀐 타종표가 다시 온 경우
            sp['bell'], sp['lunch'], sp['bell_src'], changed = bell, _lunch(bell), bell_id, True
        mine = d in sp['days'] and d not in sp['src']
        if found and not mine and found[0] > sp['src'].get(d, 0):
            sp['days'][d], sp['src'][d], changed = found[1], found[0], True
        # 쪽지는 왔는데 첨부를 아직 안 받은 것 (감독표는 그날 온 것만, 타종표는 더 새것이 있을 때만)
        need = []
        if d not in sp['days'] and any(not p and t == d for _, p, t in sheets):
            need.append('감독시간표')
        if sp.get('bell_src') and any(not p and n > sp['bell_src'] for n, p, _ in bells):
            need.append('타종표')
        if need:
            NOTE[d] = ' — 쿨메신저에서 ' + '·'.join(need) + ' 첨부를 받아 주세요'
        elif d not in sp['days']:
            NOTE[d] = ' — 내 감독·자율 배정 아직 모름'
    if changed:
        coolmsg.save_settings({'special_days': s['special_days']})
    return changed


def _lunch(bell: list) -> str:
    """시험이 끝난 뒤 한 시간."""
    h, m = map(int, bell[-1][1].split('-')[1].split(':'))
    return f'{h:02d}:{m:02d}-{h + 1:02d}:{m:02d}'
