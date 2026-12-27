import re
from collections import Counter
from pathlib import Path

from domyeon.config import Config
from domyeon.findings import Finding

NAME = "글자"

_ROOT = re.compile(r"<svg\b[^>]*>")
_VIEWBOX = re.compile(r'viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)')
_WIDTH = re.compile(r'\swidth="([\d.]+)(?:px)?"')
_FONT = re.compile(r"font-size\s*[:=]\s*[\"']?\s*([\d.]+)\s*px")


def _number(pattern: re.Pattern, text: str) -> float:
    match = pattern.search(text)
    try:
        return float(match.group(1)) if match else 0.0
    except ValueError:
        return 0.0


def measure(svg: str) -> tuple[float, float]:
    """(그림 폭, 가장 많이 쓰인 글자 크기). 알 수 없으면 0."""
    root = _ROOT.search(svg)
    head = root.group(0) if root else ""
    width = _number(_VIEWBOX, head) or _number(_WIDTH, head)
    sizes = Counter()
    for value in _FONT.findall(svg):
        try:
            size = float(value)
        except ValueError:
            continue
        if size > 0:
            sizes[size] += 1
    if not sizes:
        return width, 0.0
    top = max(sizes.values())
    return width, min(size for size, count in sizes.items() if count == top)


def check_legibility(svg_path: Path, config: Config) -> list[Finding]:
    try:
        width, font = measure(svg_path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []
    if not width or not font:
        return [Finding("warn", NAME, "SVG 에서 폭이나 글자 크기를 읽지 못함")]
    scaled = font * min(1.0, config.body_width_px / width)
    summary = (
        f"본문 폭 {config.body_width_px}px 에서 글자 약 {scaled:.1f}px (그림 폭 {width:.0f}px)"
    )
    if scaled < config.min_font_px:
        return [
            Finding(
                "warn", NAME, f"{summary}: 최소 {config.min_font_px}px 미만, 분할이나 배치 변경"
            )
        ]
    return [Finding("ok", NAME, summary)]
