# Changelog

## 0.10.1

- 기본 스타일의 선 경로 수정: 짧은 토막으로 어긋나 보이는 선, 서로 다른 선의 모서리가 맞닿는 배치를 피함

## 0.10.0

- `render` 가 mermaid `flowchart`·`erDiagram` 원본에 기본 스타일을 입힘: 한글 글꼴, 도형별 색, 글자에 맞춘 크기, 상자와 글자를 피해 가는 직각선, 그림 아래의 범례. 원본 파일은 바꾸지 않음
- 원본에 색이나 테마(`classDef`, `class`, `style`, `linkStyle`, `config:`)를 직접 적으면 기본 스타일을 입히지 않음
- `convert` 의 결과에도 같은 스타일 적용
- PNG 가장자리에 여백 추가 (`drawio` 렌더)
- 예시 그림을 새 스타일로 다시 렌더
- `publish`: 서버 인증서를 확인하지 못한 실패를 연결 실패와 구분해 표시

## 0.9.0

- `domyeon` 저장소를 통합. `fig-diagram` 스킬이 `drafthouse` 플러그인에 포함됨. `domyeon` 플러그인을 쓰던 환경은 제거 후 `drafthouse` 설치
- 명령(`domyeon.py`), 설정(`domyeon.toml`), `figure.json` 형식은 그대로

아래 0.8.0 이하는 통합 전 `domyeon` 의 기록

## 0.8.0

- `record` 명령 추가: `evidence` 의 근거 파일마다 지금의 SHA-256 을 `figure.json` 에 기록
- `check` 의 `근거` 항목 확장: 기록한 뒤 바뀌거나 없어진 근거, 기록에 없는 근거를 경고로 표시. 기록이 없는 묶음의 결과는 이전과 같음
- `figure.json` 에 선택 필드 `evidence_sha256` 추가 (형식 버전 1 유지). 값이 해시 형태가 아니면 `check` 가 오류로 보고
- 스킬 절차에 근거 시점 기록과 다시 확인하는 때 추가
- 예시 묶음 `order-data`, `sample-network` 에 근거 기록 추가

## 0.7.0

- `diff` 명령 추가: 두 그림의 요소·묶음·관계와 `figure.json` 기록의 차이 출력
- `text` 명령 추가: draw.io 원본을 mermaid 글자로 출력
- `check` 에 `배치` 항목 추가: draw.io 원본의 겹친 도형, 묶음 밖 요소, 도형·글자·묶음 테두리와 겹치는 선, 교차하는 선, 없는 셀을 가리키는 참조
- `check` 에 `근거` 항목 추가: `evidence` 의 경로와 줄 번호가 실제로 있는지 확인

## 0.6.0

- `convert` 명령 추가: mermaid `flowchart` 원본을 요소 식별자가 같은 draw.io 원본으로 변환
- draw.io 원본에서 모서리가 완전히 둥근 사각형(`rounded=1;arcSize=50`)을 시작·끝 도형으로 인식
- 스킬 설명에 쓰지 않는 경우(데이터 차트, 표, 이미지, 문서 작성, 개념 설명) 추가
- 스킬 호출 여부 평가 추가: `evals/` 의 케이스 15개와 기준선. 실행 방법은 `evals/README.md`

## 0.5.0

- 설치 방식 변경: 표준 스킬 구조(`.claude-plugin/`, `skills/fig-diagram/`)만 사용. 플러그인으로 설치하거나 스킬 폴더를 복사
- 명령 위치 변경: `python3 <스킬 폴더>/scripts/domyeon.py doctor|render|check`
- 제거: `setup`, `uninstall` 명령, `domyeon.lock`, 호스트 탐지, Python 패키지 배포
- `domyeon.toml` 은 선택. 없으면 기본값 사용
- `doctor` 는 실행 환경, 스킬 파일, 설정, 렌더 도구를 점검
- 화면이 없는 Linux 에서 `render` 가 `drawio` 를 `xvfb-run` 으로 실행 (root 이면 `--no-sandbox` 추가)
- Python 3.10 지원
- 렌더 실패 메시지에 렌더 도구의 `Error:` 줄을 우선 표시

## 0.4.0

- 스윔레인, ERD, 네트워크 아키텍처의 참조 문서와 `check` 점검 규칙 추가. 여섯 종류 모두 종류별 규칙 적용
- mermaid `erDiagram` 선언의 내용 검사 추가 (엔티티, 열, 키, 관계의 수)
- 스킬 본문에 "질문 → 종류" 선택표 추가
- 네트워크 그림용 draw.io 내장 도형 최소 세트를 참조 문서에 추가 (파일은 싣지 않음)
- 설정 `max_lanes` 추가
- 예시 묶음 추가: 스윔레인, ERD, 네트워크 아키텍처, 소프트웨어 아키텍처
- 바뀐 동작: `swimlane`, `erd`, `network-architecture` 묶음에 종류별 규칙이 적용되어 이전에 통과하던 묶음이 오류가 될 수 있음

## 0.3.0

- `fig-diagram` 스킬 본문과 참조 문서 추가: 뷰 결정, 공통 표기, mermaid·draw.io 작성법, 묶음과 검증, 플로우차트·소프트웨어 아키텍처·시스템 아키텍처
- `check` 에 내용 검사 추가: 요소 수 상한, 원본과 `elements` 의 식별자 대조, 그림 안의 제목, 종류별 규칙, 비밀·주소 형태 문자열, 본문 폭에서의 글자 크기
- `check` 에 묶음들이 든 폴더를 주면 같은 대상의 그림끼리 식별자와 이름을 대조
- `figure.json` 에 선택 필드 `level`, `subject` 와 요소의 `type`, `responsibility` 추가 (형식 버전 1 유지)
- 설정 `min_font_px` 추가
- 예시 묶음 `examples/` 추가
- 바뀐 동작: `elements` 가 비었거나 원본과 다르면 `check` 가 오류로 보고

## 0.2.0

- `render` 명령 추가: 원본(`.mmd`, `.drawio`)에서 SVG·PNG 를 만들고 `figure.json` 갱신. 렌더 도구가 없으면 "렌더 안 함" 으로 기록
- `check` 명령 추가: 그림 묶음과 원본의 형식 검사
- 그림 묶음 형식 `figure.json` 형식 버전 1 (`docs/fig-diagram/figure-format.md`)
- `doctor` 가 원본 형식별 렌더 가능 여부를 표시

## 0.1.0

- `setup`, `doctor`, `uninstall` 명령 추가
- `fig-diagram` 스킬 설치 (Claude Code, Codex, Gemini CLI, Copilot CLI)
