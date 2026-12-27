import re

from domyeon.figure.model import (
    Column,
    Count,
    Diagram,
    Edge,
    Group,
    Node,
    Shape,
    without_legend,
)

FLOWCHART_HEADERS = frozenset({"flowchart", "graph"})
ER_HEADER = "erDiagram"

_ID = re.compile(r"\w+(?:[-.]\w+)*")
_CLASS = re.compile(r":::[\w-]+")
_EDGE_ID = re.compile(r"\s*\w+@(?=[-=<ox~])")
_SIMPLE = re.compile(r"\s*([<ox]?)(-{2,}|={2,}|-\.+-|~{3,})([>ox]?)(?:\s*\|([^|]*)\|)?")
_TEXT = re.compile(
    r"\s*([<ox]?)(--|==|-\.)(?![-=.>|~])(?:\s+|(?![ox]))([^|]+?)\s*(-{2,}|={2,}|\.+-)([>ox]?)"
)
_SKIPPED = ("classDef", "class", "style", "linkStyle", "click", "direction", "accTitle", "accDescr")
_BRACKETS = (
    ("(((", (")))",)),
    ("([", ("])",)),
    ("[[", ("]]",)),
    ("[(", (")]",)),
    ("((", ("))",)),
    ("{{", ("}}",)),
    ("[/", ("/]", "\\]")),
    ("[\\", ("\\]", "/]")),
    (">", ("]",)),
    ("[", ("]",)),
    ("(", (")",)),
    ("{", ("}",)),
)
_SHAPES: dict[str, Shape] = {"(((": "terminal", "([": "terminal", "((": "terminal", "{": "decision"}
_NAMED_SHAPES: dict[str, Shape] = {
    **dict.fromkeys(("diam", "diamond", "decision", "question"), "decision"),
    **dict.fromkeys(
        ("stadium", "terminal", "pill", "circle", "circ", "sm-circ", "start", "stop",
         "dbl-circ", "double-circle", "fr-circ", "framed-circle"),
        "terminal",
    ),
}  # fmt: skip


class _Unreadable(ValueError):
    pass


def _clean(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1]
    return text.strip().strip("`").strip()


def _closing(text: str, start: int, closers: tuple[str, ...]) -> tuple[int, int]:
    """따옴표 밖에서 처음 나오는 닫는 괄호의 (시작, 끝) 위치."""
    quoted = False
    index = start
    while index < len(text):
        if text[index] == '"':
            quoted = not quoted
        elif not quoted:
            for closer in closers:
                if text.startswith(closer, index):
                    return index, index + len(closer)
        index += 1
    raise _Unreadable(text)


def _attributes(body: str) -> tuple[str, Shape]:
    label = re.search(r'label:\s*("([^"]*)"|[^,}]+)', body)
    shape = re.search(r"shape:\s*([\w-]+)", body)
    text = (label.group(2) if label.group(2) is not None else label.group(1)) if label else ""
    return _clean(text), _NAMED_SHAPES.get(shape.group(1), "other") if shape else "other"


def _node(text: str, pos: int) -> tuple[str, str | None, Shape | None, int]:
    """(식별자, 표시 글자, 모양, 다음 위치). 모양을 쓰지 않았으면 글자와 모양은 None."""
    pos += len(text[pos:]) - len(text[pos:].lstrip())
    match = _ID.match(text, pos)
    if not match:
        raise _Unreadable(text)
    node_id, pos = match.group(0), match.end()
    label: str | None = None
    shape: Shape | None = None
    if text.startswith("@{", pos):
        start, end = _closing(text, pos + 2, ("}",))
        label, shape = _attributes(text[pos + 2 : start])
        pos = end
    else:
        for opener, closers in _BRACKETS:
            if text.startswith(opener, pos):
                start, end = _closing(text, pos + len(opener), closers)
                label = _clean(text[pos + len(opener) : start])
                shape = _SHAPES.get(opener, "other")
                pos = end
                break
    extra = _CLASS.match(text, pos)
    return node_id, label, shape, extra.end() if extra else pos


def _edge(text: str, pos: int) -> tuple[Edge | None, int] | None:
    """관계 표기를 읽어 (양 끝이 빈 Edge, 다음 위치). 배치용 보이지 않는 선이면 Edge 대신 None."""
    named = _EDGE_ID.match(text, pos)
    if named:
        pos = named.end()
    match = _TEXT.match(text, pos)
    if match:
        left, body, label, _, right = match.groups()
    else:
        match = _SIMPLE.match(text, pos)
        if not match:
            return None
        left, body, right, label = match.groups()
    if body.startswith("~"):
        return None, match.end()
    direction = "none" if right != ">" else "both" if left == "<" else "forward"
    return Edge("", "", _clean(label or ""), direction, dashed="." in body), match.end()


class _Builder:
    def __init__(self) -> None:
        self.labels: dict[str, str] = {}
        self.shapes: dict[str, Shape] = {}
        self.membership: dict[str, str | None] = {}
        self.order: list[str] = []
        self.edges: list[Edge] = []
        self.groups: list[Group] = []
        self.stack: list[str] = []

    def see(self, node_id: str, label: str | None, shape: Shape | None) -> None:
        if node_id not in self.membership:
            self.order.append(node_id)
            self.membership[node_id] = None
        if self.stack and self.membership[node_id] is None:
            self.membership[node_id] = self.stack[-1]
        if label is not None:
            self.labels[node_id] = label
        if shape is not None:
            self.shapes[node_id] = shape

    def statement(self, text: str) -> None:
        pos = 0
        previous: list[str] = []
        pending: Edge | None = None
        while True:
            current = []
            while True:
                node_id, label, shape, pos = _node(text, pos)
                self.see(node_id, label, shape)
                current.append(node_id)
                rest = text[pos:].lstrip()
                if not rest.startswith("&"):
                    break
                pos = len(text) - len(rest) + 1
            if pending is not None:
                self.edges.extend(
                    Edge(source, target, pending.label, pending.direction, pending.dashed)
                    for source in previous
                    for target in current
                )
            if not text[pos:].strip():
                return
            found = _edge(text, pos)
            if found is None:
                raise _Unreadable(text)
            pending, pos = found
            previous = current

    def subgraph(self, rest: str) -> None:
        rest = rest.strip()
        match = _ID.match(rest)
        if match and rest[match.end() :].lstrip().startswith("["):
            start = rest.index("[", match.end())
            close, _ = _closing(rest, start + 1, ("]",))
            group_id, label = match.group(0), _clean(rest[start + 1 : close])
        elif match and match.end() == len(rest):
            group_id = label = match.group(0)
        else:
            group_id = label = _clean(rest)
        if not group_id:
            raise _Unreadable(rest)
        self.groups.append(Group(group_id, label, self.stack[-1] if self.stack else None))
        self.stack.append(group_id)


def _statements(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        quoted = False
        start = 0
        for index, char in enumerate(line):
            if char == '"':
                quoted = not quoted
            elif char == ";" and not quoted:
                out.append(line[start:index])
                start = index + 1
        out.append(line[start:])
    return [s.strip() for s in out if s.strip()]


def front_title(text: str) -> str:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"\s*title:\s*(.+)", line)
        if match:
            return _clean(match.group(1))
    return ""


def parse_flowchart(body: list[str], title: str = "") -> Diagram:
    """flowchart·graph 선언의 요소와 관계를 읽는다. body 는 선언 줄부터의 내용 줄."""
    builder = _Builder()
    problems = []
    for statement in _statements(body[1:]):
        word = statement.split(None, 1)[0]
        try:
            if word == "subgraph":
                builder.subgraph(statement[len(word) :])
            elif statement == "end":
                if builder.stack:
                    builder.stack.pop()
            elif word not in _SKIPPED:
                builder.statement(statement)
        except _Unreadable:
            problems.append(statement[:60])
    group_ids = {group.id for group in builder.groups}
    nodes = [
        Node(i, builder.labels.get(i, i), builder.shapes.get(i, "other"), builder.membership[i])
        for i in builder.order
        if i not in group_ids
    ]
    kept_nodes, edges, groups, has_legend = without_legend(nodes, builder.edges, builder.groups)
    return Diagram(kept_nodes, edges, groups, title, has_legend, "flowchart", tuple(problems))


_ER_NAME = r'(?:"[^"]+"|[\w-]+)'
_ER_ENTITY = re.compile(rf'^({_ER_NAME})(?:\[\s*"?([^"\]]*)"?\s*\])?\s*(\{{)?$')
_ER_RELATION = re.compile(
    rf"^({_ER_NAME})\s*([|o}}]{{2}})(--|\.\.)([|o{{]{{2}})\s*({_ER_NAME})\s*(?::\s*(.+))?$"
)
_ER_COLUMN = re.compile(
    r'^([\w\[\]().,-]+)\s+([\w*-]+)\s*((?:PK|FK|UK)(?:\s*,\s*(?:PK|FK|UK))*)?\s*(".*")?$'
)
_ER_SKIPPED = ("direction", "classDef", "class", "style", "accTitle", "accDescr")


def _count(marker: str) -> Count:
    return "many" if "{" in marker or "}" in marker else "one"


def parse_er(body: list[str], title: str = "") -> Diagram:
    """erDiagram 선언의 엔티티, 열, 관계를 읽는다. body 는 선언 줄부터의 내용 줄."""
    labels: dict[str, str] = {}
    columns: dict[str, list[Column]] = {}
    order: list[str] = []
    edges: list[Edge] = []
    problems: list[str] = []
    current: str | None = None

    def see(name: str) -> str:
        name = name.strip('"')
        if name not in columns:
            order.append(name)
            columns[name] = []
        return name

    for raw in body[1:]:
        line = raw.strip()
        if current is not None:
            if line == "}":
                current = None
                continue
            column = _ER_COLUMN.match(line)
            if column:
                keys = tuple(
                    key.strip() for key in (column.group(3) or "").split(",") if key.strip()
                )
                columns[current].append(Column(column.group(2), column.group(1), keys))
            else:
                problems.append(line[:60])
            continue
        if line.split(None, 1)[0] in _ER_SKIPPED:
            continue
        relation = _ER_RELATION.match(line)
        if relation:
            left, left_mark, body_mark, right_mark, right, label = relation.groups()
            edges.append(
                Edge(
                    see(left),
                    see(right),
                    _clean(label or ""),
                    "none",
                    dashed=body_mark == "..",
                    counts=(_count(left_mark), _count(right_mark)),
                )
            )
            continue
        entity = _ER_ENTITY.match(line)
        if entity:
            name = see(entity.group(1))
            if entity.group(2):
                labels[name] = entity.group(2).strip()
            if entity.group(3):
                current = name
            continue
        problems.append(line[:60])
    nodes = tuple(
        Node(name, labels.get(name, name), columns=tuple(columns[name])) for name in order
    )
    return Diagram(nodes, tuple(edges), (), title, False, "er", tuple(problems))
