import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "doc-publish" / "scripts"))

import mdblocks as mb  # noqa: E402

DOC = """---
title: t
---
# 제목

문단 **굵게** `a_b` [링크](https://example.com) [상대](other.md)

- 하나
- 둘

1. 첫째

- [x] 끝
- [ ] 남음

| ID | 설명 |
|---|---|
| a | `x\\|y` |

> 인용

```py
print("]]>")
```

![그림 설명](fig/a.png)
"""


def test_parse_kinds():
    kinds = [b["type"] for b in mb.parse(DOC)]
    assert kinds == ["heading", "para", "list", "list", "list", "table", "quote", "code", "para"]


def test_storage_render():
    out = mb.render_storage(mb.parse(DOC), lambda alt, target: mb.storage_image(Path(target).name, alt))
    assert "<h1>제목</h1>" in out
    assert "<strong>굵게</strong>" in out and "<code>a_b</code>" in out
    assert '<a href="https://example.com">링크</a>' in out
    assert "<ac:task-status>complete</ac:task-status>" in out
    assert "<td><code>x|y</code></td>" in out
    assert "]]]]><![CDATA[>" in out
    assert '<ac:image ac:alt="그림 설명"><ri:attachment ri:filename="a.png" /></ac:image>' in out


def test_storage_escapes_and_blocks_unsafe_links():
    out = mb.inline_storage('<script> & [x](javascript:alert(1)) `<b>`')
    assert "&lt;script&gt; &amp; x" in out and "javascript" not in out.replace("x", "", 0).split("<code>")[0]
    assert "<code>&lt;b&gt;</code>" in out


def test_image_without_resolver_keeps_alt_text():
    assert mb.inline_storage("앞 ![대체](a.png) 뒤") == "앞 대체 뒤"


def test_images_lists_references_outside_code():
    assert mb.images(DOC + "\n`![x](no.png)`\n") == [("그림 설명", "fig/a.png")]


def test_notion_render():
    blocks = mb.render_notion(mb.parse(DOC), lambda alt, target: mb.notion_block("image", marker=target))
    kinds = [b["type"] for b in blocks]
    assert kinds == ["heading_1", "paragraph", "bulleted_list_item", "bulleted_list_item", "numbered_list_item",
                     "to_do", "to_do", "table", "quote", "code", "image"]  # fmt: skip
    para = blocks[1]["paragraph"]["rich_text"]
    assert {"type": "text", "text": {"content": "링크", "link": {"url": "https://example.com"}}} in para
    assert {"type": "text", "text": {"content": "상대"}} in para
    assert blocks[9]["code"]["language"] == "python"
    assert blocks[7]["table"]["table_width"] == 2


def test_notion_limits():
    items = mb.text_items("가" * 4500)
    assert [len(i["text"]["content"]) for i in items] == [2000, 2000, 500]
    table = mb.render_notion(mb.parse("| a |\n|---|\n" + "| x |\n" * 150))[0]
    now, later = mb.split_block(table)
    assert len(now["table"]["children"]) == 100 and len(later) == 51


def test_storage_to_markdown_round_trip_shape():
    storage = mb.render_storage(mb.parse(DOC), lambda alt, target: mb.storage_image(Path(target).name, alt))
    md = mb.storage_to_markdown(storage)
    assert "# 제목" in md and "**굵게**" in md and "[링크](https://example.com)" in md
    assert "- 하나" in md and "1. 첫째" in md and "- [x] 끝" in md
    assert "| ID | 설명 |" in md and "|---|---|" in md
    assert "```py\nprint(" in md and "![](a.png)" in md


def storage(md):
    return mb.render_storage(mb.parse(md))


def test_nested_and_continued_lists():
    out = storage("1. a\n   - sub\n   - sub2\n2. b\n   이어지는 줄\n")
    assert out == "<ol><li>a<ul><li>sub</li><li>sub2</li></ul></li><li>b 이어지는 줄</li></ol>"
    blocks = mb.render_notion(mb.parse("- a\n  - b\n    - c\n- d\n"))
    assert [b["type"] for b in blocks] == ["bulleted_list_item", "bulleted_list_item"]
    child = blocks[0]["bulleted_list_item"]["children"][0]
    assert child["bulleted_list_item"]["children"][0]["bulleted_list_item"]["rich_text"][0]["text"]["content"] == "c"
    now, later = mb.split_block(blocks[0])
    assert "children" not in now["bulleted_list_item"] and len(later) == 1


def test_mixed_task_list_keeps_marks():
    assert storage("- a\n  - [x] 끝\n  - 보통\n") == "<ul><li>a<ul><li>[x] 끝</li><li>보통</li></ul></li></ul>"
    assert storage("- [ ] 할 일\n- 보통\n").count("<ac:task>") == 1


def test_fence_with_info_string_closes():
    kinds = [b["type"] for b in mb.parse('```bash title="x"\necho\n```\n\n# 다음\n\n글\n')]
    assert kinds == ["code", "heading", "para"]


def test_crlf_frontmatter_is_stripped():
    assert storage("---\r\ntitle: T\r\n---\r\n# T\r\n\r\n글\r\n") == "<h1>T</h1>\n<p>글</p>"


def test_link_addresses_are_not_emphasised():
    out = mb.inline_storage("[__init__](https://example.com/pkg/__init__.py) [w](https://x.io/Foo_(bar)) [t](https://x.io/a \"제목\")")
    assert '<a href="https://example.com/pkg/__init__.py"><strong>init</strong></a>' in out
    assert '<a href="https://x.io/Foo_(bar)">w</a>' in out and '<a href="https://x.io/a">t</a>' in out
    rich = mb.rich_text("[w](https://x.io/Foo_(bar))")
    assert rich[0]["text"] == {"content": "w", "link": {"url": "https://x.io/Foo_(bar)"}}


def test_image_name_with_parentheses_and_stray_asterisks():
    assert mb.images("![b](x_(1).png)\n") == [("b", "x_(1).png")]
    assert mb.inline_storage("docs/* 와 src/*") == "docs/* 와 src/*"


def test_nul_and_code_pipe_in_table():
    assert mb.inline_storage("a \x000\x00 b") == "a 0 b"
    table = mb.parse("| a | b |\n|---|---|\n| `p|q` | r |\n")[0]
    assert table["rows"] == [["`p|q`", "r"]]
