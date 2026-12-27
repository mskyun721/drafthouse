from collections.abc import Callable

from domyeon.config import Config
from domyeon.figure.bundle import LEVELS
from domyeon.figure.model import Diagram, Edge
from domyeon.findings import Finding

NAME = "내용"

Rule = Callable[[Diagram, dict, Config], list[Finding]]


def _error(message: str) -> Finding:
    return Finding("error", NAME, message)


def _warn(message: str) -> Finding:
    return Finding("warn", NAME, message)


def _pair(edge: Edge) -> str:
    return f"{edge.source} → {edge.target}"


def brief(items: list[str], limit: int = 5) -> str:
    shown = ", ".join(items[:limit])
    return f"{shown} 외 {len(items) - limit}개" if len(items) > limit else shown


def _not_one_way(diagram: Diagram) -> list[Finding]:
    bad = [f"{e.source} — {e.target}" for e in diagram.edges if e.direction != "forward"]
    return [_error(f"단방향이 아닌 선: {brief(bad)}")] if bad else []


def _reach(starts: set[str], links: dict[str, set[str]]) -> set[str]:
    seen, todo = set(starts), list(starts)
    while todo:
        for nxt in links.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen


def _wrong_form(diagram: Diagram, kind: str) -> list[Finding]:
    if diagram.form == "er":
        return [
            _error(f"{kind} 는 erDiagram 선언으로 그릴 수 없음: flowchart 선언이나 draw.io 사용")
        ]
    return []


def flowchart(diagram: Diagram, figure: dict, config: Config) -> list[Finding]:
    wrong = _wrong_form(diagram, "flowchart")
    return wrong or _flow_rules(diagram)


def _flow_rules(diagram: Diagram) -> list[Finding]:
    findings = _not_one_way(diagram)
    ids = diagram.node_ids()
    outgoing: dict[str, list[Edge]] = {i: [] for i in ids}
    forward: dict[str, set[str]] = {i: set() for i in ids}
    backward: dict[str, set[str]] = {i: set() for i in ids}
    for edge in diagram.edges:
        if edge.source not in ids or edge.target not in ids:
            continue
        outgoing[edge.source].append(edge)
        ways = [(edge.source, edge.target)]
        if edge.direction != "forward":
            ways.append((edge.target, edge.source))
        for a, b in ways:
            forward[a].add(b)
            backward[b].add(a)

    for node in diagram.nodes:
        if node.shape != "decision":
            continue
        if len(outgoing[node.id]) < 2:
            findings.append(_error(f"판단 {node.id}: 분기가 2개 미만"))
        if any(not edge.label for edge in outgoing[node.id]):
            findings.append(_error(f"판단 {node.id}: 조건 표기 없는 분기"))

    terminals = {node.id for node in diagram.nodes if node.shape == "terminal"}
    starts = {i for i in terminals if not backward[i]}
    ends = {i for i in terminals if not forward[i]}
    if not starts:
        findings.append(_error("시작 없음: 들어오는 선이 없는 시작·끝 모양 요소 필요"))
    if not ends:
        findings.append(_error("끝 없음: 나가는 선이 없는 시작·끝 모양 요소 필요"))
    if starts and ends:
        order = [node.id for node in diagram.nodes]
        unreached = [i for i in order if i not in _reach(starts, forward)]
        endless = [i for i in order if i not in _reach(ends, backward)]
        if unreached:
            findings.append(_error(f"시작에서 닿지 않는 요소: {brief(unreached)}"))
        if endless:
            findings.append(_error(f"끝에 닿지 않는 요소: {brief(endless)}"))
    return findings


def _level(figure: dict) -> list[Finding]:
    level = figure.get("level", "")
    if not level:
        return [_error(f"level 없음: {', '.join(LEVELS)} 중 하나")]
    if level not in LEVELS:
        return [_error(f"level 을 알 수 없음: {level} (지원: {', '.join(LEVELS)})")]
    return []


def _legend(diagram: Diagram) -> list[Finding]:
    return [] if diagram.has_legend else [_warn("그림 안에 범례 없음")]


def software_architecture(diagram: Diagram, figure: dict, config: Config) -> list[Finding]:
    wrong = _wrong_form(diagram, "software-architecture")
    if wrong:
        return wrong
    findings = [*_level(figure), *_not_one_way(diagram), *_legend(diagram)]
    unlabeled = [_pair(edge) for edge in diagram.edges if not edge.label]
    if unlabeled:
        findings.append(_warn(f"표기 없는 화살표: {brief(unlabeled)}"))
    pairs = {(e.source, e.target) for e in diagram.edges if e.direction == "forward"}
    mutual = sorted({" ↔ ".join(sorted(pair)) for pair in pairs if pair[::-1] in pairs})
    if mutual:
        findings.append(_warn(f"서로 의존: {brief(mutual)}"))
    return findings


def system_architecture(diagram: Diagram, figure: dict, config: Config) -> list[Finding]:
    wrong = _wrong_form(diagram, "system-architecture")
    if wrong:
        return wrong
    findings = [*_level(figure), *_not_one_way(diagram), *_legend(diagram)]
    if figure.get("level") != "context" and not diagram.groups:
        findings.append(_error("시스템 경계 없음: 경계를 묶음으로 표시"))
    unlabeled = [_pair(edge) for edge in diagram.edges if not edge.label]
    if unlabeled:
        findings.append(_error(f"프로토콜·수단 표기 없는 화살표: {brief(unlabeled)}"))
    return findings


def swimlane(diagram: Diagram, figure: dict, config: Config) -> list[Finding]:
    wrong = _wrong_form(diagram, "swimlane")
    if wrong:
        return wrong
    lanes = [group.id for group in diagram.groups if group.parent is None]
    findings = []
    if len(lanes) < 2:
        findings.append(_error(f"레인 {len(lanes)}개: 담당 주체별 묶음이 2개 이상 필요"))
    if len(lanes) > config.max_lanes:
        findings.append(
            _error(f"레인 {len(lanes)}개: 상한 {config.max_lanes}개 초과, 업무 단위로 분할")
        )
    lane_of = {node.id: diagram.top_group(node) for node in diagram.nodes}
    outside = [node_id for node_id, lane in lane_of.items() if lane is None]
    if outside:
        findings.append(_error(f"레인에 속하지 않은 요소: {brief(outside)}"))
    handoffs = [
        _pair(edge)
        for edge in diagram.edges
        if not edge.label
        and lane_of.get(edge.source) is not None
        and lane_of.get(edge.target) is not None
        and lane_of[edge.source] != lane_of[edge.target]
        and not _from_decision(diagram, edge)
    ]
    if handoffs:
        findings.append(_error(f"전달물 표기 없는 레인 간 화살표: {brief(handoffs)}"))
    return [*findings, *_flow_rules(diagram)]


def _from_decision(diagram: Diagram, edge: Edge) -> bool:
    """판단에서 나가는 선은 플로우차트 규칙이 조건 표기를 따로 판정."""
    return any(node.id == edge.source and node.shape == "decision" for node in diagram.nodes)


def erd(diagram: Diagram, figure: dict, config: Config) -> list[Finding]:
    if diagram.form == "flowchart":
        return [_error("erd 는 flowchart 선언으로 그릴 수 없음: erDiagram 선언 사용")]
    if diagram.form == "drawio":
        return [_warn("draw.io 원본의 ERD 는 종류별 규칙을 판정하지 않음")]
    findings = []
    keyless = [n.id for n in diagram.nodes if n.columns and not _has_key(n, "PK")]
    if keyless:
        findings.append(_error(f"기본 키(PK) 표시 없는 엔티티: {brief(keyless)}"))
    bare = [n.id for n in diagram.nodes if not n.columns]
    if bare:
        findings.append(_warn(f"열이 없는 엔티티: {brief(bare)}"))
    unlabeled = [f"{e.source} — {e.target}" for e in diagram.edges if not e.label]
    if unlabeled:
        findings.append(_warn(f"이름 없는 관계: {brief(unlabeled)}"))
    by_id = {node.id: node for node in diagram.nodes}
    need_fk = []
    for edge in diagram.edges:
        if edge.counts is None or edge.counts[0] == edge.counts[1]:
            continue
        child = by_id[edge.target if edge.counts[1] == "many" else edge.source]
        if child.columns and not _has_key(child, "FK") and child.id not in need_fk:
            need_fk.append(child.id)
    if need_fk:
        findings.append(_warn(f"외래 키(FK) 표시 없는 '다' 쪽 엔티티: {brief(need_fk)}"))
    linked = {e.source for e in diagram.edges} | {e.target for e in diagram.edges}
    alone = [n.id for n in diagram.nodes if n.id not in linked]
    if alone and len(diagram.nodes) > 1:
        findings.append(_warn(f"관계가 없는 엔티티: {brief(alone)}"))
    return findings


def _has_key(node, key: str) -> bool:
    return any(key in column.keys for column in node.columns)


def network_architecture(diagram: Diagram, figure: dict, config: Config) -> list[Finding]:
    wrong = _wrong_form(diagram, "network-architecture")
    if wrong:
        return wrong
    findings = [*_level(figure), *_not_one_way(diagram), *_legend(diagram)]
    if not diagram.groups:
        findings.append(_error("구간 경계 없음: 망·서브넷을 묶음으로 표시"))
    else:
        outside = [node.id for node in diagram.nodes if node.group is None]
        if outside:
            findings.append(_warn(f"구간 밖의 요소: {brief(outside)} (외부 주체가 맞는지 확인)"))
    unlabeled = [_pair(edge) for edge in diagram.edges if not edge.label]
    if unlabeled:
        findings.append(_error(f"포트·프로토콜 표기 없는 화살표: {brief(unlabeled)}"))
    return findings


RULES: dict[str, Rule] = {
    "flowchart": flowchart,
    "swimlane": swimlane,
    "erd": erd,
    "software-architecture": software_architecture,
    "system-architecture": system_architecture,
    "network-architecture": network_architecture,
}
