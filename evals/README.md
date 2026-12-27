# 평가

`doc-write`, `doc-publish`, `fig-diagram` 스킬이 불려야 할 요청에 불리고, 불리면 안 되는 요청에 불리지 않는지 확인하는 케이스 묶음.

## 구성

| 경로 | 내용 |
|---|---|
| `trigger-*/` | 스킬이 불려야 하는 한국어 요청 |
| `no-trigger-*/` | 스킬이 불리면 안 되는 요청 (차트, 표, 문서 작성, 개념 설명 등) |
| `<케이스>/prompt.md` | 요청 문장과 실행 조건 |
| `<케이스>/graders/skill.md` | 대상 스킬 하나의 호출 여부 검사. 모델 채점 없음 |
| `baseline.json` | 기준선. 케이스별 실행 수와 통과 수 |
| `tools/summarize.py` | 결과 요약과 기준선 비교 |
| `results/` | 실행 결과. git 에 넣지 않음 |

## 실행

Claude Code 의 `claude plugin eval` 사용. 모델을 실제로 부르므로 비용 발생.

```bash
claude plugin eval . --runs 3 -j 4 --ablation none --model sonnet \
  --no-publish --max-cost-usd 6 --threshold 0 --output-dir evals/results/<이름>
python evals/tools/summarize.py evals/results/<이름>/aggregate-result.json --against evals/baseline.json
```

- 실행 시점: `skills/*/SKILL.md` 의 `description` 을 바꾸거나 스킬을 더하고 뺐을 때
- 기준선 실행 비용: 22개 케이스 × 3회에 약 4.1달러 (2026-12-27, sonnet)
- 판정: 케이스별 통과율이 기준선보다 떨어지면 회귀. 한 번이라도 통과(`any_pass`)와 매번 통과(`all_pass`)를 따로 기록
- 기준선 갱신: 결과를 사람이 확인한 뒤 `summarize.py` 출력에 `model`, `ablation`, `runs_per_case` 를 더해 `baseline.json` 에 저장

## 케이스 규칙

- 실제 사용자가 칠 법한 요청만 작성. 평가 중임을 드러내는 말 금지
- 스킬마다 불려야 하는 요청과 불리면 안 되는 요청을 하나 이상 둠
- 허용 도구는 읽기 도구와 스킬 호출만. 파일 쓰기와 명령 실행 없음
- 형식은 `tests/fig_diagram/test_evals.py` 가 검사 (모델 호출 없음, CI 에서 실행)

## 한계

- 평가 실행은 이 플러그인만 불러옴. 다른 플러그인과 함께 설치됐을 때 어느 쪽이 불리는지는 측정하지 못함
- 케이스마다 대상 스킬 하나만 검사. 대상이 아닌 스킬이 함께 불렸는지는 확인하지 않음
- 호출 여부만 확인. 그린 결과물의 품질은 `domyeon check` 와 사람 검토가 담당
- Claude Code 한 호스트, 모델 한 종류의 결과
