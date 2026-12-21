---
name: doc-publish
description: 저장소의 markdown 문서를 Confluence 나 Notion 페이지로 게시하고, Confluence 페이지를 markdown 으로 받아 온다. "이 문서 Confluence 에 올려 줘", "Notion 에 게시해 줘", "게시된 페이지 갱신해 줘", "이 Confluence 페이지 내용 가져와 줘" 같은 요청에 사용한다. 계획을 먼저 보여 주고 사용자가 확인한 뒤에만 실제로 게시한다. 문서를 쓰거나 고치는 일, 다이어그램을 그리는 일, Jira 나 블로그 게시에는 사용하지 않는다.
license: MIT
compatibility: Python 3.10 이상. Confluence Cloud 또는 Notion 의 API 토큰과 네트워크 접근 필요
---

# doc-publish

저장소의 markdown 문서를 Confluence 와 Notion 에 옮기는 절차. 원본은 항상 저장소의 문서이고 게시 페이지는 결과물

## 절차

1. 대상 확인: 게시할 문서(파일 또는 폴더)와 대상(`confluence`, `notion`). 대상의 안내 `references/<대상>.md` 하나만 읽음
2. 설정 확인: 프로젝트의 `.drafthouse/local.toml` 과 환경 변수. 없으면 `references/commands.md` 의 형식을 보여 주고 사용자가 작성하게 함. 토큰 값을 묻거나 파일에 쓰지 않음
3. 계획 출력: `python3 <스킬 폴더>/scripts/publish.py publish <경로> --to <대상> --dry-run`
4. 계획을 사용자에게 그대로 보여 주고 확인을 받음. 문서별 신규·갱신, 첨부, "확인 항목" 을 빠짐없이 전달
5. 사용자가 확인한 뒤에만 같은 명령에 `--dry-run` 대신 `--plan <식별값>` 을 주어 실행
6. 출력된 페이지 주소를 보고

## 지킬 것

- 사용자 확인 없이 `--plan` 실행을 하지 않음. 이전 대화의 확인을 다시 쓰지 않음
- "중단:" 으로 끝난 실행은 원인을 그대로 보고. 덮어쓰기나 우회 방법을 스스로 시도하지 않음
- "게시 이후 페이지가 바뀌어" 중단되면 `fetch` 로 페이지 내용을 받아 문서와의 차이를 사용자에게 보여 주고, 문서에 옮길지는 사용자가 정함
- `--overwrite-changed` 는 사용자가 페이지의 변경을 버려도 된다고 명시한 경우에만 사용. 스스로 붙이지 않음
- "확인 항목"(내부 주소, 메일 주소)이 있으면 게시 범위에 맞는지 사용자에게 물음
- 토큰과 `.drafthouse/local.toml` 의 내용을 출력하거나 문서에 옮기지 않음
- 게시 전에 문서 점검이 필요하면 `doc-write` 스킬의 `check` 를 사용. 이 스킬은 문서 내용을 고치지 않음

## 동작 요약

- 문서 하나가 페이지 하나. 폴더를 주면 그 폴더의 `README.md` 또는 `index.md` 가 상위 페이지가 되고 나머지 문서가 그 아래 자식 페이지
- 페이지 제목은 front-matter 의 `title`, 없으면 첫 제목, 없으면 파일 이름
- 게시한 페이지에는 소유 표식을 남김. 같은 제목의 표식 없는 페이지는 건드리지 않고 중단
- 문서가 참조한 그림 파일을 함께 올림
- 비밀 형태 문자열이 있는 문서는 게시하지 않음

## 명령

- `publish`: 계획 출력(`--dry-run`) 또는 게시(`--plan`)
- `fetch`: Confluence 페이지를 markdown 으로 받아 옴. 읽기 전용
- 사용법, 설정 형식, 중단 사유: `references/commands.md`
