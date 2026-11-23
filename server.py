# -*- coding: utf-8 -*-
"""쿨메신저 검색 대시보드 (로컬 전용, http://127.0.0.1:8765)

실행:  python server.py   (또는 start_dashboard.bat 더블클릭)
"""
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import coolmsg  # noqa: E402

HOST, PORT = '127.0.0.1', int(os.environ.get('COOLMSG_PORT', '8765'))
INDEX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web', 'index.html')
LOCK = threading.Lock()  # 스냅숏 복사가 동시에 일어나지 않도록

# ---------------------------------------------------------------- 휴대폰 접속 (같은 Wi-Fi)
# PC 화면용 서버(127.0.0.1:8765)는 그대로 두고, 설정에서 켜면 별도 포트(8766)를 네트워크에 연다.
# QR 로 한 번 접속한 기기만 쿠키(접속 키)로 들어올 수 있다. 접속 키를 새로 만들면 기존 기기는 모두 끊긴다.
MOBILE_PORT = int(os.environ.get('COOLMSG_MOBILE_PORT', '8766'))
TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mobile_token.txt')
MOBILE = {'srv': None, 'error': ''}
# 휴대폰에서는 막는 것: PC 쪽 창을 조작하거나 PC 설정을 바꾸는 기능
REMOTE_BLOCKED = {'/api/open_cool', '/api/autostart', '/api/tasks_auth', '/api/tasks_logout', '/api/mobile_reset'}


def mobile_token(reset=False) -> str:
    import secrets
    if not reset:
        try:
            with open(TOKEN_FILE, encoding='utf-8') as f:
                t = f.read().strip()
            if len(t) >= 20:
                return t
        except OSError:
            pass
    t = secrets.token_urlsafe(24)
    with open(TOKEN_FILE, 'w', encoding='utf-8') as f:
        f.write(t)
    return t


def lan_ips() -> list[str]:
    import socket
    ips = []
    try:  # 기본 경로로 나가는 주소 (실제로 패킷을 보내지는 않는다)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('10.255.255.255', 1))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith(('127.', '169.254.')):
                ips.append(ip)
    except OSError:
        pass
    return ips


def set_mobile(on: bool):
    """휴대폰용 서버를 켜거나 끈다 (프로그램을 다시 시작할 필요 없음)."""
    if on and not MOBILE['srv']:
        try:
            srv = ThreadingHTTPServer(('0.0.0.0', MOBILE_PORT), Handler)
        except OSError as e:
            MOBILE['error'] = f'포트 {MOBILE_PORT}를 열 수 없습니다: {e}'
            return
        srv.remote = True
        mobile_token()
        MOBILE.update(srv=srv, error='')
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    elif not on and MOBILE['srv']:
        srv, MOBILE['srv'] = MOBILE['srv'], None
        threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()


def mobile_payload():
    on = bool(MOBILE['srv'])
    tok = mobile_token() if on else ''
    return {'on': on, 'port': MOBILE_PORT, 'error': MOBILE['error'],
            'urls': [f'http://{ip}:{MOBILE_PORT}/?k={tok}' for ip in lan_ips()] if on else []}


STARTUP_LNK = os.path.join(os.environ.get('APPDATA', ''), r'Microsoft\Windows\Start Menu\Programs\Startup',
                           '쿨메신저 대시보드.lnk')


def set_autostart(on: bool) -> bool:
    """PC 시작 시 대시보드 서버를 창 없이(pythonw) 띄우는 시작프로그램 바로가기를 만들거나 지운다."""
    import subprocess
    if not on:
        if os.path.exists(STARTUP_LNK):
            os.remove(STARTUP_LNK)
        return False
    pyw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    if not os.path.exists(pyw):
        pyw = sys.executable
    script = os.path.abspath(__file__)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
          "$s.TargetPath=$env:PYW;$s.Arguments=('-I \"'+$env:SCRIPT+'\" --no-browser');"
          "$s.WorkingDirectory=$env:WD;$s.Save()")
    env = dict(os.environ, LNK=STARTUP_LNK, PYW=pyw, SCRIPT=script, WD=os.path.dirname(script))
    subprocess.run(['powershell', '-NoProfile', '-Command', ps], env=env, check=True,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return os.path.exists(STARTUP_LNK)


def settings_payload(con):
    import gtasks
    st = coolmsg.stats(con)
    return {
        'settings': coolmsg.load_settings(),
        'autostart': os.path.exists(STARTUP_LNK),
        'tasks': gtasks.status(),
        'claude_cli': bool(coolmsg.find_claude_cli()),
        'summary': dict(coolmsg.SUMMARY_STATUS),
        'data': {'received': st['received'], 'sent': st['sent'], 'last_recv': st['recv_range'][1],
                 'first_recv': st['recv_range'][0], 'summaries': len(coolmsg.load_summaries()),
                 'done': len(coolmsg.load_done()), 'db': st['db']},
        'url': f'http://{HOST}:{PORT}/',
        'mobile': mobile_payload(),
    }


def _int(v, d):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        # 휴대폰 접속만 기록 (어디서 왔는지·결과 코드만, 내용·접속 키는 남기지 않는다)
        if self.remote:
            import datetime
            line = (fmt % a).split('?')[0]
            print(f'[mobile] {datetime.datetime.now():%m/%d %H:%M:%S} {self.client_address[0]} {line}', flush=True)

    def _send(self, code, body, ctype):
        data = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    @property
    def remote(self):
        return getattr(self.server, 'remote', False)

    def _authed(self) -> bool:
        if not self.remote:
            return True
        import hmac
        from http.cookies import SimpleCookie
        c = SimpleCookie()
        try:
            c.load(self.headers.get('Cookie', ''))
        except Exception:  # noqa: BLE001
            return False
        return 'cmk' in c and hmac.compare_digest(c['cmk'].value, mobile_token())

    def _deny(self):
        self._send(403, '<meta name="viewport" content="width=device-width"><body style="font-family:sans-serif;padding:24px">'
                        '<h3>접속 키가 필요합니다</h3><p>PC 대시보드 → 설정 → 휴대폰에서 보기의 QR 코드로 접속해 주세요.</p>',
                   'text/html; charset=utf-8')

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items() if v and v[0] != ''}
        if self.remote and q.get('k'):
            import hmac
            if not hmac.compare_digest(q['k'], mobile_token()):
                return self._deny()
            # 접속 키는 쿠키로 옮기고 주소창에서는 지운다
            self.send_response(302)
            self.send_header('Set-Cookie', f'cmk={mobile_token()}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict')
            self.send_header('Location', '/')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if not self._authed():
            return self._deny()
        if u.path in ('/', '/index.html'):
            with open(INDEX, encoding='utf-8') as f:
                return self._send(200, f.read(), 'text/html; charset=utf-8')
        if u.path == '/api/settings' and q.get('lite'):   # 첫 화면용: 설정값만 빠르게
            return self._send(200, json.dumps({'settings': coolmsg.load_settings(), 'remote': self.remote}, ensure_ascii=False),
                              'application/json; charset=utf-8')
        try:
            with LOCK:
                con = coolmsg.connect()
            if u.path == '/api/search':
                res = coolmsg.query(con, q.get('box', 'all'), q=q.get('q'), person=q.get('person'),
                                    since=q.get('since'), until=q.get('until'),
                                    has_files=q.get('files') == '1', limit=_int(q.get('limit'), 100),
                                    unread=q.get('unread') == '1')
            elif u.path == '/api/unread':
                # 헤더 배지용 가벼운 조회 (1분마다)
                res = {'count': con.execute(
                    "SELECT count(*) FROM tbl_recv WHERE IsUnRead<>0 AND (DeletedDate IS NULL OR DeletedDate='') "
                    "AND MessageType<>28").fetchone()[0]}
            elif u.path == '/api/msg':
                box = q.get('box', 'recv')
                res = coolmsg.get_message(con, _int(q.get('id'), 0), box)
                if res:  # 대시보드 전용: 보낸 사람이 쓴 서식을 살린 본문 (MCP 응답에는 넣지 않는다)
                    r = con.execute(f"SELECT MessageBody FROM {'tbl_recv' if box == 'recv' else 'tbl_send'} "
                                    "WHERE MessageKey=?", (res['id'],)).fetchone()
                    res['html'] = coolmsg.body_html(r[0]) if r else ''
            elif u.path == '/api/files':
                res = coolmsg.find_files(con, q.get('q'), q.get('person'), q.get('since'),
                                         _int(q.get('limit'), 200))
            elif u.path == '/api/todos':
                res = coolmsg.todos(con, _int(q.get('lookback'), 21), _int(q.get('days'), 30),
                                    q.get('past') == '1', _int(q.get('past_days'), 3))
            elif u.path == '/api/stats':
                res = coolmsg.stats(con)
            elif u.path == '/api/summary_status':
                res = dict(coolmsg.SUMMARY_STATUS)
            elif u.path == '/api/settings':
                res = settings_payload(con)
                res['remote'] = self.remote
                if self.remote:
                    res['mobile']['urls'] = []   # 휴대폰 화면에는 접속 키를 다시 보여 주지 않는다
            elif u.path == '/api/tasks_status':
                import gtasks
                res = gtasks.status()
            else:
                return self._send(404, '{"error":"not found"}', 'application/json')
            con.close()
            self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
        except Exception as e:  # noqa: BLE001
            self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')


    def do_POST(self):
        u = urlparse(self.path)
        if not self._authed():
            return self._deny()
        if self.remote and u.path in REMOTE_BLOCKED:
            return self._send(403, '{"error":"휴대폰에서는 쓸 수 없는 기능입니다"}', 'application/json; charset=utf-8')
        if u.path == '/api/mobile_reset':
            mobile_token(reset=True)
            return self._send(200, json.dumps(mobile_payload(), ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path == '/api/summarize':
            start_summarizer()
            return self._send(200, json.dumps(coolmsg.SUMMARY_STATUS, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path == '/api/open_cool':
            try:
                import cool_window
                n = int(self.headers.get('Content-Length', '0') or 0)
                body = json.loads(self.rfile.read(n) or b'{}') if n else {}
                if body.get('id'):
                    box = body.get('box', 'recv')
                    with LOCK:
                        con = coolmsg.connect()
                    try:
                        m = coolmsg.get_message(con, int(body['id']), box)
                    finally:
                        con.close()
                    person = m.get('from', '') if box == 'recv' else (m.get('to') or [''])[0]
                    res = cool_window.open_message(m['date'], box, (person or '').split('(')[0],
                                                   reply=bool(body.get('reply')) and box == 'recv',
                                                   paste=bool(body.get('reply')) and box == 'recv'
                                                   and coolmsg.load_settings()['auto_paste'])
                else:
                    res = cool_window.bring_to_front()
            except Exception as e:  # noqa: BLE001
                res = {'ok': False, 'error': str(e)}
            return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path in ('/api/settings', '/api/autostart', '/api/tasks_logout'):
            try:
                n = int(self.headers.get('Content-Length', '0') or 0)
                body = json.loads(self.rfile.read(n) or b'{}') if n else {}
                if u.path == '/api/settings':
                    if self.remote:
                        body.pop('mobile', None)   # 휴대폰 접속 켜기/끄기는 PC에서만
                    res = coolmsg.save_settings(body)
                    set_mobile(res['mobile'])
                elif u.path == '/api/autostart':
                    res = {'autostart': set_autostart(bool(body.get('on')))}
                else:
                    import gtasks
                    try:
                        os.remove(gtasks.TOKEN_FILE)
                    except OSError:
                        pass
                    res = gtasks.status()
                return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path in ('/api/tasks_auth', '/api/task_create'):
            try:
                import gtasks
                n = int(self.headers.get('Content-Length', '0') or 0)
                body = json.loads(self.rfile.read(n) or b'{}') if n else {}
                if u.path == '/api/tasks_auth':
                    res = gtasks.authorize()
                else:
                    notes = body.get('description') or ''
                    if not body.get('all_day') and body.get('start'):
                        notes = f"{body['start']}{'~' + body['end'] if body.get('end') else ''}\n" + notes
                    if (body.get('location') or '').strip():
                        notes = f"장소: {body['location'].strip()}\n" + notes
                    res = gtasks.create_task(body.get('summary', ''), notes, (body.get('date') or '').strip())
                    if res.get('ok') and body.get('box', 'recv') == 'recv':   # 할일 탭에 ✓ 태스크 표시
                        coolmsg.mark_single(body.get('msg_id'), (body.get('date') or '').strip(), 'task', res.get('id'))
                return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
            except PermissionError as e:
                return self._send(401, json.dumps({'error': str(e), 'need_login': True}, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path in ('/api/event_suggest', '/api/event_create'):
            try:
                n = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(n) or b'{}')
                if u.path == '/api/event_suggest':
                    with LOCK:
                        con = coolmsg.connect()
                    try:
                        res = coolmsg.suggest_event(con, int(body['id']), body.get('box', 'recv'),
                                                    'task' if body.get('kind') == 'task' else 'event')
                    finally:
                        con.close()
                else:
                    res = coolmsg.create_calendar_event(body)
                    if res.get('ok') and body.get('box', 'recv') == 'recv':   # 할일 탭에 ✓ 캘린더 표시
                        coolmsg.mark_single(body.get('msg_id'), (body.get('date') or '').strip(), 'cal', res.get('id'))
                return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
            except PermissionError as e:
                return self._send(401, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path == '/api/bulk':   # 할 일 탭 일괄 등록 (구글 캘린더 / 태스크)
            try:
                n = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(n) or b'{}')
                kind = 'task' if body.get('kind') == 'task' else 'event'
                with LOCK:
                    con = coolmsg.connect()
                try:
                    res = coolmsg.bulk_register(con, kind, [str(k) for k in body.get('keys') or []])
                finally:
                    con.close()
                return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
            except PermissionError as e:
                return self._send(401, json.dumps({'error': str(e), 'need_login': 'Claude' not in str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path == '/api/draft':
            try:
                n = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(n) or b'{}')
                with LOCK:
                    con = coolmsg.connect()
                try:
                    res = coolmsg.draft_reply(con, int(body['id']), body.get('box', 'recv'),
                                              body.get('mode', 'submit'), body.get('note', ''))
                finally:
                    con.close()
                return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
            except PermissionError as e:
                return self._send(401, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path not in ('/api/done', '/api/kind'):
            return self._send(404, '{"error":"not found"}', 'application/json')
        try:
            n = int(self.headers.get('Content-Length', '0'))
            body = json.loads(self.rfile.read(n) or b'{}')
            key = str(body['key'])
            with LOCK:
                if u.path == '/api/kind':   # 일정 ↔ 할 일 직접 옮기기
                    coolmsg.set_kind(key, str(body.get('kind')))
                else:
                    coolmsg.set_done(key, bool(body.get('done')))
            self._send(200, '{"ok":true}', 'application/json')
        except Exception as e:  # noqa: BLE001
            self._send(400, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')


def start_summarizer():
    """새 쪽지 한 줄 요약(Haiku)을 백그라운드에서 생성. 이미 실행 중이면 무시."""
    if coolmsg.SUMMARY_STATUS.get('state') == 'running':
        return

    def run():
        with LOCK:
            con = coolmsg.connect()
        try:
            coolmsg.summarize_pending(con)
        finally:
            con.close()
    coolmsg.SUMMARY_STATUS['state'] = 'running'
    threading.Thread(target=run, daemon=True).start()


def main():
    url = f'http://{HOST}:{PORT}/'
    # pythonw(창 없음)로 실행되면 출력이 없으므로 로그 파일로 보낸다
    if sys.stdout is None or sys.stderr is None:
        log = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'server.log'), 'a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stderr = log
    def already_running():
        import urllib.request
        try:
            with urllib.request.urlopen(url + 'api/summary_status', timeout=2) as r:
                return r.status == 200
        except Exception:  # noqa: BLE001
            return False

    # Windows는 같은 포트에 서버가 중복으로 붙을 수 있으므로, 먼저 기존 서버가 응답하는지 확인
    ThreadingHTTPServer.allow_reuse_address = False
    if already_running():
        print(f'이미 실행 중: {url}')
        if '--no-browser' not in sys.argv:
            webbrowser.open(url)
        return
    try:
        srv = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError as e:
        print(f'포트 {PORT}를 열 수 없습니다: {e}')
        return
    start_summarizer()
    set_mobile(coolmsg.load_settings()['mobile'])
    print(f'쿨메신저 대시보드: {url}  (Ctrl+C로 종료)')
    if '--no-browser' not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
