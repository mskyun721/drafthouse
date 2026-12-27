import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from domyeon import __version__
from domyeon.config import CONFIG_NAME, find_config
from domyeon.errors import DomyeonError
from domyeon.figure.bundle import KINDS, SOURCE_TYPES
from domyeon.figure.render import TOOLS, XVFB, no_display
from domyeon.findings import Finding

MIN_PYTHON = (3, 10)
BODY_LINE_LIMIT = 500


def skill_dir() -> Path:
    return Path(__file__).resolve().parents[3]


def _runtime() -> list[Finding]:
    found = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info < MIN_PYTHON:
        need = ".".join(map(str, MIN_PYTHON))
        return [Finding("error", "실행 환경", f"Python {found}: {need} 이상 필요")]
    return [Finding("ok", "실행 환경", f"Python {found}, domyeon {__version__}")]


def _skill(folder: Path) -> list[Finding]:
    name = "스킬"
    body = folder / "SKILL.md"
    if not body.is_file():
        return [Finding("error", name, f"SKILL.md 없음: {folder}")]
    findings = []
    lines = len(body.read_text(encoding="utf-8").splitlines())
    if lines > BODY_LINE_LIMIT:
        findings.append(Finding("warn", name, f"SKILL.md {lines}줄: {BODY_LINE_LIMIT}줄 초과"))
    missing = [kind for kind in KINDS if not (folder / "references/kinds" / f"{kind}.md").is_file()]
    if missing:
        findings.append(Finding("error", name, f"종류별 문서 없음: {', '.join(missing)}"))
    return findings or [Finding("ok", name, f"{folder.name}: 본문과 종류별 문서 {len(KINDS)}개")]


def _config(root: Path) -> list[Finding]:
    try:
        config = find_config(root)
    except DomyeonError as exc:
        return [Finding("error", "설정", str(exc))]
    start = root.resolve()
    exists = any((folder / CONFIG_NAME).is_file() for folder in (start, *start.parents))
    source = CONFIG_NAME if exists else f"{CONFIG_NAME} 없음, 기본값 사용"
    message = (
        f"{source}: 묶음 위치 {config.figures_dir}, 요소 수 상한 {config.max_elements}, "
        f"본문 폭 {config.body_width_px}px"
    )
    return [Finding("ok", "설정", message)]


def _render_tools(which: Callable[[str], str | None]) -> list[Finding]:
    name = "렌더 도구"
    findings = []
    for suffix, kind in SOURCE_TYPES.items():
        tools = TOOLS[suffix]
        found = next((tool for tool in tools if which(tool)), None)
        if found is None:
            missing = " 또는 ".join(tools)
            findings.append(Finding("warn", name, f"{missing} 없음: {kind} 원본은 렌더 안 함"))
        elif found != tools[0]:
            message = f"{tools[0]} 없음: {kind} 원본은 {found} 로 렌더 (문법 오류를 잡지 못함)"
            findings.append(Finding("warn", name, message))
        else:
            findings.append(Finding("ok", name, f"{found}: {kind} 렌더 가능"))
    if which("drawio") and no_display():
        if which(XVFB):
            findings.append(Finding("ok", name, f"화면 없는 환경: drawio 를 {XVFB} 로 실행"))
        else:
            message = f"화면 없는 환경에 {XVFB} 없음: drawio 렌더 실패 (xvfb 설치)"
            findings.append(Finding("warn", name, message))
    return findings


def run_doctor(
    root: Path,
    which: Callable[[str], str | None] = shutil.which,
    folder: Path | None = None,
) -> list[Finding]:
    return [*_runtime(), *_skill(folder or skill_dir()), *_config(root), *_render_tools(which)]
