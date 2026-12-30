# -*- coding: utf-8 -*-
"""Google Tasks 연동 (표준 라이브러리만 사용).

준비물: Google Cloud 콘솔에서 받은 'OAuth 클라이언트 ID(데스크톱 앱)' JSON 을
        bot\\google_client.json 으로 저장.
처음 한 번 authorize() 로 브라우저 로그인 → bot\\google_token.json 에 토큰 저장 (이 PC에만 보관).
권한은 Tasks(읽기·쓰기), Calendar 목록 읽기, Calendar 일정 만들기(calendar.events)만 요청한다.
캘린더 일정은 할일 탭에 보여 주고, 사용자가 대시보드에서 [추가]로 만든 일정만 기본 캘린더에 넣는다.
"""
import base64
import hashlib
import json
import os
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # bot 폴더
CLIENT_FILE = os.path.join(BASE, 'google_client.json')
TOKEN_FILE = os.path.join(BASE, 'google_token.json')
CAL_SCOPE = 'https://www.googleapis.com/auth/calendar.readonly'
CAL_WRITE_SCOPE = 'https://www.googleapis.com/auth/calendar.events'
# 태스크 읽기·쓰기 + 캘린더 목록 읽기 + 일정 만들기(대시보드에서 직접 추가)
SCOPE = ' '.join(['https://www.googleapis.com/auth/tasks', CAL_SCOPE, CAL_WRITE_SCOPE])
CAL_API = 'https://www.googleapis.com/calendar/v3'
AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
API = 'https://tasks.googleapis.com/tasks/v1'

AUTH_STATE = {'state': 'idle', 'message': ''}


def _client():
    if not os.path.exists(CLIENT_FILE):
        return None
    with open(CLIENT_FILE, encoding='utf-8') as f:
        j = json.load(f)
    c = j.get('installed') or j.get('web') or {}
    return {'id': c.get('client_id'), 'secret': c.get('client_secret')} if c.get('client_id') else None


def save_client(text: str) -> dict:
    """설정 탭에서 올린 OAuth 클라이언트 JSON(데스크톱 앱 유형)을 검사해 저장. 기존 로그인 토큰은 지운다."""
    try:
        j = json.loads(text)
    except ValueError:
        raise ValueError('JSON 파일이 아닙니다')
    c = j.get('installed') or j.get('web') or {}
    if not c.get('client_id') or not c.get('client_secret'):
        raise ValueError('구글 OAuth 클라이언트 파일이 아닙니다 (client_id 없음)')
    if not j.get('installed'):
        raise ValueError("'데스크톱 앱' 유형으로 만든 클라이언트가 필요합니다")
    tmp = CLIENT_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(j, f)
    os.replace(tmp, CLIENT_FILE)
    try:
        os.remove(TOKEN_FILE)
    except OSError:
        pass
    return status()


def _load_token():
    try:
        with open(TOKEN_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _save_token(t):
    tmp = TOKEN_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(t, f)
    os.replace(tmp, TOKEN_FILE)


def status() -> dict:
    if not _client():
        return {'state': 'no_client', 'message': 'google_client.json 이 없습니다'}
    if AUTH_STATE['state'] == 'waiting':
        return dict(AUTH_STATE)
    t = _load_token()
    if not t or not t.get('refresh_token'):
        return {'state': 'need_login', 'message': AUTH_STATE.get('message', '')}
    return {'state': 'ready', 'calendar': has_calendar(t), 'cal_write': CAL_WRITE_SCOPE in (t.get('scope') or '')}


def has_calendar(t=None) -> bool:
    """예전(태스크만) 로그인 토큰이면 False → 다시 로그인하면 캘린더 읽기 권한이 붙는다."""
    t = t or _load_token() or {}
    return CAL_SCOPE in (t.get('scope') or '')


NET_MSG = '구글 서버와 연결이 잠깐 끊겼습니다. 잠시 후 다시 눌러 주세요'


def _is_net_error(e) -> bool:
    """학교망·보안 프로그램 때문에 잠깐 끊기는 연결 오류 (SSL EOF, 연결 재설정, 시간 초과 등)."""
    import ssl
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (500, 502, 503, 504)
    return isinstance(e, (urllib.error.URLError, ssl.SSLError, ConnectionError, TimeoutError, socket.timeout))


def _post_form(url, data):
    for attempt in range(4):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(),
                                     headers={'Content-Type': 'application/x-www-form-urlencoded'})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if _is_net_error(e) and attempt < 3:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(f'구글 인증 오류: {e.read().decode(errors="replace")[:200]}')
        except Exception as e:  # noqa: BLE001
            if _is_net_error(e) and attempt < 3:
                time.sleep(1.5 * (attempt + 1))
                continue
            if _is_net_error(e):
                raise ConnectionError(NET_MSG)
            raise


def authorize() -> dict:
    """브라우저에서 구글 로그인 창을 연다. 로그인이 끝나면 토큰을 저장한다 (백그라운드)."""
    c = _client()
    if not c:
        raise RuntimeError('google_client.json 이 없습니다. 안내대로 받은 파일을 bot 폴더에 넣어 주세요')
    if AUTH_STATE['state'] == 'waiting':
        return dict(AUTH_STATE)
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    redirect = f'http://127.0.0.1:{port}/'
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    state = secrets.token_urlsafe(16)
    got = {}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get('state', [''])[0] == state:
                got['code'] = q.get('code', [''])[0]
                got['error'] = q.get('error', [''])[0]
            msg = '연결되었습니다. 이 창을 닫고 대시보드로 돌아가세요.' if got.get('code') else '연결하지 못했습니다. 대시보드에서 다시 시도해 주세요.'
            body = f'<meta charset="utf-8"><p style="font:16px sans-serif;padding:40px">{msg}</p>'.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(('127.0.0.1', port), H)
    srv.timeout = 1

    def wait():
        end = time.time() + 300
        try:
            while time.time() < end and 'code' not in got:
                srv.handle_request()
            if not got.get('code'):
                AUTH_STATE.update(state='idle', message='구글 로그인이 완료되지 않았습니다' + (f" ({got['error']})" if got.get('error') else ''))
                return
            t = _post_form(TOKEN_URL, {'code': got['code'], 'client_id': c['id'], 'client_secret': c['secret'] or '',
                                       'redirect_uri': redirect, 'grant_type': 'authorization_code',
                                       'code_verifier': verifier})
            t['expires_at'] = time.time() + int(t.get('expires_in', 3600)) - 60
            _save_token(t)
            AUTH_STATE.update(state='idle', message='')
        except Exception as e:  # noqa: BLE001
            AUTH_STATE.update(state='idle', message=str(e)[:200])
        finally:
            srv.server_close()

    AUTH_STATE.update(state='waiting', message='브라우저에서 구글 로그인을 마쳐 주세요')
    threading.Thread(target=wait, daemon=True).start()
    url = AUTH_URL + '?' + urllib.parse.urlencode({
        'client_id': c['id'], 'redirect_uri': redirect, 'response_type': 'code', 'scope': SCOPE,
        'access_type': 'offline', 'prompt': 'consent', 'state': state,
        'code_challenge': challenge, 'code_challenge_method': 'S256'})
    webbrowser.open(url)
    return dict(AUTH_STATE)


_TOKEN_LOCK = threading.Lock()   # 여러 요청이 동시에 토큰을 갱신하지 않도록


def _access_token():
    with _TOKEN_LOCK:
        return _access_token_locked()


def _access_token_locked():
    c, t = _client(), _load_token()
    if not c or not t or not t.get('refresh_token'):
        raise PermissionError('구글 태스크 연결이 필요합니다')
    if time.time() >= t.get('expires_at', 0):
        try:
            n = _post_form(TOKEN_URL, {'client_id': c['id'], 'client_secret': c['secret'] or '',
                                       'refresh_token': t['refresh_token'], 'grant_type': 'refresh_token'})
        except ConnectionError:
            raise                      # 네트워크 문제는 로그인 만료가 아니다 (토큰을 지우지 않음)
        except RuntimeError:
            # 테스트 모드 앱은 7일마다 로그인이 만료된다 → 토큰을 지우고 다시 로그인하게 한다
            try:
                os.remove(TOKEN_FILE)
            except OSError:
                pass
            raise PermissionError('구글 태스크 로그인이 만료되었습니다. 다시 로그인해 주세요')
        t['access_token'] = n['access_token']
        t['expires_at'] = time.time() + int(n.get('expires_in', 3600)) - 60
        _save_token(t)
    return t['access_token']


def _api(method, path, body=None, retry=True):
    """retry: 연결이 잠깐 끊기면 몇 번 다시 시도한다. 새로 만드는 POST 는 중복을 막으려고 호출하는 쪽에서 따로 처리."""
    tries = 4 if retry else 1
    for attempt in range(tries):
        req = urllib.request.Request(path if path.startswith('https://') else API + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Authorization': 'Bearer ' + _access_token(),
                                              'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 401:
                try:
                    os.remove(TOKEN_FILE)
                except OSError:
                    pass
                raise PermissionError('구글 태스크 로그인이 만료되었습니다. 다시 로그인해 주세요')
            if _is_net_error(e) and attempt < tries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raw = e.read().decode(errors='replace')
            if e.code == 403 and 'calendar' in path and ('SERVICE_DISABLED' in raw or 'has not been used' in raw):
                raise RuntimeError('구글 클라우드 프로젝트에서 Google Calendar API를 켜 주세요 (guide 폴더의 TASKS_SETUP.md 참고)')
            raise RuntimeError(f'구글 오류 {e.code}: {raw[:200]}')
        except Exception as e:  # noqa: BLE001
            if not _is_net_error(e):
                raise
            if attempt < tries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise ConnectionError(NET_MSG)


def create_task(title: str, notes: str = '', due_date: str = '') -> dict:
    """기본 목록(@default)에 할 일을 추가. 마감은 날짜만 반영된다 (Tasks API 제약)."""
    title = (title or '').strip()[:500]
    if not title:
        raise ValueError('제목을 입력해 주세요')
    body = {'title': title, 'notes': (notes or '')[:2000]}
    if due_date:
        body['due'] = f'{due_date}T00:00:00.000Z'
    for attempt in range(3):
        try:
            t = _api('POST', '/lists/@default/tasks', body, retry=False)
            return {'ok': True, 'id': t.get('id'), 'link': t.get('webViewLink') or 'https://tasks.google.com/'}
        except ConnectionError:
            # 응답만 끊기고 실제로는 만들어졌을 수 있다 → 같은 제목·마감이 있으면 그걸로 끝
            time.sleep(1.5 * (attempt + 1))
            try:
                for x in list_tasks(due_date):
                    if x['title'] == title and (not due_date or x['due'] == due_date):
                        return {'ok': True, 'id': x['id'], 'link': 'https://tasks.google.com/'}
            except ConnectionError:
                pass
    raise ConnectionError(NET_MSG)


def list_tasks(due_min: str = '') -> list[dict]:
    """기본 목록의 할 일(완료 포함). 일괄 등록 때 중복 판단용. due_min: 'YYYY-MM-DD' 이후 마감만."""
    out, token = [], ''
    for _ in range(10):
        q = {'showCompleted': 'true', 'showHidden': 'true', 'maxResults': '100'}
        if due_min:
            q['dueMin'] = f'{due_min}T00:00:00.000Z'
        if token:
            q['pageToken'] = token
        j = _api('GET', '/lists/@default/tasks?' + urllib.parse.urlencode(q))
        for t in j.get('items', []):
            out.append({'id': t.get('id'), 'title': t.get('title', ''), 'due': (t.get('due') or '')[:10],
                        'done': t.get('status') == 'completed'})
        token = j.get('nextPageToken')
        if not token:
            break
    return out


def delete_task(task_id: str):
    _api('DELETE', f'/lists/@default/tasks/{urllib.parse.quote(task_id)}')


def set_task_done(task_id: str, done: bool):
    body = {'status': 'completed'} if done else {'status': 'needsAction', 'completed': None}
    _api('PATCH', f'/lists/@default/tasks/{urllib.parse.quote(task_id)}', body)


def set_task_due(task_id: str, due: str):
    """마감 날짜 바꾸기 (빈 값이면 기한 없음)."""
    _api('PATCH', f'/lists/@default/tasks/{urllib.parse.quote(task_id)}', {'due': f'{due}T00:00:00.000Z' if due else None})


def move_event(cal_id: str, event_id: str, days: int):
    """일정을 며칠 앞뒤로 옮긴다. 시각·길이는 그대로. 반복 일정은 그 회차만."""
    import datetime as _dt
    if CAL_WRITE_SCOPE not in ((_load_token() or {}).get('scope') or ''):
        raise PermissionError('일정을 바꿀 권한이 없습니다. 구글 다시 로그인이 필요합니다')
    url = f"{CAL_API}/calendars/{urllib.parse.quote(cal_id or 'primary', safe='')}/events/{urllib.parse.quote(event_id, safe='')}"
    e = _api('GET', url)
    if e.get('status') == 'cancelled':
        raise RuntimeError('캘린더에서 지워진 일정입니다')

    def shift(x):
        k = 'date' if 'date' in x else 'dateTime'
        d = _dt.date.fromisoformat(x[k][:10]) + _dt.timedelta(days=days)
        return {**x, k: d.isoformat() + x[k][10:]}
    _api('PATCH', url, {'start': shift(e['start']), 'end': shift(e['end'])})


SEEN = {}   # 마지막으로 읽은 태스크 {id: 제목·마감·메모…} (자동 업무 팝업에 등록된 내용을 보여 줄 때)


def open_tasks(due_min: str, due_max: str) -> list[dict]:
    """할일 탭용: 기본 목록에서 마감이 기간 안인 것 + 마감 없는 미완료 할 일 (최근 완료 포함)."""
    # 끝낸 할 일이 수백 개라 전부 받으면 느리다 → 안 끝낸 것 + 기간 시작 이후에 끝낸 것만 동시에 받는다
    def pages(q):
        got, token = [], ''
        for _ in range(10):
            j = _api('GET', '/lists/@default/tasks?' + urllib.parse.urlencode({**q, 'maxResults': '100',
                                                                              **({'pageToken': token} if token else {})}))
            got += j.get('items', [])
            token = j.get('nextPageToken')
            if not token:
                break
        return got
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as ex:
        a = ex.submit(pages, {'showCompleted': 'false'})
        # 마감 전에 미리 끝낸 것도 잡도록 기간 시작 30일 전부터 끝낸 것
        since = (__import__('datetime').date.fromisoformat(due_min) - __import__('datetime').timedelta(days=30)).isoformat()
        b = ex.submit(pages, {'showCompleted': 'true', 'showHidden': 'true', 'completedMin': f'{since}T00:00:00.000Z'})
        items = {t['id']: t for t in a.result() + b.result()}.values()
    import newmarks   # 기간으로 거르기 전의 전체로 '처음 보는 할 일'을 가린다
    newmarks.note_tasks([{'id': t['id'], 'done': t.get('status') == 'completed'} for t in items
                         if not t.get('deleted')])
    out, seen = [], {}
    for t in items:
        if t.get('deleted') or not (t.get('title') or '').strip():
            continue
        due = (t.get('due') or '')[:10]
        done = t.get('status') == 'completed'
        # in: 이 기간에 보일 것 (나머지는 쿨메신저 항목과 완료·날짜를 맞추는 데만 쓴다)
        shown = due_min <= due <= due_max if due else not done
        out.append({'in': shown, 'id': t['id'], 'title': t['title'].strip(), 'due': due, 'done': done,
                    'notes': (t.get('notes') or '')[:200], 'link': t.get('webViewLink') or 'https://tasks.google.com/'})
        seen[t['id']] = {**out[-1], 'notes': (t.get('notes') or '')[:2000]}
    # 안 끝낸 태스크는 늘 전부 받는다 → 이번에 없으면 지운 것. 끝낸 것은 기간에 따라 빠질 수 있어 남겨 둔다
    for k in [k for k, v in list(SEEN.items()) if not v['done'] and k not in seen]:
        SEEN.pop(k, None)
    SEEN.update(seen)
    return out


def create_event(title: str, date: str, start: str = '', end: str = '', location: str = '', notes: str = '',
                 remind='default') -> dict:
    """대시보드에서 직접 추가하는 일정 → 기본 캘린더. start/end: 'HH:MM' (비우면 종일).
    remind: 'default'(캘린더 기본 알림) / 'none' / 시작 몇 분 전(숫자, 종일 일정은 그날 0시 기준)."""
    import datetime as _dt
    title = (title or '').strip()[:200]
    if not title:
        raise ValueError('제목을 입력해 주세요')
    d = _dt.date.fromisoformat((date or '').strip())
    tok = _load_token() or {}
    if CAL_WRITE_SCOPE not in (tok.get('scope') or ''):
        raise PermissionError('일정을 만들 권한이 없습니다. 구글 다시 로그인이 필요합니다')
    body = {'summary': title, 'location': (location or '').strip()[:200], 'description': (notes or '')[:2000]}
    if start:
        s = _dt.datetime.combine(d, _dt.time.fromisoformat(start))
        e = _dt.datetime.combine(d, _dt.time.fromisoformat(end)) if end else s + _dt.timedelta(hours=1)
        if e <= s:
            e = s + _dt.timedelta(hours=1)
        body['start'] = {'dateTime': s.isoformat(timespec='seconds'), 'timeZone': 'Asia/Seoul'}
        body['end'] = {'dateTime': e.isoformat(timespec='seconds'), 'timeZone': 'Asia/Seoul'}
    else:
        body['start'] = {'date': d.isoformat()}
        body['end'] = {'date': (d + _dt.timedelta(days=1)).isoformat()}
    remind = str(remind or 'default')
    if remind == 'none':
        body['reminders'] = {'useDefault': False, 'overrides': []}
    elif remind.isdigit() and 0 < int(remind) <= 40320:
        body['reminders'] = {'useDefault': False, 'overrides': [{'method': 'popup', 'minutes': int(remind)}]}
    r = _api('POST', CAL_API + '/calendars/primary/events', body, retry=False)
    return {'ok': True, 'id': r.get('id'), 'link': r.get('htmlLink') or 'https://calendar.google.com/'}


_CALS = {'t': 0, 'v': None}


def list_calendars(max_age=300) -> list[dict]:
    """구글 캘린더 화면에서 체크되어 보이는 캘린더들 (공휴일 캘린더 제외). 설정 탭에서 할일 탭 표시 여부를 고른다.
    목록은 잘 바뀌지 않으니 5분 동안 재사용한다 (설정 탭은 max_age=0 으로 새로)."""
    if not has_calendar():
        raise PermissionError('캘린더 읽기 권한이 없습니다. 구글 다시 로그인이 필요합니다')
    if _CALS['v'] is not None and time.time() - _CALS['t'] < max_age:
        return _CALS['v']
    cals = _api('GET', CAL_API + '/users/me/calendarList?minAccessRole=reader&maxResults=50').get('items', [])
    _CALS.update(t=time.time())
    _CALS['v'] = [{'id': c['id'], 'name': c.get('summaryOverride') or c.get('summary') or '', 'primary': bool(c.get('primary')),
             'color': c.get('backgroundColor') or '', 'w': c.get('accessRole') in ('owner', 'writer')}
            for c in cals if (c.get('selected') or c.get('primary')) and '#holiday' not in c.get('id', '')
            and not c.get('hidden')]
    return _CALS['v']


def list_events(date_min: str, date_max: str, hidden=()) -> list[dict]:
    """할일 탭용: 구글 캘린더에서 '내 캘린더'로 보이는(selected) 캘린더의 일정 (공휴일·설정에서 끈 캘린더 제외).
    date_min/date_max: 'YYYY-MM-DD' (한국 시각, 둘 다 포함)."""
    from datetime import date as _D, timedelta
    _ONE = timedelta(days=1)
    cals = [c for c in list_calendars() if c['id'] not in hidden]
    tmin = f'{date_min}T00:00:00+09:00'
    end = (__import__('datetime').date.fromisoformat(date_max) + __import__('datetime').timedelta(days=1)).isoformat()
    tmax = f'{end}T00:00:00+09:00'
    q = urllib.parse.urlencode({'timeMin': tmin, 'timeMax': tmax, 'singleEvents': 'true',
                                'orderBy': 'startTime', 'maxResults': '250', 'timeZone': 'Asia/Seoul'})

    def fetch(c):
        try:
            return _api('GET', f"{CAL_API}/calendars/{urllib.parse.quote(c['id'])}/events?{q}")
        except RuntimeError:
            if c['primary']:
                raise
            return {}              # 공유받은 캘린더 하나가 실패해도 나머지는 보여 준다
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max(1, min(6, len(cals)))) as ex:   # 캘린더마다 동시에 가져온다
        results = list(ex.map(fetch, cals))
    out = []
    for c, j in zip(cals, results):
        for e in j.get('items', []):
            if e.get('status') == 'cancelled':
                continue
            st, en = e.get('start', {}), e.get('end', {})
            if 'date' in st:   # 종일 일정 (여러 날이면 시작일 기준)
                due, time_ = st['date'], ''
                last = (_D.fromisoformat(en['date']) - _ONE).isoformat() if en.get('date') else due   # 끝 날짜는 그날 0시
            else:
                s, e2 = st.get('dateTime', ''), en.get('dateTime', '')
                due, time_, last = s[:10], s[11:16], e2[:10] or s[:10]
                if last > due and e2[11:16] == '00:00':   # 자정에 끝나면 전날까지
                    last = (_D.fromisoformat(last) - _ONE).isoformat()
                if e2[11:16]:
                    time_ += '~' + (e2[11:16] if last == due else '')
            base = {'id': e.get('id'), 'title': (e.get('summary') or '(제목 없음)').strip(),
                    'where': (e.get('location') or '')[:60], 'cal': '' if c['primary'] else c['name'],
                    'link': e.get('htmlLink') or 'https://calendar.google.com/',
                    # 끌어서 날짜를 옮길 수 있는 일정: 쓸 수 있는 캘린더에 있고, 남이 초대한 것이 아닌 것
                    'cid': c['id'], 'mv': bool(c.get('w')) and (e.get('organizer') or {}).get('self') is not False
                    and e.get('eventType', 'default') == 'default',
                    'created': e.get('created') or '', 'nid': e.get('recurringEventId') or e.get('id') or ''}
            # 여러 날 이어지는 일정은 기간 안의 날마다 하나씩 (key 는 날마다 따로: 완료 체크도 그날 것만)
            day = max(due, date_min)
            while day <= min(max(last, due), date_max):
                first = day == due
                out.append({**base, 'key': e.get('id') if first else f"{e.get('id')}@{day}", 'due': day, 'cont': not first,
                            'time': time_ if first or 'date' in st else '~' + e2[11:16] if day == last else ''})
                day = (_D.fromisoformat(day) + _ONE).isoformat()
    return out


# ── 학급 안내: 구글 태스크의 '학급 안내' 목록 (조회·종례 때 학생들에게 전달할 것) ──
NOTICE_LIST = '학급 안내'
_NOTICE = {'id': ''}


def notice_list_id(create: bool = True) -> str:
    """'학급 안내' 목록 id. 없으면 만든다 (create=False 면 '')."""
    if _NOTICE['id']:
        return _NOTICE['id']
    token = ''
    for _ in range(5):
        j = _api('GET', '/users/@me/lists?' + urllib.parse.urlencode({'maxResults': '100', **({'pageToken': token} if token else {})}))
        for x in j.get('items', []):
            if (x.get('title') or '').strip() == NOTICE_LIST:
                _NOTICE['id'] = x['id']
                return x['id']
        token = j.get('nextPageToken')
        if not token:
            break
    if not create:
        return ''
    x = _api('POST', '/users/@me/lists', {'title': NOTICE_LIST}, retry=False)
    _NOTICE['id'] = x['id']
    return x['id']


def _notice_path(task_id: str = '') -> str:
    p = f'/lists/{urllib.parse.quote(notice_list_id())}/tasks'
    return p + (f'/{urllib.parse.quote(task_id)}' if task_id else '')


def list_notices(since: str) -> list[dict]:
    """학급 안내 목록: 안 끝낸 것 전부 + since(YYYY-MM-DD) 이후에 끝낸 것. 날짜순."""
    items = {}
    for q in ({'showCompleted': 'false'},
              {'showCompleted': 'true', 'showHidden': 'true', 'completedMin': f'{since}T00:00:00.000Z'}):
        token = ''
        for _ in range(5):
            j = _api('GET', _notice_path() + '?' + urllib.parse.urlencode({**q, 'maxResults': '100', **({'pageToken': token} if token else {})}))
            for t in j.get('items', []):
                items[t['id']] = t
            token = j.get('nextPageToken')
            if not token:
                break
    out = []
    for t in items.values():
        if t.get('deleted') or not (t.get('title') or '').strip():
            continue
        out.append({'id': t['id'], 'title': t['title'].strip(), 'notes': (t.get('notes') or '')[:1000],
                    'due': (t.get('due') or '')[:10], 'done': t.get('status') == 'completed'})
    out.sort(key=lambda x: (x['due'] or '9999', x['title']))
    return out


def add_notice(title: str, due: str = '', notes: str = '') -> dict:
    title = (title or '').strip()[:500]
    if not title:
        raise ValueError('안내 내용을 입력해 주세요')
    body = {'title': title, 'notes': (notes or '')[:2000]}
    if due:
        body['due'] = f'{due}T00:00:00.000Z'
    t = _api('POST', _notice_path(), body, retry=False)
    return {'ok': True, 'id': t.get('id')}


def update_notice(task_id: str, title: str | None = None, due: str | None = None, done: bool | None = None):
    body = {}
    if title is not None:
        body['title'] = title.strip()[:500]
    if due is not None:
        body['due'] = f'{due}T00:00:00.000Z' if due else None
    if done is not None:
        body.update({'status': 'completed'} if done else {'status': 'needsAction', 'completed': None})
    _api('PATCH', _notice_path(task_id), body)


def delete_notice(task_id: str):
    _api('DELETE', _notice_path(task_id))
