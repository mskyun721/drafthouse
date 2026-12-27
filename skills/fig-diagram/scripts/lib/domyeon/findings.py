from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Level = Literal["ok", "warn", "error"]


@dataclass(frozen=True)
class Finding:
    level: Level
    name: str
    message: str


def render_findings(findings: Sequence[Finding]) -> str:
    return "\n".join(f"[{f.level}] {f.name}: {f.message}" for f in findings)


def has_error(findings: Sequence[Finding]) -> bool:
    return any(f.level == "error" for f in findings)
