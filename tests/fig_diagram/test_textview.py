from pathlib import Path

from domyeon.cli import main
from domyeon.figure.mermaid import parse_flowchart
from domyeon.figure.model import Diagram, Edge, Group, Node
from domyeon.figure.textview import text_view

ROOT = Path(__file__).resolve().parents[2]


def reread(view):
    return parse_flowchart(view.text.splitlines())


def test_shapes_groups_and_arrows():
    diagram = Diagram(
        nodes=(
            Node("start", "시작", "terminal"),
            Node("ask", "맞는가", "decision", "inner"),
            Node("db", "", "other", "outer"),
        ),
        edges=(
            Edge("start", "ask", "예"),
            Edge("ask", "db", dashed=True),
            Edge("db", "start", "양쪽", "both"),
            Edge("db", "ask", "", "none"),
        ),
        groups=(Group("outer", "바깥"), Group("inner", "안", "outer")),
        title="흐름",
        form="drawio",
    )
    view = text_view(diagram)
    assert view.notes == ()
    assert view.text.splitlines() == [
        "---",
        "title: 흐름",
        "---",
        "flowchart TD",
        '  start(["시작"])',
        '  subgraph outer["바깥"]',
        '    db["db"]',
        '    subgraph inner["안"]',
        '      ask{"맞는가"}',
        "    end",
        "  end",
        '  start -->|"예"| ask',
        "  ask -.-> db",
        '  db <-->|"양쪽"| start',
        "  db --- ask",
    ]


def test_ids_that_mermaid_cannot_use_are_replaced_and_reported():
    diagram = Diagram(
        nodes=(Node("end", "끝"), Node("a b", "가"), Node("id1", "나"), Node("2", "다")),
        edges=(Edge("end", "a b"),),
        form="drawio",
    )
    view = text_view(diagram)
    assert view.notes == (
        "식별자를 바꿔 표시: end → id2",
        "식별자를 바꿔 표시: a b → id3",
        "식별자를 바꿔 표시: 2 → id4",
    )
    assert reread(view).node_ids() == {"id1", "id2", "id3", "id4"}


def test_label_characters_that_would_break_the_text():
    diagram = Diagram(
        nodes=(Node("a", 'x] "y" --> z; end'), Node("b", "|{(")),
        edges=(Edge("a", "b", 'a|b "c"'),),
        form="drawio",
    )
    again = reread(text_view(diagram))
    assert again.node_ids() == {"a", "b"}
    assert [(e.source, e.target, e.label) for e in again.edges] == [("a", "b", "a/b 'c'")]


def test_lines_without_an_element_are_left_out_and_counted():
    diagram = Diagram(
        nodes=(Node("a", "가"),),
        edges=(Edge("a", "note"),),
        has_legend=True,
        form="drawio",
        dangling=("e1",),
    )
    view = text_view(diagram)
    assert "note" not in view.text
    assert view.notes == ("요소에 연결되지 않아 뺀 선 2개", "범례는 표시하지 않음")


def test_secret_shaped_text_is_masked():
    secret = "ghp_" + "a" * 36
    view = text_view(Diagram(nodes=(Node("a", secret),), form="drawio"))
    assert secret not in view.text


def test_command(tmp_path, capsys):
    folder = ROOT / "examples" / "sample-network"
    assert main(["text", str(folder)]) == 0
    out = capsys.readouterr().out
    copy = tmp_path / "copy.mmd"
    copy.write_text(out, encoding="utf-8")
    assert main(["diff", str(folder / "sample-network.drawio"), str(copy)]) == 0
    assert capsys.readouterr().out.splitlines()[:2] == ["차이 1건", "- 범례 삭제"]


def test_command_refuses_mermaid(capsys):
    assert main(["text", str(ROOT / "examples" / "check-flow")]) == 1
    assert "이미 글자로 된 원본" in capsys.readouterr().err
