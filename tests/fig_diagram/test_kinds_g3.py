import pytest
from test_content import content, elements, make

from domyeon.cli import main
from domyeon.figure.mermaid import parse_er

LANES = """---
title: 휴가 신청
---
flowchart TD
  subgraph staff [신청자]
    start([시작]) --> write[신청서 작성]
    fixed[신청서 수정]
  end
  subgraph lead [승인자]
    review{승인하는가}
    done([끝])
  end
  write -->|신청서 제출| review
  review -->|승인| done
  review -->|반려| fixed
  fixed -->|신청서 재제출| review
"""
LANE_IDS = ("staff", "lead", "start", "write", "fixed", "review", "done")

ER = """---
title: 주문 데이터
---
erDiagram
  customer ||--o{ orders : places
  orders ||--|{ order_item : contains
  customer {
    bigint id PK
    varchar name
  }
  orders {
    bigint id PK
    bigint customer_id FK
    timestamp ordered_at "주문 시각"
  }
  order_item {
    bigint id PK
    bigint order_id FK, UK
  }
"""

NET = """---
title: 서비스 망
---
flowchart LR
  user[외부 사용자] -->|HTTPS 443| proxy
  subgraph edge [공개 구간]
    proxy[프록시]
  end
  subgraph internal [내부 구간]
    app[앱 서버] -->|TCP 5432| db[(DB)]
  end
  proxy -->|HTTP 8080| app
  subgraph legend [범례]
    legend_node[노드]
  end
"""


def test_swimlane_passes(tmp_path):
    folder = make(tmp_path, LANES, "swimlane", elements=elements(*LANE_IDS))
    assert content(folder) == []
    assert content(folder, "warn") == []
    assert main(["check", str(folder)]) == 0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("write -->|신청서 제출| review", "write --> review"),
         "전달물 표기 없는 레인 간 화살표: write → review"),
        (("  write -->|신청서 제출| review", "  note[메모] --> write\n  write -->|제출| review"),
         "레인에 속하지 않은 요소: note"),
        (("review -->|반려| fixed", "review --> fixed"), "판단 review: 조건 표기 없는 분기"),
        (("    done([끝])", "    done[끝]"), "끝 없음"),
    ],
)  # fmt: skip
def test_swimlane_rules(tmp_path, change, message):
    listed = elements(*LANE_IDS, "note")
    folder = make(tmp_path, LANES.replace(*change), "swimlane", elements=listed)
    assert any(message in m for m in content(folder))
    assert main(["check", str(folder)]) == 1


def test_swimlane_lane_counts(tmp_path):
    flat = "flowchart TD\n  subgraph one [하나]\n    a([시작]) --> b([끝])\n  end\n"
    folder = make(tmp_path, flat, "swimlane", elements=elements("a", "b"))
    assert "레인 1개: 담당 주체별 묶음이 2개 이상 필요" in content(folder)
    (tmp_path / "domyeon.toml").write_text("[figures]\nmax_lanes = 1\n")
    folder = make(tmp_path, LANES, "swimlane", elements=elements(*LANE_IDS))
    assert "레인 2개: 상한 1개 초과, 업무 단위로 분할" in content(folder)


def test_nested_group_counts_as_outer_lane(tmp_path):
    nested = LANES.replace(
        "    fixed[신청서 수정]", "    subgraph redo [재작업]\n      fixed[신청서 수정]\n    end"
    )
    folder = make(tmp_path, nested, "swimlane", elements=elements(*LANE_IDS))
    assert content(folder) == []


def test_parse_er():
    diagram = parse_er(ER.split("---\n", 2)[2].splitlines(), "주문 데이터")
    assert diagram.form == "er" and diagram.title == "주문 데이터" and not diagram.unread
    assert [n.id for n in diagram.nodes] == ["customer", "orders", "order_item"]
    orders = diagram.nodes[1]
    assert [(c.type, c.name, c.keys) for c in orders.columns] == [
        ("bigint", "id", ("PK",)),
        ("bigint", "customer_id", ("FK",)),
        ("timestamp", "ordered_at", ()),
    ]
    assert diagram.nodes[2].columns[1].keys == ("FK", "UK")
    assert [(e.source, e.target, e.label, e.counts, e.dashed) for e in diagram.edges] == [
        ("customer", "orders", "places", ("one", "many"), False),
        ("orders", "order_item", "contains", ("one", "many"), False),
    ]


def test_parse_er_variants():
    lines = [
        "erDiagram",
        '  a["계정"]',
        "  a }o..o{ b : shares",
        "  c",
        "  ??? 이상한 줄",
    ]
    diagram = parse_er(lines)
    assert [(n.id, n.label) for n in diagram.nodes] == [("a", "계정"), ("b", "b"), ("c", "c")]
    assert diagram.edges[0].counts == ("many", "many") and diagram.edges[0].dashed
    assert diagram.unread == ("??? 이상한 줄",)


def test_erd_passes(tmp_path):
    listed = elements("customer", "orders", "order_item")
    folder = make(tmp_path, ER, "erd", elements=listed)
    assert content(folder) == []
    assert content(folder, "warn") == []
    assert content(folder, "ok") == ["요소 3개 (상한 15개), 관계 2개"]
    assert main(["check", str(folder)]) == 0


def test_erd_rules(tmp_path):
    listed = elements("customer", "orders", "order_item", "audit")
    broken = (
        ER.replace("    bigint id PK\n    varchar name\n", "    bigint id\n    varchar name\n")
        .replace("    bigint customer_id FK\n", "    bigint customer_id\n")
        .replace(" : contains", "")
        + "  audit\n"
    )
    folder = make(tmp_path, broken, "erd", elements=listed)
    assert content(folder) == ["기본 키(PK) 표시 없는 엔티티: customer"]
    assert content(folder, "warn") == [
        "열이 없는 엔티티: audit",
        "이름 없는 관계: orders — order_item",
        "외래 키(FK) 표시 없는 '다' 쪽 엔티티: orders",
        "관계가 없는 엔티티: audit",
    ]


def test_wrong_declaration_for_kind(tmp_path):
    folder = make(tmp_path, "flowchart TD\n  a --> b\n", "erd", elements=elements("a", "b"))
    assert content(folder) == ["erd 는 flowchart 선언으로 그릴 수 없음: erDiagram 선언 사용"]
    listed = elements("customer", "orders", "order_item")
    folder = make(tmp_path, ER, "flowchart", elements=listed)
    assert any("flowchart 는 erDiagram 선언으로 그릴 수 없음" in m for m in content(folder))


def test_network_architecture(tmp_path):
    listed = elements("user", "proxy", "app", "db", "edge", "internal")
    folder = make(tmp_path, NET, "network-architecture", elements=listed, level="deployment")
    assert content(folder) == []
    assert content(folder, "warn") == ["구간 밖의 요소: user (외부 주체가 맞는지 확인)"]
    assert main(["check", str(folder)]) == 0

    plain = NET.replace("-->|TCP 5432|", "-->")
    folder = make(tmp_path, plain, "network-architecture", elements=listed, level="deployment")
    assert "포트·프로토콜 표기 없는 화살표: app → db" in content(folder)

    flat = "flowchart LR\n  user -->|HTTPS 443| proxy\n"
    listed = elements("user", "proxy")
    folder = make(tmp_path, flat, "network-architecture", elements=listed, level="")
    found = content(folder)
    assert "구간 경계 없음: 망·서브넷을 묶음으로 표시" in found
    assert any("level 없음" in m for m in found)
