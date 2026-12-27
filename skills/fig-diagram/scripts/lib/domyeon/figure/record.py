"""근거 파일의 지금 해시를 figure.json 에 기록한다."""

from dataclasses import dataclass
from pathlib import Path

from domyeon.errors import DomyeonError
from domyeon.figure.bundle import (
    EVIDENCE_RECORD,
    FIGURE_NAME,
    read_raw,
    structure_problems,
    write_figure,
)
from domyeon.figure.check import resolve
from domyeon.figure.evidence import NO_ROOT, project_root, snapshot


@dataclass(frozen=True)
class RecordResult:
    message: str
    lines: tuple[str, ...]
    notes: tuple[str, ...]


def _state(old: str | None, new: str) -> str:
    if old is None:
        return "새로 기록"
    return "그대로" if old == new else "바뀜"


def record_bundle(path: Path) -> RecordResult:
    """대조를 마친 뒤 부른다. 근거를 하나라도 기록하지 못하면 아무것도 쓰지 않는다."""
    folder, _ = resolve(path)
    figure = read_raw(folder)
    if figure is None:
        raise DomyeonError(f"{FIGURE_NAME} 없음: domyeon render <원본> 실행")
    problems = structure_problems(figure)
    if problems:
        raise DomyeonError(f"{FIGURE_NAME} 형식 오류: {problems[0]}")
    root = project_root(folder)
    if root is None:
        raise DomyeonError(f"근거를 기록하지 못함: {NO_ROOT}")
    hashes, skipped = snapshot(root, figure["evidence"])
    old = figure.get(EVIDENCE_RECORD)
    lines = [f"{name}: {_state((old or {}).get(name), digest)}" for name, digest in hashes.items()]
    lines += [f"{name}: 기록 삭제" for name in old or {} if name not in hashes]
    if (hashes or None) != old:
        figure.pop(EVIDENCE_RECORD, None)
        if hashes:
            figure[EVIDENCE_RECORD] = hashes
        write_figure(folder, figure)
    message = f"근거 기록: {len(hashes)}개" if hashes else "기록할 근거 파일 없음"
    return RecordResult(message, tuple(lines), tuple(f"기록하지 않음: {s}" for s in skipped))
