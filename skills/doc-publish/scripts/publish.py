#!/usr/bin/env python3
"""저장소의 markdown 문서를 Confluence 와 Notion 에 게시한다. 표준 라이브러리만 사용한다.

게시는 두 단계다. `--dry-run` 이 대상 페이지를 읽어 계획과 식별값을 출력하고,
같은 명령에 `--plan <식별값>` 을 주어야 실제로 쓴다. 그 사이 문서나 대상 페이지가 바뀌면 식별값이 달라져 중단한다.
"""
from __future__ import annotations

import argparse
import base64
import fnmatch
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import mdblocks

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

LOCAL_DIR = ".drafthouse"
CONFIG_NAME = "local.toml"
MAP_NAME = "publish-map.json"
TARGETS = ("confluence", "notion")
OWNER_PROPERTY = "drafthouse"
NOTION_MARKER = "drafthouse:"
NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
NOTION_UPLOAD_VERSION = "2026-03-11"  # 파일 업로드 API 가 받는 버전
NOTION_SINGLE_PART_MAX = 20 * 1024 * 1024
TIMEOUT_SEC = 30
INDEX_NAMES = ("README.md", "index.md")
KEEP_ON_REPLACE = {"child_page", "child_database"}  # 본문을 갈아도 지우지 않는 하위 페이지

# doc-write 의 check 와 같은 목록. 접두가 정해진 토큰 형태만 본다.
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
    "url-credentials": re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]*://[^/\s:@]+:(?![<{$*])[^/\s@]+@"),
}
# 공개 범위가 넓은 곳에 올리기 전에 사람이 볼 항목. 막지는 않고 계획에 표시한다.
REVIEW_PATTERNS: dict[str, re.Pattern[str]] = {
    "내부 주소로 보이는 문자열": re.compile(
        r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
        r"|localhost|[A-Za-z0-9-]+\.(?:internal|local|corp|lan))\b"
    ),
    "메일 주소": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
}

_CONFLUENCE_ID = re.compile(r"[1-9][0-9]{0,19}")
_NOTION_ID = re.compile(r"[0-9a-f]{32}")
_PROJECT = re.compile(r"[A-Za-z0-9._-]{1,64}")
TEXT_ATTACHMENTS = {".svg", ".drawio"}  # 글자로 된 첨부는 비밀 형태 문자열을 검사
RETRIES = 3
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_STR = r'"((?:[^"\\]|\\.)*)"|\'([^\']*)\''
_KEY = r'"([^"]*)"|\'([^\']*)\'|([A-Za-z0-9_-]+)'

# (method, url, headers, body) -> (status, headers, body)
Transport = Callable[[str, str, dict, "bytes | None"], "tuple[int, dict, bytes]"]


class PublishError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 실패. 토큰과 응답 본문을 담지 않는다."""


# ---------- HTTP ----------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """인증 헤더가 다른 주소로 따라가지 않게 리다이렉트를 따르지 않는다."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def http_transport(method: str, url: str, headers: dict, body: bytes | None) -> tuple[int, dict, bytes]:
    if not url.startswith("https://"):
        raise PublishError("https 주소로만 요청")
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SEC) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        cause = getattr(exc, "reason", exc)
        if isinstance(cause, ssl.SSLCertVerificationError):
            raise PublishError(
                "요청 실패: 서버 인증서를 확인하지 못함. 네트워크가 HTTPS 를 검사하는 환경인지 확인하고 "
                "다른 네트워크에서 다시 실행"
            ) from None
        raise PublishError("요청 실패: 서버에 연결하지 못했거나 시간 초과") from None


def multipart(name: str, filename: str, data: bytes, content_type: str) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    safe = filename.replace('"', "")
    head = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{safe}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode()
    return head + data + f"\r\n--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def content_type_of(path: Path) -> str:
    return {
        ".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp",
    }.get(path.suffix.lower(), "application/octet-stream")  # fmt: skip


# ---------- 설정 ----------


def _toml_subset(text: str) -> dict[str, Any]:
    """tomllib 이 없는 3.10 용. 문자열·불리언과 한 단계 테이블만 해석한다."""
    data: dict[str, Any] = {}
    table = data
    for number, raw in enumerate(text.splitlines(), start=1):
        line = re.sub(r"""\s+#[^"']*$""", "", raw).strip()
        if not line or line.startswith("#"):
            continue
        header = re.fullmatch(rf"\[\s*(?:{_KEY})\s*\]", line)
        if header:
            table = data.setdefault(next(g for g in header.groups() if g is not None), {})
            continue
        pair = re.match(rf"(?:{_KEY})\s*=\s*(.*)$", line)
        if not pair:
            raise PublishError(f"{CONFIG_NAME} {number}행: 해석할 수 없는 줄")
        key = next(g for g in pair.groups()[:3] if g is not None)
        value = pair.group(4).strip()
        text_value = re.fullmatch(_STR, value)
        if text_value:
            table[key] = text_value.group(1) if text_value.group(1) is not None else text_value.group(2)
        elif value in ("true", "false"):
            table[key] = value == "true"
        else:
            raise PublishError(f"{CONFIG_NAME} {number}행: 문자열과 true/false 만 지원")
    return data


@dataclass
class Target:
    name: str
    parent: str
    parents: dict[str, str] = field(default_factory=dict)  # 경로 패턴 → 상위 페이지
    base_url: str = ""
    drawio_macro: bool = False
    project: str = ""  # 상위 페이지를 여러 프로젝트가 함께 쓸 때 표식에 넣는 이름

    def owner(self, rel: str) -> str:
        return f"{self.project}:{rel}" if self.project else rel

    def parent_for(self, rel: str) -> str:
        for pattern, parent in self.parents.items():
            if fnmatch.fnmatchcase(rel, pattern):
                return parent
        return self.parent


def page_id(target: str, value: Any) -> str | None:
    """주소 경로에 넣어도 되는 형태의 페이지 ID 만 통과시킨다."""
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    if target == "confluence":
        return value if _CONFLUENCE_ID.fullmatch(value) else None
    compact = value.replace("-", "").lower()
    return compact if _NOTION_ID.fullmatch(compact) else None


def load_target(root: Path, name: str) -> Target:
    path = root / LOCAL_DIR / CONFIG_NAME
    if not path.is_file():
        raise PublishError(f"설정 없음: {LOCAL_DIR}/{CONFIG_NAME} 에 [{name}] 을 작성")
    try:
        text = path.read_text(encoding="utf-8")
        data = tomllib.loads(text) if tomllib else _toml_subset(text)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise PublishError(f"{CONFIG_NAME} 을 읽을 수 없음: {type(exc).__name__}") from None
    section = data.get(name)
    if not isinstance(section, dict):
        raise PublishError(f"{CONFIG_NAME} 에 [{name}] 없음")
    parents = data.get(f"{name}-parents") or {}
    if not isinstance(parents, dict):
        raise PublishError(f"[{name}-parents] 는 '경로 패턴 = 상위 페이지' 쌍이어야 함")
    values = {"parent": section.get("parent"), **parents}
    checked = {key: page_id(name, value) for key, value in values.items()}
    bad = [key for key, value in checked.items() if value is None]
    if bad:
        raise PublishError(f"[{name}] 의 상위 페이지 ID 형식 오류: {', '.join(bad)}")
    target = Target(name, checked.pop("parent"), checked)
    project = section.get("project", "")
    if not isinstance(project, str) or (project and not _PROJECT.fullmatch(project)):
        raise PublishError(f"[{name}] project 는 영문, 숫자, '.', '_', '-' 로 64자까지")
    target.project = project
    if name == "confluence":
        base = str(section.get("base_url") or "").rstrip("/")
        parts = urllib.parse.urlsplit(base)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.path or "?" in base or "#" in base:
            raise PublishError("[confluence] base_url 은 https://<호스트> 형태여야 함")
        target.base_url = base
        target.drawio_macro = section.get("drawio_macro") is True
    return target


def env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise PublishError(f"환경 변수 {name} 없음")
    return value


# ---------- 문서 ----------


@dataclass
class Attachment:
    name: str  # 대상에 올릴 파일 이름
    path: Path
    kind: str = "image"  # image | drawio


@dataclass
class Doc:
    path: Path
    rel: str  # 프로젝트 루트 기준 경로. 소유 표식의 값
    title: str
    text: str
    blocks: list[mdblocks.Block]
    attachments: dict[str, Attachment]  # 문서의 그림 대상 → 올릴 파일
    drawio: dict[str, Attachment]
    parent: "Doc | None" = None  # 같은 폴더의 색인 문서
    notes: list[str] = field(default_factory=list)

    @property
    def digest(self) -> str:
        sha = hashlib.sha256(self.text.encode())
        for item in sorted([*self.attachments.values(), *self.drawio.values()], key=lambda a: a.name):
            sha.update(item.name.encode() + hashlib.sha256(item.path.read_bytes()).digest())
        return sha.hexdigest()


def _frontmatter_title(text: str) -> str:
    lines = text.removeprefix("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        key, sep, value = line.partition(":")
        if sep and key.strip() == "title":
            return value.strip().strip("\"'")
    return ""


def _secrets(text: str) -> list[str]:
    return [name for name, pattern in SECRET_PATTERNS.items() if pattern.search(text)]


def _inside(root: Path, path: Path) -> Path | None:
    """링크를 풀어도 프로젝트 안에 있는 파일이면 그 경로."""
    real = path.resolve()
    return real if real.is_file() and root.resolve() in real.parents else None


def _attachment(root: Path, rel: str, path: Path, kind: str = "image") -> "Attachment":
    if path.suffix.lower() in TEXT_ATTACHMENTS:
        kinds = _secrets(path.read_text(encoding="utf-8", errors="ignore"))
        if kinds:
            raise PublishError(f"{rel}: 첨부 {path.name} 에 비밀 형태 문자열이 있어 게시하지 않음 ({', '.join(kinds)})")
    return Attachment(path.name, path, kind)


def load_doc(path: Path, root: Path, target: Target) -> Doc:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PublishError(f"읽을 수 없음: {path} ({type(exc).__name__})") from None
    try:
        rel = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        raise PublishError(f"프로젝트 루트 밖의 문서: {path}") from None
    kinds = _secrets(text)
    if kinds:
        raise PublishError(f"{rel}: 비밀 형태 문자열이 있어 게시하지 않음 ({', '.join(kinds)})")
    blocks = mdblocks.parse(text)
    title = _frontmatter_title(text)
    first = blocks[0] if blocks else None
    if first and first["type"] == "heading" and first["level"] == 1:
        title = title or first["text"]
        if first["text"] == title:
            blocks = blocks[1:]  # 페이지 제목과 같은 첫 제목은 본문에서 뺌
    title = title or path.stem
    doc = Doc(path, rel, title, text, blocks, {}, {})
    used: dict[str, Path] = {}
    for _, ref in mdblocks.images(text):
        clean = urllib.parse.unquote(re.split(r"[#?]", ref, maxsplit=1)[0])
        if not clean or _SCHEME.match(ref) or ref.startswith("//") or ref in doc.attachments:
            continue
        named = root / clean.lstrip("/") if clean.startswith("/") else path.parent / clean
        source = _inside(root, named)
        if source is None:
            raise PublishError(f"{rel}: 그림 파일 없음 또는 프로젝트 밖: {ref}")
        # 벡터 원본을 참조해도 같은 이름의 PNG 가 있으면 그것을 올린다. 바꿔 올릴 파일도 프로젝트 안이어야 한다.
        png = _inside(root, named.with_suffix(".png")) if named.suffix.lower() == ".svg" else None
        item = _attachment(root, rel, png or source)
        if used.get(item.name, item.path) != item.path:  # 다른 폴더의 같은 이름
            item.name = f"{hashlib.sha256(str(item.path).encode()).hexdigest()[:8]}-{item.name}"
        used[item.name] = item.path
        doc.attachments[ref] = item
        diagram = _inside(root, named.with_suffix(".drawio")) if target.drawio_macro else None
        if diagram:
            doc.drawio[ref] = _attachment(root, rel, diagram, "drawio")
    mermaid = sum(1 for block in blocks if block["type"] == "code" and block["lang"] == "mermaid")
    if mermaid:
        doc.notes.append(f"mermaid 코드 블록 {mermaid}개: 코드 블록으로 게시")
    for label, pattern in REVIEW_PATTERNS.items():
        count = len(pattern.findall(text))
        if count:
            doc.notes.append(f"확인 항목: {label} {count}건")
    return doc


def collect(path: Path, root: Path, target: Target) -> list[Doc]:
    """파일 하나, 또는 폴더 아래 문서 전부. 폴더의 색인 문서가 있으면 나머지는 그 자식 페이지가 된다."""
    if path.is_file():
        return [load_doc(path, root, target)]
    if not path.is_dir():
        raise PublishError(f"대상 없음: {path}")
    docs: list[Doc] = []

    def walk(folder: Path, parent: Doc | None) -> None:
        files = sorted(p for p in folder.glob("*.md") if p.is_file())
        index = next((p for name in INDEX_NAMES for p in files if p.name == name), None)
        if index:
            parent_doc = load_doc(index, root, target)
            parent_doc.parent = parent
            docs.append(parent_doc)
            parent = parent_doc
        for item in files:
            if item != index:
                doc = load_doc(item, root, target)
                doc.parent = parent
                docs.append(doc)
        for sub in sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")):
            walk(sub, parent)

    walk(path, None)
    if not docs:
        raise PublishError(f"게시할 문서 없음: {path}")
    return docs


# ---------- 대응 파일 ----------


def load_map(root: Path) -> dict[str, Any]:
    path = root / LOCAL_DIR / MAP_NAME
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        data = None
    if not isinstance(data, dict):  # 빈 것으로 보고 덮어쓰면 게시 기록을 잃는다
        raise PublishError(f"{LOCAL_DIR}/{MAP_NAME} 을 읽을 수 없음. 고치거나 지운 뒤 다시 실행")
    return data


def save_map(root: Path, target: str, rel: str, entry: dict[str, Any]) -> None:
    folder = root / LOCAL_DIR
    folder.mkdir(exist_ok=True)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    data = load_map(root)
    data.setdefault(target, {})[rel] = entry
    temp = folder / f"{MAP_NAME}.tmp"
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(folder / MAP_NAME)


# ---------- 계획 ----------


@dataclass
class Step:
    doc: Doc
    action: str  # create | update
    parent: str | None  # 상위 페이지 ID. None 이면 같은 실행에서 만들 색인 페이지 아래
    page: str | None = None
    state: str = ""  # 대상 페이지의 현재 상태(버전, 수정 시각). 식별값에 들어감
    detail: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class Client:
    """대상 하나의 읽기와 쓰기. resolve 는 읽기만 한다."""

    name = ""
    overwrite = False  # 게시 이후 바뀐 페이지를 계획에 표시하고 덮어쓸지

    def resolve(self, doc: Doc, parent: str | None, known: dict[str, Any] | None) -> Step:
        raise NotImplementedError

    def apply(self, step: Step, parent: str) -> dict[str, Any]:
        raise NotImplementedError


def make_plan(client: Client, docs: list[Doc], target: Target, mapping: dict[str, Any]) -> list[Step]:
    steps: dict[int, Step] = {}
    titles: dict[tuple[Any, str], str] = {}
    for doc in docs:
        above = steps[id(doc.parent)] if doc.parent is not None else None
        parent = (above.page if above.action == "update" else None) if above else target.parent_for(doc.rel)
        other = titles.setdefault((parent or id(doc.parent), doc.title), doc.rel)
        if other != doc.rel:
            raise PublishError(f"같은 상위 페이지 아래 제목이 같은 문서: '{doc.title}' ({other}, {doc.rel})")
        known = (mapping.get(target.name) or {}).get(doc.rel)
        if parent is None:
            steps[id(doc)] = Step(doc, "create", None, detail="신규 (상위 페이지를 만든 뒤)")
        else:
            steps[id(doc)] = client.resolve(doc, parent, known if isinstance(known, dict) else None)
    return list(steps.values())


def plan_id(target: Target, steps: list[Step], overwrite: bool = False) -> str:
    payload = [target.name, target.base_url, target.project, overwrite] + [
        [step.doc.rel, step.doc.title, step.doc.digest, step.action, step.parent, step.page, step.state] for step in steps
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()[:12]


# ---------- Confluence ----------


class Confluence(Client):
    name = "confluence"

    def __init__(self, target: Target, transport: Transport = http_transport) -> None:
        self.target = target
        self.transport = transport
        token = base64.b64encode(f"{env('CONFLUENCE_EMAIL')}:{env('CONFLUENCE_API_TOKEN')}".encode()).decode()
        self.headers = {"Authorization": f"Basic {token}", "Accept": "application/json"}

    def call(self, method: str, path: str, *, body: Any = None, raw: tuple[bytes, str] | None = None,
             ok: tuple[int, ...] = (200, 201), allow: tuple[int, ...] = ()) -> tuple[int, Any]:  # fmt: skip
        headers = dict(self.headers)
        data = None
        if raw:
            data, headers["Content-Type"] = raw
            headers["X-Atlassian-Token"] = "nocheck"
        elif body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        status, _, payload = self.transport(method, f"{self.target.base_url}{path}", headers, data)
        if status not in ok + allow:
            hint = {401: "인증 실패. CONFLUENCE_EMAIL 과 CONFLUENCE_API_TOKEN 확인", 403: "권한 없음", 404: "페이지 없음"}
            raise PublishError(f"Confluence 오류: HTTP {status} {hint.get(status, '')}".strip())
        try:
            parsed = json.loads(payload) if payload else {}
        except ValueError:
            parsed = {}
        return status, parsed if isinstance(parsed, dict) else {}

    def page(self, ident: str, body: bool = False) -> dict[str, Any] | None:
        status, data = self.call("GET", f"/wiki/api/v2/pages/{ident}" + ("?body-format=storage" if body else ""), allow=(404,))
        return None if status == 404 else data

    def children(self, parent: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        cursor = ""
        for _ in range(200):
            query = "limit=250" + (f"&cursor={urllib.parse.quote(cursor)}" if cursor else "")
            _, data = self.call("GET", f"/wiki/api/v2/pages/{parent}/children?{query}")
            found += [r for r in data.get("results") or [] if isinstance(r, dict) and page_id("confluence", r.get("id"))]
            link = (data.get("_links") or {}).get("next")
            values = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query).get("cursor") if isinstance(link, str) else None
            if not values or values[0] == cursor:
                return found
            cursor = values[0]
        raise PublishError("Confluence 상위 페이지의 자식이 너무 많음")

    def owner(self, ident: str) -> dict[str, Any] | None:
        _, data = self.call("GET", f"/wiki/api/v2/pages/{ident}/properties?key={OWNER_PROPERTY}")
        return next((p for p in data.get("results") or [] if isinstance(p, dict) and p.get("key") == OWNER_PROPERTY), None)

    @staticmethod
    def _version(data: dict[str, Any]) -> int:
        try:
            return int((data.get("version") or {}).get("number", 0))
        except (TypeError, ValueError):
            raise PublishError("Confluence 가 올바르지 않은 버전을 돌려줌") from None

    def resolve(self, doc: Doc, parent: str | None, known: dict[str, Any] | None) -> Step:
        candidates: list[str] = []
        ident = page_id("confluence", (known or {}).get("page_id"))
        if ident and (known or {}).get("parent") == parent:
            candidates.append(ident)
        same = [c for c in self.children(parent) if c.get("title") == doc.title and c.get("status", "current") == "current"]
        candidates += [str(c["id"]) for c in same if str(c["id"]) not in candidates]
        for candidate in candidates:
            data = self.page(candidate)
            if not data or data.get("status", "current") != "current" or str(data.get("parentId", "")) != parent:
                continue
            prop = self.owner(candidate)
            value = prop.get("value") if prop else None
            if not isinstance(value, dict) or value.get("path") != doc.rel or value.get("project", "") != self.target.project:
                continue
            version = self._version(data)
            detail = f"갱신 (페이지 {candidate}, 버전 {version})"
            # 본문은 썼지만 표식을 고치기 전에 끊긴 지난 게시: 이 도구가 남긴 버전 설명으로 알아본다.
            unfinished = value.get("version") == version - 1 and (data.get("version") or {}).get("message") == self._message(doc)
            if unfinished:
                detail = f"갱신 (페이지 {candidate}, 버전 {version}, 지난 게시가 표식을 고치기 전에 끊김)"
            elif value.get("version") != version:  # 마지막 게시 뒤에 누군가 저장함
                changed = f"페이지 {candidate}, 현재 버전 {version}, 게시한 버전 {value.get('version')}"
                if not self.overwrite:
                    raise PublishError(f"{doc.rel}: 게시 이후 페이지가 바뀌어 덮어쓰지 않음 ({changed})")
                detail = f"갱신, 게시 이후 바뀐 페이지를 덮어씀 ({changed})"
            return Step(doc, "update", parent, candidate, f"v{version}", detail, {"data": data, "property": prop})
        if same:
            raise PublishError(f"{doc.rel}: 같은 제목의 표식 없는 페이지가 있어 중단 ('{doc.title}', 페이지 {same[0]['id']})")
        return Step(doc, "create", parent, detail="신규")

    def _message(self, doc: Doc) -> str:
        return f"drafthouse {self.target.owner(doc.rel)}"[:255]

    def _mark(self, ident: str, doc: Doc, version: int, prop: dict[str, Any] | None) -> None:
        value = {"path": doc.rel, "version": version, **({"project": self.target.project} if self.target.project else {})}
        if prop is None:
            self.call("POST", f"/wiki/api/v2/pages/{ident}/properties", body={"key": OWNER_PROPERTY, "value": value})
            return
        prop_id = page_id("confluence", prop.get("id"))
        if not prop_id:
            raise PublishError("Confluence 가 올바르지 않은 속성 ID 를 돌려줌")
        self.call("PUT", f"/wiki/api/v2/pages/{ident}/properties/{prop_id}",
                  body={"key": OWNER_PROPERTY, "value": value, "version": {"number": self._version(prop) + 1}})  # fmt: skip

    def _storage(self, doc: Doc) -> str:
        def image(alt: str, ref: str) -> str | None:
            if ref in doc.drawio:
                return mdblocks.storage_drawio(doc.drawio[ref].name)
            return mdblocks.storage_image(doc.attachments[ref].name, alt) if ref in doc.attachments else None

        return mdblocks.render_storage(doc.blocks, image)

    def _attach(self, ident: str, item: Attachment) -> None:
        raw = multipart("file", item.name, item.path.read_bytes(), content_type_of(item.path))
        status, _ = self.call("POST", f"/wiki/rest/api/content/{ident}/child/attachment", raw=raw, allow=(400,))
        if status == 400:  # 같은 이름의 첨부가 있으면 새 버전으로 올림
            query = urllib.parse.urlencode({"filename": item.name})
            _, found = self.call("GET", f"/wiki/rest/api/content/{ident}/child/attachment?{query}")
            results = found.get("results") or []
            existing = page_id("confluence", str(results[0].get("id", "")).removeprefix("att")) if results else None
            if not existing:
                raise PublishError(f"Confluence 첨부 실패: {item.name}")
            self.call("POST", f"/wiki/rest/api/content/{ident}/child/attachment/{results[0]['id']}/data", raw=raw)

    def apply(self, step: Step, parent: str) -> dict[str, Any]:
        doc = step.doc
        storage = self._storage(doc)
        files = [*doc.attachments.values(), *doc.drawio.values()]
        if step.action == "create":
            above = self.page(parent)
            if not above or not above.get("spaceId"):
                raise PublishError(f"상위 페이지 {parent} 를 읽을 수 없음")
            _, made = self.call("POST", "/wiki/api/v2/pages", body={
                "spaceId": above["spaceId"], "parentId": parent, "title": doc.title, "status": "current",
                "body": {"representation": "storage", "value": storage}})  # fmt: skip
            ident = page_id("confluence", made.get("id"))
            if not ident:
                raise PublishError("Confluence 가 올바르지 않은 페이지 ID 를 돌려줌")
            version = self._version(made) or 1
            self._mark(ident, doc, version, None)  # 표식부터 남겨, 뒤에서 끊겨도 다음 실행이 이 페이지를 알아봄
            for item in files:
                self._attach(ident, item)
        else:
            ident, prop = step.page, step.extra["property"]
            version = self._version(step.extra["data"]) + 1
            for item in files:  # 본문이 가리키는 첨부를 먼저 올림
                self._attach(ident, item)
            status, _ = self.call("PUT", f"/wiki/api/v2/pages/{ident}", allow=(409,), body={
                "id": ident, "status": "current", "title": doc.title,
                "version": {"number": version, "message": self._message(doc)},
                "body": {"representation": "storage", "value": storage}})  # fmt: skip
            if status == 409:
                raise PublishError(f"{doc.rel}: 게시 중 페이지가 바뀌어 중단 (페이지 {ident}). 다시 --dry-run")
            self._mark(ident, doc, version, prop)
        after = self.page(ident)  # 게시한 뒤 다시 읽어 확인
        if not after or after.get("title") != doc.title or self._version(after) != version:
            raise PublishError(f"{doc.rel}: 게시 뒤 확인 실패 (페이지 {ident})")
        webui = (after.get("_links") or {}).get("webui")
        tail = webui if isinstance(webui, str) and webui.startswith("/") else f"/pages/viewpage.action?pageId={ident}"
        return {"page_id": ident, "parent": parent, "version": version, "digest": doc.digest,
                "url": f"{self.target.base_url}/wiki{tail}"}  # fmt: skip

    def fetch(self, ident: str) -> tuple[dict[str, Any], str]:
        data = self.page(ident, body=True)
        if not data:
            raise PublishError(f"페이지 {ident} 없음")
        storage = ((data.get("body") or {}).get("storage") or {}).get("value") or ""
        return data, mdblocks.storage_to_markdown(storage)


# ---------- Notion ----------


class Notion(Client):
    name = "notion"

    def __init__(self, target: Target, transport: Transport = http_transport) -> None:
        self.target = target
        self.transport = transport
        self.token = env("NOTION_TOKEN")
        self.sleep: Callable[[float], None] = time.sleep

    def call(self, method: str, path: str, *, body: Any = None, raw: tuple[bytes, str] | None = None,
             version: str = NOTION_VERSION, allow: tuple[int, ...] = ()) -> tuple[int, dict[str, Any]]:  # fmt: skip
        headers = {"Authorization": f"Bearer {self.token}", "Notion-Version": version}
        data = None
        if raw:
            data, headers["Content-Type"] = raw
        elif body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        for attempt in range(RETRIES + 1):
            status, reply, payload = self.transport(method, f"{NOTION_API}{path}", headers, data)
            if status != 429 or attempt == RETRIES:
                break
            try:
                wait = float({k.lower(): v for k, v in reply.items()}.get("retry-after", 1))
            except (TypeError, ValueError):
                wait = 1.0
            self.sleep(min(max(wait, 0.5), 20))
        if status not in (200, 201) + allow:
            hint = {401: "인증 실패. NOTION_TOKEN 확인", 403: "연결에 공유되지 않은 페이지", 404: "페이지 없음 또는 공유되지 않음",
                    429: "요청 제한. 잠시 뒤 다시 실행"}  # fmt: skip
            raise PublishError(f"Notion 오류: HTTP {status} {hint.get(status, '')}".strip())
        try:
            parsed = json.loads(payload) if payload else {}
        except ValueError:
            parsed = {}
        return status, parsed if isinstance(parsed, dict) else {}

    def page(self, ident: str) -> dict[str, Any] | None:
        status, data = self.call("GET", f"/pages/{ident}", allow=(404,))
        return None if status == 404 or data.get("archived") or data.get("in_trash") else data

    def children(self, block: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        cursor = ""
        while True:
            query = "page_size=100" + (f"&start_cursor={urllib.parse.quote(cursor)}" if cursor else "")
            _, data = self.call("GET", f"/blocks/{block}/children?{query}")
            found += [r for r in data.get("results") or [] if isinstance(r, dict) and page_id("notion", r.get("id"))]
            cursor = data.get("next_cursor") or ""
            if not data.get("has_more") or not cursor:
                return found

    def marker(self, blocks: list[dict[str, Any]]) -> tuple[str | None, str | None]:
        """(표식의 값, 표식 블록 ID). 페이지 맨 위 단계의 문단만 본다."""
        for block in blocks:
            if block.get("type") != "paragraph":
                continue
            rich = (block.get("paragraph") or {}).get("rich_text") or []
            text = "".join(i.get("plain_text") or (i.get("text") or {}).get("content") or "" for i in rich if isinstance(i, dict))
            if text.startswith(NOTION_MARKER):
                return text[len(NOTION_MARKER) :].strip(), block.get("id")
        return None, None

    def holds_page(self, block: dict[str, Any], depth: int = 0) -> bool:
        """블록 안 어딘가에 하위 페이지나 데이터베이스가 있는지. 확인할 수 없을 만큼 깊으면 있다고 본다."""
        if block.get("type") in KEEP_ON_REPLACE:
            return True
        if not block.get("has_children"):
            return False
        if depth >= 8:
            return True
        return any(self.holds_page(child, depth + 1) for child in self.children(page_id("notion", block["id"])))

    def resolve(self, doc: Doc, parent: str | None, known: dict[str, Any] | None) -> Step:
        candidates: list[str] = []
        ident = page_id("notion", (known or {}).get("page_id"))
        if ident and (known or {}).get("parent") == parent:
            candidates.append(ident)
        same = [page_id("notion", c["id"]) for c in self.children(parent)
                if c.get("type") == "child_page" and (c.get("child_page") or {}).get("title") == doc.title]  # fmt: skip
        candidates += [c for c in same if c not in candidates]
        for candidate in candidates:
            data = self.page(candidate)
            above = (data or {}).get("parent") or {}
            if not data or page_id("notion", above.get("page_id")) != parent:
                continue
            blocks = self.children(candidate)
            value, marker_id = self.marker(blocks)
            if value != self.target.owner(doc.rel):
                continue
            kept = [b for b in blocks if b.get("id") != marker_id and self.holds_page(b)]
            nested = sum(1 for b in kept if b.get("type") not in KEEP_ON_REPLACE)
            remove = [b["id"] for b in blocks if b.get("id") != marker_id and b not in kept]
            edited = str(data.get("last_edited_time") or "")
            recorded = (known or {}).get("last_edited_time") if (known or {}).get("page_id") == candidate else None
            detail = f"갱신 (페이지 {candidate}{'' if recorded else ', 이 PC 에 게시 기록이 없어 그 뒤 변경 여부는 확인하지 못함'})"
            if recorded and recorded != edited:
                changed = f"페이지 {candidate}, 현재 수정 시각 {edited}, 게시 시각 {recorded}"
                if not self.overwrite:
                    raise PublishError(f"{doc.rel}: 게시 이후 페이지가 바뀌어 덮어쓰지 않음 ({changed})")
                detail = f"갱신, 게시 이후 바뀐 페이지를 덮어씀 ({changed})"
            if nested:
                detail += f". 하위 페이지를 담은 블록 {nested}개는 지우지 않고 남김"
            return Step(doc, "update", parent, candidate, edited, detail, {"remove": remove})
        if same:
            raise PublishError(f"{doc.rel}: 같은 제목의 표식 없는 페이지가 있어 중단 ('{doc.title}', 페이지 {same[0]})")
        return Step(doc, "create", parent, detail="신규")

    def _upload(self, item: Attachment) -> str:
        data = item.path.read_bytes()
        if len(data) > NOTION_SINGLE_PART_MAX:
            raise PublishError(f"Notion 에 올리기에는 큰 파일: {item.name} (20MB 초과)")
        _, made = self.call("POST", "/file_uploads", version=NOTION_UPLOAD_VERSION,
                            body={"filename": item.name, "content_type": content_type_of(item.path)})  # fmt: skip
        ident = made.get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-fA-F-]{32,36}", ident):
            raise PublishError("Notion 이 올바르지 않은 업로드 ID 를 돌려줌")
        _, sent = self.call("POST", f"/file_uploads/{ident}/send", version=NOTION_UPLOAD_VERSION,
                            raw=multipart("file", item.name, data, content_type_of(item.path)))  # fmt: skip
        if sent.get("status") != "uploaded":
            raise PublishError(f"Notion 업로드 실패: {item.name}")
        return ident

    def _blocks(self, doc: Doc) -> list[dict[str, Any]]:
        uploads = {ref: self._upload(item) for ref, item in doc.attachments.items()}

        def image(alt: str, ref: str) -> dict | None:
            if ref not in uploads:
                return None
            return mdblocks.notion_block("image", type="file_upload", file_upload={"id": uploads[ref]},
                                         caption=mdblocks.text_items(alt[: mdblocks.MAX_TEXT]))  # fmt: skip

        marker = mdblocks.notion_block("paragraph", rich_text=mdblocks.text_items(f"{NOTION_MARKER}{self.target.owner(doc.rel)}", code=True))
        return [marker, *mdblocks.render_notion(doc.blocks, image)]

    def _append(self, block: str, items: list[dict[str, Any]]) -> None:
        for chunk in mdblocks.chunks(items):
            now: list[dict] = []
            later: list[tuple[int, list[dict]]] = []
            for index, item in enumerate(chunk):
                item, rest = mdblocks.split_block(item)
                now.append(item)
                if rest:
                    later.append((index, rest))
            version = NOTION_UPLOAD_VERSION if any(i.get("type") == "image" for i in now) else NOTION_VERSION
            _, data = self.call("PATCH", f"/blocks/{block}/children", body={"children": now}, version=version)
            for index, rest in later:
                results = data.get("results") or []
                child = page_id("notion", results[index].get("id")) if index < len(results) else None
                if not child:
                    raise PublishError("Notion 이 덧붙인 블록의 ID 를 돌려주지 않음")
                self._append(child, rest)

    def apply(self, step: Step, parent: str) -> dict[str, Any]:
        doc = step.doc
        items = self._blocks(doc)
        title = {"title": {"title": mdblocks.text_items(doc.title[: mdblocks.MAX_TEXT])}}
        if step.action == "create":
            _, made = self.call("POST", "/pages", body={"parent": {"page_id": parent}, "properties": title, "children": items[:1]})
            ident = page_id("notion", made.get("id"))
            if not ident:
                raise PublishError("Notion 이 올바르지 않은 페이지 ID 를 돌려줌")
            self._append(ident, items[1:])
        else:
            ident = step.page
            # 표식 블록은 남긴다. 도중에 끊겨도 다음 실행이 이 페이지를 알아보고 이어서 갱신한다.
            for block in step.extra["remove"]:
                self.call("DELETE", f"/blocks/{page_id('notion', block)}")
            self._append(ident, items[1:])
            self.call("PATCH", f"/pages/{ident}", body={"properties": title})
        after = self.page(ident)  # 게시한 뒤 다시 읽어 확인
        if not after or self.marker(self.children(ident))[0] != self.target.owner(doc.rel):
            raise PublishError(f"{doc.rel}: 게시 뒤 확인 실패 (페이지 {ident})")
        url = after.get("url") if isinstance(after.get("url"), str) else f"https://www.notion.so/{ident}"
        return {"page_id": ident, "parent": parent, "last_edited_time": str(after.get("last_edited_time") or ""),
                "digest": doc.digest, "url": url}  # fmt: skip


# ---------- 명령 ----------


def make_client(target: Target, transport: Transport) -> Client:
    return Confluence(target, transport) if target.name == "confluence" else Notion(target, transport)


def run_publish(root: Path, path: Path, to: str, plan: str | None, transport: Transport = http_transport,
                overwrite: bool = False) -> int:  # fmt: skip
    target = load_target(root, to)
    docs = collect(path, root, target)
    client = make_client(target, transport)
    client.overwrite = overwrite
    steps = make_plan(client, docs, target, load_map(root))
    ident = plan_id(target, steps, overwrite)
    if plan is None:
        print(f"대상: {to}, 문서 {len(steps)}개")
        for step in steps:
            print(f'{step.doc.rel} → "{step.doc.title}": {step.detail}')
            files = [item.name for item in (*step.doc.attachments.values(), *step.doc.drawio.values())]
            for note in ([f"첨부: {', '.join(files)}"] if files else []) + step.doc.notes:
                print(f"  {note}")
        print(f"계획 식별값: {ident}")
        print("실제 게시는 같은 명령에서 --dry-run 만 --plan <식별값> 으로 바꿔 실행")
        return 0
    if plan != ident:
        raise PublishError("계획 식별값이 맞지 않음. 문서나 대상 페이지가 계획 뒤에 바뀜. --dry-run 을 다시 실행")
    made: dict[int, str] = {}
    for step in steps:
        parent = step.parent or made[id(step.doc.parent)]
        if step.parent is None:  # 계획 때는 없던 상위 페이지 아래: 지금 대상 상태를 확인
            step = client.resolve(step.doc, parent, None)
        entry = client.apply(step, parent)
        made[id(step.doc)] = entry["page_id"]
        save_map(root, to, step.doc.rel, entry)
        print(f"{step.doc.rel}: {'생성' if step.action == 'create' else '갱신'} {entry['url']}")
    return 0


def run_fetch(root: Path, source: str, transport: Transport = http_transport) -> int:
    match = re.search(r"/pages/(\d+)", source)
    ident = page_id("confluence", match.group(1) if match else source)
    if not ident:
        raise PublishError("Confluence 페이지 주소나 페이지 ID 를 지정")
    data, markdown = Confluence(load_target(root, "confluence"), transport).fetch(ident)
    folder = root / LOCAL_DIR / "fetched"
    folder.mkdir(parents=True, exist_ok=True)
    ignore = root / LOCAL_DIR / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    title = str(data.get("title") or "").replace("\n", " ")
    version = Confluence._version(data)
    out = folder / f"{ident}.md"
    out.write_text(f"---\ntitle: {json.dumps(title, ensure_ascii=False)}\nsource_page: {ident}\nsource_version: {version}\n---\n\n{markdown}", encoding="utf-8")
    print(f"{out.relative_to(root).as_posix()}: '{title}' 버전 {version}")
    return 0


def main(argv: list[str] | None = None, transport: Transport = http_transport) -> int:
    parser = argparse.ArgumentParser(prog="publish")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("publish", help="문서를 Confluence 나 Notion 에 게시")
    sub.add_argument("path", help="문서 파일 또는 폴더")
    sub.add_argument("--to", required=True, choices=TARGETS)
    mode = sub.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="쓰지 않고 계획과 식별값만 출력")
    mode.add_argument("--plan", help="--dry-run 이 출력한 계획 식별값")
    sub.add_argument("--overwrite-changed", action="store_true", help="게시 이후 바뀐 페이지를 계획에 표시하고 덮어씀")
    sub.add_argument("--root", default=".", help="프로젝트 루트 (기본: 현재 폴더)")
    sub = commands.add_parser("fetch", help="Confluence 페이지를 markdown 으로 받아 옴 (읽기 전용)")
    sub.add_argument("source", help="페이지 주소 또는 페이지 ID")
    sub.add_argument("--root", default=".")
    args = parser.parse_args(argv)
    root = Path(args.root)
    try:
        if args.command == "fetch":
            return run_fetch(root, args.source, transport)
        return run_publish(root, Path(args.path), args.to, args.plan, transport, args.overwrite_changed)
    except PublishError as exc:
        print(f"중단: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
