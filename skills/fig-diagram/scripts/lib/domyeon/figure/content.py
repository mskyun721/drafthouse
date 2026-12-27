from pathlib import Path

from domyeon.config import Config
from domyeon.figure.bundle import KINDS
from domyeon.figure.drawio import parse_drawio
from domyeon.figure.kinds import NAME, RULES, brief
from domyeon.figure.mermaid import (
    ER_HEADER,
    FLOWCHART_HEADERS,
    front_title,
    parse_er,
    parse_flowchart,
)
from domyeon.figure.model import Diagram
from domyeon.figure.source import mermaid_body, mermaid_header
from domyeon.findings import Finding


def read_diagram(source: Path) -> tuple[Diagram | None, str]:
    """형식 검사를 통과한 원본에서 요소와 관계를 읽는다. 못 읽으면 (None, 이유)."""
    text = source.read_text(encoding="utf-8")
    if source.suffix == ".mmd":
        body = mermaid_body(text) or [""]
        header = mermaid_header(body)
        if header == ER_HEADER:
            return parse_er(body, front_title(text)), ""
        if header not in FLOWCHART_HEADERS:
            return None, f"mermaid {header} 선언은 대상이 아님 (flowchart, erDiagram 지원)"
        return parse_flowchart(body, front_title(text)), ""
    diagram = parse_drawio(text)
    return diagram, "" if diagram else "draw.io 모델을 읽지 못함"


def _identifiers(figure: dict, diagram: Diagram) -> list[Finding]:
    listed = [item["id"] for item in figure["elements"]]
    if not listed:
        return [Finding("error", NAME, "elements 없음: 원본의 요소를 식별자와 이름으로 기록")]
    findings = []
    known = diagram.node_ids() | diagram.group_ids()
    absent = [i for i in listed if i not in known]
    if absent:
        findings.append(Finding("error", NAME, f"원본에 없는 요소: {brief(absent)}"))
    unlisted = [node.id for node in diagram.nodes if node.id not in set(listed)]
    if unlisted:
        findings.append(Finding("error", NAME, f"elements 에 없는 원본 요소: {brief(unlisted)}"))
    unnamed = [item["id"] for item in figure["elements"] if not item.get("name", "").strip()]
    if unnamed:
        findings.append(Finding("warn", NAME, f"이름 없는 요소: {brief(unnamed)}"))
    return findings


def check_content(figure: dict, diagram: Diagram, config: Config) -> list[Finding]:
    findings = _identifiers(figure, diagram)
    count = len(diagram.nodes)
    if count > config.max_elements:
        findings.append(
            Finding(
                "error",
                NAME,
                f"요소 {count}개: 상한 {config.max_elements}개 초과, 개요와 상세로 분할",
            )
        )
    if diagram.dangling:
        dangling = brief(list(diagram.dangling))
        findings.append(Finding("error", NAME, f"양 끝이 연결되지 않은 선: {dangling}"))
    if diagram.unread:
        unread = " / ".join(diagram.unread[:3])
        findings.append(Finding("warn", NAME, f"읽지 못한 문장 {len(diagram.unread)}개: {unread}"))
    if not diagram.title:
        findings.append(Finding("warn", NAME, "그림 안에 제목 없음"))
    if not figure["evidence"]:
        findings.append(Finding("warn", NAME, "근거 경로(evidence) 없음"))
    if figure["kind"] in KINDS:
        findings.extend(RULES[figure["kind"]](diagram, figure, config))
    if not any(f.level == "error" for f in findings):
        summary = f"요소 {count}개 (상한 {config.max_elements}개), 관계 {len(diagram.edges)}개"
        findings.insert(0, Finding("ok", NAME, summary))
    return findings
