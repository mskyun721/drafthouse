import pytest

from domyeon.figure.mermaid import front_title, parse_flowchart


def parse(text):
    return parse_flowchart(["flowchart TD", *text.strip().splitlines()])


def edges(diagram):
    return [(e.source, e.target, e.label, e.direction, e.dashed) for e in diagram.edges]


def test_nodes_shapes_and_labels():
    diagram = parse(
        """
        start([시작]) --> input["값 (입력)"]
        input --> ok{확인?}
        ok -->|예| done((끝))
        ok -->|아니오| input
        db[(저장소)]:::store
        note@{ shape: diam, label: "판단" }
        """
    )
    nodes = {n.id: (n.label, n.shape) for n in diagram.nodes}
    assert nodes == {
        "start": ("시작", "terminal"),
        "input": ("값 (입력)", "other"),
        "ok": ("확인?", "decision"),
        "done": ("끝", "terminal"),
        "db": ("저장소", "other"),
        "note": ("판단", "decision"),
    }
    assert not diagram.unread


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("a --> b", [("a", "b", "", "forward", False)]),
        ("a-->b", [("a", "b", "", "forward", False)]),
        ("a ---> b", [("a", "b", "", "forward", False)]),
        ("a --- b", [("a", "b", "", "none", False)]),
        ("a <--> b", [("a", "b", "", "both", False)]),
        ("a -.-> b", [("a", "b", "", "forward", True)]),
        ("a ==> b", [("a", "b", "", "forward", False)]),
        ("a -->|호출 HTTP| b", [("a", "b", "호출 HTTP", "forward", False)]),
        ("a -- 호출 HTTP --> b", [("a", "b", "호출 HTTP", "forward", False)]),
        ("a -. 발행 .-> b", [("a", "b", "발행", "forward", True)]),
        ("a == 읽기 ==> b", [("a", "b", "읽기", "forward", False)]),
        ("a --x b", [("a", "b", "", "none", False)]),
        ("a ~~~ b", []),
        ("a e1@--> b", [("a", "b", "", "forward", False)]),
        (
            "a --> b -->|x| c",
            [("a", "b", "", "forward", False), ("b", "c", "x", "forward", False)],
        ),
        (
            "a & b --> c",
            [("a", "c", "", "forward", False), ("b", "c", "", "forward", False)],
        ),
        ("a[한 - 둘] --> b; b --> c", [
            ("a", "b", "", "forward", False),
            ("b", "c", "", "forward", False),
        ]),
    ],
)  # fmt: skip
def test_edges(line, expected):
    assert edges(parse(line)) == expected


def test_subgraphs_and_membership():
    diagram = parse(
        """
        user[사용자] --> api
        subgraph system [시스템]
          api[API] --> db[(DB)]
          subgraph inner
            worker
          end
        end
        subgraph "외부 서비스"
          mail
        end
        api --> system
        classDef store fill:#fff
        style api fill:#eee
        direction LR
        """
    )
    assert [(g.id, g.label, g.parent) for g in diagram.groups] == [
        ("system", "시스템", None),
        ("inner", "inner", "system"),
        ("외부 서비스", "외부 서비스", None),
    ]
    assert {n.id: n.group for n in diagram.nodes} == {
        "user": None,
        "api": "system",
        "db": "system",
        "worker": "inner",
        "mail": "외부 서비스",
    }
    assert not diagram.unread


def test_legend_is_not_counted():
    diagram = parse(
        """
        a --> b
        subgraph legend [범례]
          l1[단계] ~~~ l2{판단}
          l1 -->|동기| l2
        end
        """
    )
    assert diagram.has_legend
    assert diagram.node_ids() == {"a", "b"}
    assert edges(diagram) == [("a", "b", "", "forward", False)]
    assert not diagram.groups


def test_unreadable_statement_is_reported():
    diagram = parse("a --> b\n%%% 이상한 줄\nb --> c")
    assert diagram.unread == ("%%% 이상한 줄",)
    assert diagram.node_ids() == {"a", "b", "c"}


def test_front_title():
    assert front_title('---\ntitle: "로그인 흐름"\n---\nflowchart TD\n') == "로그인 흐름"
    assert front_title("flowchart TD\n  title: x\n") == ""
