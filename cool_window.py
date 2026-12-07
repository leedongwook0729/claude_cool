# -*- coding: utf-8 -*-
"""쿨메신저 창 제어 (Windows 전용, 표준 라이브러리 ctypes).

- bring_to_front(): 트레이에 숨은 메인 창을 앞으로 띄운다. 실행 중이 아니면 실행한다.
- open_message(date, box, person): 메시지관리함을 열고 받은/보낸 탭을 고른 뒤,
  목록에서 날짜(초 단위)와 보낸·받는 사람이 맞는 쪽지를 클릭해 본문까지 띄운다.

쿨메신저에는 바깥에서 쪽지를 여는 명령이 없어서, 창 컨트롤에 직접 클릭 메시지를 보낸다.
목록(SysListView32)은 32비트 쿨메신저 프로세스 안에 있으므로 텍스트를 읽을 때는
그 프로세스 메모리에 버퍼를 잡아 LVM_GETITEMTEXT 로 읽는다. 쪽지 DB는 건드리지 않는다.
"""
import ctypes
import ctypes.wintypes as w
import os
import struct
import subprocess
import time

COOL_EXE = r'C:\Program Files (x86)\CoolMessenger Gentoo\CoolMessenger.exe'
SW_SHOW, SW_RESTORE = 5, 9
VK_MENU, KEYEVENTF_KEYUP = 0x12, 0x2

# 메인 창 / 메시지관리함 창의 컨트롤 ID (UI 덤프로 확인)
ID_OPEN_BOX = 3016          # 메인 창: 메시지관리함 열기 (Ctrl+B)
ID_LIST = 3195              # 관리함: 메시지 리스트
ID_TAB = {'recv': 4337, 'send': 4338}   # 관리함: 받은메시지 / 보낸메시지 탭
ID_REPLY = 3314             # 관리함: 메시지 회신 (Ctrl+R)
COL_PERSON, COL_DATE = 0, 2

LVM_FIRST = 0x1000
LVM_GETITEMCOUNT = LVM_FIRST + 4
LVM_GETITEMRECT = LVM_FIRST + 14
LVM_ENSUREVISIBLE = LVM_FIRST + 19
LVM_GETITEMTEXTW = LVM_FIRST + 115
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0201, 0x0202

u = ctypes.windll.user32
k = ctypes.windll.kernel32
u.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.SendMessageW.restype = ctypes.c_ssize_t
u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.GetDlgItem.argtypes = [w.HWND, ctypes.c_int]
u.GetDlgItem.restype = w.HWND
k.OpenProcess.restype = w.HANDLE
k.VirtualAllocEx.restype = ctypes.c_void_p
k.VirtualAllocEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD, w.DWORD]
k.VirtualFreeEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD]
k.WriteProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
k.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
k.CloseHandle.argtypes = [w.HANDLE]


def _cool_pids():
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq CoolMessenger.exe', '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True,
                         creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    pids = set()
    for line in out.splitlines():
        parts = line.strip().strip('"').split('","')
        if len(parts) > 1 and parts[1].isdigit():
            pids.add(int(parts[1]))
    return pids


def _top_windows(pids):
    found = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(h, _):
        pid = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids:
            buf = ctypes.create_unicode_buffer(64)
            u.GetWindowTextW(h, buf, 64)
            found.append((h, buf.value))
        return True
    u.EnumWindows(cb, 0)
    return found


def _main_window(pids):
    for h, title in _top_windows(pids):
        if title == 'COOLMESSENGER':
            return h
    return None


def _box_window(pids):
    """메시지관리함 창: 제목이 '안읽은 메시지' 등으로 바뀌므로 메시지 리스트 컨트롤 유무로 찾는다."""
    for h, _ in _top_windows(pids):
        lv = u.GetDlgItem(h, ID_LIST)
        if lv and u.IsWindowVisible(h):
            return h, lv
    return None, None


def _foreground(h):
    u.ShowWindow(h, SW_SHOW)
    if u.IsIconic(h):
        u.ShowWindow(h, SW_RESTORE)
    # 백그라운드 프로세스는 바로 맨 앞으로 못 가져오므로 Alt 키를 한 번 눌렀다 떼는 표준 우회
    u.keybd_event(VK_MENU, 0, 0, 0)
    u.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    return bool(u.SetForegroundWindow(h))


def _click(h, x=None, y=None):
    """컨트롤에 마우스 클릭 메시지를 보낸다 (실제 마우스 커서는 움직이지 않음)."""
    if x is None:
        r = w.RECT()
        u.GetClientRect(h, ctypes.byref(r))
        x, y = r.right // 2, r.bottom // 2
    lp = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
    u.PostMessageW(h, WM_LBUTTONDOWN, 1, lp)
    u.PostMessageW(h, WM_LBUTTONUP, 0, lp)


def bring_to_front() -> dict:
    pids = _cool_pids()
    if not pids:
        if os.path.exists(COOL_EXE):
            subprocess.Popen([COOL_EXE])
            return {'ok': True, 'action': 'started'}
        return {'ok': False, 'error': '쿨메신저 실행 파일을 찾지 못했습니다'}
    h = _main_window(pids)
    if not h:
        return {'ok': False, 'error': '쿨메신저 창을 찾지 못했습니다'}
    ok = _foreground(h)
    return {'ok': True, 'action': 'shown', 'foreground': ok}


class _RemoteList:
    """다른 프로세스(32비트 쿨메신저)의 ListView 를 읽고 클릭하는 도우미."""
    TEXT_OFF = 256

    def __init__(self, lv):
        self.lv = lv
        pid = w.DWORD()
        u.GetWindowThreadProcessId(lv, ctypes.byref(pid))
        self.hp = k.OpenProcess(0x0008 | 0x0010 | 0x0020 | 0x0400, False, pid.value)
        if not self.hp:
            raise OSError('쿨메신저 프로세스에 접근하지 못했습니다')
        self.mem = k.VirtualAllocEx(self.hp, None, 4096, 0x3000, 0x04)

    def close(self):
        k.VirtualFreeEx(self.hp, self.mem, 0, 0x8000)
        k.CloseHandle(self.hp)

    def count(self):
        return u.SendMessageW(self.lv, LVM_GETITEMCOUNT, 0, 0)

    def text(self, i, sub):
        # 32비트 LVITEMW: mask,iItem,iSubItem,state,stateMask,pszText,cchTextMax,iImage,lParam,...
        item = struct.pack('<IiiIIIiiiiiIIIi', 0x1, i, sub, 0, 0,
                           self.mem + self.TEXT_OFF, 400, 0, 0, 0, 0, 0, 0, 0, 0)
        k.WriteProcessMemory(self.hp, self.mem, item, len(item), None)
        n = u.SendMessageW(self.lv, LVM_GETITEMTEXTW, i, self.mem)
        buf = ctypes.create_string_buffer(800)
        k.ReadProcessMemory(self.hp, self.mem + self.TEXT_OFF, buf, 800, None)
        return buf.raw[:max(0, n) * 2].decode('utf-16le', 'replace')

    def click(self, i):
        u.SendMessageW(self.lv, LVM_ENSUREVISIBLE, i, 0)
        k.WriteProcessMemory(self.hp, self.mem, struct.pack('<iiii', 2, 0, 0, 0), 16, None)  # LVIR_LABEL
        u.SendMessageW(self.lv, LVM_GETITEMRECT, i, self.mem)
        buf = ctypes.create_string_buffer(16)
        k.ReadProcessMemory(self.hp, self.mem, buf, 16, None)
        l, t, r, b = struct.unpack('<iiii', buf.raw)
        _click(self.lv, (l + r) // 2, (t + b) // 2)


def _find_row(rl, date, person):
    """날짜(YYYY/MM/DD HH:MM:SS)가 같은 행 중 사람 이름이 맞는 행. 목록은 최신순."""
    hits = []
    for i in range(rl.count()):
        d = rl.text(i, COL_DATE)[:19]
        if d == date:
            hits.append(i)
        elif hits or (d and d < date):
            break           # 최신순이므로 더 내려가면 지난 날짜뿐
    if person and len(hits) > 1:
        named = [i for i in hits if person in rl.text(i, COL_PERSON)]
        hits = named or hits
    return hits[0] if hits else None


def _wait_new_window(pids, before, timeout=6.0):
    """[회신]으로 새로 뜬 답장 작성 창(보이는 큰 창)을 기다린다."""
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(0.2)
        for h, _ in _top_windows(pids):
            if h in before or not u.IsWindowVisible(h):
                continue
            r = w.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            if r.right - r.left > 300 and r.bottom - r.top > 300:
                return h
    return None


def _ctrl_v():
    VK_CONTROL, VK_V = 0x11, 0x56
    u.keybd_event(VK_CONTROL, 0, 0, 0)
    u.keybd_event(VK_V, 0, 0, 0)
    u.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
    u.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


ID_BOX_SEARCH, ID_BOX_SEARCH_BTN = 3064, 1692    # 관리함: 검색칸 / [검색]


def _get_text(h) -> str:
    n = u.SendMessageW(h, 0x000E, 0, 0)                      # WM_GETTEXTLENGTH
    buf = ctypes.create_unicode_buffer(n + 1)
    u.SendMessageW(h, 0x000D, n + 1, ctypes.addressof(buf))  # WM_GETTEXT
    return buf.value


def _clear_search(hbox):
    """관리함 검색칸에 글자가 남아 있으면 목록이 걸러져 쪽지를 못 찾으므로 비우고 다시 검색한다."""
    hs = u.GetDlgItem(hbox, ID_BOX_SEARCH)
    if hs and _get_text(hs).strip():
        _set_text(hs, '')
        u.PostMessageW(hbox, 0x0111, ID_BOX_SEARCH_BTN, u.GetDlgItem(hbox, ID_BOX_SEARCH_BTN))
        time.sleep(1.2)


def open_message(date: str, box: str = 'recv', person: str = '', reply: bool = False,
                 paste: bool = False) -> dict:
    """메시지관리함을 열고 해당 쪽지를 클릭한 상태로 만든다.
    reply=True 면 [회신]까지 누르고, paste=True 면 답장 창 본문에 클립보드(초안)를 붙여 넣는다.
    보내기는 하지 않는다."""
    date = (date or '')[:19]
    box = box if box in ID_TAB else 'recv'
    pids = _cool_pids()
    if not pids:
        r = bring_to_front()
        r['found'] = False
        r['note'] = '쿨메신저를 실행했습니다. 로그인 후 다시 눌러 주세요'
        return r
    hbox, lv = _box_window(pids)
    if not hbox:
        hmain = _main_window(pids)
        if not hmain:
            return {'ok': False, 'error': '쿨메신저 창을 찾지 못했습니다'}
        # 버튼 클릭 흉내는 메인 창이 숨어 있으면 무시되므로, 버튼이 부모에게 보내는 WM_COMMAND 를 직접 보낸다
        u.PostMessageW(hmain, 0x0111, ID_OPEN_BOX, u.GetDlgItem(hmain, ID_OPEN_BOX))
        for _ in range(30):
            time.sleep(0.2)
            hbox, lv = _box_window(pids)
            if hbox:
                break
        if not hbox:
            return {'ok': False, 'error': '메시지관리함을 열지 못했습니다'}
        time.sleep(0.5)
    _foreground(hbox)
    _clear_search(hbox)

    rl = _RemoteList(lv)
    try:
        # 받은/보낸 탭 전환. 목록이 다시 채워질 때까지 기다리며 찾는다
        _click(u.GetDlgItem(hbox, ID_TAB[box]))
        row = None
        for _ in range(15):
            time.sleep(0.3)
            row = _find_row(rl, date, person)
            if row is not None:
                break
        if row is None:
            return {'ok': True, 'found': False,
                    'note': '메시지관리함은 열었지만 목록에서 이 쪽지를 찾지 못했습니다 (오래된 쪽지일 수 있음)'}
        rl.click(row)
        res = {'ok': True, 'found': True, 'row': row, 'replied': False, 'pasted': False}
        if reply:
            # 본문이 불러와질 시간을 준 뒤 [회신] 버튼 (답장 작성 창만 열 뿐, 보내지는 않는다)
            time.sleep(0.6)
            before = {h for h, _ in _top_windows(pids)}
            u.PostMessageW(hbox, 0x0111, ID_REPLY, u.GetDlgItem(hbox, ID_REPLY))
            res['replied'] = True
            if paste:
                hr = _wait_new_window(pids, before)
                if hr:
                    time.sleep(1.2)          # 편집기(웹 화면) 로딩 대기. 커서는 본문 맨 위에 있다
                    if _foreground(hr) or u.GetForegroundWindow() == hr:
                        _ctrl_v()
                        res['pasted'] = True
        return res
    finally:
        rl.close()


ID_SEARCH = 1708            # 메인 창: 조직도 검색칸
ID_ORG = 3013               # 메인 창: 조직도 트리
ID_RECIP = 8009             # 쪽지 작성 창: 받는사람 입력칸
TVM_GETNEXTITEM, TVM_GETITEMRECT, TVM_GETITEMW, TVM_ENSUREVISIBLE = 0x110A, 0x1104, 0x113E, 0x1114


def _set_text(h, text):
    buf = ctypes.create_unicode_buffer(text)
    u.SendMessageW(h, 0x000C, 0, ctypes.addressof(buf))     # WM_SETTEXT


def _tree_people(tree, rl):
    """조직도 트리의 끝 항목(사람)들: [(handle, 표시이름)]."""
    out, stack = [], [u.SendMessageW(tree, TVM_GETNEXTITEM, 0, 0)]   # TVGN_ROOT
    while stack:
        it = stack.pop()
        while it:
            ch = u.SendMessageW(tree, TVM_GETNEXTITEM, 4, it)         # TVGN_CHILD
            if ch:
                stack.append(ch)
            else:
                # 32비트 TVITEMW: mask, hItem, state, stateMask, pszText, cchTextMax, ...
                item = struct.pack('<IIIIIiiiiI', 0x1, it, 0, 0, rl.mem + rl.TEXT_OFF, 200, 0, 0, 0, 0)
                k.WriteProcessMemory(rl.hp, rl.mem, item, len(item), None)
                u.SendMessageW(tree, TVM_GETITEMW, 0, rl.mem)
                buf = ctypes.create_string_buffer(400)
                k.ReadProcessMemory(rl.hp, rl.mem + rl.TEXT_OFF, buf, 400, None)
                out.append((it, buf.raw.decode('utf-16le', 'replace').split('\0')[0]))
            it = u.SendMessageW(tree, TVM_GETNEXTITEM, 1, it)         # TVGN_NEXT
    return out


def new_message(to: str, paste: bool = False) -> dict:
    """조직도에서 받는사람을 찾아 더블클릭한 것처럼 새 쪽지 창을 연다.
    paste=True 면 본문에 클립보드(초안)를 붙여 넣는다. 보내기는 하지 않는다."""
    to = (to or '').strip()
    pids = _cool_pids()
    if not pids:
        r = bring_to_front()
        r['note'] = '쿨메신저를 실행했습니다. 로그인 후 다시 눌러 주세요'
        return r
    hmain = _main_window(pids)
    if not hmain:
        return {'ok': False, 'error': '쿨메신저 창을 찾지 못했습니다'}
    _foreground(hmain)
    if not to:
        return {'ok': True, 'opened': False}
    ed, tree = u.GetDlgItem(hmain, ID_SEARCH), u.GetDlgItem(hmain, ID_ORG)
    rl = _RemoteList(tree)
    try:
        _set_text(ed, to)
        hit = None
        for _ in range(10):
            time.sleep(0.3)
            people = _tree_people(tree, rl)
            hit = next((h for h, t in people if to in t), None)
            if hit:
                break
        if not hit:
            _set_text(ed, '')
            return {'ok': True, 'opened': False, 'note': f'조직도에서 {to}을(를) 찾지 못했습니다'}
        u.SendMessageW(tree, TVM_ENSUREVISIBLE, 0, hit)
        k.WriteProcessMemory(rl.hp, rl.mem, struct.pack('<Iiii', hit, 0, 0, 0), 16, None)
        u.SendMessageW(tree, TVM_GETITEMRECT, 1, rl.mem)
        buf = ctypes.create_string_buffer(16)
        k.ReadProcessMemory(rl.hp, rl.mem, buf, 16, None)
        l, t, r, b = struct.unpack('<iiii', buf.raw)
        before = {h for h, _ in _top_windows(pids)}
        lp = ((((t + b) // 2) & 0xFFFF) << 16) | (((l + r) // 2) & 0xFFFF)
        u.PostMessageW(tree, WM_LBUTTONDOWN, 1, lp)
        u.PostMessageW(tree, WM_LBUTTONUP, 0, lp)
        u.PostMessageW(tree, 0x0203, 1, lp)          # WM_LBUTTONDBLCLK
        u.PostMessageW(tree, WM_LBUTTONUP, 0, lp)
        hc = _wait_new_window(pids, before)
        time.sleep(0.3)
        _set_text(ed, '')                            # 검색칸 원래대로
        if not hc:
            return {'ok': True, 'opened': False, 'note': '새 쪽지 창이 열리지 않았습니다'}
        res = {'ok': True, 'opened': True, 'pasted': False}
        if paste:
            time.sleep(1.2)                          # 편집기(웹 화면) 로딩 대기
            if _foreground(hc) or u.GetForegroundWindow() == hc:
                web = _find_class(hc, 'Chrome_RenderWidgetHostHWND')
                if web:
                    # 웹 편집기는 흉내 낸 클릭을 무시하므로 실제로 본문을 한 번 클릭하고 마우스는 제자리로
                    r, p = w.RECT(), w.POINT()
                    u.GetWindowRect(web, ctypes.byref(r))
                    u.GetCursorPos(ctypes.byref(p))
                    u.SetCursorPos(r.left + 80, r.top + 40)
                    u.mouse_event(0x0002, 0, 0, 0, 0)
                    u.mouse_event(0x0004, 0, 0, 0, 0)
                    u.SetCursorPos(p.x, p.y)
                    time.sleep(0.3)
                _ctrl_v()
                res['pasted'] = True
        return res
    finally:
        rl.close()


def _find_class(root, cls):
    found = []

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def cb(h, _):
        b = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, b, 64)
        if b.value == cls:
            found.append(h)
            return False
        return True
    u.EnumChildWindows(root, cb, 0)
    return found[0] if found else None



# ---------------------------------------------------------------- 첨부 모두 받기 (자동 처리 에이전트용)
ID_SAVE_ALL = 3320          # 관리함: 모든파일 저장 (Ctrl+S)
ID_BOX_CLOSE = 3379         # 관리함: 닫기 (ESC)
ID_DUP_SKIP = 11104         # '같은 이름을 가진 파일이 이미 존재합니다' 창: 넘어가기
TITLE_DUP = '같은 이름을 가진 파일'
TITLE_PROGRESS = '파일 다운로드 중'
TITLE_ALERT = 'Cool Alert'  # 받을 수 없을 때(기간 만료 등) 잠깐 뜨는 알림


def save_all(date: str, person: str = '', timeout: float = 90.0, close_box: bool = True) -> dict:
    """받은 쪽지 하나의 첨부를 쿨메신저 [모든파일 저장]으로 받는다 (받는 폴더는 쿨메신저 설정값).
    같은 이름 파일이 있으면 덮어쓰지 않고 '넘어가기'. 쪽지는 보내지 않는다.
    반환: {ok, found, started(다운로드 창이 떴는지), alert(Cool Alert 감지), skipped_dup, error?}"""
    pids = _cool_pids()
    if not pids:
        return {'ok': False, 'error': '쿨메신저가 실행 중이 아닙니다'}
    had_box = _box_window(pids)[0] is not None
    r = {}
    for _ in range(3):                       # 막 도착한 쪽지는 목록에 늦게 나타날 때가 있다
        r = open_message(date, 'recv', person)
        if not r.get('ok') or r.get('found'):
            break
        time.sleep(1.5)
    if not r.get('ok') or not r.get('found'):
        return {'ok': False, 'found': False, 'error': r.get('error') or r.get('note') or '쪽지를 찾지 못했습니다'}
    pids = _cool_pids()
    hbox, _ = _box_window(pids)
    time.sleep(1.5)                          # 본문·첨부 목록이 불러와질 시간
    before = {h for h, _ in _top_windows(pids)}
    u.PostMessageW(hbox, 0x0111, ID_SAVE_ALL, u.GetDlgItem(hbox, ID_SAVE_ALL))
    res = {'ok': True, 'found': True, 'started': False, 'alert': False, 'skipped_dup': 0}
    end = time.time() + timeout
    quiet_since = None
    while time.time() < end:
        time.sleep(0.4)
        progress = False
        for h, title in _top_windows(pids):
            if not u.IsWindowVisible(h):
                continue
            if title.startswith(TITLE_DUP):
                u.PostMessageW(h, 0x0111, ID_DUP_SKIP, u.GetDlgItem(h, ID_DUP_SKIP))
                res['skipped_dup'] += 1
                progress = True
            elif title.startswith(TITLE_PROGRESS):
                res['started'] = progress = True
            elif title == TITLE_ALERT and h not in before:
                res['alert'] = True
        if progress:
            quiet_since = None
            continue
        # 다운로드 창이 닫힌 뒤 2초 조용하면 끝. 창이 한 번도 안 뜨면 5초 뒤 끝(알림만 뜬 경우)
        quiet_since = quiet_since or time.time()
        if time.time() - quiet_since > (2.0 if res['started'] else 5.0):
            break
    else:
        res['timeout'] = True
    if close_box and not had_box:
        hbox, _ = _box_window(_cool_pids())
        if hbox:
            u.PostMessageW(hbox, 0x0111, ID_BOX_CLOSE, u.GetDlgItem(hbox, ID_BOX_CLOSE))
    return res


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        print(open_message(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'recv',
                           sys.argv[3] if len(sys.argv) > 3 else ''))
    else:
        print(bring_to_front())
