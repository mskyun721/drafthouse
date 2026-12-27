from pathlib import Path

from domyeon.config import Config, find_config
from domyeon.errors import DomyeonError
from domyeon.figure.bundle import (
    EVIDENCE_RECORD,
    FIGURE_NAME,
    KINDS,
    SOURCE_TYPES,
    plain_name,
    read_raw,
    sha256_of,
    structure_problems,
)
from domyeon.figure.content import check_content, read_diagram
from domyeon.figure.evidence import check_evidence, check_recorded
from domyeon.figure.layout import check_layout, read_rendered
from domyeon.figure.legibility import check_legibility
from domyeon.figure.scan import scan
from domyeon.figure.source import check_source
from domyeon.findings import Finding, has_error

NAME = "묶음"
RENDER = "렌더"
CONTENT = "내용"


def _error(message: str) -> Finding:
    return Finding("error", NAME, message)


def resolve(path: Path) -> tuple[Path, Path | None]:
    """폴더, figure.json, 원본 파일 중 무엇을 받아도 (묶음 폴더, 지정된 원본)으로 바꾼다."""
    if path.is_dir():
        return path, None
    if not path.is_file():
        raise DomyeonError(f"경로 없음: {path}")
    if path.name == FIGURE_NAME:
        return path.parent, None
    return path.parent, path


def _render_findings(folder: Path, figure: dict, source: Path | None) -> list[Finding]:
    render = figure["render"]
    if figure["visual_check"] and not render["rendered"]:
        return [Finding("error", RENDER, "렌더하지 않았는데 육안 확인으로 기록됨")]
    if not render["rendered"]:
        return [Finding("warn", RENDER, render["note"] or "렌더 안 함: domyeon render 실행")]
    missing = [key for key in ("svg", "png") if not render[key]]
    missing += [render[key] for key in ("svg", "png") if render[key] and not
                (folder / render[key]).is_file()]  # fmt: skip
    if missing:
        return [Finding("error", RENDER, f"렌더 결과 없음: {', '.join(missing)}")]
    findings = []
    if source is not None and source.is_file() and render["source_sha256"] != sha256_of(source):
        findings.append(Finding("warn", RENDER, "렌더 후 원본이 바뀜: domyeon render 재실행"))
    else:
        findings.append(
            Finding("ok", RENDER, f"{render['svg']}, {render['png']} ({render['tool']})")
        )
    if render["note"]:
        findings.append(Finding("warn", RENDER, render["note"]))
    if not figure["visual_check"]:
        findings.append(Finding("warn", RENDER, "육안 확인 안 함"))
    return findings


def _source_findings(folder: Path, figure: dict, source: Path, config: Config) -> list[Finding]:
    findings = check_source(source)
    figure_text = (folder / FIGURE_NAME).read_text(encoding="utf-8")
    if has_error(findings):
        return [*findings, *scan([figure_text], [figure_text])]
    source_text = source.read_text(encoding="utf-8")
    diagram, reason = read_diagram(source)
    shown = source_text
    if diagram is None:
        findings.append(Finding("warn", CONTENT, f"내용 검사 안 함: {reason}"))
    else:
        findings.extend(check_content(figure, diagram, config))
        if source.suffix == ".drawio":
            parts = [diagram.title, *(n.label for n in diagram.nodes)]
            parts += [e.label for e in diagram.edges] + [g.label for g in diagram.groups]
            shown = "\n".join(parts)
            fresh = figure["render"]["source_sha256"] == sha256_of(source)
            findings.extend(check_layout(source_text, read_rendered(folder, figure, fresh)))
    findings.extend(check_evidence(folder, figure["evidence"]))
    findings.extend(check_recorded(folder, figure["evidence"], figure.get(EVIDENCE_RECORD)))
    findings.extend(scan([figure_text, source_text], [figure_text, shown]))
    return findings


def check_bundle(path: Path, config: Config | None = None) -> list[Finding]:
    folder, given = resolve(path)
    config = config or find_config(folder)
    try:
        raw = read_raw(folder)
    except DomyeonError as exc:
        return [_error(str(exc)), *(check_source(given) if given else [])]
    if raw is None:
        missing = _error(f"{FIGURE_NAME} 없음: domyeon render <원본> 실행")
        return [missing, *(check_source(given) if given else [])]
    problems = structure_problems(raw)
    if problems:
        return [*(_error(p) for p in problems), *(check_source(given) if given else [])]

    findings = []
    if given is not None and given.name != raw["source"]:
        findings.append(_error(f"이 묶음의 원본은 {raw['source']}: {given.name} 이 아님"))
    source = None
    if not plain_name(raw["source"]) or Path(raw["source"]).suffix not in SOURCE_TYPES:
        findings.append(
            _error(f"source: 묶음 폴더 안의 .mmd·.drawio 파일 이름이 아님: {raw['source']}")
        )
    else:
        source = folder / raw["source"]
    if not raw["kind"]:
        findings.append(_error("kind 없음"))
    elif raw["kind"] not in KINDS:
        findings.append(_error(f"kind 를 알 수 없음: {raw['kind']} (지원: {', '.join(KINDS)})"))
    findings.extend(_error(f"{key} 없음") for key in ("title", "alt") if not raw[key].strip())
    if not any(f.level == "error" for f in findings):
        findings.append(Finding("ok", NAME, f"{raw['kind']}, 요소 {len(raw['elements'])}개"))
    if source is not None:
        findings.extend(_source_findings(folder, raw, source, config))
    findings.extend(_render_findings(folder, raw, source))
    svg = raw["render"]["svg"]
    if raw["render"]["rendered"] and svg and (folder / svg).is_file():
        findings.extend(check_legibility(folder / svg, config))
    return findings
