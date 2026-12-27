from pathlib import Path

from domyeon.errors import DomyeonError
from domyeon.figure.bundle import FIGURE_NAME, read_raw, structure_problems
from domyeon.findings import Finding

NAME = "뷰"


def find_bundles(folder: Path) -> list[Path]:
    """폴더 아래의 묶음 폴더들. 숨김 폴더 안은 보지 않음."""
    return sorted(
        path.parent
        for path in folder.rglob(FIGURE_NAME)
        if path.is_file()
        and not any(part.startswith(".") for part in path.relative_to(folder).parts)
    )


def _load(folder: Path) -> dict | None:
    try:
        raw = read_raw(folder)
    except DomyeonError:  # 읽지 못한 묶음은 묶음별 검사가 보고
        return None
    return raw if raw is not None and not structure_problems(raw) else None


def check_views(root: Path, bundles: list[Path]) -> list[Finding]:
    """같은 대상(subject)을 그린 묶음들이 같은 요소에 같은 식별자를 쓰는지 대조."""
    subjects: dict[str, list[tuple[str, dict]]] = {}
    for folder in bundles:
        figure = _load(folder)
        subject = (figure or {}).get("subject", "").strip()
        if subject:
            subjects.setdefault(subject, []).append((folder.relative_to(root).as_posix(), figure))
    findings = []
    for subject, figures in sorted(subjects.items()):
        if len(figures) < 2:
            continue
        names: dict[str, dict[str, str]] = {}
        ids: dict[str, dict[str, str]] = {}
        seen: dict[str, int] = {}
        for label, figure in figures:
            for item in figure["elements"]:
                seen[item["id"]] = seen.get(item["id"], 0) + 1
                name = " ".join(item.get("name", "").split())
                if name:
                    names.setdefault(item["id"], {}).setdefault(name, label)
                    ids.setdefault(name, {}).setdefault(item["id"], label)
        errors = []
        for key, found in sorted(names.items()):
            if len(found) > 1:
                detail = ", ".join(f"{name} ({label})" for name, label in found.items())
                errors.append(f"대상 {subject}: 식별자 {key} 의 이름이 그림마다 다름: {detail}")
        for name, found in sorted(ids.items()):
            if len(found) > 1:
                detail = ", ".join(f"{key} ({label})" for key, label in found.items())
                errors.append(f"대상 {subject}: 같은 이름 {name} 에 다른 식별자: {detail}")
        findings.extend(Finding("error", NAME, message) for message in errors)
        shared = sum(1 for count in seen.values() if count > 1)
        if not errors and shared:
            summary = f"대상 {subject}: 그림 {len(figures)}개, 공통 식별자 {shared}개"
            findings.append(Finding("ok", NAME, summary))
        elif not errors:
            findings.append(
                Finding("warn", NAME, f"대상 {subject}: 그림 {len(figures)}개에 공통 식별자 없음")
            )
    return findings
