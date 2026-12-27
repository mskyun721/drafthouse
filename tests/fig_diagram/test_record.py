import hashlib
import json

import pytest

from domyeon.cli import main
from domyeon.errors import DomyeonError
from domyeon.figure.bundle import EVIDENCE_RECORD, new_figure, structure_problems
from domyeon.figure.check import check_bundle
from domyeon.figure.evidence import check_recorded, file_names
from domyeon.figure.record import record_bundle

SOURCE = "---\ntitle: 로그인\n---\nflowchart TD\n  start([시작]) --> input[입력] --> done([완료])\n"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    folder = root / "figures" / "login"
    folder.mkdir(parents=True)
    (root / "domyeon.toml").write_text("")
    (root / "src").mkdir()
    (root / "src" / "login.py").write_text("one\ntwo\n")
    (root / "docs").mkdir()
    (root / "docs" / "login.md").write_text("로그인")
    (folder / "login.mmd").write_text(SOURCE)
    write(
        root,
        kind="flowchart",
        title="로그인",
        alt="로그인 흐름",
        elements=[{"id": i, "name": i} for i in ("start", "input", "done")],
        evidence=["src/login.py:1-2", "docs/login.md"],
    )
    return root


def folder_of(project):
    return project / "figures" / "login"


def write(project, **values):
    path = folder_of(project) / "figure.json"
    data = json.loads(path.read_text()) if path.is_file() else new_figure("login.mmd")
    data.update(values)
    path.write_text(json.dumps(data))


def figure(project):
    return json.loads((folder_of(project) / "figure.json").read_text())


def evidence_findings(project):
    return [(f.level, f.message) for f in check_bundle(folder_of(project)) if f.name == "근거"]


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def test_keys_drop_line_numbers_and_repeats():
    evidence = ["src/a.py:3-9", "./src/a.py", "src/", "담당자 설명", "https://example.com/a.md"]
    assert file_names(evidence) == ["src/a.py", "src"]


def test_record_writes_only_hashes(project):
    before = figure(project)
    result = record_bundle(folder_of(project))
    assert result.message == "근거 기록: 2개"
    assert result.lines == ("src/login.py: 새로 기록", "docs/login.md: 새로 기록")
    after = figure(project)
    assert after.pop(EVIDENCE_RECORD) == {
        "src/login.py": sha("one\ntwo\n"),
        "docs/login.md": sha("로그인"),
    }
    assert after == before
    assert "two" not in (folder_of(project) / "figure.json").read_text()


def test_figure_without_a_record_checks_as_before(project):
    assert evidence_findings(project) == [("ok", "근거 경로 2개 있음")]


def test_unchanged_evidence(project):
    record_bundle(folder_of(project))
    assert evidence_findings(project) == [
        ("ok", "근거 경로 2개 있음"),
        ("ok", "기록한 뒤 바뀐 근거 없음 (2개)"),
    ]


def test_changed_evidence_is_a_warning(project, capsys):
    record_bundle(folder_of(project))
    (project / "src" / "login.py").write_text("one\ntwo\nthree\n")
    ((level, message),) = evidence_findings(project)[1:]
    assert level == "warn"
    assert "src/login.py (기록한 뒤 바뀜)" in message and "docs/login.md" not in message
    assert message.endswith("domyeon record")
    assert main(["check", str(folder_of(project))]) == 0
    assert "[warn] 근거: 다시 확인할 근거" in capsys.readouterr().out


def test_missing_or_moved_evidence(project):
    record_bundle(folder_of(project))
    (project / "docs" / "login.md").rename(project / "docs" / "sign-in.md")
    first, second = evidence_findings(project)
    assert first == ("warn", "확인할 근거: docs/login.md (파일 없음)")
    assert "docs/login.md (기록한 뒤 없어지거나 옮겨짐)" in second[1]


def test_evidence_added_or_removed_after_recording(project):
    record_bundle(folder_of(project))
    (project / "src" / "token.py").write_text("x")
    write(project, evidence=["src/login.py:1-2", "src/token.py"])
    message = evidence_findings(project)[1][1]
    assert "docs/login.md (근거 목록에 없음)" in message
    assert "src/token.py (기록 없음)" in message


def test_record_again_reports_each_state(project):
    record_bundle(folder_of(project))
    (project / "src" / "login.py").write_text("changed")
    (project / "src" / "token.py").write_text("x")
    write(project, evidence=["src/login.py:1", "src/token.py"])
    result = record_bundle(folder_of(project) / "figure.json")
    assert result.lines == (
        "src/login.py: 바뀜",
        "src/token.py: 새로 기록",
        "docs/login.md: 기록 삭제",
    )
    assert evidence_findings(project)[1] == ("ok", "기록한 뒤 바뀐 근거 없음 (2개)")
    assert record_bundle(folder_of(project) / "login.mmd").lines == (
        "src/login.py: 그대로",
        "src/token.py: 그대로",
    )


def test_record_refuses_missing_evidence_and_writes_nothing(project, capsys):
    record_bundle(folder_of(project))
    before = (folder_of(project) / "figure.json").read_text()
    write(project, evidence=["src/login.py", "src/none.py", "../outside.py"])
    edited = (folder_of(project) / "figure.json").read_text()
    with pytest.raises(DomyeonError, match=r"src/none.py \(파일 없음\), ../outside.py"):
        record_bundle(folder_of(project))
    assert (folder_of(project) / "figure.json").read_text() == edited != before
    assert main(["record", str(folder_of(project))]) == 1
    assert "기록하지 못한 근거" in capsys.readouterr().err


def test_folders_and_private_files_are_skipped_unopened(project, monkeypatch):
    (project / "src" / ".env").write_text("hidden")
    write(project, evidence=["src/", "src/.env", "src/login.py"])
    opened = []
    real_open = type(project).open
    monkeypatch.setattr(
        "pathlib.Path.open", lambda self, *a, **k: opened.append(self.name) or real_open(self, *a)
    )
    result = record_bundle(folder_of(project))
    assert ".env" not in opened and "login.py" in opened
    assert result.notes == ("기록하지 않음: src (폴더)", "기록하지 않음: src/.env (열지 않는 파일)")
    assert list(figure(project)[EVIDENCE_RECORD]) == ["src/login.py"]


def test_record_without_file_evidence_leaves_no_field(project):
    record_bundle(folder_of(project))
    write(project, evidence=["담당자 설명"])
    result = record_bundle(folder_of(project))
    assert result.message == "기록할 근거 파일 없음"
    assert EVIDENCE_RECORD not in figure(project)
    before = (folder_of(project) / "figure.json").read_text()
    record_bundle(folder_of(project))
    assert (folder_of(project) / "figure.json").read_text() == before


def test_recorded_paths_outside_the_project_are_not_opened(project, tmp_path, monkeypatch):
    (tmp_path / "outside.txt").write_text("x")
    (project / "src" / ".env").write_text("hidden")
    recorded = {"../outside.txt": sha("x"), "src/.env": sha("hidden")}
    monkeypatch.setattr("pathlib.Path.open", lambda *a, **k: pytest.fail("파일을 열었음"))
    (finding,) = check_recorded(folder_of(project), ["../outside.txt", "src/.env"], recorded)
    level, message = finding.level, finding.message
    assert level == "warn"
    assert "상대 경로가 아님" in message and "열어 보지 않음" in message


def test_record_needs_a_bundle_and_a_project_root(project, tmp_path, monkeypatch, capsys):
    assert main(["record", str(project / "figures")]) == 1
    assert "figure.json 없음" in capsys.readouterr().err
    monkeypatch.setattr("domyeon.figure.evidence._ROOT_MARKS", ("no-such-mark",))
    assert main(["record", str(folder_of(project))]) == 1
    assert "프로젝트 루트" in capsys.readouterr().err
    write(project, **{EVIDENCE_RECORD: {"src/login.py": sha("one\ntwo\n")}})
    assert ("warn", "기록과 대조하지 못함: 프로젝트 루트(domyeon.toml, .git) 없음") in (
        evidence_findings(project)
    )


@pytest.mark.parametrize("value", [[], "abc", {"src/login.py": "abc"}, {"src/login.py": 1}])
def test_malformed_record_is_a_structure_error(project, value):
    write(project, **{EVIDENCE_RECORD: value})
    assert any(EVIDENCE_RECORD in p for p in structure_problems(figure(project)))
    assert [f.level for f in check_bundle(folder_of(project))] == ["error"]
    with pytest.raises(DomyeonError, match="형식 오류"):
        record_bundle(folder_of(project))


def test_record_command_output(project, capsys):
    assert main(["record", str(folder_of(project))]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "근거 기록: 2개",
        "- src/login.py: 새로 기록",
        "- docs/login.md: 새로 기록",
    ]
