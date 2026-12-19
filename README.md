# drafthouse

보고서, 게시물, SOP, 설명서, 기획서를 근거와 함께 작성하고 점검하는 스킬(`doc-write`).

## 설치

- Claude Code: `/plugin marketplace add mskyun721/drafthouse` 후 `/plugin install drafthouse@drafthouse`
- 직접 복사: `skills/doc-write/` 폴더를 호스트의 스킬 폴더(`.claude/skills/` 등)에 복사

## 문서 유형

| 유형 | 용도 |
|---|---|
| `report` | 조사·분석 결과, 현황, 검토 |
| `post` | 블로그 글, 공지, 기술 소개 |
| `sop` | 정해진 순서로 수행하는 표준 절차 |
| `manual` | 사용법, 설정, 문제 해결 |
| `brief` | 무엇을, 왜, 범위, 성공 기준 |

- 템플릿은 `skills/doc-write/assets/templates/`, 유형별 작성 규칙은 `skills/doc-write/references/`
- 프로젝트의 `templates/` 폴더에 둔 템플릿은 프로젝트 고유 유형으로 등록됨

## 명령

프로젝트 루트에서 실행. Python 3.10 이상, 추가 설치 없음

```
python3 <스킬 폴더>/scripts/drafthouse.py check [경로...]   # 형식, 필수 절, 빈 절, 남은 자리 표시, 링크·그림 참조, 각주, 그림 묶음 대조, 비밀 형태 문자열
python3 <스킬 폴더>/scripts/drafthouse.py list [경로...]    # 유형, 상태, 날짜, 제목, 경로
python3 <스킬 폴더>/scripts/drafthouse.py figure <묶음>     # 그림 묶음의 대체 텍스트·캡션으로 삽입 문구 출력
python3 <스킬 폴더>/scripts/drafthouse.py doctor            # 설치 상태
```

- 경로를 주지 않으면 `docs/` 아래 문서가 대상
- 문서 위치, 템플릿 폴더, 경로별 유형 규칙은 프로젝트 루트의 `drafthouse.toml` 로 지정 (선택)
- 그림 옆에 그림 묶음(`figure.json`)이 있으면 `check` 가 렌더·육안 확인 여부, 대체 텍스트, 캡션, 구성요소 표의 식별자를 대조. 묶음이 없어도 동작
- 검사 기준과 설정 형식: `skills/doc-write/references/commands.md`

## 라이선스

MIT
