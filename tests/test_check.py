import shutil
from pathlib import Path

import pytest

import drafthouse as dh

FM = "---\nkind: {kind}\ntitle: t\nstatus: draft\ndate: 2026-01-02\n---\n"
BRIEF = FM.format(kind="brief") + "".join(
    f"## {name}\n\n- 내용\n\n" for name in ("배경", "목표", "범위", "범위 밖", "성공 기준", "위험과 미결")
)


def project(tmp_path, files, config=None):
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if config is not None:
        (tmp_path / "drafthouse.toml").write_text(config, encoding="utf-8")
    return tmp_path


def messages(root, name="docs/a.md"):
    config = dh.load_config(root)
    path = root / name
    doc = dh.parse_doc(path, path.read_text(encoding="utf-8"))
    return [f"{f.level}: {f.message}" for f in dh.check_doc(doc, root, config, dh.load_templates(root, config))]


def test_valid_brief_passes(tmp_path):
    assert messages(project(tmp_path, {"docs/a.md": BRIEF})) == []


@pytest.mark.parametrize("kind", dh.BUILTIN_KINDS)
def test_unfilled_template_fails(tmp_path, kind):
    text = (dh.SKILL_DIR / "assets" / "templates" / f"{kind}.md").read_text(encoding="utf-8")
    found = messages(project(tmp_path, {"docs/a.md": text}))
    assert any("필수 필드 없음: title" in m for m in found)
    assert any("빈 절" in m for m in found)


def test_missing_required_section(tmp_path):
    text = BRIEF.replace("## 범위 밖\n\n- 내용\n\n", "")
    assert messages(project(tmp_path, {"docs/a.md": text})) == ["error: 필수 절 없음: 범위 밖"]


def test_optional_section_may_be_absent_or_marked(tmp_path):
    text = BRIEF + "## 일정 (선택)\n\n- 1월\n"
    assert messages(project(tmp_path, {"docs/a.md": text})) == []


def test_empty_section_comment_only(tmp_path):
    text = BRIEF.replace("## 목표\n\n- 내용", "## 목표\n\n<!-- 안내\n여러 줄 -->")
    assert messages(project(tmp_path, {"docs/a.md": text})) == ["error: 빈 절: 목표"]


def test_parent_heading_with_subsections_is_not_empty(tmp_path):
    text = BRIEF.replace("## 목표\n\n- 내용", "## 목표\n\n### 하나\n\n- 내용")
    assert messages(project(tmp_path, {"docs/a.md": text})) == []


def test_heading_inside_code_block_ignored(tmp_path):
    text = BRIEF + "```\n## 가짜 제목\n```\n"
    assert messages(project(tmp_path, {"docs/a.md": text})) == []


def test_status_and_date_values(tmp_path):
    text = BRIEF.replace("status: draft", "status: done").replace("2026-01-02", "1월 2일")
    found = messages(project(tmp_path, {"docs/a.md": text}))
    assert any("status" in m for m in found) and any("date" in m for m in found)


def test_unclosed_frontmatter(tmp_path):
    found = messages(project(tmp_path, {"docs/a.md": "---\ntitle: t\n\n본문\n"}))
    assert found == ["error: front-matter 가 닫히지 않음"]


def test_untyped_doc_gets_common_checks_only(tmp_path):
    text = "# 제목\n\n## 빈 절\n\n[없음](missing.md) ![그림](fig.png)\n"
    assert messages(project(tmp_path, {"docs/a.md": text})) == [
        "error: 그림 파일 없음: fig.png",
        "error: 깨진 링크: missing.md",
    ]


def test_links_that_resolve_or_are_skipped(tmp_path):
    text = (
        "[옆](b.md#절) [루트](/docs/b.md) [공백](<my file.md>) [인코딩](my%20file.md) "
        '[제목](b.md "설명") [밖](https://example.com/x) [앵커](#here) [메일](mailto:a@example.com)\n'
        "`[코드](none.md)`\n\n```\n[블록](none.md)\n```\n"
    )
    root = project(tmp_path, {"docs/a.md": text, "docs/b.md": "b\n", "docs/my file.md": "c\n"})
    assert messages(root) == []


def test_secret_reports_kind_not_value(tmp_path):
    token = "ghp_" + "a1" * 20
    found = messages(project(tmp_path, {"docs/a.md": f"토큰 {token}\n"}))
    assert found == ["error: 비밀 형태 문자열: github-token"]
    assert token not in "".join(found)


def test_secret_scan_leaves_prose_alone(tmp_path):
    text = "password: 8자 이상\nBearer <token>\npostgres://user:${PW}@host/db\n"
    assert messages(project(tmp_path, {"docs/a.md": text})) == []


def test_unknown_kind_warns(tmp_path):
    found = messages(project(tmp_path, {"docs/a.md": "---\nkind: memo\n---\n본문\n"}))
    assert found == ["warn: 유형 memo 의 템플릿 없음, 공통 검사만 적용"]


def test_project_template_and_path_rule(tmp_path):
    root = project(
        tmp_path,
        {
            "templates/review.md": "---\nowner:\n---\n## 대상\n\n## 판정\n\n## 메모 (선택)\n",
            "research/r1.md": "---\nowner: a\n---\n## 대상\n\n- x\n",
        },
        'docs = ["research"]\n[kinds]\n"research/*" = "review"\n',
    )
    # 프로젝트 템플릿은 title·status·date 를 요구하지 않음
    assert messages(root, "research/r1.md") == ["error: 필수 절 없음: 판정"]


def test_project_template_overrides_builtin(tmp_path):
    root = project(tmp_path, {"templates/brief.md": "## 한 줄\n", "docs/a.md": "---\nkind: brief\n---\n## 한 줄\n\nx\n"})
    assert messages(root) == []


def test_cli_exit_codes_and_scope(tmp_path, capsys):
    root = project(
        tmp_path,
        {"docs/ok.md": BRIEF, "docs/.hidden/x.md": "[x](none.md)\n", "docs/templates/t.md": "[x](none.md)\n"},
        'templates = ["docs/templates"]\n',
    )
    assert dh.main(["check", "--root", str(root)]) == 0
    assert "문서 1개, 오류 0, 경고 0" in capsys.readouterr().out
    (root / "docs" / "bad.md").write_text("[x](none.md)\n", encoding="utf-8")
    assert dh.main(["check", "--root", str(root)]) == 1
    assert "docs/bad.md:1: error: 깨진 링크: none.md" in capsys.readouterr().out
    assert dh.main(["check", "--root", str(root), str(root / "nope")]) == 2
    (root / "drafthouse.toml").write_text("docs = 3\n", encoding="utf-8")
    assert dh.main(["check", "--root", str(root)]) == 2
    assert "drafthouse.toml" in capsys.readouterr().err


def test_non_utf8_file_reported(tmp_path, capsys):
    root = project(tmp_path, {})
    (root / "docs").mkdir()
    (root / "docs" / "a.md").write_bytes(b"\xff\xfe\x00")
    assert dh.main(["check", "--root", str(root)]) == 1
    assert "읽을 수 없음" in capsys.readouterr().out


def test_list_output_and_filters(tmp_path, capsys):
    root = project(tmp_path, {"docs/a.md": BRIEF, "docs/b.md": "# 첫 제목\n\n본문\n"})
    assert dh.main(["list", "--root", str(root)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "kind\tstatus\tdate\ttitle\tpath",
        "brief\tdraft\t2026-01-02\tt\tdocs/a.md",
        "-\t-\t-\t첫 제목\tdocs/b.md",
    ]
    assert dh.main(["list", "--root", str(root), "--kind", "brief", "--status", "approved"]) == 0
    assert capsys.readouterr().out.splitlines() == ["kind\tstatus\tdate\ttitle\tpath"]


def test_copied_skill_checks_with_its_own_templates(tmp_path):
    dest = tmp_path / "skills" / "doc-write"
    shutil.copytree(dh.SKILL_DIR, dest, ignore=shutil.ignore_patterns("__pycache__"))
    templates = dh.load_templates(tmp_path, dh.Config(), skill_dir=dest)
    assert set(dh.BUILTIN_KINDS) <= set(templates)
    assert all(templates[k].builtin for k in dh.BUILTIN_KINDS)
