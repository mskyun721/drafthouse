import pytest

from domyeon.figure.evidence import check_evidence


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    folder = root / "figures" / "login"
    folder.mkdir(parents=True)
    (root / "domyeon.toml").write_text("")
    (root / "src").mkdir()
    (root / "src" / "login.py").write_text("one\ntwo\n\n\nfive\n")
    return root


def result(project, *evidence):
    return [(f.level, f.message) for f in check_evidence(project / "figures/login", list(evidence))]


def test_existing_paths_and_lines(project):
    assert result(project, "src/login.py", "src/login.py:1-2", "src/", "src/login.py:5") == [
        ("ok", "근거 경로 4개 있음")
    ]


@pytest.mark.parametrize(
    ("item", "problem"),
    [
        ("src/none.py", "파일 없음"),
        ("../outside.py", "상대 경로가 아님"),
        ("/etc/hosts", "상대 경로가 아님"),
        ("src/login.py:0", "줄 범위가 잘못됨"),
        ("src/login.py:3-2", "줄 범위가 잘못됨"),
        ("src/login.py:9", "파일은 5줄까지 있음"),
        ("src/login.py:3-4", "비어 있음"),
        ("src/x:1", "파일 없음"),
    ],
)
def test_references_that_do_not_hold(project, item, problem):
    ((level, message),) = result(project, item)
    assert level == "warn"
    assert item in message and problem in message


def test_line_number_on_a_folder(project):
    (project / "src" / "sub").mkdir()
    assert "폴더에 줄 번호" in result(project, "src/sub:3")[0][1]


def test_link_that_leaves_the_project(project, tmp_path):
    (tmp_path / "secret.txt").write_text("x")
    (project / "src" / "link.txt").symlink_to(tmp_path / "secret.txt")
    assert "프로젝트 밖" in result(project, "src/link.txt")[0][1]


@pytest.mark.parametrize("name", [".env", ".env.local", "server.pem", "id_rsa", "secrets.yaml"])
def test_private_files_are_never_opened(project, name, monkeypatch):
    (project / "src" / name).write_text("hidden")
    monkeypatch.setattr("pathlib.Path.read_text", lambda *a, **k: pytest.fail("파일을 열었음"))
    assert "열어 보지 않음" in result(project, f"src/{name}:1")[0][1]


def test_binary_file(project):
    (project / "src" / "a.bin").write_bytes(b"\xff\xfe\x00")
    assert "글자 파일이 아니라" in result(project, "src/a.bin:1")[0][1]


def test_descriptions_and_addresses_are_not_paths(project):
    assert result(project, "담당자 설명", "https://example.com/a.md") == []
    assert result(project, "src/login.py", "담당자 설명") == [
        ("ok", "근거 경로 1개 있음, 경로가 아니라 확인하지 않은 근거 1개")
    ]


def test_without_a_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr("domyeon.figure.evidence._ROOT_MARKS", ("no-such-mark",))
    ((level, message),) = [(f.level, f.message) for f in check_evidence(tmp_path, ["a/b.py"])]
    assert level == "warn" and "프로젝트 루트" in message
