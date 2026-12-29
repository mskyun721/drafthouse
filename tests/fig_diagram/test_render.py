import json
import subprocess
from pathlib import Path

import pytest

from domyeon.cli import main
from domyeon.errors import DomyeonError
from domyeon.figure.bundle import sha256_of
from domyeon.figure.render import render_source

NONE = lambda exe: None  # noqa: E731
ONLY_DRAWIO = lambda exe: "/bin/drawio" if exe == "drawio" else None  # noqa: E731
BOTH = lambda exe: "/bin/" + exe  # noqa: E731


class FakeRun:
    def __init__(self, returncode=0, write=True):
        self.calls = []
        self.returncode = returncode
        self.write = write

    def __call__(self, argv):
        self.calls.append(argv)
        if self.write and self.returncode == 0:
            Path(argv[argv.index("-o") + 1]).write_bytes(b"out:" + argv[0].encode())
        return subprocess.CompletedProcess(argv, self.returncode, "", "줄 1\n문법 오류")


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "figures" / "login"
    folder.mkdir(parents=True)
    path = folder / "login.mmd"
    path.write_text("flowchart TD\n  a --> b\n")
    return path


def figure(source):
    return json.loads((source.parent / "figure.json").read_text())


def test_no_tool_creates_bundle_marked_not_rendered(source):
    result = render_source(source, NONE, FakeRun())
    assert not result.rendered
    data = figure(source)
    assert data["format_version"] == 1
    assert data["source"] == "login.mmd"
    assert data["render"] == {
        "rendered": False,
        "tool": "",
        "note": "mmdc 또는 drawio 없음: mermaid 원본은 렌더 안 함",
        "source_sha256": "",
        "svg": None,
        "png": None,
    }
    assert data["visual_check"] is False
    assert sorted(p.name for p in source.parent.iterdir()) == ["figure.json", "login.mmd"]


def test_mmdc_renders_svg_and_png(source):
    run = FakeRun()
    result = render_source(source, BOTH, run)
    assert result.rendered
    assert [call[0] for call in run.calls] == ["/bin/mmdc", "/bin/mmdc"]
    assert "-s" not in run.calls[0] and run.calls[1][-2:] == ["-s", "2"]
    assert "-c" in run.calls[0] and "-c" in run.calls[1]
    assert (source.parent / "login.svg").read_bytes() == b"out:/bin/mmdc"
    assert (source.parent / "login.png").is_file()
    render = figure(source)["render"]
    assert render["rendered"] and render["tool"] == "mmdc" and render["note"] == ""
    assert render["source_sha256"] == sha256_of(source)
    assert (render["svg"], render["png"]) == ("login.svg", "login.png")


def test_mermaid_falls_back_to_drawio_with_note(source):
    run = FakeRun()
    render_source(source, ONLY_DRAWIO, run)
    assert run.calls[0][:4] == ["/bin/drawio", "-x", "-f", "xml"]
    assert run.calls[1][:4] == ["/bin/drawio", "-x", "-f", "svg"]
    assert run.calls[2][:6] == ["/bin/drawio", "-x", "-f", "png", "-s", "2"]
    assert [call[-1] for call in run.calls] == [str(source)] * 3
    render = figure(source)["render"]
    assert render["tool"] == "drawio"
    assert render["note"].split(" / ") == [
        "drawio 로 렌더: mermaid 문법 오류를 잡지 못함",
        "기본 스타일을 입히지 못해 렌더 도구의 모양 그대로 둠",
    ]


def test_existing_fields_and_unknown_keys_survive(source):
    render_source(source, NONE, FakeRun())
    data = figure(source)
    data.update(kind="flowchart", title="로그인", alt="로그인 흐름", extra={"keep": 1})
    data["elements"] = [{"id": "a", "name": "시작"}]
    (source.parent / "figure.json").write_text(json.dumps(data))
    render_source(source, BOTH, FakeRun())
    after = figure(source)
    assert after["title"] == "로그인" and after["extra"] == {"keep": 1}
    assert after["elements"] == [{"id": "a", "name": "시작"}]


def test_visual_check_kept_for_same_source_and_reset_on_change(source):
    render_source(source, BOTH, FakeRun())
    data = figure(source)
    data["visual_check"] = True
    (source.parent / "figure.json").write_text(json.dumps(data))
    render_source(source, BOTH, FakeRun())
    assert figure(source)["visual_check"] is True
    assert render_source(source, NONE, FakeRun()).rendered
    assert figure(source)["render"]["rendered"] is True
    source.write_text("flowchart TD\n  a --> c\n")
    render_source(source, BOTH, FakeRun())
    assert figure(source)["visual_check"] is False


def test_changed_source_without_tool_removes_stale_outputs(source):
    render_source(source, BOTH, FakeRun())
    source.write_text("flowchart TD\n  a --> c\n")
    assert not render_source(source, NONE, FakeRun()).rendered
    assert sorted(p.name for p in source.parent.iterdir()) == ["figure.json", "login.mmd"]
    assert figure(source)["render"]["svg"] is None


@pytest.mark.parametrize("run", [FakeRun(returncode=1), FakeRun(write=False)])
def test_tool_failure_is_error_and_writes_nothing(source, run):
    with pytest.raises(DomyeonError, match="mmdc 렌더 실패"):
        render_source(source, BOTH, run)
    assert [p.name for p in source.parent.iterdir()] == ["login.mmd"]


def test_broken_or_foreign_figure_json_is_not_overwritten(source):
    path = source.parent / "figure.json"
    path.write_text("{")
    with pytest.raises(DomyeonError, match="읽을 수 없음"):
        render_source(source, BOTH, FakeRun())
    path.write_text('{"format_version": 2}')
    with pytest.raises(DomyeonError, match="지원하지 않는 형식 버전"):
        render_source(source, BOTH, FakeRun())
    assert path.read_text() == '{"format_version": 2}'
    render_other = source.parent / "other.mmd"
    render_other.write_text("flowchart TD\n  a --> b\n")
    path.unlink()
    render_source(source, NONE, FakeRun())
    with pytest.raises(DomyeonError, match="이 묶음의 원본은 login.mmd"):
        render_source(render_other, NONE, FakeRun())


def test_cli_render_without_tools(source, capsys, monkeypatch):
    monkeypatch.setattr("shutil.which", NONE)
    assert main(["render", str(source)]) == 0
    assert "렌더 안 함" in capsys.readouterr().out


def test_cli_render_rejects_bad_source(tmp_path, capsys):
    bad = tmp_path / "x.mmd"
    bad.write_text("a --> b\n")
    assert main(["render", str(bad)]) == 1
    assert "[error] 원본" in capsys.readouterr().out
    assert not (tmp_path / "figure.json").exists()
    assert main(["render", str(tmp_path)]) == 1


@pytest.fixture
def headless_linux(monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr("os.geteuid", lambda: 1000)


def test_headless_linux_wraps_drawio_with_xvfb(source, headless_linux):
    run = FakeRun()
    render_source(source, lambda exe: None if exe == "mmdc" else "/bin/" + exe, run)
    assert all(argv[:3] == ["/bin/xvfb-run", "-a", "/bin/drawio"] for argv in run.calls)
    assert "--no-sandbox" not in run.calls[0]


def test_headless_linux_root_adds_no_sandbox(source, headless_linux, monkeypatch):
    monkeypatch.setattr("os.geteuid", lambda: 0)
    run = FakeRun()
    render_source(source, lambda exe: None if exe == "mmdc" else "/bin/" + exe, run)
    assert run.calls[0][:4] == ["/bin/xvfb-run", "-a", "/bin/drawio", "--no-sandbox"]


def test_headless_linux_without_xvfb_fails_and_writes_nothing(source, headless_linux):
    with pytest.raises(DomyeonError, match="xvfb-run 필요"):
        render_source(source, ONLY_DRAWIO, FakeRun())
    assert not (source.parent / "figure.json").exists()


def test_headless_linux_does_not_wrap_mmdc(source, headless_linux):
    run = FakeRun()
    render_source(source, BOTH, run)
    assert run.calls[0][0] == "/bin/mmdc"


def test_display_present_runs_drawio_directly(source, headless_linux, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    run = FakeRun()
    render_source(source, ONLY_DRAWIO, run)
    assert run.calls[0][0] == "/bin/drawio"


def test_failure_message_prefers_named_error_line(source):
    def run(argv):
        text = "Generating\n\nError: Parse error on line 2:\n...x\n    at fromText (a.mjs:1:1)"
        return subprocess.CompletedProcess(argv, 1, "", text)

    with pytest.raises(
        DomyeonError, match=r"mmdc 렌더 실패 \(svg\): Error: Parse error on line 2:$"
    ):
        render_source(source, BOTH, run)
