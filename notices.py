"""학급 안내: 조회·종례 때 학생들에게 전달할 것을 구글 태스크 '학급 안내' 목록으로 관리한다.

- 할일 탭 [학급 안내] 팝업이 이 목록을 보여 주고 추가·완료·삭제한다 (구글 태스크와 그대로 연동).
- 자동 업무가 쪽지를 분류할 때 '학생들에게 전할 말'(job['notice'])을 뽑아 두면 팝업에 '쪽지에서 찾은 안내'로 뜬다.
  선생님이 [넣기]를 눌러야 목록에 들어간다.
- 비서(planner)는 오늘·지난 미완료 안내를 읽어 조회·종례 때 전할 것으로 보여 준다 (읽기만).
"""
import datetime as dt
import threading
import time

import gtasks

_CACHE = {'t': 0.0, 'items': None}
_LOCK = threading.Lock()
SLOTS = ('조회', '종례')


def _today() -> str:
    return dt.date.today().isoformat()


def items(fresh: bool = False) -> list[dict]:
    """목록 (30초 캐시). 지난 14일 안에 끝낸 것까지."""
    with _LOCK:
        if not fresh and _CACHE['items'] is not None and time.time() - _CACHE['t'] < 30:
            return _CACHE['items']
    since = (dt.date.today() - dt.timedelta(days=14)).isoformat()
    got = gtasks.list_notices(since)
    with _LOCK:
        _CACHE.update(t=time.time(), items=got)
    return got


def _drop_cache():
    with _LOCK:
        _CACHE['items'] = None


def _title(text: str, slot: str) -> str:
    text = (text or '').strip()
    return f'[{slot}] {text}' if slot in SLOTS and not text.startswith('[') else text


def slot_of(title: str) -> str:
    return next((s for s in SLOTS if title.startswith(f'[{s}]')), '')


def enabled() -> bool:
    import coolmsg
    return coolmsg.is_homeroom()


def today_open() -> list[dict]:
    """비서용: 오늘까지(지난 것 포함) 안 끝낸 안내. 날짜 없는 것도 넣는다."""
    try:
        if not enabled():
            return []
        if gtasks.status()['state'] != 'ready':
            return []
        t = _today()
        return [x for x in items() if not x['done'] and (not x['due'] or x['due'] <= t)]
    except Exception:  # noqa: BLE001
        return []


def candidates() -> list[dict]:
    """자동 업무가 쪽지에서 찾은 학생 전달 사항 중 아직 넣지도 넘기지도 않은 것 (최근 21일)."""
    try:
        import agent
        if not agent.enabled() or not enabled():
            return []
        cut = (dt.date.today() - dt.timedelta(days=21)).strftime('%Y%m%d')
        today = _today()
        out, seen = [], set()
        for j in sorted(agent.list_jobs(), key=lambda x: x['id'], reverse=True):   # 새 쪽지 먼저 (재발송은 새 것만)
            if not j.get('notice') or j.get('notice_state') == 'skipped' or j['id'][:8] < cut:
                continue
            if j.get('notice_due') and j['notice_due'] < today:   # 전할 날이 지난 안내
                continue
            key = ''.join(ch for ch in j['notice'] if ch.isalnum())[:24]
            if key in seen:
                continue
            seen.add(key)
            out.append({'job': j['id'], 'text': j['notice'], 'from': j['msg'].get('from', ''),
                        'date': (j['msg'].get('date') or '')[:10], 'due': j.get('notice_due') or '', 'label': j.get('label', ''),
                        'added': j.get('notice_state') == 'added'})
        out.sort(key=lambda x: x['date'], reverse=True)
        return out[:20]
    except Exception:  # noqa: BLE001
        return []


def view(fresh: bool = False) -> dict:
    if not enabled():
        return {'state': 'off', 'items': [], 'candidates': []}
    st = gtasks.status()['state']
    if st != 'ready':
        return {'state': st, 'items': [], 'candidates': candidates()}
    return {'state': 'ready', 'today': _today(), 'items': items(fresh), 'candidates': candidates()}


def _mark_job(jid: str, state: str):
    import agent
    job = agent.load_job(jid)
    if job:
        job['notice_state'] = state
        agent.job_log(job, '학급 안내에 넣음' if state == 'added' else '학급 안내 후보에서 뺌')
        agent.save_job(job)


def act(b: dict) -> dict:
    """팝업에서 온 변경: add / take(쪽지 후보 넣기) / skip / done / undone / edit / delete."""
    op = str(b.get('op') or '')
    tid = str(b.get('id') or '')
    due = str(b.get('due') or '')[:10]
    slot = str(b.get('slot') or '')
    try:
        if op in ('add', 'take'):
            if op == 'take' and b.get('job'):
                import agent
                if (agent.load_job(str(b['job'])) or {}).get('notice_state') == 'added':
                    return {'ok': True}   # 두 번 눌러도 한 번만
            r = gtasks.add_notice(_title(str(b.get('text') or ''), slot), due, str(b.get('notes') or ''))
            if op == 'take' and b.get('job'):
                _mark_job(str(b['job']), 'added')
        elif op == 'skip':
            _mark_job(str(b.get('job') or ''), 'skipped')
            r = {'ok': True}
        elif op in ('done', 'undone'):
            gtasks.update_notice(tid, done=op == 'done')
            r = {'ok': True}
        elif op == 'edit':
            gtasks.update_notice(tid, title=_title(str(b.get('text') or ''), slot), due=due)
            r = {'ok': True}
        elif op == 'delete':
            gtasks.delete_notice(tid)
            r = {'ok': True}
        else:
            return {'ok': False, 'error': '알 수 없는 동작'}
    except (ValueError, PermissionError, ConnectionError, RuntimeError) as e:
        return {'ok': False, 'error': str(e)}
    _drop_cache()
    return r
