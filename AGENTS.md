# drafthouse — Agent Guide

이 저장소 자체를 개발할 때 모든 CLI 호스트가 읽는 공통 규칙. 사용자 프로젝트에 설치되는 지침은 `skills/` 안에 있고 이 파일과 별개.

## 범위

- 보고서, 게시물, SOP, 설명서, 기획서를 작성하고 점검하는 스킬(`doc-write`)과 게시 스킬(`doc-publish`)
- 넣지 않는 것: 다이어그램의 생성과 렌더(domyeon 담당), 개발 검증·gate·보안 검사(gatejigi 담당), 투자 수치 계산과 데이터 수집, MCP 서버
- 스킬과 코드에 특정 도메인(개발, 투자)의 용어나 문서 유형을 박지 않음
- 읽는 순서: 이 파일 → `docs/INDEX.md`(문서 색인과 결정 기록) → 필요한 문서 본문. 대상 파일이 정해진 1~2개 수정이면 그 파일만 읽음
- 설계: `docs/design/00-overview.md`. "(사용자 결정)" 표기는 바꾸기 전에 확인, "(제안)" 표기는 검수 전

## 테스트

```bash
python -m pip install pytest
python -m pytest -q
python skills/doc-write/scripts/drafthouse.py doctor
```

- Python 3.10 과 3.13 에서 통과해야 함 (CI 기준)
- 표준 라이브러리만 사용. 런타임 의존성을 추가하지 않음
- 코드 변경은 테스트를 먼저 작성
- 실제 Confluence·Notion 게시는 사용자 계정과 대상 페이지가 필요. 테스트는 가짜 서버로만 수행하고 실제 게시를 검증했다고 적지 않음

## 작업 방식

- 표준 스킬 구조(`skills/<이름>/`, `.claude-plugin/`)만 사용. 자체 설치 명령과 잠금 파일을 두지 않음
- 플러그인 버전은 `.claude-plugin/plugin.json` 에서 올림
- 커밋, push 는 사용자가 요청할 때만
- 사용법이 바뀌면 `README.md` 갱신. README 에는 현재 사용법만 기록
- 문서는 개조식으로 작성하고 항목은 명사형으로 끝냄. 코드·명령·인용문은 예외
- 공개 저장소. 근무처를 식별할 수 있는 이름·주소·메일, 비밀값을 추적 파일과 커밋 메시지에 쓰지 않음
- 다른 프로젝트의 자료를 옮길 때 라이선스 확인. 라이선스가 없는 자료는 복사하지 않음 (설계 11절)

## 저장소 지도

| 경로 | 내용 |
|---|---|
| `skills/doc-write/SKILL.md` | 문서 작성 절차 |
| `skills/doc-write/references/` | 문서 유형별 규칙. 쓰려는 유형 하나만 읽음 |
| `skills/doc-write/assets/templates/` | 유형별 템플릿 |
| `skills/doc-write/scripts/` | `drafthouse.py` 명령(`doctor`, `check`, `list`, `figure`)과 라이브러리 |
| `skills/doc-publish/` | 게시 스킬과 스크립트 |
| `.claude-plugin/` | 플러그인 선언과 마켓플레이스 목록 |
| `docs/design/` | 설계 문서 |
| `docs/research/` | 비슷한 프로젝트 검토 |
| `docs/plans/` | 단계별 계획 |
| `tests/` | 테스트 |
