#!/usr/bin/env python3
"""drafthouse 스킬 동봉 스크립트. 표준 라이브러리만 사용한다."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import unquote

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

MAX_BODY_LINES = 500
MAX_DESCRIPTION = 1024
MAX_NAME = 64
MIN_PYTHON = (3, 10)

SKILL_DIR = Path(__file__).resolve().parents[1]
CONFIG_NAME = "drafthouse.toml"
BUILTIN_KINDS = ("report", "post", "sop", "manual", "brief")
STATUSES = ("draft", "approved", "rejected")
NEUTRAL_FIELDS = ("title", "status", "date")
OPTIONAL_MARK = "(선택)"
SKIP_DIRS = {"node_modules"}
FIGURE_FILE = "figure.json"
FIGURE_FORMAT = 1  # 읽을 수 있는 그림 묶음 형식 버전의 상한
ID_HEADERS = ("id", "식별자")
SKILL_KEYS = ("name", "description", "license", "allowed-tools", "metadata", "compatibility")
INVISIBLE = "\u200b\u200c\u2060\ufeff"
# 대화 응답에서 문서로 딸려 온 문구. 문서 안에서 쓸 일이 드문 것만 둔다.
CHAT_RESIDUE = (
    "도움이 되셨기를",
    "도움이 되었기를",
    "도움이 되길 바랍니다",
    "궁금한 점이 있으시면",
    "추가로 필요한 것이 있으면",
    "더 필요한 것이 있으면",
    "물론입니다",
    "좋은 질문입니다",
    "AI 언어 모델로서",
    "제 지식 컷오프",
    "제가 학습한 시점",
    "i hope this helps",
    "let me know if you",
    "feel free to ask",
    "great question",
    "as an ai language model",
    "my knowledge cutoff",
    "as of my last update",
)

# 접두가 정해진 토큰 형태만 본다. 일반 문장("password: 8자 이상")은 걸리지 않는다.
SECRET_PATTERNS: dict[str, re.Pattern[str]] = {
    "private-key": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    "aws-access-key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "github-token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b"),
    "notion-token": re.compile(r"\b(?:ntn_[A-Za-z0-9]{40,}|secret_[A-Za-z0-9]{43})\b"),
    "slack-token": re.compile(r"\bxox[abpr]-[0-9]{6,}-[A-Za-z0-9-]{8,}"),
    "atlassian-token": re.compile(r"\bATATT3[A-Za-z0-9_=-]{40,}"),
    "google-api-key": re.compile(r"(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])"),
    "anthropic-key": re.compile(r"(?<![A-Za-z0-9_-])sk-ant-[A-Za-z0-9_-]{20,}"),
    "openai-key": re.compile(r"(?<![A-Za-z0-9_-])sk-(?!ant-)(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}"),
    "stripe-key": re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9A-Za-z]{16,}"),
    "gitlab-token": re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    # 자리 표시 비밀번호(`<pw>`, `${PW}`, `{pw}`, `***`)는 제외
    "url-credentials": re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:(?![<{$*])[^/\s@]+@"),
}

_STR = r'"((?:[^"\\]|\\.)*)"|\'([^\']*)\''
_KEY = r'"([^"]*)"|\'([^\']*)\'|([A-Za-z0-9_-]+)'
_FENCE = re.compile(r"(`{3,}|~{3,})")
_HEADING = re.compile(r"(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
_LINK = re.compile(r"(!?)\[((?:[^\]\\]|\\.)*)\]\(\s*(?:<([^>]*)>|([^)\s]+))(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`]*`")
_PLACEHOLDER = re.compile(r"(?<![A-Za-z0-9_])(?:TODO|TBD|FIXME)(?![A-Za-z0-9_])|여기에 입력|내용을 입력")
_ANGLE = re.compile(r"(?<![A-Za-z0-9_])<[^<>\s/!:][^<>:]*>")
_NOTE_DEF = re.compile(r"[ \t>]*\[\^([^\]\s]+)\]:")
_NOTE_REF = re.compile(r"\[\^([^\]\s]+)\]")
_CAPTION_NUMBER = re.compile(r"(?:그림|표|Figure|Fig\.?)\s*\d+[.:]?\s*", re.IGNORECASE)
_SKILL_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_SKILL_FILE = re.compile(r"(?:(?<=[`\s(])|^)((?:references|assets|scripts)/[^`\s)]+)")
_TABLE_RULE = re.compile(r"\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?")


class ConfigError(Exception):
    pass


# ---------- front-matter ----------


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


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
            result[key.strip()] = _unquote(value.strip())
    return {}  # 닫는 구분선 없음


def body_of(text: str) -> str:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return "\n".join(lines[i + 1 :])
    return text


# ---------- 스킬 형식 ----------


def check_skill(skill_dir: Path) -> list[str]:
    reasons: list[str] = []
    path = skill_dir / "SKILL.md"
    if not path.is_file():
        return [f"SKILL.md 없음: {skill_dir}"]
    text = path.read_text(encoding="utf-8")
    fm = parse_frontmatter(text)
    if not fm:
        return ["front-matter 없음 또는 닫히지 않음"]
    unknown = sorted(set(fm) - set(SKILL_KEYS))
    if unknown:
        reasons.append(f"front-matter 에 허용하지 않는 키: {', '.join(unknown)}")
    name = fm.get("name", "")
    if not 1 <= len(name) <= MAX_NAME:
        reasons.append(f"name 길이는 1~{MAX_NAME}자여야 함")
    elif not _SKILL_NAME.fullmatch(name):
        reasons.append("name 은 소문자·숫자와 하이픈만 사용, 하이픈으로 시작·끝나거나 연속하면 안 됨")
    elif name != skill_dir.name:
        reasons.append(f"name({name})이 폴더 이름({skill_dir.name})과 다름")
    description = fm.get("description", "")
    if not 1 <= len(description) <= MAX_DESCRIPTION:
        reasons.append(f"description 길이는 1~{MAX_DESCRIPTION}자여야 함")
    if "<" in description or ">" in description:
        reasons.append("description 에 꺾쇠 괄호를 쓸 수 없음")
    body_lines = len(body_of(text).strip("\n").splitlines())
    if body_lines > MAX_BODY_LINES:
        reasons.append(f"본문 {body_lines}줄, {MAX_BODY_LINES}줄 이하여야 함")
    spans = _INLINE_CODE.findall(body_of(text)) + [f"({m[2] or m[3]})" for m in _LINK.findall(body_of(text))]
    paths = [path.split("#")[0].rstrip(".,") for span in spans for path in _SKILL_FILE.findall(span)]
    for rel in dict.fromkeys(paths):
        if rel and not re.search(r"[<>*]", rel) and not (skill_dir / rel).exists():
            reasons.append(f"참조한 파일 없음: {rel}")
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


def check_builtin_kinds(skill_dir: Path) -> list[str]:
    reasons: list[str] = []
    for kind in BUILTIN_KINDS:
        for sub in ("assets/templates", "references"):
            if not (skill_dir / sub / f"{kind}.md").is_file():
                reasons.append(f"{sub}/{kind}.md 없음")
    return reasons


# ---------- 설정 ----------


@dataclass
class Config:
    docs: list[str] = field(default_factory=lambda: ["docs"])
    templates: list[str] = field(default_factory=lambda: ["templates"])
    kinds: dict[str, str] = field(default_factory=dict)


def _strip_comment(line: str) -> str:
    quote = ""
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\" and quote == '"':
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return line[:i]
        i += 1
    return line


def _toml_string(match: re.Match[str]) -> str:
    if match.group(2) is not None:
        return match.group(2)
    escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
    return re.sub(r"\\(.)", lambda m: escapes.get(m.group(1), m.group(1)), match.group(1))


def _toml_value(raw: str, lineno: int) -> object:
    raw = raw.strip()
    match = re.fullmatch(_STR, raw)
    if match:
        return _toml_string(match)
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        items: list[str] = []
        pos = 0
        while pos < len(inner):
            match = re.compile(_STR).match(inner, pos)
            sep = re.compile(r"\s*(?:,\s*|$)").match(inner, match.end()) if match else None
            if not match or not sep:
                raise ConfigError(f"{lineno}행: 문자열 배열만 지원")
            items.append(_toml_string(match))
            pos = sep.end()
        return items
    if raw in ("true", "false"):
        return raw == "true"
    if re.fullmatch(r"[+-]?\d+", raw):
        return int(raw)
    raise ConfigError(f"{lineno}행: 지원하지 않는 값")


def parse_toml_subset(text: str) -> dict[str, object]:
    """tomllib 이 없는 3.10 용. 문자열·문자열 배열·불리언·정수와 한 단계 테이블만 해석한다."""
    data: dict[str, object] = {}
    table = data
    lines = [_strip_comment(line).strip() for line in text.splitlines()]
    i = 0
    while i < len(lines):
        line, lineno = lines[i], i + 1
        i += 1
        if not line:
            continue
        header = re.fullmatch(rf"\[\s*(?:{_KEY})\s*\]", line)
        if header:
            name = next(g for g in header.groups() if g is not None)
            table = data.setdefault(name, {})
            if not isinstance(table, dict):
                raise ConfigError(f"{lineno}행: {name} 이 값과 테이블로 중복 정의됨")
            continue
        pair = re.match(rf"(?:{_KEY})\s*=\s*(.*)$", line)
        if not pair:
            raise ConfigError(f"{lineno}행: 해석할 수 없는 줄")
        key = next(g for g in pair.groups()[:3] if g is not None)
        raw = pair.group(4)
        while raw.startswith("[") and not raw.endswith("]") and i < len(lines):
            raw += " " + lines[i]
            i += 1
        table[key] = _toml_value(raw, lineno)
    return data


def parse_toml(text: str) -> dict[str, object]:
    if tomllib is None:
        return parse_toml_subset(text)
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(str(exc)) from exc


def _relative_paths(value: object, key: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{key} 는 문자열 배열이어야 함")
    for item in value:
        if Path(item).is_absolute() or ".." in Path(item).parts:
            raise ConfigError(f"{key} 는 프로젝트 안의 상대 경로여야 함: {item}")
    return list(value)


def load_config(root: Path) -> Config:
    path = root / CONFIG_NAME
    if not path.is_file():
        return Config()
    try:
        data = parse_toml(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        raise ConfigError(f"UTF-8 이 아님: {exc}") from exc
    config = Config()
    if "docs" in data:
        config.docs = _relative_paths(data["docs"], "docs")
        if not config.docs:
            raise ConfigError("docs 가 비어 있음")
    if "templates" in data:
        config.templates = _relative_paths(data["templates"], "templates")
    if "kinds" in data:
        kinds = data["kinds"]
        if not isinstance(kinds, dict) or not all(isinstance(v, str) and v for v in kinds.values()):
            raise ConfigError("[kinds] 는 '경로 패턴 = 유형' 문자열 쌍이어야 함")
        config.kinds = dict(kinds)
    return config


# ---------- 문서 ----------


@dataclass(frozen=True)
class Heading:
    line: int  # 1부터
    level: int
    title: str


@dataclass
class Doc:
    path: Path
    lines: list[str]
    fm: dict[str, str]
    fm_closed: bool
    body_start: int  # 본문 첫 줄의 0부터 세는 위치
    code: list[bool]
    headings: list[Heading]

    @property
    def title(self) -> str:
        return self.fm.get("title") or (self.headings[0].title if self.headings else "")


@dataclass(frozen=True)
class Template:
    kind: str
    path: Path
    sections: tuple[tuple[str, bool], ...]  # (절 제목, 선택 여부)
    builtin: bool


@dataclass(frozen=True)
class Finding:
    path: Path
    line: int
    level: str  # error | warn
    message: str


def parse_doc(path: Path, text: str) -> Doc:
    text = text.removeprefix("\ufeff")  # 맨 앞 BOM 은 내용이 아님
    lines = text.splitlines()
    fm: dict[str, str] = {}
    fm_closed = True
    body_start = 0
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            fm_closed = False
        else:
            fm = parse_frontmatter(text)
            body_start = end + 1
    code = [False] * len(lines)
    headings: list[Heading] = []
    fence = ""
    for i in range(body_start, len(lines)):
        stripped = lines[i].strip()
        mark = _FENCE.match(stripped)
        if fence:
            code[i] = True
            if mark and stripped == mark.group(1) and stripped[0] == fence[0] and len(stripped) >= len(fence):
                fence = ""
        elif mark:
            code[i] = True
            fence = mark.group(1)
        else:
            heading = _HEADING.match(lines[i])
            if heading:
                headings.append(Heading(i + 1, len(heading.group(1)), heading.group(2).strip()))
    return Doc(path, lines, fm, fm_closed, body_start, code, headings)


def section_name(title: str) -> tuple[str, bool]:
    if title.endswith(OPTIONAL_MARK):
        return title[: -len(OPTIONAL_MARK)].strip(), True
    return title, False


def load_templates(root: Path, config: Config, skill_dir: Path = SKILL_DIR) -> dict[str, Template]:
    """기본 유형 뒤에 프로젝트 템플릿을 읽어, 같은 이름이면 프로젝트 것이 우선한다."""
    folders = [(True, skill_dir / "assets" / "templates")]
    folders += [(False, root / name) for name in config.templates]
    result: dict[str, Template] = {}
    for builtin, folder in folders:
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            try:
                doc = parse_doc(path, path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
            kind = doc.fm.get("kind") or path.stem
            sections = tuple(section_name(h.title) for h in doc.headings if h.level == 2)
            result[kind] = Template(kind, path, sections, builtin)
    return result


def resolve_kind(doc: Doc, root: Path, config: Config) -> str:
    if doc.fm.get("kind"):
        return doc.fm["kind"]
    try:
        rel = doc.path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return ""
    for pattern, kind in config.kinds.items():
        if fnmatch.fnmatchcase(rel, pattern):
            return kind
    return ""


@dataclass(frozen=True)
class Link:
    index: int  # 줄의 0부터 세는 위치
    image: bool
    text: str
    target: str
    dest: Path


def local_links(doc: Doc, root: Path) -> list[Link]:
    """코드 밖에서 프로젝트 안의 파일을 가리키는 링크와 그림 참조."""
    found: list[Link] = []
    for i in range(doc.body_start, len(doc.lines)):
        if doc.code[i]:
            continue
        for match in _LINK.finditer(re.sub(r"`[^`]*`", "", doc.lines[i])):
            target = match.group(3) if match.group(3) is not None else match.group(4)
            if not target or target.startswith(("#", "//")) or _SCHEME.match(target):
                continue
            clean = unquote(re.split(r"[#?]", target, maxsplit=1)[0])
            if not clean:
                continue
            dest = root / clean.lstrip("/") if clean.startswith("/") else doc.path.parent / clean
            label = re.sub(r"\\(.)", r"\1", match.group(2)).strip()
            found.append(Link(i, bool(match.group(1)), label, target, dest))
    return found


def _check_links(doc: Doc, links: list[Link]) -> list[Finding]:
    return [
        Finding(doc.path, link.index + 1, "error", f"{'그림 파일 없음' if link.image else '깨진 링크'}: {link.target}")
        for link in links
        if not link.dest.exists()
    ]


# ---------- 그림 묶음 ----------


@dataclass(frozen=True)
class Figure:
    alt: str
    caption: str
    ids: tuple[str, ...]
    rendered: bool
    visual_check: bool
    images: tuple[str, ...]  # 렌더 결과 파일 이름, SVG 먼저


def load_figure(folder: Path) -> Figure | str | None:
    """그림 묶음을 읽는다. 묶음이 없으면 None, 쓸 수 없으면 그 이유."""
    path = folder / FIGURE_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "읽을 수 없음"
    if not isinstance(data, dict):
        return "읽을 수 없음"
    version = data.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return "형식 버전을 알 수 없음"
    if version > FIGURE_FORMAT:
        return f"형식 버전 {version} 는 지원하지 않음"

    def text(value: object) -> str:
        return value.strip() if isinstance(value, str) else ""

    render = data.get("render") if isinstance(data.get("render"), dict) else {}
    elements = data.get("elements") if isinstance(data.get("elements"), list) else []
    ids = tuple(
        str(item["id"]).strip() for item in elements if isinstance(item, dict) and str(item.get("id") or "").strip()
    )
    images = tuple(name for name in (text(render.get("svg")), text(render.get("png"))) if name)
    return Figure(
        text(data.get("alt")),
        text(data.get("caption")),
        ids,
        render.get("rendered") is True,
        data.get("visual_check") is True,
        images,
    )


def _cells(line: str) -> list[str]:
    return [cell.strip().strip("`*").strip() for cell in line.strip().strip("|").split("|")]


def _component_ids(doc: Doc, start: int, stop: int, known: tuple[str, ...]) -> tuple[int, list[str]] | None:
    """start~stop 줄 사이에서 구성요소 표의 (제목 줄 위치, 식별자 목록).

    첫 열 제목이 ID 이고 그림의 요소 식별자를 하나 이상 담은 첫 표만 구성요소 표로 본다.
    """
    for i in range(start, stop - 1):
        if doc.code[i] or "|" not in doc.lines[i] or not _TABLE_RULE.fullmatch(doc.lines[i + 1].strip()):
            continue
        if _cells(doc.lines[i])[0].lower() not in ID_HEADERS:
            continue
        ids: list[str] = []
        for row in range(i + 2, stop):
            if doc.code[row] or "|" not in doc.lines[row]:
                break
            if _cells(doc.lines[row])[0]:
                ids.append(_cells(doc.lines[row])[0])
        if any(name in known for name in ids):
            return i, ids
    return None


def _figure_scope(doc: Doc, index: int, images: list[int]) -> int:
    """그림 줄 다음부터 구성요소 표를 찾을 범위의 끝. 다음 그림, 또는 그림이 속한 절이 끝나는 제목."""
    current = [h.level for h in doc.headings if h.line - 1 < index]
    level = current[-1] if current else 0
    stops = [h.line - 1 for h in doc.headings if h.line - 1 > index and h.level <= level]
    stops += [i for i in images if i > index]
    return min(stops, default=len(doc.lines))


def _check_figures(doc: Doc, links: list[Link]) -> list[Finding]:
    found: list[Finding] = []
    images = [link for link in links if link.image and link.dest.is_file()]
    body = [doc.lines[i] for i in range(doc.body_start, len(doc.lines)) if not doc.code[i]]
    for link in images:
        figure = load_figure(link.dest.parent)
        if figure is None:
            continue
        if isinstance(figure, Figure) and figure.images and link.dest.name not in figure.images:
            continue  # 묶음 폴더에 있지만 그 묶음의 그림이 아닌 파일

        def report(level: str, message: str, index: int = link.index) -> None:
            found.append(Finding(doc.path, index + 1, level, message))

        if isinstance(figure, str):
            report("warn", f"그림 묶음 {figure}: {link.target}")
            continue
        if not figure.rendered:
            report("warn", f"그림 렌더 안 함: {link.target}")
        elif not figure.visual_check:
            report("warn", f"그림 육안 확인 안 함: {link.target}")
        if figure.alt and not link.text:
            report("warn", f"대체 텍스트 없음, 그림 묶음의 alt 사용: {link.target}")
        elif figure.alt and link.text != figure.alt:
            report("warn", f"대체 텍스트가 그림 묶음과 다름: {link.target}")
        caption = _CAPTION_NUMBER.sub("", figure.caption, count=1) if figure.caption else ""
        if caption and not any(caption in line for line in body):
            report("warn", f"그림 캡션 없음: {figure.caption}")
        scope = _figure_scope(doc, link.index, [item.index for item in images])
        table = _component_ids(doc, link.index + 1, scope, figure.ids) if figure.ids else None
        if table:
            index, ids = table
            for name in dict.fromkeys(ids):
                if name not in figure.ids:
                    report("error", f"구성요소 표의 식별자가 그림에 없음: {name}", index)
            for name in figure.ids:
                if name not in ids:
                    report("warn", f"그림의 요소가 구성요소 표에 없음: {name}", index)
    return found


def _check_secrets(doc: Doc) -> list[Finding]:
    return [
        Finding(doc.path, i + 1, "error", f"비밀 형태 문자열: {name}")  # 값은 출력하지 않음
        for i, line in enumerate(doc.lines)
        for name, pattern in SECRET_PATTERNS.items()
        if pattern.search(line)
    ]


def _prose(doc: Doc) -> list[tuple[int, str]]:
    """코드 블록과 인라인 코드를 뺀 본문 줄."""
    return [
        (i, _INLINE_CODE.sub("", doc.lines[i])) for i in range(doc.body_start, len(doc.lines)) if not doc.code[i]
    ]


def _check_text(doc: Doc) -> list[Finding]:
    found: list[Finding] = []
    heading_lines = {h.line - 1 for h in doc.headings}
    defined: dict[str, int] = {}
    used: dict[str, int] = {}
    for i, line in _prose(doc):
        marks = _PLACEHOLDER.findall(line)
        if i in heading_lines:
            marks += _ANGLE.findall(line)
        found += [Finding(doc.path, i + 1, "error", f"남은 자리 표시: {mark}") for mark in dict.fromkeys(marks)]
        lowered = line.lower()
        for phrase in CHAT_RESIDUE:
            if phrase.lower() in lowered:
                found.append(Finding(doc.path, i + 1, "warn", f"대화체 잔여 문구: {phrase}"))
        for ch in dict.fromkeys(c for c in line if c in INVISIBLE):
            found.append(Finding(doc.path, i + 1, "warn", f"보이지 않는 문자: U+{ord(ch):04X}"))
        definition = _NOTE_DEF.match(line)
        if definition:
            name = definition.group(1).lower()
            if name in defined:
                found.append(Finding(doc.path, i + 1, "warn", f"중복 정의된 각주: [^{definition.group(1)}]"))
            defined.setdefault(name, i)
            line = line[definition.end() :]
        for name in _NOTE_REF.findall(line):
            used.setdefault(name.lower(), i)
    found += [
        Finding(doc.path, i + 1, "error", f"정의 없는 각주: [^{name}]") for name, i in used.items() if name not in defined
    ]
    found += [
        Finding(doc.path, i + 1, "warn", f"쓰이지 않은 각주: [^{name}]") for name, i in defined.items() if name not in used
    ]
    return found


def _check_typed(doc: Doc, template: Template) -> list[Finding]:
    found: list[Finding] = []
    if template.builtin:
        for name in NEUTRAL_FIELDS:
            if not doc.fm.get(name):
                found.append(Finding(doc.path, 1, "error", f"front-matter 필수 필드 없음: {name}"))
        status = doc.fm.get("status")
        if status and status not in STATUSES:
            found.append(Finding(doc.path, 1, "error", f"status 는 {', '.join(STATUSES)} 중 하나여야 함: {status}"))
        if doc.fm.get("date"):
            try:
                date.fromisoformat(doc.fm["date"])
            except ValueError:
                found.append(Finding(doc.path, 1, "error", f"date 는 YYYY-MM-DD 형식이어야 함: {doc.fm['date']}"))
    present = {section_name(h.title)[0] for h in doc.headings if h.level == 2}
    for title, optional in template.sections:
        if not optional and title not in present:
            found.append(Finding(doc.path, 1, "error", f"필수 절 없음: {title}"))
    for index, heading in enumerate(doc.headings):
        following = doc.headings[index + 1] if index + 1 < len(doc.headings) else None
        end = following.line - 1 if following else len(doc.lines)
        content = _COMMENT.sub("", "\n".join(doc.lines[heading.line : end]))
        if not content.strip() and (following is None or following.level <= heading.level):
            found.append(Finding(doc.path, heading.line, "error", f"빈 절: {heading.title}"))
    return found


def check_doc(doc: Doc, root: Path, config: Config, templates: dict[str, Template]) -> list[Finding]:
    found: list[Finding] = []
    if not doc.fm_closed:
        found.append(Finding(doc.path, 1, "error", "front-matter 가 닫히지 않음"))
    kind = resolve_kind(doc, root, config)
    typed = bool(kind and kind in templates)
    if typed:
        found += _check_typed(doc, templates[kind])
    elif kind:
        found.append(Finding(doc.path, 1, "warn", f"유형 {kind} 의 템플릿 없음, 공통 검사만 적용"))
    links = local_links(doc, root)
    found += _check_links(doc, links)
    found += _check_figures(doc, links)
    if typed:
        found += _check_text(doc)
    found += _check_secrets(doc)
    return sorted(dict.fromkeys(found), key=lambda f: (f.line, f.level, f.message))


def collect_paths(root: Path, config: Config, targets: list[str]) -> tuple[list[Path], list[str]]:
    """검사할 markdown 파일과, 존재하지 않는 대상 목록."""
    excluded = {(root / name).resolve() for name in config.templates}
    bases = [Path(t) for t in targets] if targets else [root / name for name in config.docs]
    files: list[Path] = []
    missing: list[str] = []
    for base in bases:
        if base.is_file():
            files.append(base)
        elif base.is_dir():
            for path in sorted(base.rglob("*.md")):
                parts = path.relative_to(base).parts
                if any(p.startswith(".") or p in SKIP_DIRS for p in parts):
                    continue
                if any(parent in excluded for parent in path.resolve().parents):
                    continue
                files.append(path)
        else:
            missing.append(str(base))
    return list(dict.fromkeys(files)), missing


def _display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def _load_project(root: Path) -> tuple[Config, dict[str, Template]] | None:
    try:
        config = load_config(root)
    except ConfigError as exc:
        print(f"{CONFIG_NAME}: {exc}", file=sys.stderr)
        return None
    return config, load_templates(root, config)


def _read_docs(files: list[Path]) -> tuple[list[Doc], list[Finding]]:
    docs: list[Doc] = []
    unreadable: list[Finding] = []
    for path in files:
        try:
            docs.append(parse_doc(path, path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError) as exc:
            unreadable.append(Finding(path, 1, "error", f"읽을 수 없음: {type(exc).__name__}"))
    return docs, unreadable


# ---------- 명령 ----------


def run_check(root: Path, targets: list[str]) -> int:
    project = _load_project(root)
    if project is None:
        return 2
    config, templates = project
    files, missing = collect_paths(root, config, targets)
    if missing and targets:
        for name in missing:
            print(f"대상 없음: {name}", file=sys.stderr)
        return 2
    docs, findings = _read_docs(files)
    for doc in docs:
        findings += check_doc(doc, root, config, templates)
    for item in findings:
        print(f"{_display(item.path, root)}:{item.line}: {item.level}: {item.message}")
    errors = sum(1 for item in findings if item.level == "error")
    print(f"문서 {len(files)}개, 오류 {errors}, 경고 {len(findings) - errors}")
    return 1 if errors else 0


def run_list(root: Path, targets: list[str], kind: str | None, status: str | None) -> int:
    project = _load_project(root)
    if project is None:
        return 2
    config, _ = project
    files, missing = collect_paths(root, config, targets)
    if missing and targets:
        for name in missing:
            print(f"대상 없음: {name}", file=sys.stderr)
        return 2
    docs, _ = _read_docs(files)
    print("kind\tstatus\tdate\ttitle\tpath")
    for doc in docs:
        row = (resolve_kind(doc, root, config), doc.fm.get("status", ""), doc.fm.get("date", ""))
        if (kind and row[0] != kind) or (status and row[1] != status):
            continue
        cells = [*row, doc.title.replace("\t", " "), _display(doc.path, root)]
        print("\t".join(cell or "-" for cell in cells))
    return 0


def run_figure(target: Path, doc: Path | None) -> int:
    folder = target if target.is_dir() else target.parent
    figure = load_figure(folder)
    if not isinstance(figure, Figure):
        print(f"그림 묶음 {figure or '없음'}: {folder}", file=sys.stderr)
        return 2
    names = [target.name] if target.is_file() else [name for name in figure.images if (folder / name).is_file()]
    if not names:
        print(f"렌더된 그림 파일 없음: {folder}", file=sys.stderr)
        return 2
    base = doc.parent if doc else Path.cwd()
    rel = Path(os.path.relpath((folder / names[0]).resolve(), base.resolve())).as_posix()
    alt = re.sub(r"([\\\[\]])", r"\\\1", figure.alt)
    dest = f"<{rel}>" if re.search(r"[\s()]", rel) else rel
    print(f"![{alt}]({dest})")
    if figure.caption:
        print(f"\n{figure.caption}")
    return 0


def doctor() -> int:
    checks: list[tuple[str, list[str]]] = []
    version = sys.version_info[:2]
    checks.append(
        (
            f"python {version[0]}.{version[1]}",
            [] if version >= MIN_PYTHON else [f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]} 이상 필요"],
        )
    )
    checks.append((f"skill {SKILL_DIR.name}", check_skill(SKILL_DIR)))
    checks.append(("kinds", check_builtin_kinds(SKILL_DIR)))
    plugin_root = SKILL_DIR.parents[1]
    if (plugin_root / ".claude-plugin").is_dir():
        checks.append(("manifests", check_manifests(plugin_root)))
    if (Path.cwd() / CONFIG_NAME).is_file():
        try:
            load_config(Path.cwd())
            checks.append((CONFIG_NAME, []))
        except ConfigError as exc:
            checks.append((CONFIG_NAME, [str(exc)]))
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
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="설치 상태 점검")
    for name, text in (("check", "문서 형식·링크·비밀 검사"), ("list", "문서 목록")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("paths", nargs="*", help="파일 또는 폴더. 없으면 설정의 문서 위치")
        sub.add_argument("--root", default=".", help="프로젝트 루트 (기본: 현재 폴더)")
        if name == "list":
            sub.add_argument("--kind")
            sub.add_argument("--status")
    sub = commands.add_parser("figure", help="그림 묶음의 대체 텍스트와 캡션으로 삽입 문구 출력")
    sub.add_argument("path", help="그림 묶음 폴더 또는 그 안의 그림 파일")
    sub.add_argument("--doc", help="그림을 넣을 문서 경로. 상대 경로의 기준 (기본: 현재 폴더)")
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return doctor()
    if args.command == "figure":
        return run_figure(Path(args.path), Path(args.doc) if args.doc else None)
    if args.command == "check":
        return run_check(Path(args.root), args.paths)
    return run_list(Path(args.root), args.paths, args.kind, args.status)


if __name__ == "__main__":
    sys.exit(main())
