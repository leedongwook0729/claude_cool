# claude_cool — 쿨메신저 대시보드

쿨메신저(CoolMessenger) PC 프로그램의 쪽지 DB를 **읽기 전용**으로 열어
검색·할 일 정리·답장 초안·구글 캘린더/태스크 등록을 돕는 도구입니다.
요약·분류·초안은 이 PC에 로그인한 Claude 계정(Claude Code CLI, Sonnet/Haiku)으로 만듭니다.

> 쿨메신저 원본 DB는 절대 수정하지 않습니다. 매번 임시 폴더에 복사본을 만들어 읽습니다.

**다른 PC에 설치하려면 → [설치 안내](guide/INSTALL.md)** (`install.bat` 더블클릭 후 설정 탭에서 계정 연결)

## 주요 기능

- **메시지** — 받은/보낸 쪽지 검색, 안 읽음 표시(쿨메신저와 실시간 연동), 보낸 사람 서식(색·굵기·크기) 그대로 보기,
  넓은 화면에서는 목록/본문 분할 보기
- **할일** — 쪽지에서 날짜를 뽑아 왼쪽 *일정* / 오른쪽 *할 일*로 나눠 표시 (Sonnet 분류),
  완료 체크, 구글 캘린더·태스크 **일괄 등록**(이미 있는 것은 Sonnet이 비교해 건너뜀)
- **답장** — 자료 제출용/질문용 답장 초안 → [답장하기]로 쿨메신저 회신 창에 자동 붙여넣기 (보내기는 직접)
- **첨부파일** — 쪽지 안에서 받아 둔 파일을 [열기]·[폴더]로 바로 열기
  (쿨메신저의 파일 받는 폴더를 레지스트리에서 자동으로 찾음, 설정에서 바꿀 수 있음)
- **구글 태스크 동기화** — 쪽지에서 나온 할 일을 구글 태스크에 자동으로 넣고, 완료 표시를 양쪽에서 맞춤
- **설정** — 내 정보(이름·학교·맡은 일), 시작 화면·할일 기본 보기, 쪽지 DB 선택, Claude 로그인, 구글 캘린더 커넥터·태스크 연결
- **MCP 커넥터 / 스킬** — Claude 앱에서 쪽지를 조회하는 도구 (`app/mcp_server.py`, `skills/`). `install.bat` 이 자동 등록 (`app/setup_claude.py`)

- **자동 업무 (추가 기능, 기본 꺼짐)** — 새 쪽지를 분류하고 첨부 양식 채우기·답장 초안을 미리 준비. 설정 → 자동 업무에서 켭니다 → [자동 업무 안내](guide/AGENT.md)
  - **할 일 추천** — 자동 업무 화면 아래. 내 수업 시간표·학교 일과표·오늘 일정·할 일을 모아 빈 시간에 할 일을 배치 (완료·미루기, 궁금한 건 '!'로 물어봄).
    시간표는 설정 → 시간표에서 입력

## 사람마다 다른 것 (모두 설정 탭에서)

| 항목 | 어디에 저장 |
|---|---|
| 이름·학교·맡은 일 (프롬프트에 들어감), 쪽지 DB 경로, 내 수업 시간표·학교 일과표 | `settings.json` |
| Claude 계정 | Claude Code 로그인 (`claude auth login`) |
| 구글 캘린더 | claude.ai 계정의 Google Calendar 커넥터 |
| 구글 태스크 | `google_client.json` (OAuth 클라이언트) + `google_token.json` (로그인) |

## 폴더

| 폴더 | 내용 |
|---|---|
| `install.bat` | 설치·업데이트 (더블클릭) |
| `app/` | 프로그램. `server.py` 가 대시보드 서버(http://127.0.0.1:8765, 이 PC에서만 접속), `web/` 이 화면 |
| `guide/` | 설명서 — [설치](guide/INSTALL.md) · [구글 태스크 연결](guide/TASKS_SETUP.md) · [자동 업무](guide/AGENT.md) · [자동 업무 설계](guide/AGENT_PLAN.md) |
| `skills/` | AI가 쓰는 스킬 — `chat`(Claude 채팅) · `code`(Claude Code) · `agy`(한글 문서·글 다듬기) |
| `tools/` | 서버 켜기·끄기, 나눠 줄 zip 만들기, 설치 스크립트 |

설정과 기록(`settings.json`, `done.json` 등)은 설치한 PC의 `bot` 폴더 바로 아래에 쌓이고 깃허브에는 올라가지 않습니다.

<details>
<summary>app 안의 파일 (고칠 때 참고)</summary>

| 파일 | 내용 |
|---|---|
| `server.py`, `web/index.html` | 대시보드 서버와 화면 |
| `coolmsg.py` | DB 읽기·검색·마감 추출·요약·분류·초안, CLI(`python app/coolmsg.py -h`) |
| `cool_window.py`, `localfiles.py` | 쿨메신저 창 조작, 받은 첨부 찾기 |
| `gtasks.py`, `tasksync.py` | 구글 태스크·캘린더 연결, 완료·날짜 맞추기 |
| `notices.py`, `newmarks.py` | 학급 안내, 새 항목 표시 |
| `agent.py`, `matcher.py`, `history.py`, `web/agent.html` | 추가 기능 *자동 업무* |
| `planner.py`, `chat.py`, `special.py` | 오늘의 비서, 비서와 대화, 시험 기간 시간표 |
| `mcp_server.py`, `setup_claude.py` | Claude 커넥터와 등록 |

</details>

파이썬 표준 라이브러리만 씁니다(설치할 패키지 없음, Python 3.10 이상). 추가 기능 *자동 업무*만 `pyhwpxlib` 가 필요합니다.

## 올리지 않는 파일 (`.gitignore`)

구글 OAuth 클라이언트·토큰, 쪽지 요약/분류/완료/등록 기록, 브리핑, 설정(이름 포함), 로그, 자동 업무 작업 기록·설정.
**학생 개인정보와 비밀 키가 들어 있으므로 절대 커밋하지 마세요.**
