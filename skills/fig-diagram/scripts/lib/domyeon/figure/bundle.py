import hashlib
import json
import re
from pathlib import Path

from domyeon.errors import DomyeonError
from domyeon.paths import write_atomic

FIGURE_NAME = "figure.json"
FORMAT_VERSION = 1
KINDS = (
    "flowchart",
    "swimlane",
    "erd",
    "software-architecture",
    "system-architecture",
    "network-architecture",
)
SOURCE_TYPES = {".mmd": "mermaid", ".drawio": "draw.io"}

LEVELS = ("context", "container", "component", "deployment")
ARCHITECTURE_KINDS = ("software-architecture", "system-architecture", "network-architecture")

_OPTIONAL_STRINGS = ("level", "subject")
_STRINGS = ("kind", "title", "alt", "caption", "source")
_STRING_LISTS = ("evidence", "assumptions")
_RENDER_STRINGS = ("tool", "note", "source_sha256")
_OUTPUTS = ("svg", "png")
# 근거 파일을 마지막으로 대조한 시점의 해시. domyeon record 가 기록
EVIDENCE_RECORD = "evidence_sha256"
_SHA256 = re.compile(r"[0-9a-f]{64}")


def plain_name(value: object) -> bool:
    return (
        isinstance(value, str)
        and value not in ("", ".", "..")
        and "/" not in value
        and "\\" not in value
    )


def new_figure(source: str) -> dict:
    return {
        "format_version": FORMAT_VERSION,
        "kind": "",
        "title": "",
        "alt": "",
        "caption": "",
        "source": source,
        "elements": [],
        "evidence": [],
        "assumptions": [],
        "render": {
            "rendered": False,
            "tool": "",
            "note": "",
            "source_sha256": "",
            "svg": None,
            "png": None,
        },
        "visual_check": False,
    }


def _elements(value: object) -> list[str]:
    if not isinstance(value, list):
        return ["elements: 목록이 아님"]
    problems = []
    seen = set()
    for index, item in enumerate(value):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            problems.append(f"elements[{index}]: id 없음")
            continue
        if not isinstance(item.get("name", ""), str):
            problems.append(f"elements[{index}]: name 이 문자열이 아님")
        if item["id"] in seen:
            problems.append(f"elements: 식별자 중복 {item['id']}")
        seen.add(item["id"])
    return problems


def _render(value: object) -> list[str]:
    if not isinstance(value, dict):
        return ["render: 객체가 아님"]
    problems = []
    if not isinstance(value.get("rendered"), bool):
        problems.append("render.rendered: 참·거짓이 아님")
    problems.extend(
        f"render.{key}: 문자열이 아님"
        for key in _RENDER_STRINGS
        if not isinstance(value.get(key), str)
    )
    problems.extend(
        f"render.{key}: 파일 이름이 아님"
        for key in _OUTPUTS
        if value.get(key) is not None and not plain_name(value.get(key))
    )
    return problems


def _evidence_record(value: object) -> list[str]:
    if not isinstance(value, dict):
        return [f"{EVIDENCE_RECORD}: 객체가 아님"]
    bad = [k for k, v in value.items() if not isinstance(v, str) or not _SHA256.fullmatch(v)]
    return (
        [f"{EVIDENCE_RECORD}: SHA-256 이 아닌 값 {len(bad)}개 (domyeon record 로 기록)"]
        if bad
        else []
    )


def structure_problems(raw: object) -> list[str]:
    """형식 버전 1 의 필드와 타입만 확인. 값의 의미는 check 가 판정."""
    if not isinstance(raw, dict):
        return ["최상위가 객체가 아님"]
    version = raw.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return ["format_version: 1 이상의 정수가 아님"]
    if version > FORMAT_VERSION:
        return [f"format_version {version}: 지원하지 않는 형식 버전 (지원: {FORMAT_VERSION})"]
    problems = [f"{key}: 문자열이 아님" for key in _STRINGS if not isinstance(raw.get(key), str)]
    problems.extend(
        f"{key}: 문자열이 아님"
        for key in _OPTIONAL_STRINGS
        if key in raw and not isinstance(raw[key], str)
    )
    for key in _STRING_LISTS:
        value = raw.get(key)
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            problems.append(f"{key}: 문자열 목록이 아님")
    if EVIDENCE_RECORD in raw:
        problems.extend(_evidence_record(raw[EVIDENCE_RECORD]))
    problems.extend(_elements(raw.get("elements")))
    problems.extend(_render(raw.get("render")))
    if not isinstance(raw.get("visual_check"), bool):
        problems.append("visual_check: 참·거짓이 아님")
    return problems


def read_raw(folder: Path) -> object | None:
    path = folder / FIGURE_NAME
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DomyeonError(f"{FIGURE_NAME} 을 읽을 수 없음") from exc


def write_figure(folder: Path, figure: dict) -> None:
    text = json.dumps(figure, ensure_ascii=False, indent=2) + "\n"
    write_atomic(folder / FIGURE_NAME, text.encode("utf-8"))


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
