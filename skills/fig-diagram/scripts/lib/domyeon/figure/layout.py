"""draw.io 원본의 배치 점검.

도형끼리의 겹침은 원본 좌표로, 선은 렌더한 SVG 에 그려진 실제 경로로 판정한다.
원본에는 자동으로 꺾이는 선의 경로가 없기 때문이다.
"""

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree  # noqa: S405 - 파싱은 drawio.parse_xml 이 DTD 를 거부한 뒤 수행

from domyeon.figure.drawio import cells_of, first_model, parse_xml
from domyeon.figure.kinds import brief
from domyeon.figure.model import LEGEND_ID, TITLE_ID
from domyeon.findings import Finding

NAME = "배치"

INSET = 2.0  # 테두리에 닿기만 한 것은 겹침으로 보지 않음
STEP = 2.0  # 선을 따라 확인하는 간격
RUN = 10.0  # 나란히 겹친 길이가 이보다 짧으면 넘어감
CURVE_PARTS = 8

Point = tuple[float, float]
Line = list[Point]

_DOCTYPE = re.compile(r"<!DOCTYPE[^>\[]*>")
_TOKEN = re.compile(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")
_HALF_PIXEL = re.compile(r"translate\(\s*0?\.5\s*[, ]\s*0?\.5\s*\)")
_NEEDS = {"M": 2, "L": 2, "Q": 4, "C": 6}


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float
    form: str = "rect"

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    def moved(self, by: Point) -> "Box":
        return Box(self.x + by[0], self.y + by[1], self.width, self.height, self.form)

    def holds(self, point: Point) -> bool:
        """점이 도형의 안쪽(테두리에서 INSET 이상)에 있는가."""
        half_w, half_h = self.width / 2 - INSET, self.height / 2 - INSET
        if half_w <= 0 or half_h <= 0:
            return False
        dx = abs(point[0] - self.x - self.width / 2) / half_w
        dy = abs(point[1] - self.y - self.height / 2) / half_h
        if self.form == "rhombus":
            return dx + dy < 1
        if self.form == "ellipse":
            return dx * dx + dy * dy < 1
        return dx < 1 and dy < 1

    def overlaps(self, other: "Box") -> bool:
        return (
            min(self.right, other.right) - max(self.x, other.x) > INSET
            and min(self.bottom, other.bottom) - max(self.y, other.y) > INSET
        )


@dataclass
class Drawn:
    """SVG 에 그려진 셀 하나."""

    lines: list[Line] = field(default_factory=list)
    shapes: list[Box] = field(default_factory=list)
    labels: list[Box] = field(default_factory=list)


@dataclass(frozen=True)
class Cell:
    id: str
    parent: str | None
    box: Box | None  # 절대 좌표. 회전했거나 크기를 모르면 None
    is_text: bool


def _error(message: str) -> Finding:
    return Finding("error", NAME, message)


def _warn(message: str) -> Finding:
    return Finding("warn", NAME, message)


def reference_problems(cells: list[dict]) -> list[Finding]:
    """렌더하면 사라지거나 엉뚱하게 그려지는 셀. 원본만 보고 판정한다."""
    counts = Counter(c["id"] for c in cells)
    known = set(counts)
    edges = {c["id"] for c in cells if c["edge"]}
    findings = []

    def report(message: str, ids: list[str]) -> None:
        if ids:
            findings.append(_error(f"{message}: {brief(ids)}"))

    report("셀 식별자 중복", sorted(i or "(빈 값)" for i, n in counts.items() if n > 1))
    report(
        "없는 셀을 parent 로 지정",
        [c["id"] for c in cells if c["parent"] is not None and c["parent"] not in known],
    )
    report("자기 자신을 parent 로 지정", [c["id"] for c in cells if c["id"] == c["parent"]])
    report(
        "없는 요소에 연결된 선",
        [
            c["id"]
            for c in cells
            if c["edge"] and any(c[end] and c[end] not in known for end in ("source", "target"))
        ],
    )
    report("위치 정보(mxGeometry)가 없는 선", [c["id"] for c in cells if c["edge"] and not c["at"]])
    report(
        "크기가 없는 도형",
        [
            c["id"]
            for c in cells
            if c["vertex"]
            and c["parent"] not in edges
            and not (c["at"] and (c["at"].relative or (c["at"].width > 0 and c["at"].height > 0)))
        ],
    )
    return findings


def _form(cell: dict) -> str:
    if "rhombus" in cell["flags"] or cell["values"].get("shape") == "rhombus":
        return "rhombus"
    if "ellipse" in cell["flags"] or cell["values"].get("shape") == "ellipse":
        return "ellipse"
    return "rect"


def _vertices(cells: list[dict]) -> dict[str, Cell]:
    by_id = {c["id"]: c for c in cells}
    found = {}
    for cell in cells:
        if not cell["vertex"] or (by_id.get(cell["parent"]) or {}).get("edge"):
            continue
        x = y = 0.0
        known = True
        current, seen = cell, set()
        while current is not None and current["vertex"] and current["id"] not in seen:
            seen.add(current["id"])
            at = current["at"]
            if at is None or at.relative or current["values"].get("rotation", "0") != "0":
                known = False
                break
            x, y = x + at.x, y + at.y
            current = by_id.get(current["parent"])
        at = cell["at"]
        box = Box(x, y, at.width, at.height, _form(cell)) if known and at else None
        parent = cell["parent"] if (by_id.get(cell["parent"]) or {}).get("vertex") else None
        found[cell["id"]] = Cell(cell["id"], parent, box, "text" in cell["flags"])
    return found


def _ancestors(cell_id: str | None, cells: dict[str, Cell]) -> list[str]:
    chain: list[str] = []
    while cell_id in cells and cell_id not in chain:
        chain.append(cell_id)
        cell_id = cells[cell_id].parent
    return chain


def _shape_findings(cells: dict[str, Cell]) -> list[Finding]:
    outside, overlapping = [], []
    solid = [c for c in cells.values() if c.box and not c.is_text]
    for cell in solid:
        parent = cells.get(cell.parent) if cell.parent else None
        if parent is None or parent.box is None:
            continue
        over = max(
            parent.box.x - cell.box.x,
            parent.box.y - cell.box.y,
            cell.box.right - parent.box.right,
            cell.box.bottom - parent.box.bottom,
        )
        if over > INSET:
            outside.append(f"{cell.id} ({parent.id} 밖으로 {over:.0f}px)")
    for one, two in combinations(solid, 2):
        if one.id in _ancestors(two.id, cells) or two.id in _ancestors(one.id, cells):
            continue
        # 묶음끼리 겹치면 그 안의 요소까지 다시 알리지 않음
        inner = {one.parent, two.parent} - {None}
        if one.parent != two.parent and any(
            cells[p].box and _unrelated_overlap(p, other, cells)
            for p, other in ((one.parent, two), (two.parent, one))
            if p in inner
        ):
            continue
        if one.box.overlaps(two.box):
            overlapping.append(f"{one.id} · {two.id}")
    findings = []
    if outside:
        findings.append(_warn(f"묶음 밖으로 나간 요소: {brief(outside)}"))
    if overlapping:
        findings.append(_warn(f"겹친 도형: {brief(overlapping)}"))
    return findings


def _unrelated_overlap(group: str, other: Cell, cells: dict[str, Cell]) -> bool:
    if group in _ancestors(other.id, cells) or other.id in _ancestors(group, cells):
        return False
    return cells[group].box.overlaps(other.box)


def _bend(points: list[Point]) -> Iterator[Point]:
    """조절점으로 정해지는 곡선 위의 점들. 시작점은 뺀다."""
    for index in range(1, CURVE_PARTS + 1):
        part = index / CURVE_PARTS
        level = points
        while len(level) > 1:
            level = [
                (a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part)
                for a, b in zip(level, level[1:], strict=False)
            ]
        yield level[0]


def read_path(data: str) -> list[Line] | None:
    """SVG path 를 꺾은선들로 바꾼다. 다루지 않는 명령이 있으면 None."""
    lines: list[Line] = []
    tokens = _TOKEN.findall(data)
    command, index = "", 0
    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
            if command == "Z":
                if lines and lines[-1]:
                    lines[-1].append(lines[-1][0])
                continue
        need = _NEEDS.get(command)
        if need is None or index + need > len(tokens):
            return None
        try:
            values = [float(token) for token in tokens[index : index + need]]
        except ValueError:
            return None
        index += need
        points = list(zip(values[::2], values[1::2], strict=True))
        if command == "M":
            lines.append(points)
            command = "L"
        elif not lines:
            return None
        elif command == "L":
            lines[-1].extend(points)
        else:
            lines[-1].extend(_bend([lines[-1][-1], *points]))
    return lines


def _number(item: ElementTree.Element, key: str) -> float:
    try:
        return float(item.get(key) or 0)
    except ValueError:
        return 0.0


def _bounds(lines: list[Line]) -> Box | None:
    points = [point for line in lines for point in line]
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def read_svg(text: str) -> dict[str, Drawn]:
    """draw.io 가 만든 SVG 에서 셀마다 그려진 선, 도형, 글자 상자를 읽는다."""
    try:
        root = parse_xml(_DOCTYPE.sub("", text, count=1))
    except (ValueError, ElementTree.ParseError):
        return {}
    drawn: dict[str, Drawn] = {}

    def walk(item: ElementTree.Element, cell_id: str | None) -> None:
        moved = item.get("transform")
        if moved and not _HALF_PIXEL.fullmatch(moved.strip()):
            return  # 회전·확대된 부분은 좌표를 그대로 쓸 수 없음
        cell_id = item.get("data-cell-id") or cell_id
        tag = item.tag.rsplit("}", 1)[-1] if isinstance(item.tag, str) else ""
        if cell_id is not None:
            cell = drawn.setdefault(cell_id, Drawn())
            box = Box(*(_number(item, key) for key in ("x", "y", "width", "height")))
            if tag == "path":
                lines = read_path(item.get("d") or "")
                bounds = _bounds(lines) if lines else None
                if bounds:
                    cell.shapes.append(bounds)
                    if item.get("fill") == "none":
                        cell.lines.extend(lines)
            elif tag == "rect":
                cell.shapes.append(box)
            elif tag == "ellipse":
                rx, ry = _number(item, "rx"), _number(item, "ry")
                cx, cy = _number(item, "cx"), _number(item, "cy")
                cell.shapes.append(Box(cx - rx, cy - ry, 2 * rx, 2 * ry))
            elif tag == "image" and box.width and box.height:
                cell.labels.append(box)
        for child in item:
            walk(child, cell_id)

    walk(root, None)
    return drawn


def _shift(cells: dict[str, Cell], drawn: dict[str, Drawn]) -> Point | None:
    """원본 좌표를 SVG 좌표로 옮기는 값. SVG 는 그림의 왼쪽 위를 잘라 내어 그려진다."""
    votes: Counter[Point] = Counter()
    for cell in cells.values():
        for shape in drawn[cell.id].shapes if cell.box and cell.id in drawn else ():
            same_size = (
                abs(shape.width - cell.box.width) <= 1 and abs(shape.height - cell.box.height) <= 1
            )
            if same_size:
                votes[(round(shape.x - cell.box.x), round(shape.y - cell.box.y))] += 1
                break
    return votes.most_common(1)[0][0] if votes else None


def _segments(lines: list[Line]) -> list[tuple[Point, Point]]:
    return [(a, b) for line in lines for a, b in zip(line, line[1:], strict=False) if a != b]


def _along(lines: list[Line]) -> Iterator[Point]:
    for (ax, ay), (bx, by) in _segments(lines):
        count = max(1, int((abs(bx - ax) + abs(by - ay)) / STEP))
        for index in range(count + 1):
            yield ax + (bx - ax) * index / count, ay + (by - ay) * index / count


def _side(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _cross(one: tuple[Point, Point], two: tuple[Point, Point]) -> bool:
    a, b = one
    c, d = two
    return _side(a, b, c) * _side(a, b, d) < 0 and _side(c, d, a) * _side(c, d, b) < 0


def _shared_run(one: tuple[Point, Point], two: tuple[Point, Point]) -> float:
    """가로끼리 또는 세로끼리 거의 같은 자리에 겹친 길이."""
    for axis, other in ((0, 1), (1, 0)):
        flat = all(abs(s[0][other] - s[1][other]) < 1 for s in (one, two))
        if flat and abs(one[0][other] - two[0][other]) < INSET:
            low = max(min(p[axis] for p in one), min(p[axis] for p in two))
            high = min(max(p[axis] for p in one), max(p[axis] for p in two))
            return max(0.0, high - low)
    return 0.0


def _border(box: Box) -> list[tuple[Point, Point]]:
    corners = [
        (box.x, box.y),
        (box.right, box.y),
        (box.right, box.bottom),
        (box.x, box.bottom),
    ]
    return list(zip(corners, [*corners[1:], corners[0]], strict=True))


def _placed(cells: dict[str, Cell], containers: set[str], shift: Point) -> dict[str, Box]:
    """SVG 좌표로 옮긴 도형. 묶음과 글자 셀은 뺀다."""
    return {
        i: cell.box.moved(shift)
        for i, cell in cells.items()
        if cell.box and i not in containers and not cell.is_text
    }


def _free_labels(drawn: dict[str, Drawn], solid: dict[str, Box]) -> dict[str, list[Box]]:
    """도형 안에 있지 않은 글자. 도형 안의 이름은 도형의 겹침으로 이미 판정된다."""
    found = {}
    for cell_id, item in drawn.items():
        own = solid.get(cell_id)
        labels = [b for b in item.labels if own is None or not b.overlaps(own)]
        if labels:
            found[cell_id] = labels
    return found


def _label_findings(
    cells: dict[str, Cell], solid: dict[str, Box], labels: dict[str, list[Box]]
) -> list[Finding]:
    hidden = [
        f"{cell_id} · {other}"
        for cell_id, boxes in labels.items()
        for other, box in solid.items()
        if other != cell_id
        and other not in _ancestors(cell_id, cells)
        and any(label.overlaps(box) for label in boxes)
    ]
    mixed = [
        f"{one} · {two}"
        for (one, first), (two, second) in combinations(labels.items(), 2)
        if any(a.overlaps(b) for a in first for b in second)
    ]
    messages = (("도형과 겹친 글자", hidden), ("서로 겹친 글자", mixed))
    return [_warn(f"{message}: {brief(items)}") for message, items in messages if items]


def _line_findings(
    edges: list[dict],
    cells: dict[str, Cell],
    borders: dict[str, Box],
    drawn: dict[str, Drawn],
    solid: dict[str, Box],
    labels: dict[str, list[Box]],
) -> list[Finding]:
    through, over_text, on_border, crossing, together = [], [], [], [], []
    for edge in edges:
        lines = drawn[edge["id"]].lines
        own = {*_ancestors(edge["source"], cells), *_ancestors(edge["target"], cells)}
        ends = {edge["source"], edge["target"]}
        points = list(_along(lines))
        for cell_id, box in solid.items():
            if cell_id in own or ends & set(_ancestors(cell_id, cells)):
                continue
            if any(box.holds(point) for point in points):
                through.append(f"{edge['id']} → {cell_id}")
        for cell_id, boxes in labels.items():
            if cell_id != edge["id"] and any(b.holds(p) for b in boxes for p in points):
                over_text.append(f"{edge['id']} → {cell_id}")
        for cell_id, box in borders.items():
            sides = _border(box)
            if any(_shared_run(s, side) > RUN for s in _segments(lines) for side in sides):
                on_border.append(f"{edge['id']} → {cell_id}")
    for one, two in combinations(edges, 2):
        first, second = (_segments(drawn[e["id"]].lines) for e in (one, two))
        pair = f"{one['id']} · {two['id']}"
        shares_end = {one["source"], one["target"]} & {two["source"], two["target"]}
        if not shares_end and any(_shared_run(a, b) > RUN for a in first for b in second):
            together.append(pair)
        elif any(_cross(a, b) for a in first for b in second):
            crossing.append(pair)
    messages = (
        ("다른 도형을 지나는 선", through),
        ("글자를 지나는 선", over_text),
        ("묶음 테두리를 따라 겹친 선", on_border),
        ("같은 자리에 겹친 선", together),
        ("서로 교차하는 선", crossing),
    )
    return [_warn(f"{message}: {brief(items)}") for message, items in messages if items]


def check_layout(text: str, svg: str | None) -> list[Finding]:
    """배치 점검. svg 는 지금 원본에서 렌더한 것이고 없으면 선은 판정하지 않는다."""
    model = first_model(text)
    if model is None:
        return []
    raw = cells_of(model)
    broken = reference_problems(raw)
    if broken:
        return broken
    every = _vertices(raw)
    # 범례는 하나의 도형으로 보고 안쪽은 점검하지 않음
    cells = {i: c for i, c in every.items() if LEGEND_ID not in _ancestors(c.parent, every)}
    containers = {c.parent for c in cells.values() if c.parent}
    findings = _shape_findings(cells)
    edges = [c for c in raw if c["edge"] and LEGEND_ID not in _ancestors(c["parent"], every)]
    drawn = {}
    if svg is not None:
        hidden = set(every) - set(cells)
        drawn = {i: d for i, d in read_svg(svg).items() if i not in hidden}
    shift = _shift(cells, drawn)
    judged = []
    if shift is not None:
        judged = [e for e in edges if e["id"] in drawn and drawn[e["id"]].lines]
        solid = _placed(cells, containers, shift)
        labels = _free_labels(drawn, solid)
        borders = {i: cells[i].box.moved(shift) for i in sorted(containers) if cells[i].box}
        findings += _label_findings(cells, solid, labels)
        findings += _line_findings(judged, cells, borders, drawn, solid, labels)
    skipped = len(edges) - len(judged)
    if skipped:
        reason = "렌더 후 다시 검사" if svg is None else "SVG 에서 경로를 읽지 못함"
        findings.append(_warn(f"판정하지 못한 선 {skipped}개: {reason}"))
    turned = [c.id for c in cells.values() if c.box is None and c.id != TITLE_ID]
    if turned:
        findings.append(_warn(f"판정하지 못한 도형: {brief(turned)} (회전 또는 상대 좌표)"))
    if not findings:
        shapes = len(set(cells) - containers - {c.id for c in cells.values() if c.is_text})
        findings.append(Finding("ok", NAME, f"도형 {shapes}개, 선 {len(judged)}개: 겹침 없음"))
    return findings


def read_rendered(folder: Path, figure: dict, fresh: bool) -> str | None:
    """원본과 같은 시점에 렌더한 SVG 의 내용."""
    name = figure["render"]["svg"]
    if not fresh or not figure["render"]["rendered"] or not name:
        return None
    try:
        return (folder / name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
