# claude_cool — 쿨메신저 대시보드

쿨메신저(CoolMessenger) PC 프로그램의 쪽지 DB를 **읽기 전용**으로 열어
검색·할 일 정리·답장 초안·구글 캘린더/태스크 등록을 돕는 개인용 도구입니다.
요약·분류·초안은 이 PC의 Claude Code CLI(Sonnet/Haiku)로 만듭니다.

> 쿨메신저 원본 DB는 절대 수정하지 않습니다. 매번 임시 폴더에 복사본을 만들어 읽습니다.

## 주요 기능

- **메시지** — 받은/보낸 쪽지 검색, 안 읽음 표시(쿨메신저와 실시간 연동), 보낸 사람 서식(색·굵기·크기) 그대로 보기,
  넓은 화면에서는 목록/본문 분할 보기
- **할일** — 쪽지에서 날짜를 뽑아 왼쪽 *일정* / 오른쪽 *할 일*로 나눠 표시 (Sonnet 분류),
  완료 체크, 구글 캘린더·태스크 **일괄 등록**(이미 있는 것은 Sonnet이 비교해 건너뜀)
- **답장** — 자료 제출용/질문용 답장 초안 → [답장하기]로 쿨메신저 회신 창에 자동 붙여넣기 (보내기는 직접)
- **첨부파일** — 파일명·보낸 사람 PC 경로 검색
- **휴대폰 보기** — 같은 망의 휴대폰에서 QR 접속 키로 보기 (설정에서 켜기)
- **MCP 커넥터 / 스킬** — Claude 앱에서 쪽지를 조회하는 도구 (`mcp_server.py`, `chat-skill/`)

## 파일

| 파일 | 내용 |
|---|---|
| `server.py` | 대시보드 웹 서버 (http://127.0.0.1:8765) |
| `web/index.html` | 대시보드 화면 (한 파일) |
| `coolmsg.py` | DB 읽기·검색·마감 추출·요약·분류·초안·캘린더 등록, CLI(`python coolmsg.py -h`) |
| `cool_window.py` | 쿨메신저 창 조작 (메시지관리함에서 쪽지 선택·회신·붙여넣기) |
| `gtasks.py` | 구글 태스크 API (표준 라이브러리 OAuth) — 설정 방법은 `TASKS_SETUP.md` |
| `mcp_server.py` | Claude용 읽기 전용 MCP 서버 |
| `start_dashboard.bat` / `stop_dashboard.bat` | 서버 켜기/끄기 |

## 실행

1. Python 3.12 이상, 쿨메신저 설치(DB: `%LOCALAPPDATA%\CoolMessenger\Memo\…`)
2. 요약·초안 기능: Claude Code CLI 로그인 필요, 캘린더 등록: claude.ai 계정에 Google Calendar 커넥터 연결
3. `start_dashboard.bat` 실행 → 브라우저에서 http://127.0.0.1:8765

## 올리지 않는 파일 (`.gitignore`)

구글 OAuth 클라이언트·토큰, 휴대폰 접속 키, 쪽지 요약/분류/완료/등록 기록, 브리핑, 설정, 로그.
**학생 개인정보와 비밀 키가 들어 있으므로 절대 커밋하지 마세요.**
