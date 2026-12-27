import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree  # noqa: S405 - 파싱은 drawio.parse_xml 이 DTD 를 거부한 뒤 수행

from domyeon.errors import DomyeonError
from domyeon.figure.bundle import read_raw, structure_problems, write_figure
from domyeon.figure.drawio import parse_drawio, parse_xml
from domyeon.figure.mermaid import FLOWCHART_HEADERS, front_title, parse_flowchart
from domyeon.figure.model import LEGEND_ID, TITLE_ID, Diagram
from domyeon.figure.render import Run, Which, failure_reason, headless, run_tool
from domyeon.figure.source import mermaid_body, mermaid_header
from domyeon.paths import write_atomic

TOOL = "drawio"
_WRAPPERS = ("object", "UserObject")
_REFERENCES = ("parent", "source", "target")
_NOT_WORD = re.compile(r"\W+")


@dataclass(frozen=True)
class ConvertResult:
    target: Path
    notes: tuple[str, ...]


def _new_ids(root: ElementTree.Element, title: str) -> dict[str, str]:
    """draw.io 가 붙인 번호 식별자를 mermaid 원본의 식별자로 되돌리는 대응표."""
    mapping: dict[str, str] = {}
    for item in root:
        old = item.get("id") or ""
        marker = item.get("mermaidId") or ""
        kind, _, name = marker.partition(":")
        if item.tag in _WRAPPERS and kind == "n" and name:
            mapping[old] = name
        elif item.tag in _WRAPPERS and kind == "e" and name:
            mapping[old] = "e-" + _NOT_WORD.sub("-", name).strip("-")
        elif title and item.tag == "mxCell" and TITLE_ID not in mapping.values():
            is_text = (item.get("style") or "").startswith("text;")
            if is_text and (item.get("value") or "").strip() == title:
                mapping[old] = TITLE_ID
    return mapping


def restore_ids(text: str, title: str) -> str:
    """draw.io 가 mermaid 에서 만든 XML 의 식별자를 원본의 것으로 바꾼다."""
    try:
        tree = parse_xml(text)
    except (ValueError, ElementTree.ParseError) as exc:
        raise DomyeonError(f"변환 결과를 읽을 수 없음: {exc}") from exc
    root = tree.find(".//root")
    if root is None:
        raise DomyeonError("변환 결과에 모델이 없음")
    mapping = _new_ids(root, title)
    kept = {item.get("id") for item in root} - set(mapping)
    renamed = list(mapping.values())
    clash = sorted({name for name in renamed if renamed.count(name) > 1 or name in kept})
    if clash:
        raise DomyeonError(f"식별자가 겹쳐 변환하지 않음: {', '.join(clash[:5])}")
    for item in root:
        if item.get("id") in mapping:
            item.set("id", mapping[item.get("id")])
        for cell in (item, *item.findall("mxCell")):
            for key in _REFERENCES:
                if cell.get(key) in mapping:
                    cell.set(key, mapping[cell.get(key)])
    ElementTree.indent(tree, space="  ")
    return ElementTree.tostring(tree, encoding="unicode") + "\n"


def _edges(diagram: Diagram) -> list[tuple]:
    return sorted((e.source, e.target, e.label, e.direction, e.dashed) for e in diagram.edges)


def differences(before: Diagram, after: Diagram) -> tuple[list[str], list[str]]:
    """변환 전후의 차이. (변환을 막는 차이, 알리기만 하는 차이)"""
    blocking, notes = [], []
    lost = sorted(before.node_ids() - after.node_ids())
    added = sorted(after.node_ids() - before.node_ids())
    if lost or added:
        blocking.append(f"요소 식별자 다름: 빠짐 {lost[:5]}, 생김 {added[:5]}")
    if before.group_ids() != after.group_ids():
        changed = sorted(before.group_ids() ^ after.group_ids())
        blocking.append(f"묶음 식별자 다름: {changed[:5]}")
    ends = [edge[:2] for edge in _edges(before)]
    if ends != [edge[:2] for edge in _edges(after)]:
        blocking.append(f"관계의 양 끝 다름: 원본 {len(ends)}개, 결과 {len(after.edges)}개")
    if blocking:
        return blocking, notes
    groups = {node.id: node.group for node in after.nodes}
    moved = sorted(node.id for node in before.nodes if groups[node.id] != node.group)
    if moved:
        blocking.append(f"요소가 속한 묶음 다름: {moved[:5]}")
    if _edges(before) != _edges(after):
        notes.append("관계의 표기·방향·선 모양이 원본과 다름: 그림에서 확인")
    labels = {node.id: node.label for node in after.nodes}
    relabeled = sorted(node.id for node in before.nodes if labels[node.id] != node.label)
    if relabeled:
        notes.append(f"이름 표기가 원본과 다른 요소: {', '.join(relabeled[:5])}")
    shapes = {node.id: node.shape for node in after.nodes}
    reshaped = sorted(node.id for node in before.nodes if shapes[node.id] != node.shape)
    if reshaped:
        notes.append(f"도형 종류가 원본과 다른 요소: {', '.join(reshaped[:5])}")
    if before.title and not after.title:
        notes.append(f'제목 셀을 찾지 못함: id="{TITLE_ID}" 인 글자 셀 추가')
    if before.has_legend and not after.has_legend:
        notes.append(f'범례 묶음을 찾지 못함: 식별자 "{LEGEND_ID}" 확인')
    return blocking, notes


def _read_flowchart(source: Path) -> Diagram:
    text = source.read_text(encoding="utf-8")
    body = mermaid_body(text) or [""]
    header = mermaid_header(body)
    if header not in FLOWCHART_HEADERS:
        raise DomyeonError(f"mermaid {header} 선언은 변환 대상이 아님 (flowchart 만 지원)")
    return parse_flowchart(body, front_title(text))


def _export_xml(source: Path, exe: str, run: Run, which: Which) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / f"{source.stem}.drawio"
        argv = [exe, "-x", "-f", "xml", "-u", "-o", str(output), str(source)]
        done = run(headless(TOOL, argv, which))
        if done.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
            raise DomyeonError(f"{TOOL} 변환 실패{failure_reason(done)}")
        return output.read_text(encoding="utf-8")


def _switch_bundle(folder: Path, source: Path, target: Path) -> bool:
    """묶음이 있으면 원본을 새 파일로 바꾸고 다시 렌더하도록 표시."""
    raw = read_raw(folder)
    if raw is None:
        return False
    problems = structure_problems(raw)
    if problems:
        raise DomyeonError(f"figure.json 형식 오류: {problems[0]}")
    if raw["source"] != source.name:
        raise DomyeonError(f"이 묶음의 원본은 {raw['source']}: 그림 하나는 폴더 하나")
    raw["source"] = target.name
    raw["render"].update(rendered=False, tool="", note="원본 변환 후 렌더 전", source_sha256="")
    raw["visual_check"] = False
    write_figure(folder, raw)
    return True


def convert_source(source: Path, which: Which | None = None, run: Run = run_tool) -> ConvertResult:
    """mermaid flowchart 원본 옆에 식별자가 같은 draw.io 원본을 만든다."""
    which = which or shutil.which
    if source.suffix != ".mmd":
        raise DomyeonError(f"mermaid 원본(.mmd)만 변환: {source.name}")
    target = source.with_suffix(".drawio")
    if target.exists():
        raise DomyeonError(f"이미 있음: {target.name} (덮어쓰지 않음)")
    before = _read_flowchart(source)
    if before.unread:
        raise DomyeonError(f"읽지 못한 문장이 있어 변환하지 않음: {before.unread[0]}")
    exe = which(TOOL)
    if not exe:
        raise DomyeonError(f"{TOOL} 없음: 변환은 draw.io 데스크톱의 명령이 필요")
    text = restore_ids(_export_xml(source, exe, run, which), before.title)
    after = parse_drawio(text)
    if after is None:
        raise DomyeonError("변환 결과의 모델을 읽지 못함")
    blocking, notes = differences(before, after)
    if blocking:
        raise DomyeonError("변환 결과가 원본과 달라 쓰지 않음: " + " / ".join(blocking))
    write_atomic(target, text.encode("utf-8"))
    if _switch_bundle(source.parent, source, target):
        notes.append(f"figure.json 의 원본을 {target.name} 로 바꿈: render 다시 실행")
    notes.append(f"원래 원본 {source.name} 은 남겨 둠: 두 원본을 함께 고치지 않도록 정리")
    return ConvertResult(target, tuple(notes))
