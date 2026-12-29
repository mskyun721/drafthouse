# fig-diagram 사용법

코딩 에이전트로 다이어그램(플로우차트, 스윔레인, ERD, 소프트웨어·시스템·네트워크 아키텍처)을 그리고 점검하는 스킬(`fig-diagram`).

- 문서 도구 없이 단독으로 사용 가능
- 그림 내용을 외부 렌더 서비스로 보내지 않음
- 추가 설치 없음 (Python 3.10 이상, 표준 라이브러리만 사용)

## 설치

- Claude Code: `/plugin marketplace add mskyun721/drafthouse` 후 `/plugin install drafthouse@drafthouse`
- 직접 복사: `skills/fig-diagram/` 폴더를 호스트의 스킬 폴더(`.claude/skills/` 등)에 복사
- 확인 범위: Claude Code 의 플러그인 설치. 다른 호스트는 폴더 복사 방식이고 호스트별 인식 여부는 확인하지 못함
- 설치 후 에이전트에게 다이어그램을 요청하면 `fig-diagram` 스킬이 적용됨

## 명령

프로젝트 루트에서 실행. 아래에서 `domyeon` 은 `python3 <스킬 폴더>/scripts/domyeon.py` 를 줄여 쓴 것

| 명령 | 내용 |
|---|---|
| `domyeon doctor` | 실행 환경, 스킬 파일, 설정, 렌더 도구 점검 |
| `domyeon render <원본>` | 원본(`.mmd`, `.drawio`) 옆에 SVG 와 2배 해상도 PNG 를 만들고 `figure.json` 갱신 |
| `domyeon convert <원본.mmd>` | mermaid `flowchart` 원본 옆에 요소 식별자가 같은 draw.io 원본(`.drawio`)을 만듦. 손으로 배치를 고치려 할 때 사용 |
| `domyeon diff <이전> <이후>` | 두 그림의 요소·묶음·관계와 `figure.json` 기록의 차이 출력. 경로는 묶음 폴더, `figure.json`, 원본 파일 중 하나 |
| `domyeon text <경로>` | draw.io 원본의 요소·묶음·관계를 mermaid 글자로 출력. 파일은 만들지 않음 |
| `domyeon record <경로>` | `evidence` 의 근거 파일마다 지금의 해시를 `figure.json` 에 기록. 경로는 묶음 폴더, `figure.json`, 원본 파일 중 하나 |
| `domyeon check <경로>` | 그림 묶음의 형식·내용 검사. 경로는 묶음 폴더, `figure.json`, 원본 파일 중 하나 (오류가 있으면 종료 코드 1) |
| `domyeon check <폴더>` | 묶음들이 든 폴더를 주면 묶음마다 검사하고 같은 대상(`subject`)의 그림끼리 식별자와 이름을 대조 |

- `render` 는 원본 형식이 틀렸거나 렌더 도구가 실패하면 아무것도 쓰지 않고 종료 코드 1
- `render` 는 mermaid `flowchart`·`erDiagram` 원본에 기본 스타일(글꼴, 도형별 색, 간격, 선 경로)을 입힘. 원본 파일은 바꾸지 않음
  - 원본에 `classDef`·`class`·`style`·`linkStyle` 이나 테마 설정이 있으면 입히지 않고 적힌 모양대로 렌더
  - `drawio` 로 렌더할 때는 도형 크기와 선 경로까지 다시 정하고, `mmdc` 로 렌더할 때는 색과 글꼴만 바꿈. `mmdc` 에서는 시작·끝, 판단, 저장소의 색이 구분되지 않고 모양으로만 구분됨
  - 확인 환경: macOS 와 Ubuntu 24.04(arm64) 의 draw.io 데스크톱, macOS 의 mermaid-cli 12.2.0
  - 입히지 못한 원본은 렌더 도구의 모양 그대로 두고 `figure.json` 과 `check` 에 표시. draw.io 원본은 바꾸지 않음
- `render` 는 `figure.json` 의 렌더 항목만 바꾸고 나머지 값은 유지. 원본이 바뀌면 육안 확인 기록을 지움
- `check` 의 경고(`[warn]`)는 종료 코드에 영향 없음
- `convert` 는 `drawio` 명령이 필요. 변환 결과의 요소·묶음·관계가 원본과 다르면 아무것도 쓰지 않고 종료 코드 1
  - 같은 이름의 `.drawio` 가 이미 있으면 덮어쓰지 않음. `erDiagram` 등 다른 선언은 대상이 아님
  - 묶음이 있으면 `figure.json` 의 원본을 새 파일로 바꾸고 렌더 기록을 지움. 이어서 `render` 실행
  - 원래 `.mmd` 는 지우지 않음. 두 원본을 함께 고치지 않도록 직접 정리
- `diff` 는 내용만 비교. 배치, 색, 선의 경로는 보지 않음. mermaid 와 draw.io 원본끼리도 비교 가능
  - 차이가 있어도 종료 코드 0. 읽을 수 없거나 비교 대상이 아니면 종료 코드 1
  - 이름은 같고 식별자만 바뀐 요소는 삭제·추가가 아니라 식별자 변경으로 표시
  - 비교 대상은 `check` 의 내용 검사와 같음(`flowchart`, `erDiagram`, draw.io 첫 페이지). ERD 는 ERD 끼리만 비교
  - 비밀 형태 문자열은 가려서 출력

- `record` 는 그림을 근거와 대조한 뒤 실행. 해시만 기록하고 파일 내용은 남기지 않음
  - 근거 경로에 파일이 없거나 프로젝트 밖이면 아무것도 쓰지 않고 종료 코드 1. 폴더와 비밀값 파일로 보이는 이름은 건너뛰고 `참고:` 로 표시
  - 줄 번호가 있는 근거도 파일 전체를 해시. `evidence` 에서 빠진 경로의 기록은 지움
  - 묶음 하나씩만 기록. 묶음들이 든 폴더는 받지 않음

근거가 바뀐 그림 찾기

```bash
python3 <스킬 폴더>/scripts/domyeon.py record figures/login   # 그림을 근거와 대조한 뒤 한 번
python3 <스킬 폴더>/scripts/domyeon.py check figures          # 나중에: 근거가 바뀐 묶음에 경고
```

```
[warn] 근거: 다시 확인할 근거: src/auth/login.py (기록한 뒤 바뀜) → 그림과 대조한 뒤 domyeon record
```

커밋된 그림과 지금 그림의 비교

```bash
git show HEAD:figures/login/login.mmd > /tmp/login-before.mmd
python3 <스킬 폴더>/scripts/domyeon.py diff /tmp/login-before.mmd figures/login
```

## 첫 그림

```bash
mkdir -p figures/login
cat > figures/login/login.mmd <<'MMD'
---
title: 로그인 흐름
---
flowchart TD
  start([시작]) --> input[입력]
  input --> verify{입력이 맞는가}
  verify -->|맞음| done([완료])
  verify -->|틀림| input
MMD
python3 <스킬 폴더>/scripts/domyeon.py render figures/login/login.mmd   # login.svg, login.png, figure.json 생성
python3 <스킬 폴더>/scripts/domyeon.py check figures/login              # 묶음 검사
```

- 그림 하나는 폴더 하나. 원본, SVG, PNG, `figure.json` 을 같은 폴더에 둠
- `render` 직후의 `figure.json` 은 `kind`, `title`, `alt`, `elements` 가 비어 있어 `check` 가 오류로 보고. 값을 채운 뒤 통과
- 렌더 도구가 없으면 원본과 `figure.json` 만 남기고 "렌더 안 함" 으로 기록 (종료 코드 0)
- 완성된 묶음의 예시는 [`examples/`](../../examples/): 여섯 종류 각각 한 건 이상. `examples/domyeon/` 은 같은 대상을 세 수준으로 그린 것. `examples/order-data/`, `examples/sample-network/` 는 근거 기록이 있는 묶음

## 설정

`domyeon.toml` (프로젝트 루트, 선택). 없으면 기본값 사용. `check` 는 묶음 폴더에서 위로 올라가며 이 파일을 찾음

```toml
[figures]
dir = "figures"
max_elements = 15
body_width_px = 720
min_font_px = 9
max_lanes = 6
```

| 항목 | 기본값 | 내용 |
|---|---|---|
| `[figures] dir` | `"figures"` | 그림 묶음 위치. 문서 옆의 상대 경로 |
| `[figures] max_elements` | `15` | 그림 하나의 요소 수 상한 |
| `[figures] body_width_px` | `720` | 본문 폭 기준 (px) |
| `[figures] min_font_px` | `9` | 그림을 본문 폭으로 줄였을 때의 최소 글자 크기 (px) |
| `[figures] max_lanes` | `6` | 스윔레인의 레인 수 상한 |

## 검사 항목

`domyeon check` 의 출력은 `[ok|warn|error] 항목: 내용` 형식

| 항목 | 내용 |
|---|---|
| `묶음` | `figure.json` 의 필드와 타입, `kind`·`title`·`alt` |
| `원본` | mermaid 선언, draw.io XML 형식 |
| `내용` | 요소 수 상한, 원본과 `elements` 의 식별자 대조, 그림 안의 제목, 근거 경로, 종류별 규칙 |
| `배치` | draw.io 원본만. 겹친 도형, 묶음 밖으로 나간 요소, 도형·글자·묶음 테두리와 겹치는 선, 교차하는 선은 경고. 없는 셀을 가리키는 참조, 중복 식별자, 크기나 위치가 없는 셀은 오류 |
| `근거` | `evidence` 가 경로이면 파일과 줄 번호(`경로:줄`, `경로:시작-끝`)가 있는지 확인 (경고). `record` 로 남긴 기록이 있으면 그 뒤에 바뀌거나 없어진 근거, 기록에 없는 근거를 표시 (경고). 내용이 그림을 뒷받침하는지는 판정하지 않음 |
| `보안` | 비밀 형태 문자열(오류, 값은 출력하지 않음), 주소 형태 문자열(경고) |
| `렌더` | 렌더 결과 파일, 렌더 후 원본 변경, 육안 확인 여부 |
| `글자` | SVG 를 본문 폭으로 줄였을 때의 글자 크기 |
| `뷰` | 같은 대상을 그린 묶음 사이의 식별자와 이름 (폴더를 검사할 때) |

`배치` 와 `근거` 의 범위

- 선은 렌더한 SVG 에 그려진 실제 경로로 판정. 렌더하지 않았거나 렌더 뒤 원본이 바뀌었으면 판정하지 않은 선의 수를 경고로 표시
- 회전한 도형과 읽을 수 없는 경로는 판정하지 않고 그 수나 식별자를 표시
- 범례는 도형 하나로 취급. mermaid 원본은 배치를 렌더 도구가 정하므로 대상이 아님
- 근거 경로는 프로젝트 루트(`domyeon.toml` 또는 `.git` 이 있는 폴더) 기준. 비밀값 파일로 보이는 이름은 열지 않음
- 근거 기록(`evidence_sha256`)이 없는 묶음은 바뀐 근거를 대조하지 않고 경고도 내지 않음
- 근거가 바뀌었다는 경고는 다시 볼 그림을 가려낼 뿐, 그림이 틀렸다는 판정이 아님. 옮겨진 파일은 없어진 것으로 표시
- 통과해도 육안 확인을 대신하지 않음

종류별 규칙

| 종류 | 오류 | 경고 |
|---|---|---|
| `flowchart` | 판단의 분기 2개 미만, 조건 없는 분기, 시작·끝 없음, 시작에서 닿지 않거나 끝에 닿지 않는 요소, 단방향이 아닌 선 | |
| `swimlane` | 레인 2개 미만, 레인 수 상한 초과, 레인 밖의 요소, 전달물 표기 없는 레인 간 화살표, `flowchart` 의 오류 전부 | |
| `erd` | 기본 키 표시 없는 엔티티, `flowchart` 선언으로 그린 ERD | 열이 없는 엔티티, 이름 없는 관계, 외래 키 표시 없는 '다' 쪽 엔티티, 관계가 없는 엔티티 |
| `software-architecture` | `level` 없음, 단방향이 아닌 선 | 표기 없는 화살표, 서로 의존하는 쌍, 범례 없음 |
| `system-architecture` | `level` 없음, 경계 묶음 없음(맥락 수준 제외), 표기 없는 화살표, 단방향이 아닌 선 | 범례 없음 |
| `network-architecture` | `level` 없음, 구간 묶음 없음, 표기 없는 화살표, 단방향이 아닌 선 | 구간 밖의 요소, 범례 없음 |

- 내용 검사는 mermaid `flowchart`·`erDiagram` 선언과 draw.io 원본이 대상. 다른 mermaid 선언은 경고로 알리고 건너뜀
- ERD 는 `erDiagram` 선언으로 작성. draw.io 원본의 ERD 는 종류별 규칙을 판정하지 않음
- 제목은 mermaid 머리말의 `title:` 또는 draw.io 의 `id="title"` 셀, 범례는 식별자가 `legend` 인 묶음. 둘 다 요소로 세지 않음
- 표기 규칙의 전체는 스킬의 참조 문서 (`skills/fig-diagram/references/`)

## 렌더 도구 (선택)

| 도구 | 대상 |
|---|---|
| `mmdc` (mermaid-cli) | mermaid 원본 |
| `drawio` (draw.io 데스크톱의 명령) | draw.io 원본, `mmdc` 가 없을 때의 mermaid 원본 |

- 없어도 점검은 실패하지 않음. `doctor` 가 경고로 표시
- `drawio` 로 mermaid 를 렌더하면 문법이 틀린 원본도 오류 없이 그림이 나옴. 이 경우 `figure.json` 과 `check` 에 경고로 기록
- `check` 의 mermaid 검사는 다이어그램 선언까지만 확인. 문법 오류는 `mmdc` 렌더에서 드러남
  - 확인: mermaid-cli 12.2.0 으로 문법이 틀린 원본을 렌더하면 종료 코드 1 과 오류 줄 번호가 나오고 묶음에 아무것도 쓰지 않음
- 렌더는 로컬 도구만 사용하고 실행 시간이 120초를 넘으면 실패로 처리
- 화면이 없는 Linux 에서는 `drawio` 에 가상 화면이 필요. `render` 가 `xvfb-run -a` 로 감싸 실행하고 root 이면 `--no-sandbox` 를 붙임
  - `xvfb-run` 이 없으면 `render` 는 아무것도 쓰지 않고 종료 코드 1, `doctor` 는 경고로 표시
  - 확인 환경: Ubuntu 24.04 컨테이너(arm64, amd64 에뮬레이션), draw.io 데스크톱 32.8.8, 패키지 `xvfb`·`libasound2t64` 설치. 일반 사용자와 root 양쪽에서 PNG·SVG 내보내기 성공
  - 한글이 네모로 나오면 한글 글꼴 설치 (확인 환경은 `fonts-noto-cjk`)

## 그림 묶음 형식

- `figure.json` 이 다른 도구와의 접점. 필드와 규칙은 [`figure-format.md`](figure-format.md)

## 개발

```bash
python -m pip install pytest ruff
python -m pytest -q
python -m ruff check skills/fig-diagram tests/fig_diagram evals
python -m ruff format --check skills/fig-diagram tests/fig_diagram evals
```

## 라이선스

MIT
