"""평가 결과(aggregate-result.json)를 기준선 형식으로 요약하거나 기준선과 비교.

    python evals/tools/summarize.py <aggregate-result.json>                 # 요약 출력
    python evals/tools/summarize.py <aggregate-result.json> --against evals/baseline.json

비교는 케이스별 통과율이 기준선보다 떨어졌으면 종료 코드 1.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def summarize(result: dict) -> dict:
    cases = {}
    for case in result["cases"]:
        runs = case["arms"]["with"]
        passed = [bool(run["passed"]) for run in runs]
        cases[case["name"]] = {
            "runs": len(runs),
            "passed": sum(passed),
            "any_pass": any(passed),
            "all_pass": all(passed),
        }
    return {
        "claude_version": result.get("claudeVersion"),
        "started_at": result.get("startedAt"),
        "cost_usd": round(result.get("costUsd", 0.0), 2),
        "cases": dict(sorted(cases.items())),
    }


def regressions(current: dict, baseline: dict) -> list[str]:
    found = []
    for name, base in baseline["cases"].items():
        now = current["cases"].get(name)
        if now is None:
            found.append(f"{name}: 결과 없음")
        elif now["passed"] / now["runs"] < base["passed"] / base["runs"]:
            before = f"{base['passed']}/{base['runs']}"
            found.append(f"{name}: {before} -> {now['passed']}/{now['runs']}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", type=Path)
    parser.add_argument("--against", type=Path)
    args = parser.parse_args(argv)
    current = summarize(json.loads(args.result.read_text(encoding="utf-8")))
    if not args.against:
        print(json.dumps(current, ensure_ascii=False, indent=2))
        return 0
    found = regressions(current, json.loads(args.against.read_text(encoding="utf-8")))
    for line in found:
        print(line)
    print("회귀 없음" if not found else f"회귀 {len(found)}건")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
