"""선의 직각 경로와 글자 자리 고르기.

후보 경로마다 벌점을 매겨 가장 작은 것을 고른다. 도형과 글자를 지나는 것이 가장 크고,
다른 선과의 겹침, 교차, 꺾임, 길이 순이다.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import pairwise, product

Point = tuple[float, float]
Rect = tuple[float, float, float, float]  # x, y, 폭, 높이

CLEAR = 9.0  # 선과 도형 사이의 최소 간격
NEAR = 16.0  # 이보다 가까이 나란히 가는 선은 피함
CHANNEL = 20.0  # 도형 옆으로 돌아가는 선의 간격
ARROW = 14.0  # 화살촉 앞에 비워 둘 길이
JOG = 12.0  # 이보다 짧은 토막은 선이 어긋난 것처럼 보임
KEEP = 160  # 다른 선과 견주어 볼 후보 수
ROUNDS = 3
SAME = 0.5
SIDES = {"b": (0, 1), "t": (0, -1), "l": (-1, 0), "r": (1, 0)}


@dataclass(frozen=True)
class Link:
    source: str
    target: str
    label: tuple[float, float] | None = None  # 글자의 폭과 높이


@dataclass
class Scene:
    nodes: dict[str, Rect]
    groups: dict[str, Rect] = field(default_factory=dict)
    heads: list[Rect] = field(default_factory=list)  # 묶음 제목이 차지하는 자리
    middle_only: set[str] = field(default_factory=set)  # 면의 가운데에만 선을 잇는 도형
    sideways: bool = False  # 왼쪽에서 오른쪽으로 읽는 그림
    stub: float = 16.0  # 도형에서 곧게 나오는 길이


@dataclass(frozen=True)
class Route:
    points: tuple[Point, ...]
    leave: tuple[str, float]  # 나가는 면과 그 면에서의 위치(0~1)
    enter: tuple[str, float]
    label_at: float | None = None  # 경로를 따라간 위치(0~1)
    label_box: Rect | None = None


def _hits(a: Point, b: Point, box: Rect, margin: float = 0) -> bool:
    """가로나 세로인 선분이 상자에 닿는가."""
    x, y, w, h = box
    return (
        max(a[0], b[0]) > x - margin
        and min(a[0], b[0]) < x + w + margin
        and max(a[1], b[1]) > y - margin
        and min(a[1], b[1]) < y + h + margin
    )


def _overlap(one: Rect, two: Rect, margin: float = 0) -> bool:
    return _hits(one[:2], (one[0] + one[2], one[1] + one[3]), two, margin)


def _flat(a: Point, b: Point) -> bool:
    return abs(a[1] - b[1]) < SAME


def _length(a: Point, b: Point) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _clean(points: list[Point]) -> tuple[Point, ...] | None:
    """겹친 점과 곧은 선 위의 점을 뺀다. 되돌아가는 경로는 None."""
    out: list[Point] = []
    for point in points:
        if out and _length(point, out[-1]) < SAME:
            continue
        while len(out) > 1:
            before, last = out[-2], out[-1]
            axis = next(
                (i for i in (0, 1) if abs(before[i] - last[i]) < SAME > abs(last[i] - point[i])),
                None,
            )
            if axis is None:
                break
            if (last[1 - axis] - before[1 - axis]) * (point[1 - axis] - last[1 - axis]) < 0:
                return None
            out.pop()
        out.append(point)
    return tuple(out) if len(out) > 1 else None


def _snap(box: Rect, side: str, at: float) -> float:
    """선 끝이 정수 좌표에 놓이도록 면에서의 위치를 맞춘다."""
    size = box[2] if side in "bt" else box[3]
    return at if at == 0.5 else round(size * at) / size


def _port(box: Rect, side: str, at: float) -> Point:
    x, y, w, h = box
    if side in "bt":
        return x + w * at, y + (h if side == "b" else 0)
    return x + (w if side == "r" else 0), y + h * at


def _borders(box: Rect) -> tuple[Rect, Rect, Rect, Rect]:
    x, y, w, h = box
    return (x, y, w, 0), (x, y + h, w, 0), (x, y, 0, h), (x + w, y, 0, h)


@dataclass(frozen=True)
class _Path:
    cost: float
    points: tuple[Point, ...]
    leave: tuple[str, float]
    enter: tuple[str, float]


class _Router:
    def __init__(self, scene: Scene, links: dict[str, Link]) -> None:
        self.scene = scene
        self.links = links
        self.done: dict[str, Route] = {}
        boxes = [*scene.nodes.values(), *scene.groups.values()]
        self.columns = sorted({v for x, _, w, _ in boxes for v in (x - CHANNEL, x + w + CHANNEL)})
        self.rows = sorted({v for _, y, _, h in boxes for v in (y - CHANNEL, y + h + CHANNEL)})

    def _box(self, item: str) -> Rect:
        return self.scene.nodes.get(item) or self.scene.groups[item]

    def _places(self, item: str) -> tuple[float, ...]:
        return (0.5,) if item in self.scene.middle_only else (0.5, 0.28, 0.72)

    def _paths(self, link: Link) -> Iterator[_Path]:
        forward = ("r", "l") if self.scene.sideways else ("b", "t")
        start_box, end_box = self._box(link.source), self._box(link.target)
        choices = product(SIDES, SIDES, self._places(link.source), self._places(link.target))
        for out, into, wanted_at, wanted_to in choices:
            at, to = _snap(start_box, out, wanted_at), _snap(end_box, into, wanted_to)
            first, last = _port(start_box, out, at), _port(end_box, into, to)
            a = tuple(first[i] + SIDES[out][i] * self.scene.stub for i in (0, 1))
            b = tuple(last[i] + SIDES[into][i] * (self.scene.stub + 4) for i in (0, 1))
            base = 6 * (at != 0.5) + 6 * (to != 0.5)
            base += 5 * (out != forward[0]) + 5 * (into != forward[1])
            across = {(a[0] + b[0]) / 2, a[0], b[0], *self.columns}
            down = {(a[1] + b[1]) / 2, a[1], b[1], *self.rows}
            middles = [((x, a[1]), (x, b[1])) for x in sorted(across)]
            middles += [((a[0], y), (b[0], y)) for y in sorted(down)]
            for middle in middles:
                points = _clean([first, a, *middle, b, last])
                if points:
                    length = sum(_length(p, q) for p, q in pairwise(points))
                    cost = base + 14 * (len(points) - 2) + 0.06 * length
                    yield _Path(cost, points, (out, at), (into, to))

    def _fixed_cost(self, link: Link, points: tuple[Point, ...]) -> float:
        """다른 선과 상관없이 정해지는 벌점."""
        cost = 0.0
        segments = list(pairwise(points))
        ends = (link.source, link.target)
        for name, box in self.scene.nodes.items():
            for index, (a, b) in enumerate(segments):
                touching = (name == link.source and index == 0) or (
                    name == link.target and index == len(segments) - 1
                )
                if not touching and _hits(a, b, box, -1 if name in ends else CLEAR):
                    cost += 600
        for a, b in segments:
            cost += 60 * (_length(a, b) < JOG)
            cost += sum(120 for head in self.scene.heads if _hits(a, b, head))
            for group in self.scene.groups.values():
                top, bottom, left, right = _borders(group)
                along = (top, bottom) if _flat(a, b) else (left, right)
                cost += sum(80 for border in along if _hits(a, b, border, 8))
        return cost

    def candidates(self, link: Link) -> list[_Path]:
        """벌점이 작은 후보. 짧은 것부터 보다가 막히지 않은 것이 충분하면 멈춘다."""
        found, clear = [], 0
        for path in sorted(self._paths(link), key=lambda p: (p.cost, p.points)):
            extra = self._fixed_cost(link, path.points)
            found.append(_Path(path.cost + extra, path.points, path.leave, path.enter))
            clear += extra == 0
            if clear >= KEEP:
                break
        return sorted(found, key=lambda p: (p.cost, p.points))[:KEEP]

    def _against_lines(self, link: Link, points: tuple[Point, ...], others: list) -> float:
        cost = 0.0
        for other, route in others:
            shared = other.source == link.source or other.target == link.target
            if not shared:
                # 모서리가 맞닿으면 두 선이 이어지거나 교차한 것처럼 보임
                cost += 150 * sum(
                    abs(p[0] - q[0]) < NEAR and abs(p[1] - q[1]) < NEAR
                    for p in points[1:-1]
                    for q in route.points[1:-1]
                )
            for a, b in pairwise(points):
                if route.label_box and _hits(a, b, route.label_box, 3):
                    cost += 200
                for c, d in pairwise(route.points):
                    if _flat(a, b) != _flat(c, d):
                        box = (min(c[0], d[0]), min(c[1], d[1]), abs(c[0] - d[0]), abs(c[1] - d[1]))
                        cost += 45 * (not shared and _hits(a, b, box))
                        continue
                    axis = 0 if _flat(a, b) else 1
                    run = min(max(a[axis], b[axis]), max(c[axis], d[axis])) - max(
                        min(a[axis], b[axis]), min(c[axis], d[axis])
                    )
                    apart = abs(a[1 - axis] - c[1 - axis])
                    if apart < CLEAR and run > 3:
                        cost += (60 if shared else 200) + run * 0.4
                    elif apart < NEAR and run > 30:
                        cost += 40
        return cost

    def _label(self, link: Link, points: tuple[Point, ...], others: list) -> tuple:
        """(벌점, 경로를 따라간 위치, 글자 상자). 놓을 곳이 없으면 위치가 None."""
        if link.label is None:
            return 0.0, None, None
        w, h = link.label
        total = sum(_length(a, b) for a, b in pairwise(points))
        best = (220.0, 0.5, None)
        walked = 0.0
        for a, b in pairwise(points):
            size = _length(a, b)
            room = size - (w if _flat(a, b) else h)
            if room >= (2 * ARROW if b == points[-1] else 20):
                for part in (0.5, 0.3, 0.7):
                    if b == points[-1] and size * (1 - part) < (size - room) / 2 + ARROW:
                        continue
                    x, y = (a[i] + (b[i] - a[i]) * part for i in (0, 1))
                    box = (x - w / 2, y - h / 2, w, h)
                    cost = 3 * (part != 0.5) + self._label_cost(box, others)
                    if cost < best[0]:
                        best = (cost, (walked + size * part) / total, box)
            walked += size
        return best

    def _label_cost(self, box: Rect, others: list) -> float:
        scene = self.scene
        cost = 250.0 * sum(_overlap(box, node, 3) for node in scene.nodes.values())
        cost += 150 * sum(_overlap(box, head) for head in scene.heads)
        cost += 25 * sum(_overlap(box, b) for g in scene.groups.values() for b in _borders(g))
        for _, route in others:
            cost += 250 * bool(route.label_box and _overlap(box, route.label_box, 4))
            cost += 200 * sum(_hits(a, b, box, 2) for a, b in pairwise(route.points))
        return cost

    def run(self) -> dict[str, Route]:
        paths = {name: self.candidates(link) for name, link in self.links.items()}
        for _ in range(ROUNDS):
            before = dict(self.done)
            for name, link in self.links.items():
                others = [(self.links[k], r) for k, r in self.done.items() if k != name]
                best = None
                for path in paths[name]:
                    if best and path.cost >= best[0]:
                        break
                    cost = path.cost + self._against_lines(link, path.points, others)
                    if best and cost >= best[0]:
                        continue
                    extra, at, box = self._label(link, path.points, others)
                    if best is None or cost + extra < best[0]:
                        route = Route(path.points, path.leave, path.enter, at, box)
                        best = (cost + extra, route)
                self.done[name] = best[1]
            if self.done == before:
                break
        return self.done


def route_links(scene: Scene, links: dict[str, Link]) -> dict[str, Route]:
    return _Router(scene, links).run()
