import json
import subprocess
import sys
from pathlib import Path

from domyeon import __version__
from domyeon.cli import main
from domyeon.doctor import run_doctor

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/fig-diagram/scripts/domyeon.py"
ALL_TOOLS = lambda exe: "/bin/" + exe  # noqa: E731
NO_TOOLS = lambda exe: None  # noqa: E731


def levels(findings, name):
    return [(f.level, f.message) for f in findings if f.name == name]


def test_version_matches_plugin_manifest(capsys):
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert plugin["version"] == __version__
    assert plugin["name"] == market["plugins"][0]["name"]
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"domyeon {__version__}"


def test_no_command_prints_help(capsys):
    assert main([]) == 2
    assert "render" in capsys.readouterr().out


def test_script_runs_from_any_folder(tmp_path):
    done = subprocess.run(
        [sys.executable, str(SCRIPT), "doctor"], cwd=tmp_path, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    assert "[ok] 스킬: fig-diagram" in done.stdout
    assert "domyeon.toml 없음, 기본값 사용" in done.stdout


def test_doctor_all_ok_with_tools(tmp_path):
    findings = run_doctor(tmp_path, ALL_TOOLS)
    assert {f.level for f in findings} == {"ok"}
    assert [f.name for f in findings] == ["실행 환경", "스킬", "설정", "렌더 도구", "렌더 도구"]


def test_doctor_reports_config_and_missing_tools(tmp_path, capsys):
    (tmp_path / "domyeon.toml").write_text("[figures]\nmax_elements = 20\n")
    findings = run_doctor(tmp_path, NO_TOOLS)
    assert "domyeon.toml: 묶음 위치 figures, 요소 수 상한 20" in levels(findings, "설정")[0][1]
    assert [level for level, _ in levels(findings, "렌더 도구")] == ["warn", "warn"]
    (tmp_path / "domyeon.toml").write_text("[figures")
    assert levels(run_doctor(tmp_path, NO_TOOLS), "설정") == [
        ("error", "domyeon.toml 을 읽을 수 없음")
    ]
    assert main(["doctor", "--root", str(tmp_path)]) == 1


def test_doctor_checks_skill_folder(tmp_path):
    assert levels(run_doctor(tmp_path, NO_TOOLS, tmp_path), "스킬")[0][0] == "error"
    (tmp_path / "SKILL.md").write_text("x\n" * 501)
    found = levels(run_doctor(tmp_path, NO_TOOLS, tmp_path), "스킬")
    assert ("warn", "SKILL.md 501줄: 500줄 초과") in found
    assert any("종류별 문서 없음" in message for _, message in found)


def test_doctor_headless_linux(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    found = levels(run_doctor(tmp_path, ALL_TOOLS), "렌더 도구")
    assert ("ok", "화면 없는 환경: drawio 를 xvfb-run 로 실행") in found
    only_drawio = lambda exe: "/bin/drawio" if exe == "drawio" else None  # noqa: E731
    found = levels(run_doctor(tmp_path, only_drawio), "렌더 도구")
    assert ("warn", "화면 없는 환경에 xvfb-run 없음: drawio 렌더 실패 (xvfb 설치)") in found
