import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from domyeon.errors import DomyeonError
from domyeon.figure.bundle import (
    SOURCE_TYPES,
    new_figure,
    read_raw,
    sha256_of,
    structure_problems,
    write_figure,
)
from domyeon.figure.style import MMDC_CONFIG, apply_style, styles_source
from domyeon.paths import write_atomic

TIMEOUT_SECONDS = 120
PNG_SCALE = "2"
BORDER = "24"  # draw.io 가 PNG 가장자리에 두는 여백 (px)
XVFB = "xvfb-run"
# 원본 형식별 렌더 도구. 앞에 있는 것을 먼저 사용
TOOLS: dict[str, tuple[str, ...]] = {".mmd": ("mmdc", "drawio"), ".drawio": ("drawio",)}

Which = Callable[[str], str | None]
Run = Callable[[list[str]], subprocess.CompletedProcess]


@dataclass(frozen=True)
class RenderResult:
    rendered: bool
    message: str


def run_tool(argv: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(  # noqa: S603 - 인자 목록 실행, 셸 없음
            argv, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise DomyeonError(f"렌더 시간 초과 ({TIMEOUT_SECONDS}초): {argv[0]}") from exc


def _argv(tool: str, exe: str, source: Path, output: Path, config: Path | None) -> list[str]:
    scale = ["-s", PNG_SCALE] if output.suffix == ".png" else []
    if tool == "mmdc":
        look = ["-c", str(config)] if config else []
        return [exe, "-i", str(source), "-o", str(output), "-b", "white", *look, *scale]
    extra = [*scale, "-b", BORDER] if output.suffix == ".png" else []
    return [exe, "-x", "-f", output.suffix[1:], *extra, "-o", str(output), str(source)]


def no_display() -> bool:
    """화면이 없는 Linux 인지. draw.io 는 이 환경에서 가상 화면 없이 실행되지 않음."""
    if not sys.platform.startswith("linux"):
        return False
    return not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def headless(tool: str, argv: list[str], which: Which) -> list[str]:
    if tool != "drawio":
        return argv
    if _is_root() and sys.platform.startswith("linux"):
        argv = [argv[0], "--no-sandbox", *argv[1:]]
    if not no_display():
        return argv
    xvfb = which(XVFB)
    if not xvfb:
        raise DomyeonError(f"화면 없는 환경: drawio 렌더에 {XVFB} 필요 (xvfb 설치)")
    return [xvfb, "-a", *argv]


def failure_reason(done: subprocess.CompletedProcess) -> str:
    """도구 출력에서 원인 한 줄. `Error:` 로 시작하는 줄을 먼저 고름."""
    detail = (done.stderr or done.stdout or "").strip().splitlines()
    named = next((line for line in detail if line.startswith("Error:")), None)
    reason = named or (detail[-1] if detail else "")
    return f": {reason[:200]}" if reason else ""


def _find_tool(suffix: str, which: Which) -> tuple[str, str] | None:
    for tool in TOOLS[suffix]:
        exe = which(tool)
        if exe:
            return tool, exe
    return None


def _load(folder: Path, source: Path) -> dict:
    raw = read_raw(folder)
    if raw is None:
        return new_figure(source.name)
    problems = structure_problems(raw)
    if problems:
        raise DomyeonError(f"figure.json 형식 오류: {problems[0]}")
    if raw["source"] != source.name:
        raise DomyeonError(f"이 묶음의 원본은 {raw['source']}: 그림 하나는 폴더 하나")
    return raw


def _remove_outputs(folder: Path, render: dict) -> None:
    for key in ("svg", "png"):
        if render[key]:
            (folder / render[key]).unlink(missing_ok=True)


def mermaid_to_xml(
    source: Path, exe: str, run: Run, which: Which
) -> tuple[str | None, subprocess.CompletedProcess]:
    """mermaid 원본을 draw.io 의 셀로 바꾼 XML. 만들지 못하면 None."""
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "converted.xml"
        argv = [exe, "-x", "-f", "xml", "-u", "-o", str(output), str(source)]
        done = run(headless("drawio", argv, which))
        if done.returncode != 0 or not output.is_file():
            return None, done
        return output.read_text(encoding="utf-8", errors="replace"), done


def _styled(tool: str, exe: str, source: Path, run: Run, which: Which) -> str | None:
    """기본 스타일을 입힌 중간 파일의 내용. 원본을 그대로 렌더해야 하면 None."""
    if tool == "mmdc":
        return MMDC_CONFIG
    text, _ = mermaid_to_xml(source, exe, run, which)
    return apply_style(text) if text else None


def _export(
    tool: str, exe: str, source: Path, styled: str | None, run: Run, which: Which
) -> dict[str, bytes]:
    outputs = {}
    with tempfile.TemporaryDirectory() as tmp:
        config = None
        given = source
        if styled is not None and tool == "mmdc":
            config = Path(tmp) / "mermaid.json"
            config.write_text(styled, encoding="utf-8")
        elif styled is not None:
            given = Path(tmp) / f"{source.stem}.drawio"
            given.write_text(styled, encoding="utf-8")
        for ext in ("svg", "png"):
            output = Path(tmp) / f"{source.stem}.{ext}"
            done = run(headless(tool, _argv(tool, exe, given, output, config), which))
            if done.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
                raise DomyeonError(f"{tool} 렌더 실패 ({ext}){failure_reason(done)}")
            outputs[ext] = output.read_bytes()
    return outputs


def render_source(source: Path, which: Which | None = None, run: Run = run_tool) -> RenderResult:
    """원본 옆에 SVG·PNG 를 만들고 figure.json 을 갱신. 원본 형식 검사는 호출 전에 끝낸다."""
    which = which or shutil.which
    folder = source.parent
    figure = _load(folder, source)
    render = figure["render"]
    digest = sha256_of(source)
    unchanged = render["rendered"] and render["source_sha256"] == digest
    found = _find_tool(source.suffix, which)

    if found is None:
        kind = SOURCE_TYPES[source.suffix]
        missing = " 또는 ".join(TOOLS[source.suffix])
        if unchanged:
            return RenderResult(True, f"{missing} 없음: 같은 원본의 기존 렌더 유지")
        _remove_outputs(folder, render)
        note = f"{missing} 없음: {kind} 원본은 렌더 안 함"
        render.update(rendered=False, tool="", note=note, source_sha256="", svg=None, png=None)
        figure["visual_check"] = False
        write_figure(folder, figure)
        return RenderResult(False, f"렌더 안 함: {missing} 없음")

    tool, exe = found
    wanted = source.suffix == ".mmd" and styles_source(source.read_text(encoding="utf-8"))
    styled = _styled(tool, exe, source, run, which) if wanted else None
    outputs = _export(tool, exe, source, styled, run, which)
    names = {ext: f"{source.stem}.{ext}" for ext in outputs}
    for key in ("svg", "png"):
        if render[key] and render[key] != names[key]:
            (folder / render[key]).unlink(missing_ok=True)
    for ext, data in outputs.items():
        write_atomic(folder / names[ext], data)
    notes = []
    if source.suffix == ".mmd" and tool != "mmdc":
        notes.append(f"{tool} 로 렌더: mermaid 문법 오류를 잡지 못함")
    if wanted and styled is None:
        notes.append("기본 스타일을 입히지 못해 렌더 도구의 모양 그대로 둠")
    note = " / ".join(notes)
    render.update(rendered=True, tool=tool, note=note, source_sha256=digest, **names)
    if not unchanged:
        figure["visual_check"] = False
    write_figure(folder, figure)
    message = f"렌더 완료 ({tool}): {names['svg']}, {names['png']}"
    return RenderResult(True, f"{message} ({note})" if note else message)
