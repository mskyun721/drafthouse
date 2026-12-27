import json
import re
from pathlib import Path

from domyeon.cli import main
from domyeon.figure.bundle import KINDS
from domyeon.figure.kinds import RULES

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "fig-diagram"
# 특정 주제나 제품에만 쓰이는 말. 스킬과 코드는 주제와 무관해야 함
DOMAIN_TERMS = (
    "투자", "주식", "종목", "매수", "매도", "증권", "Spring", "Kotlin", "WebFlux",
    "Confluence", "Notion", "gatejigi", "drafthouse", "agent-platform",
)  # fmt: skip


def test_skill_links_point_to_existing_references():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"`(references/[\w/-]+\.md)`", text))
    assert linked
    assert all((SKILL / rel).is_file() for rel in linked)
    on_disk = {p.relative_to(SKILL).as_posix() for p in (SKILL / "references").rglob("*.md")}
    assert on_disk == linked


def test_skill_frontmatter():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    head = text.split("---\n")[1]
    fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
    assert fields["license"] == "MIT"
    assert fields["name"] == SKILL.name
    assert 1 <= len(fields["description"]) <= 1024
    assert len(text.splitlines()) <= 500


def test_every_kind_with_rules_has_a_reference():
    assert {p.stem for p in (SKILL / "references" / "kinds").glob("*.md")} == set(RULES)
    assert set(RULES) == set(KINDS)


def test_skill_and_code_have_no_domain_terms():
    files = [*SKILL.rglob("*.md"), *SKILL.rglob("*.py")]
    hits = [
        f"{path.relative_to(ROOT)}: {term}"
        for path in files
        for term in DOMAIN_TERMS
        if term.lower() in path.read_text(encoding="utf-8").lower()
    ]
    assert hits == []


def test_examples_pass_check(capsys):
    assert main(["check", str(ROOT / "examples")]) == 0
    out = capsys.readouterr().out
    assert "[error]" not in out
    assert "대상 domyeon: 그림 3개, 공통 식별자 5개" in out
    assert out.count("기록한 뒤 바뀐 근거 없음 (1개)") == 2
    assert "다시 확인할 근거" not in out
    kinds = {
        json.loads(path.read_text(encoding="utf-8"))["kind"]
        for path in (ROOT / "examples").rglob("figure.json")
    }
    assert kinds == set(KINDS)
