# -*- coding: utf-8 -*-
"""쿨메신저 검색 대시보드 (로컬 전용, http://127.0.0.1:8765)

실행:  python server.py   (또는 tools\\start_dashboard.bat 더블클릭)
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
import localfiles  # noqa: E402
import newmarks  # noqa: E402


def _dl_override() -> str:
    return coolmsg.load_settings().get('download_dir') or ''

HOST, PORT = '127.0.0.1', int(os.environ.get('COOLMSG_PORT', '8765'))
INDEX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web', 'index.html')
AGENT_PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web', 'agent.html')
BOOT = os.getpid()
LOCK = threading.Lock()  # 스냅숏 복사가 동시에 일어나지 않도록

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


def settings_payload():
    import gtasks
    data = None
    db_error = ''
    try:
        with LOCK:
            con = coolmsg.connect()
        try:
            st = coolmsg.stats(con, light=True)
        finally:
            con.close()
        data = {'received': st['received'], 'sent': st['sent'], 'last_recv': st['recv_range'][1],
                'first_recv': st['recv_range'][0], 'summaries': len(coolmsg.load_summaries()),
                'done': len(coolmsg.load_done()), 'db': st['db']}
    except Exception as e:  # noqa: BLE001
        db_error = str(e)
    return {
        'settings': coolmsg.load_settings(),
        'autostart': os.path.exists(STARTUP_LNK),
        'tasks': gtasks.status(),
        'claude_cli': bool(coolmsg.find_claude_cli()),
        'summary': dict(coolmsg.SUMMARY_STATUS),
        'data': data,
        'db_error': db_error,
        'db_candidates': [{'path': p, 'name': os.path.basename(p), 'size': os.path.getsize(p)}
                          for p in coolmsg.db_candidates()],
        'me': coolmsg.me_desc(),
        'download': localfiles.folder_info(_dl_override()),
        'url': f'http://{HOST}:{PORT}/',
    }


def _int(v, d):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        pass

    def _send(self, code, body, ctype):
        data = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        try:
            self.end_headers()
            self.wfile.write(data)
        except ConnectionError:      # 화면을 닫거나 새로고침해 받을 곳이 없어진 것
            self.close_connection = True

    def _same_origin(self) -> bool:
        """다른 웹사이트가 이 PC의 대시보드로 요청을 보내는 것(CSRF)을 막는다."""
        o = self.headers.get('Origin')
        return not o or o in (f'http://{HOST}:{PORT}', f'http://localhost:{PORT}')

    def _json(self):
        n = int(self.headers.get('Content-Length', '0') or 0)
        return json.loads(self.rfile.read(n) or b'{}') if n else {}

    def _agent(self, method, path, arg):
        """자동 업무 API (/api/agent/...) — agent.py 의 대시보드 연결 함수를 쓴다."""
        import agent as agent_server
        agent_server.MOVE = move_item
        sub = '/api/' + path[len('/api/agent/'):]
        if not agent_server.enabled():   # 추가 기능을 켜지 않았으면 아무것도 하지 않는다
            return self._ok({} if sub in ('/api/map', '/api/changes') else {'ok': False, 'error': '자동 업무가 꺼져 있습니다 (설정 → 자동 업무)'},
                            200 if sub in ('/api/map', '/api/changes') else 404)
        try:
            if sub == '/api/map':     # 쪽지 목록에 붙일 상태 표시: 받은 쪽지 번호 → 상태
                code, res = 200, agent_server.job_map()
            elif method == 'GET':
                code, res = agent_server.api_get(sub, arg)
            else:
                code, res = agent_server.api_post(sub, arg)
        except Exception as e:  # noqa: BLE001
            code, res = 500, {'ok': False, 'error': f'{type(e).__name__}: {e}'}
        self._ok(res, code)

    def _ok(self, res, code=200):
        self._send(code, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items() if v and v[0] != ''}
        if u.path in ('/', '/index.html'):
            with open(INDEX, encoding='utf-8') as f:
                return self._send(200, f.read(), 'text/html; charset=utf-8')
        if u.path == '/agent' and coolmsg.load_settings().get('agent_enabled'):   # 자동 업무 화면 (탭·쪽지 창 안에 끼워 넣어 쓴다)
            with open(AGENT_PAGE, encoding='utf-8') as f:
                return self._send(200, f.read(), 'text/html; charset=utf-8')
        if u.path.startswith('/api/agent/'):
            return self._agent('GET', u.path, q)
        if u.path == '/api/notices':   # 할일 탭 [학급 안내]: 구글 태스크 '학급 안내' 목록 + 쪽지에서 찾은 후보
            import notices
            try:
                return self._ok(notices.view(fresh=bool(q.get('fresh'))))
            except Exception as e:  # noqa: BLE001
                return self._ok({'error': f'{type(e).__name__}: {e}'}, 500)
        if u.path == '/api/plan':   # 오늘의 비서 (자동 업무 아래)
            import planner
            planner.GOOGLE = google_items
            try:
                return self._ok(planner.view())
            except Exception as e:  # noqa: BLE001
                return self._ok({'error': f'{type(e).__name__}: {e}'}, 500)
        if u.path == '/api/sched':   # 자동 업무 [일정 접수] 칸: 일정 전달 쪽지가 구글에 들어갔는지
            try:
                return self._ok(sched_view(bool(q.get('fresh'))))
            except Exception as e:  # noqa: BLE001
                return self._ok({'error': f'{type(e).__name__}: {e}'}, 500)
        if u.path == '/api/plan/chat':   # 비서와 나눈 대화
            import chat
            return self._ok(chat.view(str(q.get('focus') or '')[:120]))
        if u.path == '/api/plan/source':   # 비서 추천 카드의 원문 (받은 쪽지·자동 업무 요약)
            import chat
            import planner
            planner.GOOGLE = google_items
            try:
                return self._ok(chat.source(str(q.get('id') or '')[:120]))
            except Exception as e:  # noqa: BLE001
                return self._ok({'error': f'{type(e).__name__}: {e}'}, 500)
        if u.path == '/api/settings' and q.get('lite'):   # 첫 화면용: 설정값만 빠르게
            return self._send(200, json.dumps({'settings': coolmsg.load_settings()}, ensure_ascii=False),
                              'application/json; charset=utf-8')
        if u.path == '/api/sync_ver':   # 화면이 5초마다 묻는다 (구글을 부르지 않는 가벼운 조회)
            return self._ok({'n': SYNC_VER['n'], 'boot': BOOT, 'build': os.stat(INDEX).st_mtime_ns // 10**6})
        if u.path == '/api/settings':
            return self._ok(settings_payload())
        if u.path == '/api/claude_status':
            return self._ok(coolmsg.claude_status(q.get('calendar') == '1'))
        if u.path == '/api/agy_status':
            import agent
            return self._ok(agent.agy_status())
        if u.path == '/api/google_items':
            return self._ok(newmarks.mark_google(google_items(q.get('from', ''), q.get('to', ''), q.get('fresh') == '1')))
        if u.path == '/api/gcals':   # 설정 탭: 할일 탭에 보일 구글 캘린더 고르기
            import gtasks
            try:
                return self._ok({'cals': gtasks.list_calendars(max_age=0),
                                 'hidden': coolmsg.load_settings().get('hidden_cals') or []})
            except PermissionError as e:
                return self._ok({'cals': [], 'error': str(e), 'need_login': True})
            except Exception as e:  # noqa: BLE001
                return self._ok({'cals': [], 'error': str(e)[:200]})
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
                # IsUnRead>0 은 색인을 타서 안 읽은 몇 건만 본다. 최근 수신 시각도 색인으로 같이 (헤더 표시용)
                res = {'count': con.execute(
                    "SELECT count(*) FROM tbl_recv WHERE IsUnRead>0 AND (DeletedDate IS NULL OR DeletedDate='') "
                    "AND MessageType<>28").fetchone()[0],
                       'last': (con.execute('SELECT max(ReceiveDate) FROM tbl_recv').fetchone()[0] or '')[:16]}
            elif u.path == '/api/msg':
                box = q.get('box', 'recv')
                res = coolmsg.get_message(con, _int(q.get('id'), 0), box)
                if res:  # 대시보드 전용: 보낸 사람이 쓴 서식을 살린 본문 (MCP 응답에는 넣지 않는다)
                    r = con.execute(f"SELECT MessageBody FROM {'tbl_recv' if box == 'recv' else 'tbl_send'} "
                                    "WHERE MessageKey=?", (res['id'],)).fetchone()
                    res['html'] = coolmsg.body_html(r[0]) if r else ''
                    for f in res['files']:   # 이 PC에 받아 둔 파일이 있는지 (경로는 보내지 않고 있음/없음만)
                        f['local'] = bool(localfiles.locate(f, box, _dl_override(), verify=False))
                    if box == 'recv':   # 이 쪽지에서 구글 캘린더·태스크에 들어간 것이 있는지 (이미 있던 것 포함)
                        pre = f"{res['id']}|"
                        regs = {k: v for k, v in coolmsg.load_registered().items() if k.startswith(pre)}
                        res['reg'] = {s: any(r.get(s) for r in regs.values()) for s in ('cal', 'task')}
                        # 대시보드에서 완료 체크한 것: 그 칸(캘린더/태스크)에 들어간 항목이 모두 완료면 완료
                        done = coolmsg.load_done()
                        res['reg_done'] = {s: res['reg'][s] and all(k in done for k, r in regs.items() if r.get(s))
                                           for s in ('cal', 'task')}
            elif u.path == '/api/contacts':   # 새 쪽지 받는 사람 자동완성
                res = coolmsg.contacts(con)
            elif u.path == '/api/todos':
                import datetime as _dt
                td, old = _dt.date.today().isoformat(), (_dt.date.today() - _dt.timedelta(days=60)).isoformat()
                # 60일 넘은 쪽지에서 날짜만 보고 뽑은(분류·등록된 적 없는) 앞날 항목은 태스크에도 없으므로 보이지 않는다
                res = newmarks.mark_todos(t for t in coolmsg.todos(con, _int(q.get('lookback'), 21), _int(q.get('days'), 30),
                                                        q.get('past') == '1', _int(q.get('past_days'), 3))
                                          if not (t['kind_by'] == 'rule' and not t['reg'] and not t.get('moved') and t['due'] >= td
                                                  and t['received'][:10].replace('/', '-') < old))
            elif u.path == '/api/summary_status':
                res = dict(coolmsg.SUMMARY_STATUS)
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
        if not self._same_origin():
            return self._send(403, '{"error":"forbidden"}', 'application/json')
        if u.path.startswith('/api/agent/'):
            return self._agent('POST', u.path, self._json())
        if u.path == '/api/notices':   # 학급 안내 추가·완료·삭제·후보 넣기
            import notices
            return self._ok(notices.act(self._json()))
        if u.path == '/api/plan':   # 오늘의 비서: 지금 다시 짜기
            import planner
            planner.GOOGLE = google_items
            planner.start(force=True)
            return self._ok({'ok': True})
        if u.path == '/api/plan/chat':   # 비서에게 말 걸기 (Opus)
            import chat
            import planner
            planner.GOOGLE = google_items
            b = self._json()
            fc = str(b.get('focus') or '')[:120]
            return self._ok(chat.clear(fc) if b.get('clear') else chat.say(str(b.get('text') or ''), fc))
        if u.path == '/api/plan/scan':   # 오늘의 비서 [업무 찾기]: 놓친 할 일 다시 찾기
            import planner
            planner.GOOGLE = google_items
            return self._ok(planner.scan())
        if u.path in ('/api/plan/done', '/api/plan/answer', '/api/plan/later'):   # 추천 카드 완료 / '!' 질문에 답
            import planner
            planner.GOOGLE = google_items
            b = self._json()
            try:
                if u.path.endswith('/later'):
                    res = planner.postpone(str(b.get('id') or ''), str(b.get('title') or '')[:80], str(b.get('start') or ''),
                                           str(b.get('end') or ''), 'tomorrow' if b.get('mode') == 'tomorrow' else 'later')
                elif u.path.endswith('/done'):
                    res = planner.mark_done(str(b.get('id') or ''), str(b.get('title') or '')[:80], str(b.get('start') or ''))
                    GCACHE.clear()
                else:
                    res = planner.answer(str(b.get('id') or ''), str(b.get('a') or '').strip())
                return self._ok(res)
            except Exception as e:  # noqa: BLE001
                return self._ok({'ok': False, 'error': f'{type(e).__name__}: {e}'})
        if u.path in ('/api/bulk', '/api/event_create', '/api/done', '/api/kind', '/api/settings'):
            SCACHE.clear()
            GCACHE.clear()     # 등록·완료가 바뀌면 다음 할일 탭에서 구글 항목을 새로 가져온다
        if u.path == '/api/open_file':   # 첨부파일 열기 / 폴더에서 보기 (그 쪽지의 첨부로 찾은 파일만)
            try:
                body = self._json()
                box = 'send' if body.get('box') == 'send' else 'recv'
                with LOCK:
                    con = coolmsg.connect()
                try:
                    m = coolmsg.get_message(con, int(body.get('id') or 0), box)
                finally:
                    con.close()
                files = (m or {}).get('files') or []
                i = int(body.get('idx', -1))
                if not 0 <= i < len(files):
                    return self._ok({'ok': False, 'error': '첨부파일을 찾지 못했습니다'})
                p = localfiles.locate(files[i], box, _dl_override())
                if not p:
                    return self._ok({'ok': False, 'error': '이 PC에서 파일을 찾지 못했습니다. 쿨메신저에서 먼저 받아 주세요'})
                localfiles.open_path(p, reveal=bool(body.get('reveal')))
                return self._ok({'ok': True})
            except Exception as e:  # noqa: BLE001
                return self._ok({'ok': False, 'error': str(e)})
        if u.path == '/api/open_download_dir':   # 헤더 [받은 파일]: 첨부파일 받는 폴더를 탐색기로 연다
            d = localfiles.download_dir(_dl_override())
            if not d:
                return self._ok({'ok': False, 'error': '첨부파일 폴더를 찾지 못했습니다. 설정 → 쪽지·답장 → 첨부파일 폴더에서 지정해 주세요'})
            os.startfile(d)  # noqa: S606
            return self._ok({'ok': True})
        if u.path == '/api/pick_download_dir':   # 폴더 고르기 창 → 설정에 저장 (auto=true 면 자동으로 되돌림)
            try:
                body = self._json()
                if body.get('auto'):
                    coolmsg.save_settings({'download_dir': ''})
                else:
                    p = localfiles.pick_folder(localfiles.download_dir(_dl_override()))
                    if p:
                        coolmsg.save_settings({'download_dir': p})
                return self._ok(localfiles.folder_info(_dl_override()))
            except Exception as e:  # noqa: BLE001
                return self._ok({'error': str(e)}, 400)
        if u.path in ('/api/claude_login', '/api/google_client', '/api/agy_install', '/api/agy_login'):
            try:
                if u.path == '/api/claude_login':
                    return self._ok(coolmsg.claude_login())
                if u.path == '/api/agy_install':
                    import agent
                    return self._ok(agent.agy_install())
                if u.path == '/api/agy_login':
                    import agent
                    return self._ok(agent.agy_login())
                import gtasks
                return self._ok(gtasks.save_client(str(self._json().get('text') or '')))
            except Exception as e:  # noqa: BLE001
                return self._ok({'error': str(e)}, 400)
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
                elif body.get('new_to'):
                    # 새 쪽지: 조직도에서 첫 받는사람을 열고 초안을 붙여 넣는다 (보내기는 선생님이)
                    res = cool_window.new_message(str(body['new_to']).split('(')[0].strip(),
                                                  paste=coolmsg.load_settings()['auto_paste'])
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
                    res = coolmsg.save_settings(body)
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
        if u.path == '/api/seen':   # 새 항목(초록 점)을 눌러 봄
            try:
                n = int(self.headers.get('Content-Length', '0') or 0)
                newmarks.see(json.loads(self.rfile.read(n) or b'{}').get('ids') or [])
                return self._ok({'ok': True})
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path in ('/api/tasks_auth', '/api/task_create', '/api/gtask_done', '/api/gevent_add', '/api/gtask_add'):
            try:
                import gtasks
                n = int(self.headers.get('Content-Length', '0') or 0)
                body = json.loads(self.rfile.read(n) or b'{}') if n else {}
                GCACHE.clear()
                if u.path == '/api/tasks_auth':
                    res = gtasks.authorize()
                elif u.path == '/api/gtask_done':   # 할일 탭에서 구글 태스크 항목 체크 → 구글에서도 완료
                    import tasksync
                    gid = str(body.get('id', ''))
                    tasksync.touch_gid(gid)
                    gtasks.set_task_done(gid, bool(body.get('done')))
                    if tasksync.links().get(gid):   # 이어진 쿨메신저 항목도 함께
                        with LOCK:
                            coolmsg.set_done(tasksync.links()[gid], bool(body.get('done')))
                    res = {'ok': True}
                elif u.path == '/api/gevent_add':   # 할일 탭 [+ 추가] → 구글 캘린더 기본 캘린더
                    res = gtasks.create_event(body.get('title', ''), body.get('date', ''), body.get('start', ''),
                                              body.get('end', ''), body.get('location', ''), remind=body.get('remind', 'default'))
                elif u.path == '/api/gtask_add':    # 할일 탭 [+ 추가] → 구글 태스크
                    res = gtasks.create_task(body.get('title', ''), body.get('notes', ''), (body.get('date') or '').strip())
                else:
                    notes = body.get('description') or ''
                    if not body.get('all_day') and body.get('start'):
                        notes = f"{body['start']}{'~' + body['end'] if body.get('end') else ''}\n" + notes
                    if (body.get('location') or '').strip():
                        notes = f"장소: {body['location'].strip()}\n" + notes
                    res = gtasks.create_task(body.get('summary', ''), notes, (body.get('date') or '').strip())
                    if res.get('ok') and body.get('box', 'recv') == 'recv':   # 할일 탭에 ✓ 태스크 표시
                        coolmsg.mark_single(body.get('msg_id'), (body.get('date') or '').strip(), 'task', res.get('id'), body.get('summary') or '')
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
                        coolmsg.mark_single(body.get('msg_id'), (body.get('date') or '').strip(), 'cal', res.get('id'), body.get('summary') or '')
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
                SCACHE.clear()
                GCACHE.clear()
                return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
            except PermissionError as e:
                return self._send(401, json.dumps({'error': str(e), 'need_login': 'Claude' not in str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path in ('/api/draft', '/api/compose'):
            try:
                n = int(self.headers.get('Content-Length', '0'))
                body = json.loads(self.rfile.read(n) or b'{}')
                with LOCK:
                    con = coolmsg.connect()
                try:
                    if u.path == '/api/compose':   # 새 쪽지 초안 (보내지는 않는다)
                        res = coolmsg.draft_new(con, body.get('to') or [], body.get('cc') or [], body.get('content', ''))
                    else:
                        res = coolmsg.draft_reply(con, int(body['id']), body.get('box', 'recv'),
                                                  body.get('mode', 'submit'), body.get('note', ''))
                finally:
                    con.close()
                return self._send(200, json.dumps(res, ensure_ascii=False), 'application/json; charset=utf-8')
            except PermissionError as e:
                return self._send(401, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')
        if u.path == '/api/move':   # 할일 탭에서 끌어 날짜 옮기기
            try:
                n = int(self.headers.get('Content-Length', '0') or 0)
                return self._ok(move_item(json.loads(self.rfile.read(n) or b'{}')))
            except PermissionError as e:
                return self._send(401, json.dumps({'error': str(e), 'need_login': True}, ensure_ascii=False), 'application/json; charset=utf-8')
            except Exception as e:  # noqa: BLE001
                return self._send(500, json.dumps({'error': str(e)[:200]}, ensure_ascii=False), 'application/json; charset=utf-8')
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
                    import tasksync
                    tasksync.touch(key)
                    coolmsg.set_done(key, bool(body.get('done')))
                    GCACHE.clear()
            if u.path == '/api/kind' and body.get('kind') == 'task':
                threading.Thread(target=coolmsg.auto_sync_tasks, daemon=True).start()   # 할 일로 옮기면 태스크에도
            gid = coolmsg.task_gid(key) if u.path == '/api/done' else ''
            if gid:   # 연결된 구글 태스크도 완료/되돌리기
                import gtasks
                try:
                    gtasks.set_task_done(gid, bool(body.get('done')))
                except Exception as e:  # noqa: BLE001
                    return self._send(200, json.dumps({'ok': True, 'warn': '구글 태스크에는 반영하지 못했습니다: ' + str(e)[:120]},
                                                      ensure_ascii=False), 'application/json; charset=utf-8')
            self._send(200, '{"ok":true}', 'application/json')
        except Exception as e:  # noqa: BLE001
            self._send(400, json.dumps({'error': str(e)}, ensure_ascii=False), 'application/json; charset=utf-8')


def move_item(b: dict) -> dict:
    """할일 탭 항목의 날짜를 from → to 로. 구글(태스크·캘린더)을 먼저 바꾸고, 되면 앱에도 적는다.
    g: 'task' 구글 태스크만 있는 것 / 'cal' 캘린더 일정 / '' 쿨메신저 항목(이어진 구글 항목도 함께)."""
    import datetime as _dt
    import gtasks
    import tasksync
    key, g, gid = str(b.get('key') or ''), b.get('g') or '', str(b.get('gid') or '')
    old, new = str(b.get('from') or ''), str(b.get('to') or '')
    for x in (old, new):
        if x:
            _dt.date.fromisoformat(x)
    if not new and g == 'cal':
        raise ValueError('일정에는 날짜가 필요합니다')
    days = (_dt.date.fromisoformat(new) - _dt.date.fromisoformat(old)).days if old and new else 0
    cool = '|' in key and not key.startswith(('g:', 'gt:'))
    reg = coolmsg.load_registered()
    ups = {key: new} if cool else {}
    if g == 'task':
        gtasks.set_task_due(gid, new)
    elif g == 'cal':
        gtasks.move_event(str(b.get('cid') or ''), gid, days)
        moved = coolmsg.load_moved()
        for k, v in reg.items():      # 이 일정을 만든 쪽지 항목도 같은 만큼
            cur = moved.get(k) or k.split('|', 1)[-1]
            if v.get('cal') == gid and k not in ups and cur:
                ups[k] = (_dt.date.fromisoformat(cur) + _dt.timedelta(days=days)).isoformat()
    elif cool:
        tid, cal = coolmsg.task_gid(key), reg.get(key, {}).get('cal')
        if tid:
            tasksync.touch(key)
            gtasks.set_task_due(tid, new)
        if isinstance(cal, str) and cal not in ('dup', 'new') and days:
            gtasks.move_event('primary', cal, days)
    else:
        raise ValueError('옮길 항목을 찾지 못했습니다')
    for k in ups:
        tasksync.touch(k)
    coolmsg.set_moved(ups)
    GCACHE.clear()
    if cool and old and new and coolmsg.load_settings().get('agent_enabled'):
        import agent
        agent.move_due(key.split('|')[0], old, new)
    return {'ok': True}


SCACHE = {}   # 일정 접수 칸 (구글 캘린더를 자주 부르지 않게 잠깐 보관)


def sched_view(fresh=False) -> dict:
    """일정 전달로 분류한 최근 쪽지마다, 대시보드(할일 탭)에 일정·할 일로 잡혔는지. 기준은 대시보드다 —
    일정은 할일 탭 일정 칸에 있으면 들어간 것(구글 캘린더는 따지지 않는다), 할 일은 구글 태스크까지 들어갔는지 본다.
    st: dash(대시보드 일정에 있음) / task·dup(태스크에 들어감) / none(태스크에 아직 안 들어감) / miss(AI는 날짜를 읽었는데 할일 탭에 없음) / nodate(날짜를 못 찾음) / done / past"""
    import datetime as _dt
    import time
    import agent
    import gtasks
    hit = SCACHE.get('v')
    if hit and not fresh and time.time() - hit[0] < 45:
        return hit[1]
    today = _dt.date.today()
    cut = (today - _dt.timedelta(days=30)).strftime('%Y%m%d')
    jobs = [j for j in agent.peek_jobs() if j['kind'] == 'event' and j['id'][:8] >= cut]
    ids = {j['msg']['id'] for j in jobs}
    with LOCK:
        con = coolmsg.connect()
    try:
        items = [t for t in coolmsg.todos(con, lookback_days=35, upcoming_days=365, include_past=True) if t['msg_id'] in ids]
    finally:
        con.close()
    g_state = gtasks.status().get('state')
    t0, out = today.isoformat(), {}
    recent = (today - _dt.timedelta(days=7)).strftime('%Y%m%d')
    for j in jobs:
        its = []
        for t in sorted((t for t in items if t['msg_id'] == j['msg']['id'] and t['kind'] in ('event', 'task')), key=lambda t: t['due']):
            v = (t.get('reg') or {}).get('task')
            st = ('done' if t['done'] else 'past' if t['due'] < t0 else 'dash' if t['kind'] == 'event'
                  else 'dup' if v == 'dup' else 'task' if v else 'none')
            its.append({'key': t['key'], 'due': t['due'], 'kind': t['kind'], 'st': st,
                        'label': (t.get('label') or t.get('summary') or t.get('snippet') or '')[:60]})
        if not its and j['id'][:8] >= recent and not j.get('sched_ok'):   # 할일 탭에 일정이 없는 최근 쪽지 → 직접 확인
            its = agent.event_dates(j)            # AI가 읽은 날짜 (끝난 것은 past 라 보이지 않는다)
            if not its:
                its = [{'key': '', 'due': '', 'kind': 'event', 'st': 'nodate', 'label': '쪽지에서 날짜를 찾지 못함'}]
        if any(x['st'] in ('nodate', 'miss') or (x['due'] >= t0 and x['st'] == 'none') for x in its):   # 대시보드·태스크에 빠진 것이 남은 쪽지만
            out[j['id']] = its
    res = {'google': g_state, 'jobs': out}
    SCACHE['v'] = (time.time(), res)
    return res


GCACHE = {}   # (from, to) → (시각, 결과). 탭을 오갈 때마다 구글을 부르지 않도록 잠깐 보관


def google_items(d_from: str, d_to: str, fresh=False) -> dict:
    """할일 탭에 함께 보여 줄 구글 캘린더 일정·구글 태스크 할 일.
    쿨메신저 쪽지에서 등록한 것(registered.json 의 id)은 이미 할일 탭에 있으니 뺀다."""
    import re as _re
    import time
    import gtasks
    from concurrent.futures import ThreadPoolExecutor
    if not (_re.fullmatch(r'\d{4}-\d{2}-\d{2}', d_from or '') and _re.fullmatch(r'\d{4}-\d{2}-\d{2}', d_to or '')):
        return {'error': '기간이 올바르지 않습니다'}
    st = gtasks.status()
    if st['state'] != 'ready':
        return {'state': st['state']}
    hit = GCACHE.get((d_from, d_to))
    if hit and not fresh:
        age = time.time() - hit[0]
        if age < 60:
            return hit[1]
        if age < 900:   # 조금 지난 결과는 바로 돌려주고, 화면이 곧이어 새 것을 달라고 한다 (stale)
            return {**hit[1], 'stale': True}
    import tasksync
    started = time.time()
    res = {'state': 'ready', 'calendar': st.get('calendar', False), 'cal_write': st.get('cal_write', False),
           'events': [], 'tasks': [],
           'done': [k for k in coolmsg.load_done() if k.startswith('g:')]}   # 캘린더 일정에 한 완료 체크 (이 PC에만)

    hidden = set(coolmsg.load_settings().get('hidden_cals') or [])

    def get(fn):
        try:
            if fn is gtasks.list_events:
                # 쿨메신저 일정을 캘린더에 넣은 것도 돌려준다 → 화면에서 그 쪽지 항목과 하나로 합쳐 캘린더 일정 모양으로 보인다
                return fn(d_from, d_to, hidden), ''
            return fn(d_from, d_to), ''
        except PermissionError as e:
            return [], 'login:' + str(e)
        except Exception as e:  # noqa: BLE001
            return [], str(e)[:200]
    with ThreadPoolExecutor(2) as ex:
        ft = ex.submit(get, gtasks.open_tasks)
        fe = ex.submit(get, gtasks.list_events) if res['calendar'] else None
        tasks, res['task_error'] = ft.result()
        if fe:
            res['events'], res['event_error'] = fe.result()
    # 쿨메신저 항목과 이어진 태스크: 완료 표시를 서로 맞추고, 날짜·제목은 구글 것을 화면에 쓴다
    if tasks:
        res['synced'] = tasksync.sync(tasks, started, gtasks.set_task_done)
        res['synced'] = tasksync.sync_due(tasks, started) or res['synced']
    link = tasksync.links()
    res['linked'] = {t['id']: {'due': t['due'], 'title': t['title']} for t in tasks if t['id'] in link}
    res['tasks'] = [{**t, 'ckey': link.get(t['id'], '')} for t in tasks if t['in']]
    if not res.get('task_error') and not res.get('event_error'):
        GCACHE[(d_from, d_to)] = (time.time(), {**res, 'synced': False})
    return res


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


SYNC_VER = {'n': 0}   # 구글 태스크가 바뀔 때마다 하나씩 (화면은 이 값이 달라지면 다시 읽는다)


def start_task_sync(interval=30):
    """화면이 열려 있지 않아도 구글 태스크를 읽어 완료 표시를 앱과 맞춘다."""
    import time
    import datetime as _dt
    import gtasks
    import tasksync

    def run():
        last, err = None, ''
        while True:
            time.sleep(interval)
            try:
                if coolmsg.load_settings().get('agent_enabled'):   # 자동 업무 ↔ 할일 탭 (할일 탭 ↔ 구글은 아래)
                    import agent
                    r = agent.link_todos()
                    if r['made'] or r['closed']:
                        SYNC_VER['n'] += 1
            except Exception as e:  # noqa: BLE001
                print('todo link:', str(e)[:200])
            try:
                if gtasks.status()['state'] != 'ready':
                    continue
                started = time.time()
                tasks = gtasks.open_tasks((_dt.date.today() - _dt.timedelta(days=30)).isoformat(),
                                          (_dt.date.today() + _dt.timedelta(days=400)).isoformat())
                changed = tasksync.sync(tasks, started, gtasks.set_task_done)
                changed = tasksync.sync_due(tasks, started) or changed
                sig = sorted((t['id'], t['done'], t['due'], t['title'], t['notes']) for t in tasks)
                if changed or (last is not None and sig != last):
                    GCACHE.clear()
                    SYNC_VER['n'] += 1
                last, err = sig, ''
            except Exception as e:  # noqa: BLE001
                if str(e) != err:      # 같은 오류는 한 번만 적는다
                    err = str(e)
                    print('task sync:', err[:200])
                time.sleep(45)
    threading.Thread(target=run, daemon=True).start()


def start_plan_loop(interval=300):
    """대시보드를 켜 두지 않아도 오늘의 비서를 주기적으로 맞춰 둔다 (평일 근무 시간 앞뒤만).
    planner.view() 가 날짜가 바뀌었거나 할 일·일정이 바뀌었을 때만 AI 로 다시 짠다 (30분에 한 번까지)."""
    import time
    import datetime as _dt

    def run():
        err = ''
        time.sleep(20)
        while True:
            try:
                import planner
                planner.GOOGLE = google_items
                now = _dt.datetime.now()
                w = planner.gather()['fixed']['work']
                m = now.hour * 60 + now.minute
                if now.weekday() < 5 and w[0] - 60 <= m <= w[1]:
                    planner.view()
                err = ''
            except Exception as e:  # noqa: BLE001
                if str(e) != err:
                    err = str(e)
                    print('plan loop:', err[:200])
            time.sleep(interval)
    threading.Thread(target=run, daemon=True).start()


def start_watcher(interval=15):
    """새 쪽지가 오면 바로 요약한다.
    원본 DB 파일의 크기·수정 시각만 가볍게 보다가, 바뀌었을 때만 최근 받은/보낸 시각을 확인해
    새 쪽지가 있으면 start_summarizer() (읽음 표시처럼 쪽지가 늘지 않은 변화는 무시)."""
    import time

    def newest():
        with LOCK:
            con = coolmsg.connect()
        try:
            coolmsg._text_ids(con, 'recv', ['\0'])   # 키워드 검색용 글 목록을 미리 올려 둔다 (첫 검색이 느리지 않게)
            return (con.execute('SELECT max(ReceiveDate) FROM tbl_recv').fetchone()[0],
                    con.execute('SELECT max(SendDate) FROM tbl_send').fetchone()[0])
        finally:
            con.close()

    def run():
        sig = seen = None
        first = True
        while True:
            time.sleep(1 if first else interval)   # 시작 직후 한 번은 바로 (검색용 글 목록 준비)
            first = False
            try:
                src = coolmsg.find_db()
                s = coolmsg._sig(src) + '|' + coolmsg._sig(src + '-wal')
                if s == sig:
                    continue
                sig = s
                n = newest()
                if seen is None:
                    seen = n          # 처음 한 번은 기준만 잡는다 (시작 때 이미 요약을 돌림)
                elif n != seen:
                    if coolmsg.SUMMARY_STATUS.get('state') == 'running':
                        sig = None    # 지금 요약 중이면 다음 확인 때 다시 시도
                        continue
                    seen = n
                    start_summarizer()
            except Exception as e:  # noqa: BLE001
                print('watcher:', e)
    threading.Thread(target=run, daemon=True).start()


LOG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'server.log')


def _trim_log(limit=500_000, keep=100_000):
    """켤 때 한 번: 기록이 커졌으면 최근 것만 남긴다."""
    try:
        if os.path.getsize(LOG_FILE) > limit:
            with open(LOG_FILE, 'rb') as f:
                f.seek(-keep, 2)
                tail = f.read().split(b'\n', 1)[-1]
            with open(LOG_FILE, 'wb') as f:
                f.write(tail)
    except OSError:
        pass


def main():
    url = f'http://{HOST}:{PORT}/'
    # pythonw(창 없음)로 실행되면 출력이 없으므로 로그 파일로 보낸다
    if sys.stdout is None or sys.stderr is None:
        _trim_log()
        log = open(LOG_FILE, 'a', encoding='utf-8', buffering=1)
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
    try:
        coolmsg.find_db()
        start_summarizer()
    except Exception as e:  # noqa: BLE001  (첫 설치: 설정 탭에서 DB를 고르게 한다)
        print(e)
    start_watcher()
    start_task_sync()
    start_plan_loop()
    try:                      # 자동 업무(추가 기능): 새 쪽지가 오면 에이전트 실행. 설정에서 꺼 두면 감시만 쉰다
        import agent
        agent.start_watcher()
    except Exception as e:  # noqa: BLE001
        print('자동 업무 감시를 시작하지 못함:', e)
    print(f'쿨메신저 대시보드: {url}  (Ctrl+C로 종료)')
    if '--no-browser' not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
