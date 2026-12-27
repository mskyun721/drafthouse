from dataclasses import dataclass, field, replace
from typing import Literal

Shape = Literal["terminal", "decision", "other"]
Direction = Literal["forward", "both", "none"]
Form = Literal["flowchart", "er", "drawio"]
Count = Literal["one", "many"]

# 그림 안의 제목·범례에 쓰는 예약 식별자. 요소로 세지 않음
TITLE_ID = "title"
LEGEND_ID = "legend"


@dataclass(frozen=True)
class Column:
    name: str
    type: str = ""
    keys: tuple[str, ...] = ()


@dataclass(frozen=True)
class Node:
    id: str
    label: str = ""
    shape: Shape = "other"
    group: str | None = None
    columns: tuple[Column, ...] = ()


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    label: str = ""
    direction: Direction = "forward"
    dashed: bool = False
    counts: tuple[Count, Count] | None = None  # 관계의 수 (source 쪽, target 쪽)


@dataclass(frozen=True)
class Group:
    id: str
    label: str = ""
    parent: str | None = None


@dataclass(frozen=True)
class Diagram:
    """원본에서 읽은 요소·관계. 제목과 범례는 빼고 담는다."""

    nodes: tuple[Node, ...] = ()
    edges: tuple[Edge, ...] = ()
    groups: tuple[Group, ...] = ()
    title: str = ""
    has_legend: bool = False
    form: Form = "flowchart"
    unread: tuple[str, ...] = field(default=())  # 읽지 못한 문장
    dangling: tuple[str, ...] = field(default=())  # 양 끝이 연결되지 않은 선

    def node_ids(self) -> set[str]:
        return {node.id for node in self.nodes}

    def group_ids(self) -> set[str]:
        return {group.id for group in self.groups}

    def top_group(self, node: Node) -> str | None:
        """요소가 속한 가장 바깥 묶음."""
        parents = {group.id: group.parent for group in self.groups}
        current, seen = node.group, set()
        while current is not None and parents.get(current) is not None and current not in seen:
            seen.add(current)
            current = parents[current]
        return current


def without_legend(
    nodes: list[Node], edges: list[Edge], groups: list[Group]
) -> tuple[tuple[Node, ...], tuple[Edge, ...], tuple[Group, ...], bool]:
    """범례 묶음과 그 안의 요소·관계, 제목 요소를 뺀다."""
    parents = {group.id: group.parent for group in groups}

    def in_legend(group: str | None) -> bool:
        seen = set()
        while group is not None and group not in seen:
            if group == LEGEND_ID:
                return True
            seen.add(group)
            group = parents.get(group)
        return False

    dropped = {n.id for n in nodes if n.id in (TITLE_ID, LEGEND_ID) or in_legend(n.group)}
    has_legend = LEGEND_ID in parents or any(n.id == LEGEND_ID for n in nodes)
    return (
        tuple(n for n in nodes if n.id not in dropped),
        tuple(e for e in edges if e.source not in dropped and e.target not in dropped),
        tuple(g for g in groups if not in_legend(g.id)),
        has_legend,
    )


def renamed_ids(diagram: Diagram, nodes: dict[str, str], groups: dict[str, str]) -> Diagram:
    """식별자를 (이전 → 이후) 대응표대로 바꾼 그림."""
    ends = {**groups, **nodes}
    return replace(
        diagram,
        nodes=tuple(
            replace(n, id=nodes.get(n.id, n.id), group=groups.get(n.group, n.group))
            for n in diagram.nodes
        ),
        edges=tuple(
            replace(e, source=ends.get(e.source, e.source), target=ends.get(e.target, e.target))
            for e in diagram.edges
        ),
        groups=tuple(
            replace(g, id=groups.get(g.id, g.id), parent=groups.get(g.parent, g.parent))
            for g in diagram.groups
        ),
    )
