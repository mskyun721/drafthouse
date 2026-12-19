import json
from pathlib import Path

import pytest

import drafthouse as dh

ROOT = Path(__file__).resolve().parents[1]
SKILLS = sorted(ROOT.glob("skills/*/SKILL.md"))


def split(path: Path):
    text = path.read_text(encoding="utf-8")
    return dh.parse_frontmatter(text), dh.body_of(text)


def test_skills_exist():
    assert SKILLS


@pytest.mark.parametrize("path", SKILLS)
def test_skill_name_matches_folder(path):
    fm, _ = split(path)
    assert fm["name"] == path.parent.name
    assert 1 <= len(fm["name"]) <= 64


@pytest.mark.parametrize("path", SKILLS)
def test_description_length(path):
    fm, _ = split(path)
    assert 1 <= len(fm["description"]) <= 1024


@pytest.mark.parametrize("path", sorted(p for p in (ROOT / "skills").rglob("*") if p.suffix in (".md", ".py")))
def test_no_domain_terms(path):
    text = path.read_text(encoding="utf-8")
    for term in ("매수", "매도", "종목"):
        assert term not in text


@pytest.mark.parametrize("kind", dh.BUILTIN_KINDS)
def test_builtin_kind_files(kind):
    skill = ROOT / "skills" / "doc-write"
    template = skill / "assets" / "templates" / f"{kind}.md"
    assert dh.parse_frontmatter(template.read_text(encoding="utf-8"))["kind"] == kind
    assert (skill / "references" / f"{kind}.md").is_file()
    assert f"| {kind} |" in (skill / "SKILL.md").read_text(encoding="utf-8")


def test_body_line_limit(tmp_path):
    def make(n):
        d = tmp_path / f"s{n}" / "x"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(
            "---\nname: x\ndescription: d\n---\n" + "\n".join(["l"] * n) + "\n",
            encoding="utf-8",
        )
        return d

    assert dh.check_skill(make(500)) == []
    assert any("500" in r for r in dh.check_skill(make(501)))


def test_manifests_parse():
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert plugin["name"] == market["plugins"][0]["name"]
