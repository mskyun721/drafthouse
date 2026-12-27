"""draw.io 원본을 읽기 쉬운 mermaid 글자로 보여 준다. 파일은 만들지 않는다."""

import re
from dataclasses import dataclass
from pathlib import Path

from domyeon.errors import DomyeonError
from domyeon.figure.convert import differences
from domyeon.figure.mermaid import parse_flowchart
from domyeon.figure.model import Diagram, Edge, Node, renamed_ids
from domyeon.figure.scan import mask

_PLAIN_ID = re.compile(r"[A-Za-z_]\w*(?:-\w+)*", re.ASCII)
_RESERVED = {
    "end", "graph", "flowchart", "subgraph", "style", "class", "classdef", "linkstyle",
    "click", "direction", "default", "acctitle", "accdescr",
}  # fmt: skip
_ARROWS = {
    ("forward", False): "-->",
    ("forward", True): "-.->",
    ("both", False): "<-->",
    ("both", True): "<-.->",
    ("none", False): "---",
    ("none", True): "-.-",
}
_FRAMES = {"terminal": ("([", "])"), "decision": ("{", "}"), "other": ("[", "]")}


@dataclass(frozen=True)
class TextView:
    text: str
    notes: tuple[str, ...]


def _quote(label: str) -> str:
    return '"' + label.replace('"', "'").replace("|", "/") + '"'


def _plain_ids(diagram: Diagram) -> dict[str, str]:
    """mermaid 에 그대로 쓸 수 없는 식별자의 (원래 → 대신 쓸 것)."""
    ids = [item.id for item in (*diagram.groups, *diagram.nodes)]
    taken = set(ids)
    mapping = {}
    for old in ids:
        if _PLAIN_ID.fullmatch(old) and old.lower() not in _RESERVED:
            continue
        number = len(mapping) + 1
        while f"id{number}" in taken:
            number += 1
        mapping[old] = f"id{number}"
        taken.add(mapping[old])
    return mapping


def _node(node: Node) -> str:
    left, right = _FRAMES[node.shape]
    return f"{node.id}{left}{_quote(node.label or node.id)}{right}"


def _edge(edge: Edge) -> str:
    label = f"|{_quote(edge.label)}|" if edge.label else ""
    return f"{edge.source} {_ARROWS[edge.direction, edge.dashed]}{label} {edge.target}"


def _body(diagram: Diagram) -> list[str]:
    lines = ["flowchart TD"]

    def write(group: str | None, depth: int) -> None:
        pad = "  " * depth
        lines.extend(f"{pad}{_node(node)}" for node in diagram.nodes if node.group == group)
        for child in diagram.groups:
            if child.parent == group:
                lines.append(f"{pad}subgraph {child.id}[{_quote(child.label or child.id)}]")
                write(child.id, depth + 1)
                lines.append(f"{pad}end")

    write(None, 1)
    lines.extend(f"  {_edge(edge)}" for edge in diagram.edges)
    return lines


def text_view(diagram: Diagram) -> TextView:
    notes = []
    known = diagram.node_ids() | diagram.group_ids()
    edges = tuple(e for e in diagram.edges if e.source in known and e.target in known)
    lost = len(diagram.edges) - len(edges) + len(diagram.dangling)
    if lost:
        notes.append(f"요소에 연결되지 않아 뺀 선 {lost}개")
    if diagram.has_legend:
        notes.append("범례는 표시하지 않음")
    mapping = _plain_ids(diagram)
    notes.extend(f"식별자를 바꿔 표시: {old} → {new}" for old, new in mapping.items())
    kept = renamed_ids(
        Diagram(diagram.nodes, edges, diagram.groups, form=diagram.form), mapping, mapping
    )
    lines = _body(kept)
    blocking, _ = differences(kept, parse_flowchart(lines))
    if blocking:
        raise DomyeonError("글자로 옮기면 내용이 달라져 표시하지 않음: " + " / ".join(blocking))
    head = ["---", f"title: {diagram.title}", "---"] if diagram.title else []
    return TextView(mask("\n".join([*head, *lines])), tuple(mask(note) for note in notes))


def text_of(source: Path, diagram: Diagram) -> TextView:
    if source.suffix != ".drawio":
        raise DomyeonError(f"{source.name} 은 이미 글자로 된 원본: draw.io 원본만 대상")
    return text_view(diagram)
