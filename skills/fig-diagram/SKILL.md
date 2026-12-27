---
name: fig-diagram
description: Use when the user asks to draw or revise a diagram such as a flowchart, swimlane diagram, ERD, or a software, system or network architecture diagram in this project. Do not use it for data charts (bar, line, pie), tables, images or logos, writing or publishing documents, or explaining what a diagram type is.
license: MIT
---

# fig-diagram

- 그리는 방법보다 무엇을 어느 수준으로 보여 줄지 먼저 정하는 절차
- 프로젝트의 `AGENTS.md`·`CLAUDE.md` 가 정한 산출물 위치와 금지 사항이 이 스킬보다 우선
- 그림 묶음 위치, 요소 수 상한, 본문 폭 기준은 프로젝트 루트의 `domyeon.toml` 에서 확인. 파일이 없으면 기본값(`figures/`, 15개, 720px)
- 명령은 프로젝트 루트에서 실행. 이 스킬의 문서에서 `domyeon` 은 `python3 <스킬 폴더>/scripts/domyeon.py` 를 줄여 쓴 것

## 절차

1. 질문 정하기: 이 그림이 답할 질문 하나와 독자를 한 줄로 적음. 질문이 둘이면 그림도 둘 → `references/views.md`
2. 종류와 수준 고르기: 질문에서 종류 하나를 고르고, 아키텍처 계열이면 수준도 하나 고름. 종류별 문서는 고른 것 하나만 읽음

| 그림이 답할 질문 | 종류 (`kind`) | 문서 |
|---|---|---|
| 무엇이 어떤 순서와 조건으로 진행되는가 | `flowchart` | `references/kinds/flowchart.md` |
| 누가 무엇을 하고 일이 누구에게 넘어가는가 | `swimlane` | `references/kinds/swimlane.md` |
| 어떤 데이터가 있고 서로 어떻게 이어지는가 | `erd` | `references/kinds/erd.md` |
| 코드가 어떤 단위로 나뉘고 무엇이 무엇에 의존하는가 | `software-architecture` | `references/kinds/software-architecture.md` |
| 무엇이 따로 실행되고 서로 어떻게 통신하는가 | `system-architecture` | `references/kinds/system-architecture.md` |
| 어느 구간에 무엇이 있고 어떤 통신이 허용되는가 | `network-architecture` | `references/kinds/network-architecture.md` |

   - 질문이 두 줄에 걸치면 그림을 나눔. 맞는 줄이 없으면 그리기 전에 사용자에게 확인

3. 근거 모으기: 요소와 관계마다 근거(파일, 사용자가 준 자료)를 확인. 근거가 없는 것은 그리지 않거나 가정으로 기록 → `references/notation.md`
4. 요소 목록 정하기: 식별자, 이름, 유형, 책임을 먼저 표로 정하고 요소 수 상한을 넘으면 그리기 전에 분할
5. 원본 쓰기: 기본은 mermaid(ERD 는 `erDiagram` 선언, 그 밖에는 `flowchart` 선언) → `references/mermaid.md`. 배치가 중요하거나 편집 도구에서 고쳐야 하면 draw.io → `references/drawio.md`
6. 묶음 만들기와 검증: `domyeon render <원본>` → `figure.json` 채우기 → `domyeon check <묶음 폴더>` → 렌더한 그림 직접 확인 → `domyeon record <묶음 폴더>` 로 근거 시점 기록 → `references/bundle.md`
7. 보고: 검증 3단계 결과를 단계별로 보고. 하지 않은 단계는 하지 않았다고 적음

## 지켜야 할 것

- 한 그림에 한 가지 질문, 한 가지 수준. 수준을 섞지 않음
- 근거에 없는 요소나 값을 그리지 않음. 추정은 `assumptions` 에 기록
- 있는 그림을 고치거나 다시 쓰기 전에 `domyeon check` 로 근거가 바뀌었는지 확인. 바뀐 근거를 다시 읽어 그림과 대조한 뒤에만 `domyeon record` 실행
- 같은 대상을 그린 여러 그림은 같은 요소에 같은 식별자와 이름을 사용
- 렌더한 그림을 직접 본 뒤에만 `visual_check` 를 `true` 로 기록. 렌더하지 못했으면 "육안 확인 안 함" 으로 보고
- 그림 내용을 외부 렌더 서비스로 보내지 않음
- 비밀값을 그림과 `figure.json` 에 넣지 않음. 내부 주소·호스트 이름은 공개 범위를 확인한 뒤에만 표기
- `check` 의 오류를 남긴 채 완료로 보고하지 않음. 경고는 고치거나 남긴 이유를 보고
