"""mermaid 원본의 기본 그림 스타일.

draw.io 가 mermaid 에서 만든 XML 의 색, 글꼴, 도형 크기, 간격, 선 경로를 바꾼다.
원본 파일은 바꾸지 않는다.
"""

import json
import math
import re
from dataclasses import dataclass, field
from itertools import combinations
from xml.etree import ElementTree  # noqa: S405 - 파싱은 drawio.parse_xml 이 DTD 를 거부한 뒤 수행

from domyeon.figure.drawio import parse_xml, style_parts
from domyeon.figure.mermaid import FLOWCHART_HEADERS
from domyeon.figure.model import LEGEND_ID
from domyeon.figure.route import Link, Rect, Route, Scene, route_links
from domyeon.figure.source import mermaid_body, mermaid_header

FONT = "Pretendard,Apple SD Gothic Neo,Noto Sans KR,Noto Sans CJK KR,Malgun Gothic,sans-serif"
FONT_PX, LABEL_PX, TITLE_PX, GROUP_PX = 14, 12, 20, 13
LINE_PX = 19

_BASE = f"fontFamily={FONT};fontSize={FONT_PX};html=1;whiteSpace=wrap;"
_FRAME = (
    "rounded=1;absoluteArcSize=1;arcSize=20;container=1;collapsible=0;verticalAlign=top;"
    "align=left;spacingLeft=12;spacingTop=6;strokeColor=#CBD5E1;fontStyle=1;"
)
_COLORS = {
    "step": "fillColor=#FFFFFF;strokeColor=#94A3B8;strokeWidth=1.2;fontColor=#1E293B;",
    "terminal": "fillColor=#1E3A5F;strokeColor=#1E3A5F;fontColor=#FFFFFF;fontStyle=1;",
    "decision": "fillColor=#FFF7E6;strokeColor=#E0A030;strokeWidth=1.2;fontColor=#5C3B00;",
    "store": "fillColor=#E8F5F2;strokeColor=#3B9C88;strokeWidth=1.2;fontColor=#134E42;",
}
_COLORS |= {"circle": _COLORS["terminal"], "other": _COLORS["step"]}
_SHAPES = {
    "step": "rounded=1;absoluteArcSize=1;arcSize=16;",
    "terminal": "rounded=1;arcSize=50;",
    "decision": "rhombus;",
    "store": "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=9;",
}
_GROUP = _BASE + _FRAME + f"fillColor=#F8FAFC;fontColor=#475569;fontSize={GROUP_PX};"
_LEGEND = _BASE + _FRAME + f"fillColor=none;dashed=1;fontColor=#64748B;fontSize={LABEL_PX};"
_TITLE = (
    f"text;html=1;align=left;verticalAlign=middle;fontFamily={FONT};fontSize={TITLE_PX};"
    "fontStyle=1;fontColor=#0F172A;"
)
_EDGE = (
    f"rounded=1;arcSize=12;html=1;endFill=1;strokeColor=#64748B;fontFamily={FONT};"
    f"fontSize={LABEL_PX};fontColor=#334155;labelBackgroundColor=#FFFFFF;"
)
_TABLE = {"fillColor": "#E8EEF6", "strokeColor": "#94A3B8", "fontColor": "#1E3A5F"}
_ROW = {"fillColor": "#FFFFFF", "strokeColor": "#CBD5E1", "fontColor": "#1E293B"}
# 원본의 선 모양 가운데 뜻이 있어 남기는 것
_KEEP_EDGE = ("dashed", "dashPattern", "startArrow", "endArrow", "startSize", "endSize")
_LOOKS = ("fillColor", "strokeColor", "strokeWidth", "fontColor", "fontFamily", "fontSize")

_BREAK = re.compile(r"<br\s*/?>|\n", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_OWN_LOOK = re.compile(r"^\s*(?:classDef|class|style|linkStyle)\s|:::|^\s*%%\{", re.MULTILINE)
_OWN_CONFIG = re.compile(r"^(?:config|theme)\s*:", re.MULTILINE)
_MARGIN = {"side": 24.0, "top": 42.0, "bottom": 22.0}

MMDC_CONFIG = json.dumps(
    {
        "theme": "base",
        "themeVariables": {
            "fontFamily": FONT,
            "fontSize": f"{FONT_PX}px",
            "primaryColor": "#FFFFFF",
            "primaryBorderColor": "#94A3B8",
            "primaryTextColor": "#1E293B",
            "lineColor": "#64748B",
            "clusterBkg": "#F8FAFC",
            "clusterBorder": "#CBD5E1",
            "edgeLabelBackground": "#FFFFFF",
            "titleColor": "#0F172A",
        },
        "flowchart": {"curve": "linear"},
    }
)


def has_own_look(source: str) -> bool:
    """원본이 색이나 테마를 직접 정했는가. 이 경우 스타일을 바꾸지 않는다."""
    head = source.split("---", 2)[1] if source.lstrip().startswith("---") else ""
    return bool(_OWN_LOOK.search(source) or _OWN_CONFIG.search(head))


def styles_source(source: str) -> bool:
    """기본 스타일을 입힐 원본인가."""
    header = mermaid_header(mermaid_body(source) or [""])
    return header in (*FLOWCHART_HEADERS, "erDiagram") and not has_own_look(source)


@dataclass
class _Item:
    holder: ElementTree.Element  # 이름과 식별자가 있는 요소
    cell: ElementTree.Element

    @property
    def label(self) -> str:
        return self.holder.get("label") or self.holder.get("value") or ""

    @property
    def name(self) -> str:
        return (self.holder.get("mermaidId") or "").partition(":")[2]


@dataclass
class _Sheet:
    items: dict[str, _Item]
    kinds: dict[str, str] = field(default_factory=dict)  # 요소
    groups: list[str] = field(default_factory=list)  # 바깥 묶음부터
    legend: str | None = None
    samples: list[str] = field(default_factory=list)
    title: str | None = None
    edges: list[str] = field(default_factory=list)
    sample_edges: list[str] = field(default_factory=list)
    boxes: dict[str, Rect] = field(default_factory=dict)

    def parent(self, item: str) -> str:
        return self.items[item].cell.get("parent") or ""

    def ends(self, edge: str) -> tuple[str, str]:
        cell = self.items[edge].cell
        return cell.get("source") or "", cell.get("target") or ""

    @property
    def is_erd(self) -> bool:
        return "table" in self.kinds.values()


def _lines(label: str) -> list[str]:
    return [_TAG.sub("", line).strip() for line in _BREAK.split(label)]


def text_width(text: str, size: float = FONT_PX) -> float:
    """글자 폭의 어림값. 한글은 글자 크기, 그 밖은 그 0.56배."""
    return sum(size * (1.0 if ord(char) > 0x2E80 else 0.56) for char in text)


def _label_width(label: str, size: float = FONT_PX) -> float:
    return max(text_width(line, size) for line in _lines(label))


def _kind(cell: ElementTree.Element) -> str:
    flags, values = style_parts(cell.get("style"))
    shape = values.get("shape")
    if "rhombus" in flags:
        return "decision"
    if "ellipse" in flags:
        return "circle"
    if shape == "cylinder3":
        return "store"
    if shape == "table":
        return "table"
    if values.get("rounded") == "1" and values.get("arcSize") == "50":
        return "terminal"
    return "other" if shape else "step"


def _geometry(cell: ElementTree.Element) -> Rect:
    item = cell.find("mxGeometry")
    if item is None:
        return 0.0, 0.0, 0.0, 0.0
    x, y, w, h = (float(item.get(key) or 0) for key in ("x", "y", "width", "height"))
    return x, y, w, h


def _read(root: ElementTree.Element) -> _Sheet | None:
    items = {}
    for holder in root:
        cell = holder if holder.tag == "mxCell" else holder.find("mxCell")
        if cell is not None:
            items[holder.get("id") or ""] = _Item(holder, cell)
    sheet = _Sheet(items)
    for name, item in items.items():
        if item.cell.get("edge") == "1":
            sheet.edges.append(name)
        elif item.cell.get("vertex") == "1":
            if (item.cell.get("style") or "").startswith("text;"):
                sheet.title = sheet.title or name
            elif item.name:
                sheet.kinds[name] = _kind(item.cell)
    parents = {sheet.parent(i) for i in sheet.kinds} & set(sheet.kinds)
    sheet.groups = [i for i in sheet.kinds if i in parents]
    for group in sheet.groups:
        del sheet.kinds[group]
    if not sheet.kinds:
        return None
    for name in (*sheet.groups, *sheet.kinds):
        x, y, w, h = _geometry(items[name].cell)
        above = sheet.parent(name)
        while above in sheet.groups:
            dx, dy, _, _ = _geometry(items[above].cell)
            x, y, above = x + dx, y + dy, sheet.parent(above)
        sheet.boxes[name] = (x, y, w, h)
    sheet.groups.sort(key=lambda g: _depth(sheet, g))
    _take_legend(sheet)
    return sheet if sheet.kinds else None


def _depth(sheet: _Sheet, item: str) -> int:
    depth = 0
    while (item := sheet.parent(item)) in sheet.groups:
        depth += 1
    return depth


def _take_legend(sheet: _Sheet) -> None:
    """범례를 본문에서 떼어 낸다. 본문과 이어지거나 안에 묶음이 있으면 보통 묶음으로 둔다."""
    legend = next((g for g in sheet.groups if sheet.items[g].name == LEGEND_ID), None)
    if legend is None or any(sheet.parent(g) == legend for g in sheet.groups):
        return
    samples = {i for i in sheet.kinds if sheet.parent(i) == legend}
    inside = [e for e in sheet.edges if set(sheet.ends(e)) <= samples]
    touching = [e for e in sheet.edges if set(sheet.ends(e)) & (samples | {legend})]
    if len(inside) != len(touching) or not set(sheet.kinds) - samples:
        return
    sheet.legend = legend
    sheet.samples = [i for i in sheet.kinds if i in samples]
    sheet.sample_edges = inside
    sheet.edges = [e for e in sheet.edges if e not in inside]
    sheet.groups.remove(legend)


def _size(kind: str, label: str, now: Rect) -> tuple[float, float]:
    """글자에 맞춘 도형 크기."""
    wide = _label_width(label)

    def rows(room: float) -> int:
        return sum(max(1, math.ceil(text_width(line) / room)) for line in _lines(label))

    if kind == "step":
        width = min(max(120.0, wide + 36), max(260.0, now[2]))
        return width, 44.0 + LINE_PX * (rows(width - 20) - 1)
    if kind == "terminal":
        width = min(max(96.0, wide + 40), max(260.0, now[2]))
        return width, 38.0 + LINE_PX * (rows(width - 30) - 1)
    if kind == "decision":
        width = min(max(150.0, wide * 1.5 + 44), 300.0)
        return width, 76.0 + 28 * (rows(width * 0.62) - 1)
    if kind == "store":
        width = min(max(100.0, wide + 34), max(240.0, now[2]))
        return width, 62.0 + LINE_PX * (rows(width - 20) - 1)
    return now[2], now[3]


def _align(boxes: dict[str, Rect]) -> None:
    """거의 같은 줄에 있는 도형의 중심을 맞춘다."""
    for axis in (0, 1):
        last = None
        for middle, name in sorted((b[axis] + b[axis + 2] / 2, n) for n, b in boxes.items()):
            if last is not None and middle - last <= 5:
                box = list(boxes[name])
                box[axis] += last - middle
                boxes[name] = tuple(box)
            else:
                last = middle


def _bands(boxes: dict[str, Rect], axis: int) -> list[list[float]]:
    """도형이 차지하는 띠. 띠와 띠 사이는 그림 전체를 가로지르는 빈 곳이다."""
    bands: list[list[float]] = []
    for low, high in sorted((b[axis], b[axis] + b[axis + 2]) for b in boxes.values()):
        if bands and low <= bands[-1][1]:
            bands[-1][1] = max(bands[-1][1], high)
        else:
            bands.append([low, high])
    return bands


def _squeeze(
    boxes: dict[str, Rect],
    borders: list[Rect],
    axis: int,
    gap: float,
    names: list[tuple[str, str, float]],
) -> None:
    """빈 띠를 gap 까지 줄인다. 묶음 테두리와 이웃한 띠를 잇는 선의 글자만큼 더 둔다."""
    bands = _bands(boxes, axis)

    def band(item: str) -> int:
        return next(i for i, (_, high) in enumerate(bands) if boxes[item][axis] <= high)

    room = [0.0] * len(bands)
    for source, target, width in names:
        if source in boxes and target in boxes:
            first, second = sorted((band(source), band(target)))
            if second == first + 1:
                room[first] = max(room[first], width)
    cuts = []
    edges = [v for b in borders for v in (b[axis], b[axis] + b[axis + 2])]
    for index, ((_, low), (high, _)) in enumerate(zip(bands, bands[1:], strict=False)):
        wanted = gap + room[index] + 34 * sum(low <= v <= high for v in edges)
        cuts.append((high, max(0.0, high - low - wanted)))
    for name, box in boxes.items():
        moved = list(box)
        moved[axis] -= sum(cut for at, cut in cuts if box[axis] >= at)
        boxes[name] = tuple(moved)


def _hug(sheet: _Sheet, boxes: dict[str, Rect]) -> dict[str, Rect]:
    """묶음을 안의 요소에 맞춘다. 안쪽 묶음부터."""
    found: dict[str, Rect] = {}
    for group in reversed(sheet.groups):
        inside = [b for i, b in (boxes | found).items() if sheet.parent(i) == group]
        left = min(b[0] for b in inside) - _MARGIN["side"]
        top = min(b[1] for b in inside) - _MARGIN["top"]
        right = max(b[0] + b[2] for b in inside) + _MARGIN["side"]
        bottom = max(b[1] + b[3] for b in inside) + _MARGIN["bottom"]
        name = 2.0 * math.ceil(_label_width(sheet.items[group].label, GROUP_PX) / 2) + 32
        found[group] = (left, top, max(right - left, name), bottom - top)
    return found


def _crowded(sheet: _Sheet, boxes: dict[str, Rect], groups: dict[str, Rect]) -> bool:
    def inside(item: str, group: str) -> bool:
        while (item := sheet.parent(item)) in groups:
            if item == group:
                return True
        return False

    everything = boxes | groups
    for one, two in combinations(everything, 2):
        if inside(one, two) or inside(two, one):
            continue
        a, b = everything[one], everything[two]
        if all(a[i] < b[i] + b[i + 2] + 16 and b[i] < a[i] + a[i + 2] + 16 for i in (0, 1)):
            return True
    return False


def _reads_sideways(sheet: _Sheet) -> bool:
    across = down = 0.0
    for edge in sheet.edges:
        a, b = (sheet.boxes[end] for end in sheet.ends(edge))
        across += abs(a[0] + a[2] / 2 - b[0] - b[2] / 2)
        down += abs(a[1] + a[3] / 2 - b[1] - b[3] / 2)
    return across > down


def _arrange(sheet: _Sheet, sideways: bool) -> bool:
    """도형 크기와 간격을 정해 sheet.boxes 에 적는다. 겹치지 않게 놓지 못하면 False."""
    names = [(*sheet.ends(e), _label_width(sheet.items[e].label, LABEL_PX)) for e in sheet.edges]
    if sheet.is_erd:
        gaps = (76.0 if sideways else 70.0, 60.0 if sideways else 84.0)
    else:
        gaps = (48.0 if sideways else 60.0, 46.0)
    for scale in (1.0, 1.2, 1.45, 1.75, 2.1, 2.6, 3.2):
        boxes = {}
        for name, kind in sheet.kinds.items():
            x, y, w, h = sheet.boxes[name]
            wide, high = _size(kind, sheet.items[name].label, sheet.boxes[name])
            middle = ((x + w / 2) * scale, (y + h / 2) * scale)
            wide, high = 2.0 * math.ceil(wide / 2), 2.0 * math.ceil(high / 2)
            boxes[name] = (middle[0] - wide / 2, middle[1] - high / 2, wide, high)
        _align(boxes)
        for axis in (1, 0):
            borders = list(_hug(sheet, boxes).values())
            _squeeze(boxes, borders, axis, gaps[axis], names if sideways and axis == 0 else [])
        # 정수 좌표에 놓아야 곧은 선이 조금씩 기울지 않음
        boxes = {
            n: (math.floor(x + 0.5), math.floor(y + 0.5), w, h) for n, (x, y, w, h) in boxes.items()
        }
        groups = _hug(sheet, boxes)
        if not _crowded(sheet, boxes, groups):
            sheet.boxes.update(boxes | groups)
            return True
    return False


def _place(item: _Item, box: Rect, origin: Rect | None = None) -> None:
    x, y, w, h = box
    if origin:
        x, y = x - origin[0], y - origin[1]
    geometry = item.cell.find("mxGeometry")
    for key, value in zip(("x", "y", "width", "height"), (x, y, w, h), strict=True):
        geometry.set(key, f"{value:.1f}")


def _restyle(cell: ElementTree.Element, looks: dict[str, str]) -> None:
    """도형을 정하는 값은 두고 looks 만 바꾼다."""
    parts = [p for p in (cell.get("style") or "").split(";") if p]
    kept = [p for p in parts if p.partition("=")[0] not in looks]
    cell.set("style", ";".join([*kept, *(f"{k}={v}" for k, v in looks.items())]) + ";")


def _paint(item: _Item, kind: str) -> None:
    if kind in _SHAPES:
        item.cell.set("style", _BASE + _SHAPES[kind] + _COLORS[kind])
        return
    _, looks = style_parts(_COLORS[kind])
    _restyle(item.cell, {"fontFamily": FONT, "fontSize": str(FONT_PX), **looks})


def _paint_table(sheet: _Sheet, table: str) -> None:
    font = {"fontFamily": FONT, "fontSize": str(FONT_PX)}
    _restyle(sheet.items[table].cell, {**font, **_TABLE, "fontStyle": "1"})
    for row, item in sheet.items.items():
        if sheet.parent(row) != table or item.cell.get("vertex") != "1":
            continue
        _restyle(item.cell, {k: _ROW[k] for k in ("fillColor", "strokeColor")})
        for column in sheet.items.values():
            if column.cell.get("parent") == row:
                _restyle(column.cell, {**font, **_ROW, "fillColor": "none"})


def _edge_style(cell: ElementTree.Element) -> str:
    _, values = style_parts(cell.get("style"))
    kept = "".join(f"{key}={values[key]};" for key in _KEEP_EDGE if key in values)
    thick = float(values.get("strokeWidth") or 1) > 2
    hidden = "strokeColor=none;" if values.get("strokeColor") == "none" else ""
    return f"{_EDGE}{kept}strokeWidth={2.6 if thick else 1.3};{hidden}"


def _anchor(name: str, side: str, at: float) -> str:
    x, y = {"b": (at, 1), "t": (at, 0), "l": (0, at), "r": (1, at)}[side]
    return f"{name}X={x};{name}Y={y};{name}Perimeter=1;"


def _draw_edge(item: _Item, route: Route) -> None:
    cell = item.cell
    cell.set("style", _edge_style(cell) + _anchor("exit", *route.leave))
    cell.set("style", cell.get("style") + _anchor("entry", *route.enter))
    cell.set("parent", "1")
    geometry = cell.find("mxGeometry")
    if geometry is None:
        geometry = ElementTree.SubElement(cell, "mxGeometry")
    for child in list(geometry):
        geometry.remove(child)
    geometry.attrib.clear()
    geometry.set("relative", "1")
    geometry.set("as", "geometry")
    if route.label_at is not None:
        geometry.set("x", f"{2 * route.label_at - 1:.3f}")
    if len(route.points) > 2:
        points = ElementTree.SubElement(geometry, "Array", {"as": "points"})
        for x, y in route.points[1:-1]:
            ElementTree.SubElement(points, "mxPoint", x=f"{x:.1f}", y=f"{y:.1f}")


def _draw_legend(sheet: _Sheet, left: float, top: float, width: float) -> None:
    follows = {sheet.ends(edge): edge for edge in sheet.sample_edges}
    x, y, right, before = 14.0, 32.0, 0.0, ""
    for sample in sheet.samples:
        item, kind = sheet.items[sample], sheet.kinds.pop(sample)
        wide = _label_width(item.label, LABEL_PX) + (60 if kind == "decision" else 28)
        rows = len(_lines(item.label)) - 1
        high = (46.0 if kind == "store" else 32.0) + 16 * rows
        if kind in ("circle", "other", "table"):
            _, _, wide, high = sheet.boxes[sample]
        linked = follows.get((before, sample)) or follows.get((sample, before))
        if linked:
            x += _label_width(sheet.items[linked].label, LABEL_PX) + 36
        elif before and x + wide > max(width, 360):
            x, y = 14.0, y + 60
        _paint(item, kind)
        _restyle(item.cell, {"fontSize": str(LABEL_PX)})
        _place(item, (x, y + max(0.0, (46 - high) / 2), wide, high))
        x += wide + 14
        right, before = max(right, x), sample
    for edge in sheet.sample_edges:
        source, target = sheet.ends(edge)
        ahead = sheet.samples.index(source) < sheet.samples.index(target)
        sides = ("r", "l") if ahead else ("l", "r")
        _draw_edge(sheet.items[edge], Route((), (sides[0], 0.5), (sides[1], 0.5)))
    legend = sheet.items[sheet.legend]
    legend.cell.set("style", _LEGEND)
    tallest = max((_geometry(sheet.items[s].cell)[3] for s in sheet.samples), default=46.0)
    _place(legend, (left, top, max(right, 80.0), y + max(46.0, tallest) + 12))


def _draw(sheet: _Sheet, routes: dict[str, Route]) -> None:
    for group in sheet.groups:
        sheet.items[group].cell.set("style", _GROUP)
        _place(sheet.items[group], sheet.boxes[group], sheet.boxes.get(sheet.parent(group)))
    drawn = [n for n in sheet.kinds if n not in sheet.samples]
    for name in drawn:
        if sheet.kinds[name] == "table":
            _paint_table(sheet, name)
            # 표의 크기는 안의 줄과 맞아야 하므로 원래 값을 씀
            _, _, wide, high = _geometry(sheet.items[name].cell)
            sheet.boxes[name] = (*sheet.boxes[name][:2], wide, high)
        else:
            _paint(sheet.items[name], sheet.kinds[name])
        _place(sheet.items[name], sheet.boxes[name], sheet.boxes.get(sheet.parent(name)))
    for edge, route in routes.items():
        _draw_edge(sheet.items[edge], route)
    boxes = [sheet.boxes[n] for n in (*drawn, *sheet.groups)]
    points = [p for route in routes.values() for p in route.points]
    left = min([b[0] for b in boxes] + [p[0] for p in points])
    top = min([b[1] for b in boxes] + [p[1] for p in points])
    right = max([b[0] + b[2] for b in boxes] + [p[0] for p in points])
    bottom = max([b[1] + b[3] for b in boxes] + [p[1] for p in points])
    if sheet.legend:
        _draw_legend(sheet, left, bottom + 32, right - left)
    if sheet.title:
        title = sheet.items[sheet.title]
        title.cell.set("style", _TITLE)
        _place(title, (left, top - 56, _label_width(title.label, TITLE_PX) + 20, 30))


def apply_style(text: str) -> str | None:
    """draw.io 가 mermaid 에서 만든 XML 에 기본 스타일을 입힌다. 다룰 수 없으면 None."""
    try:
        tree = parse_xml(text)
        root = tree.find(".//root")
        sheet = _read(root) if root is not None else None
    except (ValueError, ElementTree.ParseError):
        return None
    if sheet is None:
        return None
    known = {*sheet.kinds, *sheet.groups} - set(sheet.samples)
    if any(not set(sheet.ends(edge)) <= known for edge in sheet.edges):
        return None
    sideways = _reads_sideways(sheet)
    main = {n: k for n, k in sheet.kinds.items() if n not in sheet.samples}
    body = _Sheet(sheet.items, main, sheet.groups, edges=sheet.edges, boxes=sheet.boxes)
    if not _arrange(body, sideways):
        return None
    heads = [
        (box[0] + 8, box[1] + 2, _label_width(sheet.items[g].label, GROUP_PX) + 12, 26.0)
        for g, box in ((g, sheet.boxes[g]) for g in sheet.groups)
    ]
    scene = Scene(
        nodes={n: sheet.boxes[n] for n in main},
        groups={g: sheet.boxes[g] for g in sheet.groups},
        heads=heads,
        middle_only={n for n, k in main.items() if k not in ("step", "table")},
        sideways=sideways,
        stub=26.0 if sheet.is_erd else 16.0,
    )
    links = {}
    for edge in sheet.edges:
        label = sheet.items[edge].label
        size = (_label_width(label, LABEL_PX) + 8, 18.0 + 15 * (len(_lines(label)) - 1))
        links[edge] = Link(*sheet.ends(edge), size if label.strip() else None)
    _draw(sheet, route_links(scene, links))
    return ElementTree.tostring(tree, encoding="unicode")
