# 그림 묶음 형식 (`figure.json`, 형식 버전 1)

- 그림 하나는 폴더 하나. 폴더 안에 원본, SVG, PNG, `figure.json` 을 둠
- `figure.json` 은 UTF-8 JSON 객체. 다른 도구는 이 파일만 읽으면 그림을 쓸 수 있음

## 예시

```json
{
  "format_version": 1,
  "kind": "flowchart",
  "title": "로그인 흐름",
  "alt": "입력을 확인해 성공하면 완료, 실패하면 입력으로 돌아가는 흐름",
  "caption": "그림 1. 로그인 흐름",
  "source": "login.mmd",
  "elements": [
    {"id": "input", "name": "입력"},
    {"id": "verify", "name": "확인"}
  ],
  "evidence": ["src/auth/login.py"],
  "evidence_sha256": {
    "src/auth/login.py": "<근거 파일의 SHA-256>"
  },
  "assumptions": [],
  "render": {
    "rendered": true,
    "tool": "mmdc",
    "note": "",
    "source_sha256": "<원본 파일의 SHA-256>",
    "svg": "login.svg",
    "png": "login.png"
  },
  "visual_check": false
}
```

## 필드

| 필드 | 타입 | 내용 |
|---|---|---|
| `format_version` | 정수 | 형식 버전. 현재 `1` |
| `kind` | 문자열 | `flowchart`, `swimlane`, `erd`, `software-architecture`, `system-architecture`, `network-architecture` 중 하나 |
| `level` | 문자열 (선택) | 아키텍처 계열의 수준. `context`, `container`, `component`, `deployment` 중 하나 |
| `subject` | 문자열 (선택) | 그린 대상의 짧은 이름. 같은 대상을 그린 묶음은 같은 값 |
| `title` | 문자열 | 그림 제목 |
| `alt` | 문자열 | 대체 텍스트 |
| `caption` | 문자열 | 캡션. 비워도 됨 |
| `source` | 문자열 | 원본 파일 이름 (`.mmd` 또는 `.drawio`). 묶음 폴더 안의 파일 이름만 허용, 경로 불가 |
| `elements` | 객체 목록 | 요소. 각 항목에 `id`(필수, 묶음 안에서 유일), `name`(선택, 문자열), `type`·`responsibility`(선택, 문자열) |
| `evidence` | 문자열 목록 | 근거 경로 |
| `evidence_sha256` | 객체 (선택) | 근거 파일을 그림과 마지막으로 대조한 시점의 해시. 키는 `evidence` 에서 줄 번호를 뗀 프로젝트 루트 기준 경로, 값은 그 파일의 SHA-256 (소문자 16진수 64자) |
| `assumptions` | 문자열 목록 | 근거 없이 추정한 내용 |
| `render.rendered` | 참·거짓 | 렌더 여부 |
| `render.tool` | 문자열 | 렌더에 쓴 도구. 렌더하지 않았으면 빈 문자열 |
| `render.note` | 문자열 | 렌더하지 않은 이유나 렌더 결과의 한계 |
| `render.source_sha256` | 문자열 | 렌더한 시점의 원본 해시 |
| `render.svg`, `render.png` | 문자열 또는 `null` | 렌더 결과 파일 이름. 없으면 `null` |
| `visual_check` | 참·거짓 | 렌더한 그림을 직접 확인했는지 여부 |

## 규칙

- 누가 쓰는가: `render.*` 는 `domyeon render`, `evidence_sha256` 은 `domyeon record` 가 기록. 나머지는 그림을 만든 쪽(에이전트나 사람)이 기록
- `evidence_sha256` 에는 해시만 기록하고 파일 내용은 넣지 않음. 폴더와 비밀값 파일로 보이는 이름은 기록하지 않음
- `evidence_sha256` 이 있으면 `domyeon check` 가 지금 파일과 대조해 다른 것을 경고로 보고. 없으면 대조하지 않음
- `domyeon render` 는 `figure.json` 이 없으면 빈 값으로 새로 만들고, 있으면 `render.*` 만 갱신
- 원본이 바뀐 뒤 렌더하면 `visual_check` 는 `false` 로 되돌아감
- `render.rendered` 가 `false` 인데 `visual_check` 가 `true` 이면 오류
- `kind`, `title`, `alt` 가 비어 있으면 `domyeon check` 가 오류로 보고
- `elements` 의 `id` 는 원본의 요소 식별자와 같음. 원본의 모든 요소가 `elements` 에 있어야 하고 묶음(경계)의 식별자는 넣어도 되고 빼도 됨
- 원본의 제목(`title`)과 범례(`legend`)는 `elements` 에 넣지 않음
- ERD(`erDiagram` 원본)의 요소는 엔티티이고 `id` 는 엔티티 이름. 열은 `elements` 에 넣지 않음
- 같은 `subject` 를 가진 묶음들은 같은 요소에 같은 `id` 와 `name` 을 사용
- `software-architecture`, `system-architecture`, `network-architecture` 는 `level` 이 없으면 `domyeon check` 가 오류로 보고
- 위 표에 없는 키는 허용하고 `domyeon render` 가 지우지 않음. `elements` 항목의 추가 키도 같음

## 버전

- 필드를 추가하는 변경은 형식 버전을 올리지 않음. 읽는 쪽은 모르는 키를 무시
- 기존 필드의 뜻이나 타입을 바꾸면 형식 버전을 올림
- 읽는 쪽은 자기가 아는 버전보다 큰 `format_version` 을 거부. `domyeon` 은 이전 형식 버전 읽기를 유지
