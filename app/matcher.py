# -*- coding: utf-8 -*-
"""과거 자료 찾기: 받은 양식과 비슷한, 예전에 내가 작성한 파일을 '내 드라이브'에서 찾는다.

1) 파일 이름 글자조각(2글자) 유사도 + 가산점(지난 연도 폴더, 내 정보가 붙은 이름, 보낸 적 있는 파일)
2) 이름 상위 후보의 본문 글자조각 유사도 (양식 구조가 같은지)
3) 상위 후보를 Claude 에게 보여 주고 하나를 고르게 한다 (agent.py 에서)
원본 파일은 읽기만 한다.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import tempfile
import zipfile

APP = os.path.dirname(os.path.abspath(__file__))      # 프로그램 폴더
HERE = os.path.dirname(APP)   # bot 폴더: 설정·기록이 쌓이는 곳
CACHE_DIR = os.path.join(HERE, 'agent_cache', 'text')
AGENT_SETTINGS = os.path.join(HERE, 'agent_settings.json')


def _agent_settings() -> dict:
    try:
        with open(AGENT_SETTINGS, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def drive_dir() -> str:
    """예전 자료를 찾을 폴더 (agent_settings.json 의 drive_dir). 기본: 구글 드라이브 '내 드라이브', 없으면 문서 폴더."""
    d = _agent_settings().get('drive_dir')
    if d:
        return d
    g = os.path.join(os.path.expanduser('~'), '내 드라이브')
    return g if os.path.isdir(g) else os.path.join(os.path.expanduser('~'), 'Documents')


def archive_dirs() -> tuple:
    """받은 파일·양식을 모아 두는 폴더 이름들 (drive_dir 바로 아래). 여기 있는 것은 남이 준 양식일 가능성이 높다."""
    return tuple(_agent_settings().get('archive_dirs') or ())
EXTS = ('.hwp', '.hwpx', '.xlsx', '.docx')
SKIP_DIRS = {'.tmp.drivedownload', '.tmp.driveupload', '$RECYCLE.BIN'}

STOP = set('붙임 서식 양식 별지 작성용 취합용 제출용 전송용 수합용 확정 수정 수정본 최종 안내용 첨부 학교명 성명 소속교 '
           '교과목명 학교 교육청 교육지원청 hwp hwpx xlsx xls docx'.split())


def _stop_words() -> set:
    """어느 파일에나 붙는 말: 위 목록 + 설정의 학교 이름(○○고 → ○○고등학교도) + agent_settings 의 stop_words."""
    extra = list(_agent_settings().get('stop_words') or [])
    try:
        import coolmsg
        sch = coolmsg.load_settings().get('my_school', '').strip()
    except Exception:  # noqa: BLE001
        sch = ''
    if sch:
        extra += [sch] + ([sch + '등학교'] if sch.endswith('고') else [])
    return STOP | set(extra)


# ---------------------------------------------------------------- 문서 글자 읽기
def doc_text(path: str, limit: int = 6000) -> str:
    """hwpx·hwp·xlsx·docx 의 글자. 실패하면 ''. (경로+수정시각으로 캐시)"""
    try:
        st = os.stat(path)
    except OSError:
        return ''
    key = hashlib.md5(f'{path}|{st.st_mtime_ns}|{st.st_size}'.encode('utf-8')).hexdigest()
    cp = os.path.join(CACHE_DIR, key + '.txt')
    if os.path.exists(cp):
        with open(cp, encoding='utf-8') as f:
            return f.read()[:limit]
    text = ''
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == '.hwpx':
            from pyhwpxlib import api
            text = api.extract_text(path)
        elif ext == '.hwp':
            from pyhwpxlib import api, hwp2hwpx
            out = os.path.join(tempfile.gettempdir(), f'cm_agent_{key}.hwpx')
            hwp2hwpx.convert(path, out)
            try:
                text = api.extract_text(out)
            finally:
                os.remove(out)
        elif ext in ('.xlsx', '.docx'):
            text = _zip_xml_text(path, 'xl/sharedStrings.xml' if ext == '.xlsx' else 'word/document.xml')
    except Exception:  # noqa: BLE001  (깨진 파일·암호 파일 등)
        text = ''
    text = re.sub(r'[ \t]+', ' ', text or '').strip()
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(cp, 'w', encoding='utf-8') as f:
        f.write(text[:20000])
    return text[:limit]


def _zip_xml_text(path, member) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read(member).decode('utf-8', 'replace')
    return ' '.join(html_unescape(t) for t in re.findall(r'<(?:\w+:)?t[^>]*>([^<]*)</(?:\w+:)?t>', xml))


def html_unescape(s):
    import html
    return html.unescape(s)


# ---------------------------------------------------------------- 유사도
def norm_name(name: str) -> str:
    s = os.path.splitext(name)[0]
    s = re.sub(r'\.(hwp|hwpx)$', '', s, flags=re.I)
    s = re.sub(r'(19|20)\d\d(학년도|년도|년)?', ' ', s)
    s = re.sub(r'[ㅇo○○]{2,}', ' ', s)
    s = re.sub(r'\d+', ' ', s)
    s = re.sub(r'[^가-힣A-Za-z]+', ' ', s)
    stop = _stop_words()
    return ' '.join(w for w in s.split() if w not in stop)


def grams(s: str) -> set:
    s = re.sub(r'\s+', '', s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def dice(a: set, b: set) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def school_year(d: dt.date | None = None) -> int:
    d = d or dt.date.today()
    return d.year if d.month >= 3 else d.year - 1


def path_years(p: str) -> list[int]:
    return [int(y) for y in re.findall(r'(?<!\d)(20[12]\d)(?!\d)', p)]


def _copy_rank(p: str) -> int:
    rel = os.path.relpath(p, drive_dir())
    arch = archive_dirs()
    return 1 if arch and rel.startswith(arch) else 0


# ---------------------------------------------------------------- 후보 찾기
def index(root: str | None = None) -> list[dict]:
    root = root or drive_dir()
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS and not d.startswith('.')]
        for f in fn:
            if f.startswith('~$') or not f.lower().endswith(EXTS):
                continue
            p = os.path.join(dp, f)
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append({'path': p, 'name': f, 'size': st.st_size, 'mtime': st.st_mtime,
                        'g': grams(norm_name(f))})
    return out


def candidates(template_path: str, msg_date: str, markers: list[str], sent: dict,
               idx: list[dict] | None = None, k: int = 8) -> list[dict]:
    """template_path: 방금 받은 양식. msg_date: 'YYYY/MM/DD HH:MM:SS'. sent: history.sent_names()."""
    idx = idx if idx is not None else index()
    tname = os.path.basename(template_path)
    tg = grams(norm_name(tname))
    tsize = os.path.getsize(template_path) if os.path.exists(template_path) else -1
    msg_ts = dt.datetime.strptime(msg_date[:19], '%Y/%m/%d %H:%M:%S').timestamp()
    sy = school_year(dt.date.fromtimestamp(msg_ts))
    scored = []
    for c in idx:
        if os.path.normcase(c['path']) == os.path.normcase(template_path):
            continue
        if c['name'] == tname and c['size'] == tsize:
            continue                      # 같은 양식의 사본
        if c['mtime'] > msg_ts + 60 and c['name'] == tname:
            continue
        s = dice(tg, c['g'])
        if s < 0.2:
            continue
        bonus, why = 0.0, []
        ys = path_years(c['path'])
        if ys and max(ys) == sy - 1:
            bonus += 0.15; why.append('작년 폴더')
        elif ys and max(ys) == sy - 2:
            bonus += 0.08; why.append('재작년 폴더')
        elif ys and max(ys) == sy:
            bonus += 0.03; why.append('올해 폴더')
        if any(m and m in c['name'] for m in markers):
            bonus += 0.1; why.append('내 정보가 붙은 이름')
        if c['name'].lower() in sent:
            bonus += 0.15; why.append(f"{sent[c['name'].lower()]['date'][:10]}에 보낸 파일")
        if any(os.sep + a + os.sep in c['path'] for a in archive_dirs()):
            bonus -= 0.1                  # 받은 파일 폴더는 남이 준 양식일 가능성이 높다
        scored.append({**{x: c[x] for x in ('path', 'name', 'size', 'mtime')},
                       'name_score': round(s, 3), 'bonus': round(bonus, 3), 'why': why})
    scored.sort(key=lambda c: c['name_score'] + c['bonus'], reverse=True)
    # 같은 파일(이름·크기 동일)이 여러 폴더에 복사돼 있으면 하나만. 정리 폴더(10·11번)보다 업무 폴더 쪽을 남긴다
    scored.sort(key=lambda c: (c['name'], c['size'], _copy_rank(c['path'])))
    uniq, seen = [], set()
    for c in scored:
        if (c['name'], c['size']) not in seen:
            seen.add((c['name'], c['size']))
            uniq.append(c)
    uniq.sort(key=lambda c: c['name_score'] + c['bonus'], reverse=True)
    top = uniq[:k * 3]
    # 본문 구조 비교 (상위 후보만, 문서를 열어야 해서 느리다)
    tt = grams(doc_text(template_path, 4000))
    for c in top:
        c['text_score'] = round(dice(tt, grams(doc_text(c['path'], 4000))), 3) if tt else 0.0
        c['score'] = round(c['name_score'] * 0.5 + c['text_score'] * 0.5 + c['bonus'], 3)
    top.sort(key=lambda c: c['score'], reverse=True)
    return top[:k]


if __name__ == '__main__':
    import sys
    sys.path.insert(0, APP)
    sys.stdout.reconfigure(encoding='utf-8')
    import coolmsg
    import history
    import agent
    con = coolmsg.connect()
    sent = history.sent_names(con)
    idx = index()
    print('색인', len(idx), '개')
    for t in sys.argv[1:]:
        print('\n#', os.path.basename(t))
        for c in candidates(t, dt.datetime.now().strftime('%Y/%m/%d %H:%M:%S'), agent._markers(), sent, idx):
            print(f"  {c['score']:.2f} (이름 {c['name_score']:.2f} 본문 {c['text_score']:.2f} +{c['bonus']:.2f}) "
                  f"{os.path.relpath(c['path'], drive_dir())}  {' · '.join(c['why'])}")
