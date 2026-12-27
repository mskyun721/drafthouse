import argparse
import sys
from pathlib import Path

from domyeon.errors import DomyeonError
from domyeon.figure.bundle import FIGURE_NAME
from domyeon.figure.check import check_bundle
from domyeon.figure.convert import convert_source
from domyeon.figure.diff import diff_figures, load
from domyeon.figure.record import record_bundle
from domyeon.figure.render import render_source
from domyeon.figure.source import check_source
from domyeon.figure.textview import text_of
from domyeon.figure.views import check_views, find_bundles
from domyeon.findings import has_error, render_findings


def cmd_render(args: argparse.Namespace) -> int:
    source = Path(args.source)
    if source.is_dir():
        raise DomyeonError(f"원본 파일을 지정: {source}")
    findings = check_source(source)
    if has_error(findings):
        print(render_findings(findings))
        return 1
    result = render_source(source)
    print(result.message)
    return 0


def cmd_convert(args: argparse.Namespace) -> int:
    source = Path(args.source)
    findings = check_source(source)
    if has_error(findings):
        print(render_findings(findings))
        return 1
    result = convert_source(source)
    print(f"변환 완료: {result.target.name}")
    for note in result.notes:
        print(f"- {note}")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    result = diff_figures(Path(args.before), Path(args.after))
    print(f"차이 {len(result.changes)}건" if result.changes else "차이 없음")
    for change in result.changes:
        print(f"- {change}")
    for note in result.notes:
        print(f"참고: {note}")
    return 0


def cmd_text(args: argparse.Namespace) -> int:
    side = load(Path(args.path))
    view = text_of(side.source, side.diagram)
    print(view.text)
    for note in view.notes:
        print(f"참고: {note}", file=sys.stderr)
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    result = record_bundle(Path(args.path))
    print(result.message)
    for line in result.lines:
        print(f"- {line}")
    for note in result.notes:
        print(f"참고: {note}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    path = Path(args.path)
    bundles = find_bundles(path) if path.is_dir() and not (path / FIGURE_NAME).is_file() else []
    if not bundles:
        findings = check_bundle(path)
        print(render_findings(findings))
        return 1 if has_error(findings) else 0
    failed = False
    for folder in bundles:
        findings = check_bundle(folder)
        failed = failed or has_error(findings)
        print(f"# {folder.relative_to(path).as_posix()}")
        print(render_findings(findings))
    views = check_views(path, bundles)
    if views:
        print("# 뷰 대조")
        print(render_findings(views))
    return 1 if failed or has_error(views) else 0
