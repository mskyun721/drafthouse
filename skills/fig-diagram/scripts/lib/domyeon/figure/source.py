import re
from pathlib import Path
from xml.etree import ElementTree  # noqa: S405 - 파싱은 drawio.parse_xml 이 DTD 를 거부한 뒤 수행

from domyeon.figure.bundle import SOURCE_TYPES
from domyeon.figure.drawio import page_model, parse_xml
from domyeon.findings import Finding

NAME = "원본"

MERMAID_HEADERS = frozenset(
    {
        "flowchart", "graph", "sequenceDiagram", "classDiagram", "stateDiagram",
        "stateDiagram-v2", "erDiagram", "journey", "gantt", "pie", "quadrantChart",
        "requirementDiagram", "gitGraph", "C4Context", "C4Container", "C4Component",
        "C4Dynamic", "C4Deployment", "mindmap", "timeline", "zenuml", "sankey",
        "sankey-beta", "xychart", "xychart-beta", "block", "block-beta", "packet",
        "packet-beta", "kanban", "architecture", "architecture-beta", "radar-beta",
        "treemap", "treemap-beta",
    }
)  # fmt: skip

_TOKEN = re.compile(r"[A-Za-z0-9-]+")


def _error(message: str) -> list[Finding]:
    return [Finding("error", NAME, message)]


def mermaid_body(text: str) -> list[str] | None:
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        try:
            end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
        except StopIteration:
            return None
        lines = lines[end + 1 :]
    return [line for line in lines if line.strip() and not line.strip().startswith("%%")]


def mermaid_header(body: list[str]) -> str:
    match = _TOKEN.match(body[0].strip())
    return match.group(0) if match else ""


def check_mermaid(text: str) -> list[Finding]:
    body = mermaid_body(text)
    if body is None:
        return _error("mermaid 머리말 블록(---)이 닫히지 않음")
    if not body:
        return _error("mermaid 내용 없음")
    header = mermaid_header(body)
    if header not in MERMAID_HEADERS:
        return _error(f"mermaid 다이어그램 선언을 알 수 없음: {body[0].strip()[:40]}")
    if len(body) == 1 and body[0].strip() == header:
        return _error(f"mermaid 선언({header}) 뒤에 내용 없음")
    return [Finding("ok", NAME, f"mermaid {header} (선언만 검사, 문법은 mmdc 렌더로 확인)")]


def check_drawio(text: str) -> list[Finding]:
    try:
        root = parse_xml(text)
    except ValueError:
        return _error("draw.io 파일에 DTD 선언이 있음")
    except ElementTree.ParseError as exc:
        return _error(f"draw.io XML 을 읽을 수 없음: {exc}")
    if root.tag == "mxGraphModel":
        return [Finding("ok", NAME, "draw.io 모델 1개")]
    if root.tag != "mxfile":
        return _error(f"draw.io 최상위 요소가 mxfile 이 아님: {root.tag}")
    diagrams = root.findall("diagram")
    if not diagrams:
        return _error("draw.io 페이지(diagram) 없음")
    broken = [index for index, diagram in enumerate(diagrams, 1) if page_model(diagram) is None]
    if broken:
        return _error(f"draw.io 페이지 {', '.join(map(str, broken))} 에 모델(mxGraphModel) 없음")
    findings = [Finding("ok", NAME, f"draw.io 페이지 {len(diagrams)}개")]
    if len(diagrams) > 1:
        findings.append(Finding("warn", NAME, "페이지가 여러 개: 첫 페이지만 렌더"))
    return findings


def check_source(path: Path) -> list[Finding]:
    kind = SOURCE_TYPES.get(path.suffix)
    if kind is None:
        return _error(f"지원하지 않는 원본 형식: {path.name} (지원: {', '.join(SOURCE_TYPES)})")
    if not path.is_file():
        return _error(f"원본 파일 없음: {path.name}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return _error(f"원본을 UTF-8 로 읽을 수 없음: {path.name}")
    return check_mermaid(text) if kind == "mermaid" else check_drawio(text)
