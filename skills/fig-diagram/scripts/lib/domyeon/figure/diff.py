from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from domyeon.errors import DomyeonError
from domyeon.figure.bundle import (
    FIGURE_NAME,
    SOURCE_TYPES,
    plain_name,
    read_raw,
    structure_problems,
)
from domyeon.figure.check import resolve
from domyeon.figure.content import read_diagram
from domyeon.figure.model import Column, Diagram, Edge, Group, Node, renamed_ids
from domyeon.figure.scan import mask
from domyeon.figure.source import check_source

NOTHING = "없음"
_ARROWS = {"forward": "→", "both": "↔", "none": "—"}
_FIGURE_VALUES = ("kind", "level", "subject", "title", "alt", "caption")
_FIGURE_LISTS = ("evidence", "assumptions")
_ELEMENT_VALUES = ("name", "type", "responsibility")


@dataclass(frozen=True)
class Side:
    source: Path
    diagram: Diagram
    figure: dict | None


@dataclass(frozen=True)
class DiffResult:
    changes: tuple[str, ...]
    notes: tuple[str, ...]


def _named(item: Node | Group) -> str:
    return f"{item.id} ({item.label})" if item.label and item.label != item.id else item.id


def _change(old: str | None, new: str | None) -> str:
    return f"{old or NOTHING} → {new or NOTHING}"


def _renamed(before: Sequence[Node | Group], after: Sequence[Node | Group]) -> dict[str, str]:
    """이름은 같고 식별자만 바뀐 항목의 (이전 → 이후). 이름이 겹치면 판단하지 않는다."""
    old_ids, new_ids = {item.id for item in before}, {item.id for item in after}

    def by_label(items: Sequence[Node | Group], other: set[str]) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for item in items:
            if item.id not in other and item.label:
                found.setdefault(item.label, []).append(item.id)
        return found

    lost, added = by_label(before, new_ids), by_label(after, old_ids)
    return {
        ids[0]: added[label][0]
        for label, ids in lost.items()
        if len(ids) == 1 and len(added.get(label, [])) == 1
    }


def _presence(kind: str, before: Sequence, after: Sequence) -> list[str]:
    old_ids, new_ids = {item.id for item in before}, {item.id for item in after}
    lines = [f"{kind} 삭제: {_named(item)}" for item in before if item.id not in new_ids]
    return lines + [f"{kind} 추가: {_named(item)}" for item in after if item.id not in old_ids]


def _group_changes(before: Diagram, after: Diagram) -> list[str]:
    lines = _presence("묶음", before.groups, after.groups)
    now = {group.id: group for group in after.groups}
    for old in before.groups:
        new = now.get(old.id)
        if new is None:
            continue
        if old.label != new.label:
            lines.append(f"묶음 변경: {old.id} 이름 {_change(old.label, new.label)}")
        if old.parent != new.parent:
            lines.append(f"묶음 변경: {old.id} 바깥 묶음 {_change(old.parent, new.parent)}")
    return lines


def _column(column: Column) -> str:
    return " ".join(part for part in (column.type, ",".join(column.keys)) if part)


def _column_changes(old: Node, new: Node) -> list[str]:
    was, now = {c.name: c for c in old.columns}, {c.name: c for c in new.columns}
    lines = [f"열 삭제 {name}" for name in was if name not in now]
    lines += [f"열 추가 {name}" for name in now if name not in was]
    lines += [
        f"열 {name} {_change(_column(was[name]), _column(now[name]))}"
        for name in was
        if name in now and was[name] != now[name]
    ]
    return lines


def _node_changes(before: Diagram, after: Diagram) -> list[str]:
    lines = _presence("요소", before.nodes, after.nodes)
    now = {node.id: node for node in after.nodes}
    for old in before.nodes:
        new = now.get(old.id)
        if new is None:
            continue
        details = []
        if old.label != new.label:
            details.append(f"이름 {_change(old.label, new.label)}")
        if old.shape != new.shape:
            details.append(f"도형 {_change(old.shape, new.shape)}")
        if old.group != new.group:
            details.append(f"묶음 {_change(old.group, new.group)}")
        details += _column_changes(old, new)
        lines += [f"요소 변경: {old.id} {detail}" for detail in details]
    return lines


def _normal(edge: Edge) -> Edge:
    """방향이 없는 선은 어느 쪽부터 적었는지에 따라 달라지지 않게 한다."""
    if edge.direction == "forward" or edge.source <= edge.target:
        return edge
    counts = (edge.counts[1], edge.counts[0]) if edge.counts else None
    return replace(edge, source=edge.target, target=edge.source, counts=counts)


def _edge(edge: Edge) -> str:
    text = f"{edge.source} {_ARROWS[edge.direction]} {edge.target}"
    if edge.label:
        text += f" [{edge.label}]"
    if edge.counts:
        text += f" ({edge.counts[0]}:{edge.counts[1]})"
    return f"{text} (점선)" if edge.dashed else text


def _edge_changes(before: Diagram, after: Diagram) -> list[str]:
    lost, added = [_normal(e) for e in before.edges], [_normal(e) for e in after.edges]
    for edge in list(lost):
        if edge in added:
            lost.remove(edge)
            added.remove(edge)
    changed = []
    for old in list(lost):
        # 양 끝이 같은 선끼리만 "변경" 으로 짝지음
        new = next((e for e in added if (e.source, e.target) == (old.source, old.target)), None)
        if new is not None:
            lost.remove(old)
            added.remove(new)
            changed.append(f"관계 변경: {_edge(old)} ⇒ {_edge(new)}")
    lines = [f"관계 삭제: {_edge(edge)}" for edge in lost]
    return lines + [f"관계 추가: {_edge(edge)}" for edge in added] + changed


def _compare(before: Diagram, after: Diagram) -> tuple[list[str], dict[str, str]]:
    nodes = _renamed(before.nodes, after.nodes)
    groups = _renamed(before.groups, after.groups)
    labels = {item.id: item.label for item in (*before.nodes, *before.groups)}
    lines = []
    if before.title != after.title:
        lines.append(f"제목 변경: {_change(before.title, after.title)}")
    if before.has_legend != after.has_legend:
        lines.append("범례 추가" if after.has_legend else "범례 삭제")
    for kind, renamed in (("묶음", groups), ("요소", nodes)):
        lines += [
            f"{kind} 식별자 변경: {old} → {new} ({labels[old]})" for old, new in renamed.items()
        ]
    before = renamed_ids(before, nodes, groups)
    lines += _group_changes(before, after)
    lines += _node_changes(before, after)
    lines += _edge_changes(before, after)
    return lines, {**groups, **nodes}


def compare(before: Diagram, after: Diagram) -> list[str]:
    """두 그림의 요소·묶음·관계 차이. 배치와 색은 보지 않는다."""
    return _compare(before, after)[0]


def _figure_changes(
    before: dict, after: dict, renamed: dict[str, str], covered: set[str]
) -> list[str]:
    """figure.json 에 사람이 적은 값의 차이. covered 는 그림의 차이로 이미 알린 줄."""
    lines = [
        f"기록 변경: {key} {_change(before.get(key), after.get(key))}"
        for key in _FIGURE_VALUES
        if (before.get(key) or "") != (after.get(key) or "")
    ]
    now = {item["id"]: item for item in after["elements"]}
    for old in before["elements"]:
        key = renamed.get(old["id"], old["id"])
        new = now.get(key)
        if new is None:
            continue
        for value in _ELEMENT_VALUES:
            was, current = old.get(value) or "", new.get(value) or ""
            same_as_label = f"요소 변경: {key} 이름 {_change(was, current)}" in covered
            if was != current and not (value == "name" and same_as_label):
                lines.append(f"기록 변경: {key} {value} {_change(str(was), str(current))}")
    for key in _FIGURE_LISTS:
        lines += [f"기록 삭제: {key} {item}" for item in before[key] if item not in after[key]]
        lines += [f"기록 추가: {key} {item}" for item in after[key] if item not in before[key]]
    return lines


def _read_figure(folder: Path) -> dict | None:
    raw = read_raw(folder)
    if raw is None:
        return None
    problems = structure_problems(raw)
    if problems:
        raise DomyeonError(f"{folder}: {FIGURE_NAME} 형식 오류: {problems[0]}")
    return raw


def load(path: Path) -> Side:
    folder, source = resolve(path)
    figure = _read_figure(folder)
    if source is None:
        if figure is None:
            raise DomyeonError(f"{folder}: {FIGURE_NAME} 없음 (원본 파일을 직접 지정 가능)")
        name = figure["source"]
        if not plain_name(name) or Path(name).suffix not in SOURCE_TYPES:
            raise DomyeonError(f"{folder}: source 가 묶음 폴더 안의 원본 파일 이름이 아님")
        source = folder / name
    elif figure is not None and figure["source"] != source.name:
        figure = None  # 같은 폴더에 있는 다른 원본의 기록
    errors = [f.message for f in check_source(source) if f.level == "error"]
    if errors:
        raise DomyeonError(f"{source}: {errors[0]}")
    diagram, reason = read_diagram(source)
    if diagram is None:
        raise DomyeonError(f"{source}: 비교할 수 없음: {reason}")
    return Side(source, diagram, figure)


def diff_figures(before: Path, after: Path) -> DiffResult:
    """묶음 폴더, figure.json, 원본 파일 중 무엇이든 두 개를 받아 내용의 차이를 찾는다."""
    old, new = load(before), load(after)
    if (old.diagram.form == "er") != (new.diagram.form == "er"):
        raise DomyeonError("ERD(erDiagram)와 다른 그림은 비교하지 않음")
    changes, renamed = _compare(old.diagram, new.diagram)
    notes = []
    if old.figure is not None and new.figure is not None:
        changes += _figure_changes(old.figure, new.figure, renamed, set(changes))
    elif old.figure is not None or new.figure is not None:
        side = "이전" if old.figure is None else "이후"
        notes.append(f"{side} 쪽에 {FIGURE_NAME} 없음: 원본만 비교")
    for side, item in (("이전", old.diagram), ("이후", new.diagram)):
        if item.unread:
            notes.append(f"{side} 쪽에 읽지 못한 문장 {len(item.unread)}개: 비교에서 빠짐")
        if item.dangling:
            notes.append(
                f"{side} 쪽에 양 끝이 연결되지 않은 선 {len(item.dangling)}개: 비교에서 빠짐"
            )
    return DiffResult(tuple(mask(line) for line in changes), tuple(notes))
