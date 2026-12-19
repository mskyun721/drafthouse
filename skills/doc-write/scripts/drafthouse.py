#!/usr/bin/env python3
"""drafthouse 스킬 동봉 스크립트. 표준 라이브러리만 사용한다."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MAX_BODY_LINES = 500
MAX_DESCRIPTION = 1024
MAX_NAME = 64
MIN_PYTHON = (3, 10)


def parse_frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    result: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return result
        key, sep, value = line.partition(":")
        if sep and key.strip() and not line.startswith((" ", "\t")):
            result[key.strip()] = value.strip()
    return {}  # 닫는 구분선 없음


def body_of(text: str) -> str:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[i + 1 :])
    return text


def check_skill(skill_dir: Path) -> list[str]:
    reasons: list[str] = []
    path = skill_dir / "SKILL.md"
    if not path.is_file():
        return [f"SKILL.md 없음: {skill_dir}"]
    text = path.read_text(encoding="utf-8")
    fm = parse_frontmatter(text)
    if not fm:
        return ["front-matter 없음 또는 닫히지 않음"]
    name = fm.get("name", "")
    if not 1 <= len(name) <= MAX_NAME:
        reasons.append(f"name 길이는 1~{MAX_NAME}자여야 함")
    elif name != skill_dir.name:
        reasons.append(f"name({name})이 폴더 이름({skill_dir.name})과 다름")
    description = fm.get("description", "")
    if not 1 <= len(description) <= MAX_DESCRIPTION:
        reasons.append(f"description 길이는 1~{MAX_DESCRIPTION}자여야 함")
    body_lines = len(body_of(text).strip("\n").splitlines())
    if body_lines > MAX_BODY_LINES:
        reasons.append(f"본문 {body_lines}줄, {MAX_BODY_LINES}줄 이하여야 함")
    return reasons


def check_manifests(root: Path) -> list[str]:
    reasons: list[str] = []
    for name in ("plugin.json", "marketplace.json"):
        path = root / ".claude-plugin" / name
        if not path.is_file():
            continue
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            reasons.append(f"{name} 파싱 실패: {exc}")
    return reasons


def doctor() -> int:
    skill_dir = Path(__file__).resolve().parents[1]
    checks: list[tuple[str, list[str]]] = []
    version = sys.version_info[:2]
    checks.append(
        (
            f"python {version[0]}.{version[1]}",
            [] if version >= MIN_PYTHON else [f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]} 이상 필요"],
        )
    )
    checks.append((f"skill {skill_dir.name}", check_skill(skill_dir)))
    plugin_root = skill_dir.parents[1]
    if (plugin_root / ".claude-plugin").is_dir():
        checks.append(("manifests", check_manifests(plugin_root)))
    failed = False
    for label, reasons in checks:
        if reasons:
            failed = True
            print(f"fail: {label}")
            for reason in reasons:
                print(f"  - {reason}")
        else:
            print(f"ok: {label}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="drafthouse")
    parser.add_subparsers(dest="command", required=True).add_parser("doctor")
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return doctor()
    return 1


if __name__ == "__main__":
    sys.exit(main())
