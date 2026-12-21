import shutil
from pathlib import Path

import drafthouse as dh

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "doc-write"


def write(tmp_path, text, name="x"):
    d = tmp_path / name
    d.mkdir()
    (d / "SKILL.md").write_text(text, encoding="utf-8")
    return d


def test_real_skill_passes():
    assert dh.check_skill(SKILL) == []
    assert dh.check_skill(ROOT / "skills" / "doc-publish") == []


def test_name_mismatch(tmp_path):
    d = write(tmp_path, "---\nname: other\ndescription: d\n---\nbody\n")
    assert any("name" in r for r in dh.check_skill(d))


def test_missing_frontmatter(tmp_path):
    d = write(tmp_path, "body only\n")
    assert any("front-matter" in r for r in dh.check_skill(d))


def test_copied_skill_passes(tmp_path):
    dest = tmp_path / "doc-write"
    shutil.copytree(SKILL, dest)
    assert dh.check_skill(dest) == []


def test_broken_manifest_names_file(tmp_path):
    (tmp_path / ".claude-plugin").mkdir()
    (tmp_path / ".claude-plugin" / "plugin.json").write_text("{bad", encoding="utf-8")
    assert any("plugin.json" in r for r in dh.check_manifests(tmp_path))


def test_main_doctor_ok(capsys):
    assert dh.main(["doctor"]) == 0
    assert "fail" not in capsys.readouterr().out
