"""평가 케이스의 형식 검사. 모델을 부르지 않음."""

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVALS = ROOT / "evals"
SKILLS = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
CASES = sorted(p.parent for p in EVALS.glob("*/prompt.md"))
# 평가 중임을 드러내는 말. 실제 사용자가 칠 법한 요청만 둠
TELLTALE = re.compile(r"평가|테스트 중|eval|benchmark|스킬", re.I)


def load_summarize():
    spec = importlib.util.spec_from_file_location("summarize", EVALS / "tools" / "summarize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def front_matter(path):
    head = path.read_text(encoding="utf-8").split("---\n")[1]
    return dict(line.split(": ", 1) for line in head.strip().splitlines())


def body(path):
    return path.read_text(encoding="utf-8").split("---\n", 2)[2].strip()


def skill_of(case):
    """채점 대상 스킬. 이름은 채점 정규식의 끝에 있음."""
    pattern = front_matter(case / "graders" / "skill.md")["input_match"]
    return re.search(r'([a-z-]+)"\'$', pattern)[1]


def test_every_skill_has_both_groups():
    for skill in SKILLS:
        groups = {c.name.startswith("trigger-") for c in CASES if skill_of(c) == skill}
        assert groups == {True, False}, skill


def test_suite_has_both_groups():
    names = [c.name for c in CASES]
    assert len(names) >= 10
    assert sum(n.startswith("trigger-") for n in names) >= 5
    assert sum(n.startswith("no-trigger-") for n in names) >= 5
    assert all(n.startswith(("trigger-", "no-trigger-")) for n in names)


def test_cases_are_well_formed():
    for case in CASES:
        prompt = front_matter(case / "prompt.md")
        group = "no-trigger" if case.name.startswith("no-trigger-") else "trigger"
        assert prompt["tags"] == f"[{group}]", case.name
        assert "Skill" in prompt["allowed_tools"], case.name
        assert "Write" not in prompt["allowed_tools"], case.name
        assert "Bash" not in prompt["allowed_tools"], case.name
        grader = front_matter(case / "graders" / "skill.md")
        assert grader["type"] == "tool_used" and grader["tool"] == "Skill", case.name
        assert skill_of(case) in SKILLS, case.name
        assert grader["arm"] == "both", case.name
        assert (grader.get("max") == "0") == (group == "no-trigger"), case.name


def test_prompts_do_not_reveal_the_evaluation():
    for case in CASES:
        text = body(case / "prompt.md")
        assert text, case.name
        if case.name != "no-trigger-list-tests":
            assert not TELLTALE.search(text), case.name


def test_baseline_covers_every_case():
    baseline = json.loads((EVALS / "baseline.json").read_text(encoding="utf-8"))
    assert set(baseline["cases"]) == {c.name for c in CASES}


def test_summarize_reports_regressions():
    tool = load_summarize()
    run = {"passed": True}
    result = {"cases": [{"name": "a", "arms": {"with": [run, {"passed": False}, run]}}]}
    summary = tool.summarize(result)
    expected = {"runs": 3, "passed": 2, "any_pass": True, "all_pass": False}
    assert summary["cases"]["a"] == expected
    assert tool.regressions(summary, {"cases": {"a": {"runs": 3, "passed": 2}}}) == []
    assert tool.regressions(summary, {"cases": {"a": {"runs": 3, "passed": 3}}}) == [
        "a: 3/3 -> 2/3"
    ]
    assert tool.regressions(summary, {"cases": {"b": {"runs": 3, "passed": 3}}}) == ["b: 결과 없음"]
