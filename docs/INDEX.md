# 문서 색인

- 읽는 순서: `AGENTS.md` → 이 색인 → 필요한 문서 본문
- 문서를 더하거나 상태가 바뀌면 이 표를 함께 갱신
- 유효 열: 유효(현재 기준), 검수 전(draft), 완료(끝난 계획), 대체됨(뒤 문서가 대신함)

## 문서

| 경로 | 내용 | 작성일 | 유효 |
|---|---|---|---|
| `docs/design/00-overview.md` | drafthouse 설계 개요 (문서 특화 단위) | 2026-12-17 | 유효 |
| `docs/plans/2026-12-17-d0-skeleton.md` | drafthouse D0 뼈대 구현 계획 | 2026-12-17 | 완료 |
| `docs/research/2026-12-20-similar-projects.md` | 비슷한 인기 프로젝트 검토와 채택 판정 | 2026-12-20 | 검수 전 |
| `docs/fig-diagram/README.md` | 다이어그램 스킬 사용법 | - | 유효 |
| `docs/fig-diagram/00-overview.md` | 다이어그램 설계 개요 | 2026-12-17 | 유효 |
| `docs/fig-diagram/01-similar-projects-review.md` | 비슷한 다이어그램 프로젝트 검토와 채택 결정 | 2026-12-21 | 유효 |
| `docs/fig-diagram/02-stale-evidence.md` | 근거가 바뀐 그림 찾기 설계 | 2026-12-27 | 검수 전 |
| `docs/fig-diagram/figure-format.md` | 그림 묶음 형식 (`figure.json`, 형식 버전 1) | - | 유효 |
| `docs/plans/2026-12-18-g0-skeleton.md` | 다이어그램 G0 뼈대 구현 계획 | 2026-12-18 | 완료 |

## 결정 기록

- 결정과 이유가 적힌 곳. 새 결정은 해당 문서에 적고, 문서가 없는 결정만 아래 표에 기록
- 용도, 저장소 분리, 게시 대상, 배포 방식: `docs/design/00-overview.md` 의 "(사용자 결정)" 표기
- 비슷한 프로젝트 채택 판정: `docs/research/2026-12-20-similar-projects.md`

| 결정일 | 결정 | 이유 | 관련 경로 | 상태 |
|---|---|---|---|---|
| 2026-12-27 | `domyeon` 저장소를 이 저장소로 통합, 스킬은 분리 유지. 저장소 이름은 `drafthouse`, 명령 이름과 설정 파일(`domyeon.py`, `domyeon.toml`)은 그대로 | 설치 방식과 소비처가 같아 두 저장소를 맞춰 올리는 일을 없앰 | `docs/design/00-overview.md` | 유효 |
| 2026-12-22 | 소비 프로젝트는 스킬이 설치돼 있을 때만 사용. 개발 도구는 개발 지침에서 참조만 하고, 투자 리서치는 `drafthouse.toml` 로 유형 3개를 등록 | 소비 쪽의 독립 원칙과 문서화 기능 제외 결정 유지 | `docs/design/00-overview.md` 6.1절 | 유효 |
| 2026-12-20 | 소비 프로젝트(개발 도구, 투자 리서치) 연결은 다른 도구가 모두 만들어진 뒤 맨 마지막에 진행 | 도구가 바뀌는 동안 연결하면 소비 쪽을 반복 수정하게 됨 | `docs/design/00-overview.md` 5.4절 | 유효 |
| 2026-12-21 | `fig-diagram` 스킬 설명은 영어 한 문단 유지, 쓰지 않는 경우를 추가 | 한국어 요청 15개 케이스 × 3회 평가에서 설명 변경 전후 모두 전부 통과 | `evals/README.md`, `evals/baseline.json` | 유효 |
