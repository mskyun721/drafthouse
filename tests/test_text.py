import pytest

import drafthouse as dh

from test_check import BRIEF, messages, project


def found(tmp_path, text):
    return messages(project(tmp_path, {"docs/a.md": text}))


@pytest.mark.parametrize("mark", ["TODO", "TBD", "FIXME", "여기에 입력"])
def test_placeholder_is_error_in_typed_doc(tmp_path, mark):
    text = BRIEF.replace("## 목표\n\n- 내용", f"## 목표\n\n- {mark} 나중에")
    assert found(tmp_path, text) == [f"error: 남은 자리 표시: {mark}"]


def test_placeholder_heading_and_exemptions(tmp_path):
    assert found(tmp_path, BRIEF + "### <제목>\n\n- 내용\n") == ["error: 남은 자리 표시: <제목>"]
    assert found(tmp_path, BRIEF + "- `TODO` 는 코드\n\n```\nTODO\n```\n") == []
    assert found(tmp_path, "# 유형 없는 문서\n\nTODO 목록 정리\n") == []
    assert found(tmp_path, BRIEF + "- TODO는 나중에 채움\n") == ["error: 남은 자리 표시: TODO"]
    assert found(tmp_path, BRIEF + "### 참고 <https://example.com>\n\n- 내용\n\n### List<T> 비교\n\n- 내용\n") == []


@pytest.mark.parametrize("phrase", ["도움이 되셨기를 바랍니다", "I hope this helps", "제 지식 컷오프 기준으로"])
def test_chat_residue_warns(tmp_path, phrase):
    assert any(m.startswith("warn: 대화체 잔여 문구") for m in found(tmp_path, BRIEF + f"{phrase}\n"))


def test_invisible_character_warns(tmp_path):
    assert found(tmp_path, BRIEF + "보이지\u200b않음\n") == ["warn: 보이지 않는 문자: U+200B"]


def test_footnotes(tmp_path):
    ok = BRIEF + "사실[^a] 과 사실[^B].\n\n- 처리량[^perf]: 초당 100건\n\n[^a]: `src/a.py:3`\n[^b]: 문서 2절\n    [^perf]: 측정 로그\n"
    assert found(tmp_path, ok) == []
    bad = BRIEF + "사실[^a] 과 사실[^c].\n\n- 지연[^lat]: 20ms\n\n[^a]: 하나\n[^a]: 둘\n[^b]: 셋\n"
    assert found(tmp_path, bad) == [
        "error: 정의 없는 각주: [^c]",
        "error: 정의 없는 각주: [^lat]",
        "warn: 중복 정의된 각주: [^a]",
        "warn: 쓰이지 않은 각주: [^b]",
    ]
    assert found(tmp_path, BRIEF + "```\n값[^x]\n```\n") == []


def test_untyped_doc_gets_common_checks_only(tmp_path):
    text = "# 유형 없는 문서\n\n정규식 [^abc] 와 TODO, 도움이 되셨기를 바랍니다\u200b\n"
    assert found(tmp_path, text) == []


def test_leading_bom_keeps_type(tmp_path):
    text = "\ufeff" + BRIEF.replace("## 목표\n\n- 내용", "## 목표\n")
    assert found(tmp_path, text) == ["error: 빈 절: 목표"]


def skill(tmp_path, front, body="본문\n", name="x"):
    d = tmp_path / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\n{front}\n---\n{body}", encoding="utf-8")
    return d


def test_skill_lint(tmp_path):
    assert dh.check_skill(skill(tmp_path / "a", "name: x\ndescription: d\nlicense: MIT")) == []
    assert any("허용하지 않는 키" in r for r in dh.check_skill(skill(tmp_path / "b", "name: x\ndescription: d\nversion: 1")))
    assert any("소문자" in r for r in dh.check_skill(skill(tmp_path / "c", "name: My_Skill\ndescription: d", name="My_Skill")))
    assert any("꺾쇠" in r for r in dh.check_skill(skill(tmp_path / "d", "name: x\ndescription: <d>")))


def test_skill_referenced_files_exist(tmp_path):
    body = "규칙은 `references/a.md`, 유형별은 `references/<유형>.md`, 실행은 `scripts/run.py check`\n"
    d = skill(tmp_path, "name: x\ndescription: d", body)
    assert sorted(dh.check_skill(d)) == ["참조한 파일 없음: references/a.md", "참조한 파일 없음: scripts/run.py"]
    more = "`references/rule-<유형>.md`, `scripts/run-*.py`, `python3 scripts/no.py x`, [링크](references/no.md#절)\n"
    e = skill(tmp_path / "more", "name: x\ndescription: d", more)
    assert sorted(dh.check_skill(e)) == ["참조한 파일 없음: references/no.md", "참조한 파일 없음: scripts/no.py"]
    (d / "references").mkdir()
    (d / "references" / "a.md").write_text("a", encoding="utf-8")
    (d / "scripts").mkdir()
    (d / "scripts" / "run.py").write_text("", encoding="utf-8")
    assert dh.check_skill(d) == []
