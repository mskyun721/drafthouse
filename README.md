# drafthouse

문서를 쓰고 점검하고 게시하며 그림을 그리는 스킬 세 개. 서로 없어도 각각 단독으로 동작

- `doc-write`: 보고서, 게시물, SOP, 설명서, 기획서를 근거와 함께 작성하고 점검
- `doc-publish` (선택): 저장소의 문서를 Confluence 와 Notion 에 게시. 쓰지 않으면 설치하지 않아도 됨
- `fig-diagram`: 플로우차트, 스윔레인, ERD, 소프트웨어·시스템·네트워크 아키텍처를 그리고 점검

## 설치

- Claude Code: `/plugin marketplace add mskyun721/drafthouse` 후 `/plugin install drafthouse@drafthouse`
- 직접 복사: `skills/doc-write/` 폴더를 호스트의 스킬 폴더(`.claude/skills/` 등)에 복사. 필요에 따라 `skills/doc-publish/`, `skills/fig-diagram/` 도 복사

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

## 다이어그램

```
python3 <스킬 폴더>/scripts/domyeon.py render <원본>   # .mmd, .drawio 옆에 SVG·PNG 를 만들고 figure.json 갱신
python3 <스킬 폴더>/scripts/domyeon.py check <경로>    # 그림 묶음의 형식·내용·배치·근거 검사
```

- 나머지 명령(`convert`, `diff`, `text`, `record`, `doctor`), 설정 `domyeon.toml`, 렌더 도구: [`docs/fig-diagram/README.md`](docs/fig-diagram/README.md)
- 그림 묶음 형식: [`docs/fig-diagram/figure-format.md`](docs/fig-diagram/figure-format.md). 예시: [`examples/`](examples/)
- 그림 내용을 외부 렌더 서비스로 보내지 않음

## 게시

프로젝트 루트에서 실행. 게시 위치는 `.drafthouse/local.toml`, 인증은 환경 변수로 지정

```
python3 <스킬 폴더>/scripts/publish.py publish <파일 또는 폴더> --to <confluence|notion> --dry-run   # 계획과 식별값 출력, 쓰지 않음
python3 <스킬 폴더>/scripts/publish.py publish <파일 또는 폴더> --to <confluence|notion> --plan <식별값>
python3 <스킬 폴더>/scripts/publish.py fetch <Confluence 페이지 주소>   # markdown 으로 받아 옴, 읽기 전용
```

- 계획을 본 뒤 식별값을 주어야 게시됨. 계획 뒤에 문서나 대상 페이지가 바뀌면 중단
- 게시한 페이지에 소유 표식을 남기고, 같은 제목의 표식 없는 페이지와 게시 이후 누군가 고친 페이지는 덮어쓰지 않고 중단
- 문서가 참조한 그림 파일을 함께 올림. 비밀 형태 문자열이 있는 문서는 게시하지 않음
- 설정 형식과 중단 사유: `skills/doc-publish/references/commands.md`
- 실제 환경 확인 범위: Notion 새 페이지 게시(표, mermaid 코드 블록 포함). Notion 갱신과 그림 올리기, Confluence 는 가짜 서버 테스트로만 확인

## 라이선스

MIT
