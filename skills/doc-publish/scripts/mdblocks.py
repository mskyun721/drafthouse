"""markdown 을 블록 목록으로 읽고 Confluence storage 형식과 Notion 블록으로 바꾼다. 표준 라이브러리만 사용한다."""
from __future__ import annotations

import html
import re
from typing import Any, Callable

Block = dict[str, Any]
# 그림 참조(대체 텍스트, 대상)를 받아 대상별 조각을 돌려준다. None 이면 대체 텍스트만 남긴다.
ImageStorage = Callable[[str, str], "str | None"]
ImageNotion = Callable[[str, str], "dict | None"]

_TABLE_SEP = re.compile(r"^\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
_LIST = re.compile(r"^([ \t]*)(?:([-*+])|\d+[.)])[ \t]+(.*)")
_TASK = re.compile(r"\[( |x|X)\][ \t]+(.*)")
MAX_LIST_DEPTH = 2  # Notion 요청 하나에 담을 수 있는 중첩 깊이
_HEADING = re.compile(r"^(#{1,6})\s+(.*)")
_FENCE = re.compile(r"^(`{3,}|~{3,})\s*([\w+#.-]*)[^`]*$")
_FRONT_MATTER = re.compile(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|\Z)", re.DOTALL)
# 대상: <...> 로 감싼 것, 또는 공백 없는 문자열(짝이 맞는 괄호 한 겹 허용). 뒤의 제목은 버린다.
_DEST = r"\(\s*(?:<([^>]*)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
_IMAGE = re.compile(r"!\[((?:[^\]\\]|\\.)*)\]" + _DEST)
_LINK = re.compile(r"(?<!!)\[([^\]]+)\]" + _DEST)
_BOLD = re.compile(r"\*\*(?!\s)(.+?)(?<!\s)\*\*|__(?!\s)(.+?)(?<!\s)__")
_ITALIC = re.compile(r"(?<!\*)\*(?![\s*])(.+?)(?<![\s*])\*(?!\*)|(?<![\w_])_(?!_)(\S(?:.*?\S)?)_(?![\w_])")
_SAFE_SCHEMES = frozenset({"http", "https", "mailto"})
_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")
_URL_IGNORED = re.compile(r"[\x00-\x20\x7f]")

MAX_TEXT = 2000
MAX_RICH_ITEMS = 100
MAX_CHILDREN = 100
NOTION_LANGUAGES = frozenset(
    """abap agda arduino assembly bash basic bnf c c# c++ clojure coffeescript coq css dart dhall diff docker ebnf
    elixir elm erlang f# flow fortran gherkin glsl go graphql groovy haskell hcl html idris java javascript json julia
    kotlin latex less lisp livescript lua makefile markdown markup matlab mathematica mermaid nix objective-c ocaml
    pascal perl php powershell prolog protobuf purescript python r racket reason ruby rust sass scala scheme scss shell
    smalltalk solidity sql swift toml typescript vb.net verilog vhdl webassembly xml yaml""".split()
) | {"plain text", "llvm ir", "notion formula", "visual basic"}
LANGUAGE_ALIASES = {
    "kt": "kotlin", "kts": "kotlin", "py": "python", "js": "javascript", "ts": "typescript", "sh": "shell",
    "zsh": "shell", "console": "shell", "yml": "yaml", "md": "markdown", "dockerfile": "docker", "cs": "c#",
    "csharp": "c#", "cpp": "c++", "golang": "go", "rb": "ruby", "rs": "rust", "proto": "protobuf",
    "ps1": "powershell", "tf": "hcl", "gradle": "groovy", "jsonc": "json", "htm": "html", "objc": "objective-c",
}  # fmt: skip


def normalize(text: str) -> str:
    """줄 끝을 맞추고 맨 앞 BOM 과 NUL 문자를 뺀다."""
    return text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")


def strip_frontmatter(text: str) -> str:
    text = normalize(text)
    match = _FRONT_MATTER.match(text)
    return (text[match.end() :] if match else text).lstrip("\n")


def safe_href(href: str) -> str | None:
    """상대 주소이거나 http(s)·mailto 이면 그대로, 그 밖의 scheme(javascript: 등)이면 None."""
    raw = href
    for _ in range(3):  # 두 번 풀어 읽는 렌더러에서도 scheme 이 드러나지 않게
        raw = html.unescape(raw)
    match = _SCHEME.match(_URL_IGNORED.sub("", raw))
    return href if match is None or match.group(1).lower() in _SAFE_SCHEMES else None


def images(text: str) -> list[tuple[str, str]]:
    """문서의 그림 참조 (대체 텍스트, 대상). 코드 블록과 인라인 코드 안은 제외."""
    found: list[tuple[str, str]] = []
    for block in parse(text):
        for line in _text_lines(block):
            for match in _IMAGE.finditer(re.sub(r"`[^`]*`", "", line)):
                found.append((_unescape(match.group(1)), match.group(2) if match.group(2) is not None else match.group(3)))
    return found


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def _text_lines(block: Block) -> list[str]:
    kind = block["type"]
    if kind == "heading":
        return [block["text"]]
    if kind in ("para", "quote"):
        return list(block["lines"])
    if kind == "list":
        return [item["text"] for item in block["items"]]
    if kind == "table":
        return [cell for row in (block["header"], *block["rows"]) for cell in row]
    return []


def _split_row(line: str) -> list[str]:
    """표의 한 줄을 칸으로 나눈다. `\\|` 와 인라인 코드 안의 `|` 는 칸을 나누지 않는다."""
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    cells, current, code, i = [], "", False, 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and body[i + 1 : i + 2] == "|":
            current += "|"
            i += 2
            continue
        if ch == "`":
            code = not code
        if ch == "|" and not code:
            cells.append(current)
            current = ""
        else:
            current += ch
        i += 1
    if current.strip() or not cells:
        cells.append(current)
    return [cell.strip() for cell in cells]


def parse(md: str) -> list[Block]:
    """markdown 을 평평한 블록 목록으로 읽는다. front-matter 는 버린다."""
    lines = strip_frontmatter(md).split("\n")
    blocks: list[Block] = []
    para: list[str] = []
    items: list[dict[str, Any]] = []
    indents: list[int] = []
    quote: list[str] = []

    def flush(*, keep: str = "") -> None:
        nonlocal para, items, indents, quote
        if para and keep != "para":
            blocks.append({"type": "para", "lines": para})
            para = []
        if items and keep != "items":
            blocks.append({"type": "list", "items": items})
            items, indents = [], []
        if quote and keep != "quote":
            blocks.append({"type": "quote", "lines": quote})
            quote = []

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        fence = _FENCE.match(stripped)
        entry = _LIST.match(line)
        if fence:
            flush()
            mark = fence.group(1)
            body: list[str] = []
            i += 1
            while i < len(lines):
                closing = lines[i].strip()
                if closing.startswith(mark) and not closing.strip(mark[0]):
                    break
                body.append(lines[i])
                i += 1
            blocks.append({"type": "code", "lang": fence.group(2), "body": "\n".join(body)})
        elif _HEADING.match(line):
            heading = _HEADING.match(line)
            flush()
            blocks.append({"type": "heading", "level": len(heading.group(1)), "text": heading.group(2).strip()})
        elif stripped in ("---", "***", "___"):
            flush()
            blocks.append({"type": "hr"})
        elif stripped.startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1].strip()):
            flush()
            header = _split_row(line)
            rows: list[list[str]] = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            blocks.append({"type": "table", "header": header, "rows": rows})
            continue
        elif stripped.startswith(">"):
            flush(keep="quote")
            quote.append(stripped[1:].strip())
        elif entry and (items or len(entry.group(1).expandtabs(4)) < 4):
            flush(keep="items")
            indent = len(entry.group(1).expandtabs(4))
            while indents and indent < indents[-1]:
                indents.pop()
            if not indents or indent > indents[-1]:
                indents.append(indent)
            text = entry.group(3)
            task = _TASK.fullmatch(text) if entry.group(2) else None
            kind = "task" if task else "ul" if entry.group(2) else "ol"
            if len(indents) == 1 and items and kind != next(i["kind"] for i in reversed(items) if i["depth"] == 0):
                flush()  # 맨 바깥 항목의 종류가 바뀌면 다른 목록
                indents = [indent]
            items.append({
                "depth": min(len(indents) - 1, MAX_LIST_DEPTH),
                "kind": kind,
                "text": task.group(2) if task else text,
                "done": bool(task and task.group(1).lower() == "x"),
            })  # fmt: skip
        elif stripped == "":
            flush(keep="items" if items and i + 1 < len(lines) and _LIST.match(lines[i + 1]) else "")
        elif items and line[:1] in (" ", "\t"):
            items[-1]["text"] += " " + stripped  # 목록 항목에 이어지는 줄
        else:
            flush(keep="para")
            para.append(line)
        i += 1
    flush()
    return blocks


# ---------- Confluence storage ----------


def inline_storage(text: str, image: ImageStorage | None = None) -> str:
    """한 줄의 인라인 markdown 을 storage 형식으로 바꾼다."""
    kept: list[str] = []

    def keep(fragment: str) -> str:
        kept.append(fragment)
        return f"\x00{len(kept) - 1}\x00"

    def dest(match: re.Match[str]) -> str:
        return match.group(2) if match.group(2) is not None else match.group(3)

    def put_image(match: re.Match[str]) -> str:
        alt = _unescape(match.group(1))
        fragment = image(alt, dest(match)) if image else None
        return keep(fragment if fragment is not None else html.escape(alt))

    def put_link(match: re.Match[str]) -> str:
        label = inline_storage(match.group(1))  # 글자에는 강조를 적용하고 주소는 건드리지 않는다
        href = safe_href(dest(match))
        return keep(f'<a href="{html.escape(href, quote=True)}">{label}</a>' if href is not None else label)

    # 코드, 그림, 링크를 먼저 들어내 강조 변환이 주소와 코드를 건드리지 못하게 한다.
    result = re.sub(r"`([^`]+)`", lambda m: keep(f"<code>{html.escape(m.group(1))}</code>"), text.replace("\x00", ""))
    result = _IMAGE.sub(put_image, result)
    result = _LINK.sub(put_link, result)
    result = html.escape(result)
    result = _BOLD.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", result)
    result = _ITALIC.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", result)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], result)


def storage_image(filename: str, alt: str = "") -> str:
    name = html.escape(filename, quote=True)
    alt_attr = f' ac:alt="{html.escape(alt, quote=True)}"' if alt else ""
    return f'<ac:image{alt_attr}><ri:attachment ri:filename="{name}" /></ac:image>'


def storage_drawio(filename: str) -> str:
    params = [("diagramName", html.escape(filename)), ("simple", "0"), ("border", "true"), ("viewerToolbar", "true"),
              ("fitWindow", "false"), ("lbox", "true"), ("revision", "1")]  # fmt: skip
    body = "".join(f'<ac:parameter ac:name="{key}">{value}</ac:parameter>' for key, value in params)
    return f'<ac:structured-macro ac:name="drawio" ac:schema-version="1">{body}</ac:structured-macro>'


def _storage_list(items: list[dict[str, Any]], text: Callable[[str], str]) -> str:
    if all(item["kind"] == "task" and item["depth"] == 0 for item in items):
        tasks = "".join(
            f"<ac:task><ac:task-status>{'complete' if item['done'] else 'incomplete'}</ac:task-status>"
            f"<ac:task-body>{text(item['text'])}</ac:task-body></ac:task>"
            for item in items
        )
        return f"<ac:task-list>{tasks}</ac:task-list>"

    def body(item: dict[str, Any]) -> str:
        mark = ("[x] " if item["done"] else "[ ] ") if item["kind"] == "task" else ""
        return mark + text(item["text"])

    def level(start: int, depth: int) -> tuple[str, int]:
        """start 부터 같은 깊이의 항목을 하나의 목록으로. (조각, 다음 위치)"""
        tag = "ol" if items[start]["kind"] == "ol" else "ul"
        out, i = f"<{tag}>", start
        while i < len(items) and items[i]["depth"] >= depth:
            if items[i]["depth"] > depth:  # 부모 없이 깊어진 항목
                nested, i = level(i, items[i]["depth"])
                out += f"<li>{nested}</li>"
                continue
            if ("ol" if items[i]["kind"] == "ol" else "ul") != tag:
                break
            out += f"<li>{body(items[i])}"
            i += 1
            while i < len(items) and items[i]["depth"] > depth:
                nested, i = level(i, items[i]["depth"])
                out += nested
            out += "</li>"
        return out + f"</{tag}>", i

    parts, i = [], 0
    while i < len(items):
        fragment, i = level(i, items[i]["depth"])
        parts.append(fragment)
    return "".join(parts)


def render_storage(blocks: list[Block], image: ImageStorage | None = None) -> str:
    def text(value: str) -> str:
        return inline_storage(value, image)

    parts: list[str] = []
    for block in blocks:
        kind = block["type"]
        if kind == "heading":
            parts.append(f"<h{block['level']}>{text(block['text'])}</h{block['level']}>")
        elif kind == "para":
            only = _IMAGE.fullmatch(block["lines"][0].strip()) if len(block["lines"]) == 1 else None
            body = "<br />".join(text(line) for line in block["lines"])
            # 그림 하나뿐인 문단이 매크로로 바뀌면 블록 수준으로 둔다.
            parts.append(body if only and body.startswith("<ac:structured-macro") else f"<p>{body}</p>")
        elif kind == "list":
            parts.append(_storage_list(block["items"], text))
        elif kind == "code":
            lang = f'<ac:parameter ac:name="language">{html.escape(block["lang"])}</ac:parameter>' if block["lang"] else ""
            body = block["body"].replace("]]>", "]]]]><![CDATA[>")  # CDATA 를 끝내는 문자열을 나눠 담는다
            parts.append(
                f'<ac:structured-macro ac:name="code">{lang}'
                f"<ac:plain-text-body><![CDATA[{body}]]></ac:plain-text-body></ac:structured-macro>"
            )
        elif kind == "table":
            head = "".join(f"<th>{text(cell)}</th>" for cell in block["header"])
            rows = "".join("<tr>" + "".join(f"<td>{text(cell)}</td>" for cell in row) + "</tr>" for row in block["rows"])
            parts.append(f"<table><tbody><tr>{head}</tr>{rows}</tbody></table>")
        elif kind == "quote":
            parts.append(f"<blockquote><p>{'<br />'.join(text(line) for line in block['lines'])}</p></blockquote>")
        elif kind == "hr":
            parts.append("<hr />")
    return "\n".join(parts)


# ---------- Notion ----------

_DEST_PLAIN = r"\(\s*(?:<[^>]*>|(?:[^()\s]|\([^()\s]*\))+)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
_INLINE = re.compile(
    r"(?P<image>!\[(?P<alt>(?:[^\]\\]|\\.)*)\]" + _DEST_PLAIN + r")"
    r"|`(?P<code>[^`]+)`"
    r"|\[(?P<label>[^\]]+)\](?P<href>" + _DEST_PLAIN + r")"
    r"|\*\*(?!\s)(?P<bold>.+?)(?<!\s)\*\*|__(?!\s)(?P<bold2>.+?)(?<!\s)__"
    r"|(?<!\*)\*(?![\s*])(?P<italic>.+?)(?<![\s*])\*(?!\*)"
    r"|(?<![\w_])_(?!_)(?P<italic2>\S(?:.*?\S)?)_(?![\w_])"
)
_HTTP_URL = re.compile(r"^https?://\S+$")


def text_items(content: str, *, link: str | None = None, **annotations: Any) -> list[dict]:
    """글자를 rich_text 항목으로. 항목당 2000자 제한에 맞춰 나눈다."""
    items = []
    for start in range(0, len(content), MAX_TEXT):
        text: dict[str, Any] = {"content": content[start : start + MAX_TEXT]}
        if link:
            text["link"] = {"url": link}
        item: dict[str, Any] = {"type": "text", "text": text}
        if annotations:
            item["annotations"] = annotations
        items.append(item)
    return items


def rich_text(text: str) -> list[dict]:
    """인라인 markdown 을 rich_text 로. 상대 링크는 글자만, 문장 안의 그림은 대체 텍스트만 남긴다."""
    items: list[dict] = []
    pos = 0
    for match in _INLINE.finditer(text):
        items += text_items(text[pos : match.start()])
        if match.group("image"):
            items += text_items(_unescape(match.group("alt")))
        elif match.group("code") is not None:
            items += text_items(match.group("code"), code=True)
        elif match.group("label") is not None:
            found = re.fullmatch(_DEST, match.group("href"))
            href = (found.group(1) if found.group(1) is not None else found.group(2)).strip()
            safe = _HTTP_URL.match(href) and safe_href(href)
            items += text_items(match.group("label"), link=href if safe else None)
        elif match.group("bold") or match.group("bold2"):
            items += text_items(match.group("bold") or match.group("bold2"), bold=True)
        else:
            items += text_items(match.group("italic") or match.group("italic2"), italic=True)
        pos = match.end()
    return items + text_items(text[pos:])


def _lines(lines: list[str]) -> list[dict]:
    rich: list[dict] = []
    for index, line in enumerate(lines):
        rich += (text_items("\n") if index else []) + rich_text(line)
    return rich


def notion_block(kind: str, **payload: Any) -> dict:
    return {"object": "block", "type": kind, kind: payload}


def _text_blocks(kind: str, rich: list[dict], **extra: Any) -> list[dict]:
    if not rich:
        return [notion_block(kind, rich_text=[], **extra)]
    return [notion_block(kind, rich_text=rich[i : i + MAX_RICH_ITEMS], **extra) for i in range(0, len(rich), MAX_RICH_ITEMS)]


def code_language(lang: str) -> str:
    lang = LANGUAGE_ALIASES.get(lang.strip().lower(), lang.strip().lower())
    return lang if lang in NOTION_LANGUAGES else "plain text"


def _table(header: list[str], rows: list[list[str]]) -> dict:
    width = max(1, len(header))

    def row(cells: list[str]) -> dict:
        cells = (cells + [""] * width)[:width]
        return notion_block("table_row", cells=[rich_text(cell)[:MAX_RICH_ITEMS] for cell in cells])

    return notion_block(
        "table", table_width=width, has_column_header=True, has_row_header=False, children=[row(header), *(row(r) for r in rows)]
    )


def _notion_list(items: list[dict[str, Any]]) -> list[dict]:
    names = {"ul": "bulleted_list_item", "ol": "numbered_list_item", "task": "to_do"}
    out: list[dict] = []
    chain: list[dict] = []  # 깊이별로 마지막에 만든 블록
    for item in items:
        extra = {"checked": item["done"]} if item["kind"] == "task" else {}
        made = _text_blocks(names[item["kind"]], rich_text(item["text"]), **extra)
        depth = min(item["depth"], len(chain))
        if depth == 0:
            out += made
        else:
            payload = chain[depth - 1][chain[depth - 1]["type"]]
            payload.setdefault("children", []).extend(made)
        chain[depth:] = [made[-1]]
    return out


def render_notion(blocks: list[Block], image: ImageNotion | None = None) -> list[dict]:
    out: list[dict] = []
    for item in blocks:
        kind = item["type"]
        if kind == "heading":
            out += _text_blocks(f"heading_{min(item['level'], 3)}", rich_text(item["text"]))
        elif kind == "para":
            only = _IMAGE.fullmatch(item["lines"][0].strip()) if len(item["lines"]) == 1 else None
            made = None
            if only and image:
                made = image(_unescape(only.group(1)), only.group(2) if only.group(2) is not None else only.group(3))
            out += [made] if made else _text_blocks("paragraph", _lines(item["lines"]))
        elif kind == "list":
            out += _notion_list(item["items"])
        elif kind == "code":
            out += _text_blocks("code", text_items(item["body"]), language=code_language(item["lang"]))
        elif kind == "table":
            out.append(_table(item["header"], item["rows"]))
        elif kind == "quote":
            out += _text_blocks("quote", _lines(item["lines"]))
        elif kind == "hr":
            out.append(notion_block("divider"))
    return out


def split_block(item: dict) -> tuple[dict, list[dict]]:
    """(지금 보낼 블록, 블록이 생긴 뒤 덧붙일 자식).

    요청 하나에는 두 단계 중첩과 부모당 자식 100개까지만 담을 수 있다. 자식에게 또 자식이 있으면
    자식 전부를, 그렇지 않으면 100개를 넘는 자식을 나중으로 미룬다.
    """
    payload = item.get(item["type"])
    children = payload.get("children") if isinstance(payload, dict) else None
    if not children:
        return item, []
    if any((child.get(child["type"]) or {}).get("children") for child in children):
        keep, rest = [], children
    elif len(children) > MAX_CHILDREN:
        keep, rest = children[:MAX_CHILDREN], children[MAX_CHILDREN:]
    else:
        return item, []
    new_payload = {key: value for key, value in payload.items() if key != "children"}
    if keep:
        new_payload["children"] = keep
    return {**item, item["type"]: new_payload}, rest


def chunks(items: list[dict], size: int = MAX_CHILDREN) -> list[list[dict]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


# ---------- Confluence storage → markdown (fetch) ----------


def storage_to_markdown(storage: str) -> str:
    from html.parser import HTMLParser

    class Reader(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.out: list[str] = []
            self.lists: list[list[Any]] = []  # [종류, 번호]
            self.href: list[str | None] = []
            self.row: list[str] | None = None
            self.cell: list[str] | None = None
            self.header_row = False
            self.code = False
            self.lang = ""
            self.param = ""

        def emit(self, text: str) -> None:
            (self.cell if self.cell is not None else self.out).append(text)

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            attr = dict(attrs)
            if re.fullmatch(r"h[1-6]", tag):
                self.emit("\n\n" + "#" * int(tag[1]) + " ")
            elif tag == "p" and self.cell is None and not self.lists:
                self.emit("\n\n")
            elif tag == "br":
                self.emit("<br>" if self.cell is not None else "\n")
            elif tag in ("strong", "b"):
                self.emit("**")
            elif tag in ("em", "i"):
                self.emit("*")
            elif tag == "code":
                self.emit("`")
            elif tag == "a":
                self.href.append(attr.get("href"))
                self.emit("[")
            elif tag in ("ul", "ol"):
                self.lists.append([tag, 0])
            elif tag == "li" and self.lists:
                self.lists[-1][1] += 1
                mark = "-" if self.lists[-1][0] == "ul" else f"{self.lists[-1][1]}."
                self.emit("\n" + "  " * (len(self.lists) - 1) + mark + " ")
            elif tag == "tr":
                self.row, self.header_row = [], False
            elif tag in ("th", "td"):
                self.cell = []
                self.header_row = self.header_row or tag == "th"
            elif tag == "blockquote":
                self.emit("\n\n> ")
            elif tag == "hr":
                self.emit("\n\n---")
            elif tag == "ac:parameter":
                self.param = attr.get("ac:name") or ""
            elif tag == "ac:plain-text-body":
                self.code = True
            elif tag == "ri:attachment":
                self.emit(f"![]({attr.get('ri:filename') or ''})")
            elif tag == "ac:task-status":
                self.param = "task-status"
            elif tag == "ac:task":
                self.emit("\n- ")

        def handle_endtag(self, tag: str) -> None:
            if tag in ("strong", "b"):
                self.emit("**")
            elif tag in ("em", "i"):
                self.emit("*")
            elif tag == "code":
                self.emit("`")
            elif tag == "a":
                href = self.href.pop() if self.href else None
                self.emit(f"]({href})" if href else "]")
            elif tag in ("ul", "ol") and self.lists:
                self.lists.pop()
                if not self.lists:
                    self.emit("\n")
            elif tag in ("th", "td") and self.cell is not None and self.row is not None:
                self.row.append("".join(self.cell).strip().replace("\n", " ").replace("|", "\\|"))
                self.cell = None
            elif tag == "tr" and self.row is not None:
                self.out.append("\n| " + " | ".join(self.row) + " |")
                if self.header_row:
                    self.out.append("\n|" + "---|" * len(self.row))
                self.row = None
            elif tag == "table":
                self.out.append("\n")
            elif tag in ("ac:parameter", "ac:task-status"):
                self.param = ""
            elif tag == "ac:plain-text-body":
                self.code = False
                self.lang = ""

        def handle_data(self, data: str) -> None:
            if self.param == "language":
                self.lang = data.strip()
            elif self.param == "task-status":
                self.emit("[x] " if data.strip() == "complete" else "[ ] ")
            elif self.param:
                return
            elif self.code:
                self.out.append(f"\n\n```{self.lang}\n{data}\n```")
            else:
                self.emit(data if self.cell is not None else re.sub(r"\s*\n\s*", " ", data))

        def unknown_decl(self, data: str) -> None:  # <![CDATA[...]]>
            if data.startswith("CDATA["):
                self.handle_data(data[6:])

    reader = Reader()
    reader.feed(storage)
    reader.close()
    text = "".join(reader.out)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
