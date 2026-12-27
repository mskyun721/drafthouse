import argparse
import sys
from pathlib import Path

from domyeon import __version__
from domyeon.doctor import run_doctor
from domyeon.errors import DomyeonError
from domyeon.figure.commands import (
    cmd_check,
    cmd_convert,
    cmd_diff,
    cmd_record,
    cmd_render,
    cmd_text,
)
from domyeon.findings import has_error, render_findings


def cmd_doctor(args: argparse.Namespace) -> int:
    findings = run_doctor(Path(args.root))
    print(render_findings(findings))
    return 1 if has_error(findings) else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="domyeon", description="그림 묶음 렌더와 점검")
    parser.add_argument("--version", action="version", version=f"domyeon {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="<command>")

    doctor = commands.add_parser("doctor", help="스킬, 설정, 렌더 도구 점검")
    doctor.add_argument("--root", default=".", help="대상 프로젝트 경로 (기본: 현재 폴더)")
    doctor.set_defaults(handler=cmd_doctor)

    render = commands.add_parser("render", help="원본에서 SVG·PNG 를 만들고 figure.json 갱신")
    render.add_argument("source", help="원본 파일 (.mmd, .drawio)")
    render.set_defaults(handler=cmd_render)

    convert = commands.add_parser("convert", help="mermaid flowchart 원본을 draw.io 원본으로 변환")
    convert.add_argument("source", help="mermaid 원본 파일 (.mmd)")
    convert.set_defaults(handler=cmd_convert)

    diff = commands.add_parser("diff", help="두 그림의 요소·묶음·관계·기록 차이")
    diff.add_argument("before", help="이전 그림: 묶음 폴더, figure.json 또는 원본 파일")
    diff.add_argument("after", help="이후 그림: 묶음 폴더, figure.json 또는 원본 파일")
    diff.set_defaults(handler=cmd_diff)

    text = commands.add_parser("text", help="draw.io 원본을 mermaid 글자로 출력")
    text.add_argument("path", help="묶음 폴더, figure.json 또는 원본 파일 (.drawio)")
    text.set_defaults(handler=cmd_text)

    record = commands.add_parser("record", help="근거 파일의 지금 해시를 figure.json 에 기록")
    record.add_argument("path", help="묶음 폴더, figure.json 또는 원본 파일")
    record.set_defaults(handler=cmd_record)

    check = commands.add_parser("check", help="그림 묶음의 형식·내용 검사")
    check.add_argument("path", help="묶음 폴더, figure.json, 원본 파일 또는 묶음들이 든 폴더")
    check.set_defaults(handler=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        handler = getattr(args, "handler", None)
        if handler is None:
            parser.print_help()
            return 2
        return handler(args)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    except (DomyeonError, OSError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1
