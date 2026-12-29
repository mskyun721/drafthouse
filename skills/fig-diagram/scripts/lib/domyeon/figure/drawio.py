import base64
import html
import re
import zlib
from dataclasses import dataclass
from urllib.parse import unquote
from xml.etree import ElementTree  # noqa: S405 - DTD 가 있는 입력은 파싱 전에 거부

from domyeon.figure.model import TITLE_ID, Diagram, Edge, Group, Node, Shape, without_legend

_TAG = re.compile(r"<[^>]+>")
_WRAPPERS = ("object", "UserObject")
_CONTAINER_STYLES = ("swimlane", "group")


@dataclass(frozen=True)
class Place:
    """셀의 위치와 크기. 좌표는 부모 기준."""

    x: float
    y: float
    width: float
    height: float
    relative: bool


def inflate(payload: str) -> str:
    data = zlib.decompress(base64.b64decode(payload, validate=True), -15)
    return unquote(data.decode("utf-8"))


def parse_xml(text: str) -> ElementTree.Element:
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("DTD 선언")
    return ElementTree.fromstring(text)  # noqa: S314 - DTD 가 있는 입력은 위에서 거부


def page_model(diagram: ElementTree.Element) -> ElementTree.Element | None:
    model = diagram.find("mxGraphModel")
    if model is not None:
        return model
    payload = (diagram.text or "").strip()
    if not payload:
        return None
    try:
        model = parse_xml(inflate(payload))
    except (ValueError, zlib.error, ElementTree.ParseError):
        return None
    return model if model.tag == "mxGraphModel" else None


def first_model(text: str) -> ElementTree.Element | None:
    """첫 페이지의 모델. 형식 검사를 통과한 원본을 전제로 하고 읽지 못하면 None."""
    try:
        root = parse_xml(text)
    except (ValueError, ElementTree.ParseError):
        return None
    if root.tag == "mxGraphModel":
        return root
    diagram = root.find("diagram")
    return page_model(diagram) if diagram is not None else None


def _text(value: str | None) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", value or "")).split())


def style_parts(value: str | None) -> tuple[set[str], dict[str, str]]:
    flags, values = set(), {}
    for part in (value or "").split(";"):
        key, sep, item = part.strip().partition("=")
        if sep:
            values[key] = item
        elif key:
            flags.add(key)
    return flags, values


def _shape(flags: set[str], values: dict[str, str]) -> Shape:
    named = values.get("shape", "")
    if "rhombus" in flags or named.endswith("decision"):
        return "decision"
    if "ellipse" in flags or named.endswith("terminator") or ".start" in named:
        return "terminal"
    if values.get("rounded") == "1" and values.get("arcSize") == "50":
        return "terminal"  # draw.io 가 mermaid 의 시작·끝 도형을 바꾼 모양
    return "other"


def _place(cell: ElementTree.Element) -> Place | None:
    item = cell.find("mxGeometry")
    if item is None:
        return None
    try:
        x, y, width, height = (float(item.get(k) or 0) for k in ("x", "y", "width", "height"))
    except ValueError:
        return Place(0, 0, 0, 0, False)
    return Place(x, y, width, height, item.get("relative") == "1")


def cells_of(model: ElementTree.Element) -> list[dict]:
    root = model.find("root")
    cells = []
    for item in root if root is not None else ():
        cell = item.find("mxCell") if item.tag in _WRAPPERS else item
        if cell is None or cell.tag != "mxCell":
            continue
        label = item.get("label") if item.tag in _WRAPPERS else cell.get("value")
        flags, values = style_parts(cell.get("style"))
        cells.append(
            {
                "id": item.get("id") or "",
                "label": _text(label),
                "parent": cell.get("parent"),
                "vertex": cell.get("vertex") == "1",
                "edge": cell.get("edge") == "1",
                "source": cell.get("source"),
                "target": cell.get("target"),
                "flags": flags,
                "values": values,
                "at": _place(cell),
            }
        )
    return cells


def _edge(cell: dict, label: str) -> Edge | None:
    values = cell["values"]
    end = values.get("endArrow", "classic") != "none"
    start = values.get("startArrow", "none") != "none"
    source, target = cell["source"], cell["target"]
    if not source or not target:
        return None
    if start and not end:
        source, target, end = target, source, True
        start = False
    direction = "both" if start and end else "forward" if end else "none"
    return Edge(source, target, label, direction, dashed=values.get("dashed") == "1")


def parse_drawio(text: str) -> Diagram | None:
    model = first_model(text)
    if model is None:
        return None
    cells = cells_of(model)
    edge_ids = {c["id"] for c in cells if c["edge"]}
    vertices = [c for c in cells if c["vertex"] and c["parent"] not in edge_ids]
    edge_labels: dict[str, list[str]] = {}
    for cell in cells:
        if cell["vertex"] and cell["parent"] in edge_ids and cell["label"]:
            edge_labels.setdefault(cell["parent"], []).append(cell["label"])
    vertex_ids = {c["id"] for c in vertices}
    parents = {c["parent"] for c in vertices if c["parent"] in vertex_ids}
    containers = {
        c["id"]
        for c in vertices
        if c["id"] in parents
        or c["values"].get("container") == "1"
        or c["flags"] & set(_CONTAINER_STYLES)
    }

    def owner(cell: dict) -> str | None:
        return cell["parent"] if cell["parent"] in containers else None

    title = next((c["label"] for c in vertices if c["id"] == TITLE_ID), "")
    groups = [Group(c["id"], c["label"], owner(c)) for c in vertices if c["id"] in containers]
    nodes = [
        Node(c["id"], c["label"], _shape(c["flags"], c["values"]), owner(c))
        for c in vertices
        if c["id"] not in containers and ("text" not in c["flags"] or c["id"] == TITLE_ID)
    ]
    edges, dangling = [], []
    for cell in cells:
        if not cell["edge"]:
            continue
        labels = [cell["label"], *edge_labels.get(cell["id"], [])]
        edge = _edge(cell, " ".join(label for label in labels if label))
        if edge is None:
            dangling.append(cell["id"])
        else:
            edges.append(edge)
    kept_nodes, kept_edges, kept_groups, has_legend = without_legend(nodes, edges, groups)
    return Diagram(
        kept_nodes, kept_edges, kept_groups, title, has_legend, "drawio", dangling=tuple(dangling)
    )
