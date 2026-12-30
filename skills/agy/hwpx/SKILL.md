---
name: hwpx
description: 한글 HWP 및 HWPX 문서의 읽기, 변환, 편집, 행정 양식 빈 칸 채우기, 새 공문 및 보고서 생성을 수행한다. 사용자가 .hwp 또는 .hwpx 파일 읽기, 텍스트 추출, HWP에서 HWPX 변환, 기존 한글 양식과 표 빈 칸 채우기, 누름틀 편집, 공문·보고서·계획서·보도자료·문제지 생성을 요청할 때 사용한다.
---

# hwpx

한컴오피스나 인터넷 연결이 없는 리눅스 환경에서 HWP/HWPX 문서를 읽고, 변환하고, 서식을 보존한 채 편집하거나 행정 양식의 빈 칸을 채우는 스킬이다.

## When to Use

- `.hwp` 또는 `.hwpx` 파일의 본문과 표 내용을 읽거나 Markdown으로 추출할 때
- 구형 `.hwp` 파일을 편집 가능한 `.hwpx`로 변환할 때
- 기존 행정 서식·신청서·계약서 `.hwpx`/`.hwp` 파일의 빈 칸, 표 셀, 누름틀, 플레이스홀더를 채울 때
- 기존 `.hwpx` 문서의 문단·표·서식을 자유롭게 수정하거나 여러 문서를 병합할 때
- 공문, 요약보고, 계획·검토보고, 보도자료, 연구계획서, 문제·정답지 등 새 `.hwpx` 문서를 생성할 때

## Engine Routing (도구 선택 기준)

모든 명령은 이 `SKILL.md`가 위치한 스킬 디렉터리(`<SKILL_DIR>`)를 기준으로 실행한다.

| 작업 | 기본 도구 | 비고 |
| :--- | :--- | :--- |
| `.hwp` -> `.hwpx` 변환 | `scripts/convert_hwp.py` (번들 `python-hwpx 7.0.1`) | 오프라인 HWP 5.0 -> HWPX 변환 |
| 텍스트·표 읽기 | `scripts/text_extract.py` | 번들 `python-hwpx` 자동 로드 |
| 행정 양식 빈 칸 채우기 | `scripts/fill_hwpx.py` (`analyze` -> `fill` -> `check --strict`) | 개인정보 보호 필요 시 `scripts/secure_fill.py` |
| 자유 편집·병합·누름틀 | 번들 `python-hwpx 7.0.1` (`asset_loader.ensure_python_hwpx()`) | `mode="patch"` 바이트 보존 저장 지원 |
| 새 문서·대형 샘플 복제 | `scripts/one_shot.py` | `bodojaryo.py`, `gyehoek.py`, `research_plan.py`, `build_problem_answer_sheet.py` |

## Steps

### 1. HWP 변환 및 문서 읽기

구형 `.hwp` 파일은 바이너리 직접 편집 시 손상 위험이 크므로, 편집·양식 채우기 요청 시 반드시 `.hwpx`로 변환한 뒤 작업하고 결과도 `.hwpx`로 저장한다.

```bash
# .hwp -> .hwpx 변환 (번들 python-hwpx 7.0.1 자동 로드)
python3 "<SKILL_DIR>/scripts/convert_hwp.py" input.hwp -o converted.hwpx

# 텍스트 및 표 추출
python3 "<SKILL_DIR>/scripts/text_extract.py" document.hwpx --include-tables
python3 "<SKILL_DIR>/scripts/text_extract.py" document.hwpx --format markdown
```

### 2. 기존 행정 양식 빈 칸 채우기 (4단계 파이프라인)

XML 전체를 직접 수정하지 말고, 구조 분석 -> 값 매핑 -> 패치 -> 검증 순서로 처리한다.

1. 양식 구조 분석: 표 좌표, 라벨-빈 칸 쌍, 누름틀, 플레이스홀더를 JSON으로 추출한다.

```bash
python3 "<SKILL_DIR>/scripts/fill_hwpx.py" analyze form.hwpx > analysis.json
```

2. 채울 값 JSON(`values.json`)을 작성한다. 확인되지 않은 사실(기관명, 날짜, 성명, 문서번호 등)은 추측하지 말고 사용자에게 확인한다.
3. 원본 서식을 보존하며 양식을 채운다.

```bash
python3 "<SKILL_DIR>/scripts/fill_hwpx.py" fill form.hwpx filled.hwpx --values values.json
```

4. 후처리 및 엄격 검증을 반드시 통과시킨 뒤 전달한다.

```bash
python3 "<SKILL_DIR>/scripts/fix_namespaces.py" filled.hwpx
python3 "<SKILL_DIR>/scripts/finalize_hwpx.py" filled.hwpx --strip-linesegarray --layout
python3 "<SKILL_DIR>/scripts/validate.py" filled.hwpx --layout
python3 "<SKILL_DIR>/scripts/fill_hwpx.py" check filled.hwpx --strict
```

### 3. 자유 편집 및 정밀 패치 (번들 `python-hwpx 7.0.1`)

표 행/열 구조 변경, 문단 삽입·삭제, 누름틀·필드 조작, 문서 병합, 원본 바이트 보존 패치(`mode="patch"`)가 필요할 때는 `asset_loader.ensure_python_hwpx()`로 번들된 `python-hwpx`를 불러와 사용한다.

```python
import sys
sys.path.insert(0, "<SKILL_DIR>/scripts")
from asset_loader import ensure_python_hwpx
ensure_python_hwpx()

from hwpx import HwpxDocument

doc = HwpxDocument.open("form.hwpx")
# 편집 작업 수행 후 원본 미수정 영역 바이트 보존 저장
report = doc.save("edited.hwpx", mode="patch")
```

### 4. 새 문서 생성 및 대형 샘플 복제

새 문서를 작성할 때는 `scripts/one_shot.py` 또는 `assets/` 기반 복제 스크립트를 사용한다.

```bash
# 새 공문·보고서·도식 예시 및 스키마 확인 후 원샷 빌드
python3 "<SKILL_DIR>/scripts/one_shot.py" --example official-letter
python3 "<SKILL_DIR>/scripts/one_shot.py" --schema
python3 "<SKILL_DIR>/scripts/one_shot.py" /absolute/path/spec.json --report /absolute/path/quality.json

# 대형 참고 양식(assets/) 복제 스크립트
python3 "<SKILL_DIR>/scripts/research_plan.py" --school "OO초등학교" --title "OO 연구과제" -o research_plan.hwpx
```

사용 가능한 `assets/` 복제 스크립트는 다음과 같다.

- `scripts/bodojaryo.py`: 보도자료 복제 생성
- `scripts/gyehoek.py`: 주요업무 추진계획서 복제 생성
- `scripts/research_plan.py`: 연구학교 연구계획서 복제 생성
- `scripts/build_problem_answer_sheet.py`: 문제·정답지 복제 생성

### 5. 세부 참고 문서 (`references/`)

복잡한 공문 표기, 원샷 명세, 고급 편집 워크플로가 필요하면 해당 참고 문서를 읽는다.

- 공문 표기 규정: `references/gonmunseo-2025-writing-rules.md`
- 원샷 명세 계약: `references/one-shot.md`
- 복잡한 양식·표·각주·수식·직인·원본 편집: `references/advanced-workflows.md`
- HWPX 트러블슈팅: `references/troubleshooting.md`

## Gotchas

- **텍스트 겹침 방지 (`linesegarray` 제거 필수):** 한컴이 저장한 HWPX에는 줄바꿈 좌표 캐시(`<hp:linesegarray>`)가 들어 있다. 텍스트를 수정한 뒤 이를 제거하지 않으면 글자가 한 줄에 겹쳐 보이므로 반드시 `finalize_hwpx.py --strip-linesegarray --layout`을 실행한다.
- **리눅스 오프라인 환경 제약:** 한컴오피스 COM 렌더링이 불가능하므로 `validate.py --layout`, `fill_hwpx.py check --strict`, 그리고 수정 전후 변경 요약(어떤 칸/필드가 무엇으로 채워졌는지)으로 품질을 검증한다.
- **빈 셀 과다 높이로 인한 페이지 밀림:** 양식 원본의 빈 셀에 큰 `cellSz/@height`가 고정되어 있으면 텍스트 입력 시 페이지가 밀릴 수 있으므로 필요 시 `layout_repair.py` 또는 높이 리셋을 점검한다.
- **ZIP `mimetype` 무압축 유지:** HWPX를 수동 재패키징할 때는 최상위 `mimetype`(`application/hwp+zip`)이 첫 번째 엔트리이자 무압축(`ZIP_STORED`)이어야 한다. 가급적 `scripts/office/pack.py`, `fill_hwpx.py`, `python-hwpx`를 사용한다.
- **결과 전달:** 완성된 `.hwpx` 파일을 사용자에게 제공하고, 수행한 검증 항목과 남은 확인 사항(예: 한컴오피스에서 최종 시각 확인 필요 여부)을 간결히 안내한다.
