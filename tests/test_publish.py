import urllib.error
import ssl
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "doc-publish" / "scripts"))

import drafthouse as dh  # noqa: E402
import publish as pub  # noqa: E402

CONF = '[confluence]\nbase_url = "https://example.atlassian.net"\nparent = "100"\n\n[notion]\nparent = "' + "a" * 32 + '"\n'
DOC = "---\ntitle: 보고서\n---\n# 보고서\n\n본문 **굵게**\n\n![그림](fig/a.png)\n"


@pytest.fixture(autouse=True)
def tokens(monkeypatch):
    monkeypatch.setenv("CONFLUENCE_EMAIL", "user@example.com")
    monkeypatch.setenv("CONFLUENCE_API_TOKEN", "t")
    monkeypatch.setenv("NOTION_TOKEN", "t")


def project(tmp_path, files=None, conf=CONF):
    files = {"docs/a.md": DOC, "docs/fig/a.png": "png"} if files is None else files
    for name, text in {**files, ".drafthouse/local.toml": conf}.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


class FakeConfluence:
    def __init__(self):
        self.pages = {"100": {"id": "100", "title": "상위", "spaceId": "S", "status": "current", "version": {"number": 1}}}
        self.props, self.files, self.log, self.next, self.fail = {}, {}, [], 200, None

    def __call__(self, method, url, headers, body):
        assert url.startswith("https://example.atlassian.net/") and headers["Authorization"].startswith("Basic ")
        path = url[len("https://example.atlassian.net") :]
        self.log.append((method, path))
        data = json.loads(body) if body and headers.get("Content-Type") == "application/json" else None
        if self.fail and self.fail(method, path):
            return 500, {}, b"{}"

        def reply(value, status=200):
            return status, {}, json.dumps(value).encode()

        if m := re.fullmatch(r"/wiki/api/v2/pages/(\d+)/children\?.*", path):
            return reply({"results": [p for p in self.pages.values() if p.get("parentId") == m.group(1)]})
        if m := re.fullmatch(r"/wiki/api/v2/pages/(\d+)/properties(?:\?.*|/(\d+))?", path):
            page = m.group(1)
            if method == "GET":
                return reply({"results": [self.props[page]] if page in self.props else []})
            number = data.get("version", {}).get("number", 1)
            self.props[page] = {"id": "900", "key": data["key"], "value": data["value"], "version": {"number": number}}
            return reply(self.props[page])
        if m := re.fullmatch(r"/wiki/api/v2/pages/(\d+)(\?body-format=storage)?", path):
            page = self.pages.get(m.group(1))
            if method == "GET":
                return reply(page) if page else reply({}, 404)
            if data["version"]["number"] != page["version"]["number"] + 1:
                return reply({}, 409)
            page.update(title=data["title"], version=data["version"], body={"storage": {"value": data["body"]["value"]}})
            return reply(page)
        if path == "/wiki/api/v2/pages" and method == "POST":
            ident = str(self.next)
            self.next += 1
            self.pages[ident] = {"id": ident, "title": data["title"], "parentId": data["parentId"], "spaceId": data["spaceId"],
                                 "status": "current", "version": {"number": 1}, "body": {"storage": {"value": data["body"]["value"]}}}
            return reply(self.pages[ident])
        if m := re.fullmatch(r"/wiki/rest/api/content/(\d+)/child/attachment(?:\?.*|/(\w+)/data)?", path):
            if method == "GET":
                return reply({"results": [{"id": "att7"}]})
            name = re.search(rb'filename="([^"]+)"', body).group(1).decode()
            if name in self.files.setdefault(m.group(1), []) and not m.group(2):
                return reply({}, 400)
            self.files[m.group(1)].append(name)
            return reply({})
        raise AssertionError(f"unexpected {method} {path}")

    def writes(self):
        return [entry for entry in self.log if entry[0] != "GET"]


def run(root, fake, *args):
    return pub.main(["publish", *args, "--root", str(root)], transport=fake)


def plan_of(capsys):
    return re.search(r"계획 식별값: (\w+)", capsys.readouterr().out).group(1)


def test_secret_patterns_match_check_script():
    assert {k: v.pattern for k, v in pub.SECRET_PATTERNS.items()} == {k: v.pattern for k, v in dh.SECRET_PATTERNS.items()}


def test_dry_run_writes_nothing_and_plan_is_required(tmp_path, capsys):
    root, fake = project(tmp_path), FakeConfluence()
    assert run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 0
    out = capsys.readouterr().out
    assert 'docs/a.md → "보고서": 신규' in out and "첨부: a.png" in out and "계획 식별값: " in out
    assert fake.writes() == [] and not (root / ".drafthouse/publish-map.json").exists()
    assert run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--plan", "wrong") == 1
    assert fake.writes() == []
    with pytest.raises(SystemExit):
        pub.main(["publish", str(root / "docs/a.md"), "--to", "confluence", "--root", str(root)], transport=fake)


def test_create_then_update_then_conflict(tmp_path, capsys):
    root, fake, doc = project(tmp_path), FakeConfluence(), None
    doc = str(root / "docs/a.md")
    run(root, fake, doc, "--to", "confluence", "--dry-run")
    assert run(root, fake, doc, "--to", "confluence", "--plan", plan_of(capsys)) == 0
    page = fake.pages["200"]
    assert page["title"] == "보고서" and page["parentId"] == "100"
    assert "<h1>" not in page["body"]["storage"]["value"]  # 제목과 같은 첫 제목은 뺌
    assert '<ri:attachment ri:filename="a.png" />' in page["body"]["storage"]["value"]
    assert fake.files["200"] == ["a.png"]
    assert fake.props["200"]["value"] == {"path": "docs/a.md", "version": 1}
    saved = json.loads((root / ".drafthouse/publish-map.json").read_text(encoding="utf-8"))
    assert saved["confluence"]["docs/a.md"]["page_id"] == "200"
    assert (root / ".drafthouse/.gitignore").read_text(encoding="utf-8") == "*\n"
    capsys.readouterr()

    (root / "docs/a.md").write_text(DOC + "\n추가\n", encoding="utf-8")
    run(root, fake, doc, "--to", "confluence", "--dry-run")
    out = capsys.readouterr().out
    assert "갱신 (페이지 200, 버전 1)" in out
    assert run(root, fake, doc, "--to", "confluence", "--plan", re.search(r"식별값: (\w+)", out).group(1)) == 0
    assert page["version"]["number"] == 2 and "추가" in page["body"]["storage"]["value"]
    assert fake.props["200"]["value"]["version"] == 2 and len(fake.pages) == 2

    page["version"] = {"number": 3}  # 사람이 페이지를 고침
    capsys.readouterr()
    before = len(fake.writes())
    assert run(root, fake, doc, "--to", "confluence", "--dry-run") == 1
    assert "게시 이후 페이지가 바뀌어 덮어쓰지 않음" in capsys.readouterr().err
    assert len(fake.writes()) == before

    assert run(root, fake, doc, "--to", "confluence", "--dry-run", "--overwrite-changed") == 0
    out = capsys.readouterr().out
    assert "게시 이후 바뀐 페이지를 덮어씀 (페이지 200, 현재 버전 3, 게시한 버전 2)" in out
    ident = re.search(r"식별값: (\w+)", out).group(1)
    assert run(root, fake, doc, "--to", "confluence", "--plan", ident) == 1  # 옵션 없이는 같은 계획이 아님
    assert run(root, fake, doc, "--to", "confluence", "--plan", ident, "--overwrite-changed") == 0
    assert page["version"]["number"] == 4 and fake.props["200"]["value"]["version"] == 4


def test_plan_is_invalid_after_document_or_page_changes(tmp_path, capsys):
    root, fake = project(tmp_path), FakeConfluence()
    doc = str(root / "docs/a.md")
    run(root, fake, doc, "--to", "confluence", "--dry-run")
    ident = plan_of(capsys)
    (root / "docs/fig/a.png").write_text("changed", encoding="utf-8")
    assert run(root, fake, doc, "--to", "confluence", "--plan", ident) == 1
    assert "계획 식별값이 맞지 않음" in capsys.readouterr().err and fake.writes() == []


def test_unmarked_same_title_page_stops(tmp_path, capsys):
    root, fake = project(tmp_path), FakeConfluence()
    fake.pages["150"] = {"id": "150", "title": "보고서", "parentId": "100", "spaceId": "S", "status": "current", "version": {"number": 4}}
    assert run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    assert "같은 제목의 표식 없는 페이지" in capsys.readouterr().err


def test_page_is_found_by_marker_without_map(tmp_path, capsys):
    root, fake = project(tmp_path), FakeConfluence()
    doc = str(root / "docs/a.md")
    run(root, fake, doc, "--to", "confluence", "--dry-run")
    run(root, fake, doc, "--to", "confluence", "--plan", plan_of(capsys))
    (root / ".drafthouse/publish-map.json").unlink()
    run(root, fake, doc, "--to", "confluence", "--dry-run")
    assert "갱신 (페이지 200" in capsys.readouterr().out


def test_secret_stops_before_any_request(tmp_path, capsys):
    root = project(tmp_path, {"docs/a.md": "# 글\n\nAKIAABCDEFGHIJKLMNOP\n"})
    fake = FakeConfluence()
    assert run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    err = capsys.readouterr().err
    assert "비밀 형태 문자열" in err and "aws-access-key" in err and "AKIA" not in err and fake.log == []


def test_folder_publishes_children_under_index(tmp_path, capsys):
    root = project(tmp_path, {"docs/README.md": "# 색인\n\n개요\n", "docs/b.md": "# 하위\n\n내용 10.0.0.5\n",
                              "docs/sub/c.md": "# 더 하위\n\n```mermaid\ngraph TD\n```\n"})  # fmt: skip
    fake = FakeConfluence()
    run(root, fake, str(root / "docs"), "--to", "confluence", "--dry-run")
    out = capsys.readouterr().out
    assert "신규 (상위 페이지를 만든 뒤)" in out and "확인 항목: 내부 주소로 보이는 문자열 1건" in out
    assert "mermaid 코드 블록 1개: 코드 블록으로 게시" in out
    assert run(root, fake, str(root / "docs"), "--to", "confluence", "--plan", re.search(r"식별값: (\w+)", out).group(1)) == 0
    index = next(p for p in fake.pages.values() if p["title"] == "색인")
    assert index["parentId"] == "100"
    assert {p["title"] for p in fake.pages.values() if p.get("parentId") == index["id"]} == {"하위", "더 하위"}


def test_drawio_macro_is_opt_in(tmp_path, capsys):
    files = {"docs/a.md": "# 글\n\n![흐름](fig/flow.svg)\n", "docs/fig/flow.svg": "s", "docs/fig/flow.png": "p", "docs/fig/flow.drawio": "d"}
    root, fake = project(tmp_path, files), FakeConfluence()
    run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--dry-run")
    run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--plan", plan_of(capsys))
    assert fake.files["200"] == ["flow.png"] and 'ri:filename="flow.png"' in fake.pages["200"]["body"]["storage"]["value"]
    root2, fake2 = project(tmp_path / "two", files, CONF.replace('parent = "100"', 'parent = "100"\ndrawio_macro = true', 1)), FakeConfluence()
    run(root2, fake2, str(root2 / "docs/a.md"), "--to", "confluence", "--dry-run")
    run(root2, fake2, str(root2 / "docs/a.md"), "--to", "confluence", "--plan", plan_of(capsys))
    assert sorted(fake2.files["200"]) == ["flow.drawio", "flow.png"]
    assert 'ac:name="drawio"' in fake2.pages["200"]["body"]["storage"]["value"]


def test_fetch_saves_markdown_in_ignored_folder(tmp_path, capsys):
    root, fake = project(tmp_path), FakeConfluence()
    fake.pages["300"] = {"id": "300", "title": "원격", "status": "current", "version": {"number": 5},
                         "body": {"storage": {"value": "<h2>절</h2><p>내용</p>"}}}  # fmt: skip
    assert pub.main(["fetch", "https://example.atlassian.net/wiki/spaces/S/pages/300/x", "--root", str(root)], transport=fake) == 0
    text = (root / ".drafthouse/fetched/300.md").read_text(encoding="utf-8")
    assert "source_version: 5" in text and "## 절" in text and "내용" in text and fake.writes() == []


@pytest.mark.parametrize("conf, message", [
    ('[confluence]\nbase_url = "http://example.atlassian.net"\nparent = "100"\n', "https"),
    ('[confluence]\nbase_url = "https://example.atlassian.net"\nparent = "../1"\n', "상위 페이지 ID"),
    ("[notion]\nparent = \"x\"\n", "[confluence] 없음"),
])  # fmt: skip
def test_bad_config_is_reported(tmp_path, capsys, conf, message):
    root = project(tmp_path, conf=conf)
    assert run(root, FakeConfluence(), str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    assert message in capsys.readouterr().err


def test_missing_token_names_the_variable(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CONFLUENCE_API_TOKEN")
    root = project(tmp_path)
    assert run(root, FakeConfluence(), str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    assert "CONFLUENCE_API_TOKEN" in capsys.readouterr().err


def test_toml_subset_reads_the_same_config():
    data = pub._toml_subset(CONF + '\n[confluence-parents]\n"docs/reports/*" = "234"  # 주석\n')
    assert data["confluence"]["parent"] == "100" and data["confluence-parents"] == {"docs/reports/*": "234"}


class FakeNotion:
    def __init__(self):
        self.parent = "a" * 32
        self.pages, self.blocks, self.uploads, self.log, self.count = {}, {self.parent: []}, {}, [], 0
        self.fail = None

    def ident(self):
        self.count += 1
        return f"{self.count:032x}"

    def add(self, parent, items):
        made = []
        for item in items:
            block = {**item, "id": self.ident()}
            self.blocks.setdefault(parent, []).append(block)
            children = (item.get(item["type"]) or {}).get("children") or []
            self.blocks[block["id"]] = []
            self.add(block["id"], children)
            made.append(block)
        return made

    def __call__(self, method, url, headers, body):
        assert headers["Authorization"] == "Bearer t"
        path = url[len("https://api.notion.com/v1") :]
        self.log.append((method, path, headers["Notion-Version"]))
        data = json.loads(body) if body and headers.get("Content-Type") == "application/json" else None
        failed = self.fail(method, path) if self.fail else 0
        if failed:
            return failed, {"Retry-After": "0"}, b"{}"

        def reply(value, status=200):
            return status, {}, json.dumps(value).encode()

        if m := re.fullmatch(r"/blocks/(\w+)/children(\?.*)?", path):
            if method == "GET":
                return reply({"results": self.blocks.get(m.group(1), []), "has_more": False})
            if m.group(1) in self.pages:
                self.pages[m.group(1)]["last_edited_time"] += "+"
            return reply({"results": self.add(m.group(1), data["children"])})
        if m := re.fullmatch(r"/blocks/(\w+)", path):
            for items in self.blocks.values():
                items[:] = [b for b in items if b["id"] != m.group(1)]
            return reply({})
        if path == "/pages" and method == "POST":
            ident = self.ident()
            title = data["properties"]["title"]["title"][0]["text"]["content"]
            self.pages[ident] = {"id": ident, "parent": {"type": "page_id", "page_id": data["parent"]["page_id"]},
                                 "url": f"https://www.notion.so/{ident}", "last_edited_time": "t1", "title": title}
            self.blocks[data["parent"]["page_id"]].append({"id": ident, "type": "child_page", "child_page": {"title": title}})
            self.blocks[ident] = []
            self.add(ident, data["children"])
            return reply(self.pages[ident])
        if m := re.fullmatch(r"/pages/(\w+)", path):
            page = self.pages.get(m.group(1))
            if page and method == "PATCH":
                page["title"] = data["properties"]["title"]["title"][0]["text"]["content"]
            return reply(page) if page else reply({}, 404)
        if path == "/file_uploads":
            ident = self.ident()
            self.uploads[ident] = data["filename"]
            return reply({"id": ident, "status": "pending"})
        if m := re.fullmatch(r"/file_uploads/(\w+)/send", path):
            assert b'name="file"' in body and "multipart/form-data; boundary=" in headers["Content-Type"]
            return reply({"id": m.group(1), "status": "uploaded"})
        raise AssertionError(f"unexpected {method} {path}")

    def writes(self):
        return [entry for entry in self.log if entry[0] != "GET"]


def test_notion_create_update_and_conflict(tmp_path, capsys):
    root, fake = project(tmp_path), FakeNotion()
    doc = str(root / "docs/a.md")
    assert run(root, fake, doc, "--to", "notion", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "신규" in out and fake.writes() == []
    assert run(root, fake, doc, "--to", "notion", "--plan", re.search(r"식별값: (\w+)", out).group(1)) == 0
    (ident, page), = fake.pages.items()
    kinds = [b["type"] for b in fake.blocks[ident]]
    assert kinds == ["paragraph", "paragraph", "image"]
    assert fake.blocks[ident][0]["paragraph"]["rich_text"][0]["text"]["content"] == "drafthouse:docs/a.md"
    image = fake.blocks[ident][2]["image"]
    assert image["type"] == "file_upload" and fake.uploads[image["file_upload"]["id"]] == "a.png"
    assert image["caption"][0]["text"]["content"] == "그림"
    assert ("POST", "/file_uploads", pub.NOTION_UPLOAD_VERSION) in fake.log
    capsys.readouterr()

    fake.blocks[ident].append({"id": fake.ident(), "type": "child_page", "child_page": {"title": "사람이 만든 하위"}})
    (root / "docs/a.md").write_text(DOC.replace("본문", "바뀐 본문"), encoding="utf-8")
    run(root, fake, doc, "--to", "notion", "--dry-run")
    out = capsys.readouterr().out
    assert f"갱신 (페이지 {ident})" in out
    assert run(root, fake, doc, "--to", "notion", "--plan", re.search(r"식별값: (\w+)", out).group(1)) == 0
    kinds = [b["type"] for b in fake.blocks[ident]]
    assert kinds == ["paragraph", "child_page", "paragraph", "image"] and len(fake.pages) == 1
    assert "바뀐 본문" in json.dumps(fake.blocks[ident], ensure_ascii=False)

    page["last_edited_time"] = "사람이 고침"
    capsys.readouterr()
    assert run(root, fake, doc, "--to", "notion", "--dry-run") == 1
    assert "게시 이후 페이지가 바뀌어 덮어쓰지 않음" in capsys.readouterr().err


def test_notion_unmarked_same_title_page_stops(tmp_path, capsys):
    root, fake = project(tmp_path), FakeNotion()
    other = fake.ident()
    fake.pages[other] = {"id": other, "parent": {"type": "page_id", "page_id": fake.parent}, "last_edited_time": "t"}
    fake.blocks[fake.parent].append({"id": other, "type": "child_page", "child_page": {"title": "보고서"}})
    fake.blocks[other] = []
    assert run(root, fake, str(root / "docs/a.md"), "--to", "notion", "--dry-run") == 1
    assert "같은 제목의 표식 없는 페이지" in capsys.readouterr().err and fake.writes() == []


def publish(root, fake, to, capsys, *extra):
    doc = str(root / "docs/a.md")
    assert run(root, fake, doc, "--to", to, "--dry-run", *extra) == 0
    out = capsys.readouterr().out
    return run(root, fake, doc, "--to", to, "--plan", re.search(r"식별값: (\w+)", out).group(1), *extra), out


def test_confluence_recovers_after_failed_create_and_update(tmp_path, capsys):
    root, fake = project(tmp_path), FakeConfluence()
    fake.fail = lambda method, path: method == "POST" and "attachment" in path
    assert publish(root, fake, "confluence", capsys)[0] == 1
    assert fake.props["200"]["value"]["path"] == "docs/a.md"  # 첨부 전에 표식을 남김
    fake.fail = None
    code, out = publish(root, fake, "confluence", capsys)
    assert code == 0 and "갱신 (페이지 200" in out and len(fake.pages) == 2

    (root / "docs/a.md").write_text(DOC + "\n둘째\n", encoding="utf-8")
    fake.fail = lambda method, path: method == "PUT" and "/properties/" in path
    assert publish(root, fake, "confluence", capsys)[0] == 1
    fake.fail = None
    code, out = publish(root, fake, "confluence", capsys)  # 본문만 쓰고 끊긴 게시를 충돌로 보지 않음
    assert code == 0 and "지난 게시가 표식을 고치기 전에 끊김" in out
    assert fake.props["200"]["value"]["version"] == fake.pages["200"]["version"]["number"]


def test_project_name_separates_pages_with_the_same_path(tmp_path, capsys):
    fake = FakeConfluence()
    one = project(tmp_path / "one", conf=CONF.replace('parent = "100"', 'parent = "100"\nproject = "one"', 1))
    two = project(tmp_path / "two", conf=CONF.replace('parent = "100"', 'parent = "100"\nproject = "two"', 1))
    assert publish(one, fake, "confluence", capsys)[0] == 0
    assert fake.props["200"]["value"]["project"] == "one"
    assert run(two, fake, str(two / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    assert "같은 제목의 표식 없는 페이지" in capsys.readouterr().err


def test_sibling_symlink_outside_project_is_not_uploaded(tmp_path, capsys):
    outside = tmp_path / "outside.png"
    outside.write_text("밖", encoding="utf-8")
    root = project(tmp_path / "p", {"docs/a.md": "# 글\n\n![a](fig/a.svg)\n", "docs/fig/a.svg": "<svg/>"})
    (root / "docs/fig/a.png").symlink_to(outside)
    fake = FakeConfluence()
    assert run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 0
    assert "첨부: a.svg" in capsys.readouterr().out


def test_secret_in_text_attachment_stops(tmp_path, capsys):
    root = project(tmp_path, {"docs/a.md": "# 글\n\n![a](a.svg)\n", "docs/a.svg": "<svg>AKIAABCDEFGHIJKLMNOP</svg>"})
    fake = FakeConfluence()
    assert run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    assert "첨부 a.svg 에 비밀 형태 문자열" in capsys.readouterr().err and fake.log == []


def test_duplicate_titles_and_broken_map_stop(tmp_path, capsys):
    root = project(tmp_path, {"docs/a.md": "# 같음\n", "docs/b.md": "# 같음\n"})
    fake = FakeConfluence()
    assert run(root, fake, str(root / "docs"), "--to", "confluence", "--dry-run") == 1
    assert "제목이 같은 문서" in capsys.readouterr().err
    (root / ".drafthouse/publish-map.json").write_text("{", encoding="utf-8")
    assert run(root, fake, str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    assert "publish-map.json 을 읽을 수 없음" in capsys.readouterr().err


def test_transport_refuses_plain_http_and_redirects():
    with pytest.raises(pub.PublishError):
        pub.http_transport("GET", "http://example.com/", {}, None)
    assert pub._NoRedirect().redirect_request(None, None, 302, "", {}, "http://other.example/") is None


@pytest.mark.parametrize("base", ["https://u:p@example.atlassian.net", "https://example.atlassian.net#x", "https://example.atlassian.net?"])
def test_base_url_rejects_credentials_and_fragments(tmp_path, capsys, base):
    root = project(tmp_path, conf=f'[confluence]\nbase_url = "{base}"\nparent = "100"\n')
    assert run(root, FakeConfluence(), str(root / "docs/a.md"), "--to", "confluence", "--dry-run") == 1
    assert "base_url" in capsys.readouterr().err


def test_notion_keeps_blocks_that_hold_pages_and_survives_failure(tmp_path, capsys):
    root, fake = project(tmp_path), FakeNotion()
    assert publish(root, fake, "notion", capsys)[0] == 0
    (ident,) = fake.pages
    toggle, inner, plain = fake.ident(), fake.ident(), fake.ident()
    fake.blocks[ident] += [{"id": toggle, "type": "toggle", "has_children": True, "toggle": {}},
                           {"id": plain, "type": "toggle", "has_children": True, "toggle": {}}]
    fake.blocks[toggle] = [{"id": inner, "type": "child_page", "child_page": {"title": "안쪽"}}]
    fake.blocks[plain] = [{"id": fake.ident(), "type": "paragraph", "paragraph": {"rich_text": []}}]
    (root / ".drafthouse/publish-map.json").unlink()  # 다른 PC

    fake.fail = lambda method, path: 500 if method == "PATCH" and path.endswith("/children") else 0
    code, out = publish(root, fake, "notion", capsys)
    assert code == 1 and "하위 페이지를 담은 블록 1개는 지우지 않고 남김" in out
    ids = [b["id"] for b in fake.blocks[ident]]
    assert toggle in ids and plain not in ids
    assert fake.blocks[ident][0]["paragraph"]["rich_text"][0]["text"]["content"] == "drafthouse:docs/a.md"  # 표식은 남음

    fake.fail = None
    assert publish(root, fake, "notion", capsys)[0] == 0
    assert [b["type"] for b in fake.blocks[ident]] == ["paragraph", "toggle", "paragraph", "image"]


def test_notion_retries_rate_limit(tmp_path, capsys):
    root, fake, seen, waits = project(tmp_path), FakeNotion(), [], []
    target = pub.load_target(root, "notion")
    client = pub.Notion(target, fake)
    client.sleep = waits.append

    def limited(method, path):
        seen.append(path)
        return 429 if len(seen) == 1 else 0

    fake.fail = limited
    assert client.children(fake.parent) == [] and len(waits) == 1


@pytest.mark.parametrize(
    ("cause", "message"),
    [
        (ssl.SSLCertVerificationError("self-signed certificate"), "서버 인증서를 확인하지 못함"),
        (OSError("unreachable"), "서버에 연결하지 못했거나 시간 초과"),
    ],
)
def test_connection_failure_names_the_cause(monkeypatch, cause, message):
    class Opener:
        def open(self, *args, **kwargs):
            raise urllib.error.URLError(cause)

    monkeypatch.setattr(pub, "_OPENER", Opener())
    with pytest.raises(pub.PublishError, match=message):
        pub.http_transport("GET", "https://example.com/", {}, None)
