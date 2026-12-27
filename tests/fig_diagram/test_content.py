import json

import pytest
from test_render import NONE, FakeRun

from domyeon.cli import main
from domyeon.figure.check import check_bundle
from domyeon.figure.render import render_source

FLOW = """---
title: 주문 확인
---
flowchart TD
  start([시작]) --> input[입력]
  input --> ok{확인}
  ok -->|통과| done([끝])
  ok -->|실패| input
"""
SYSTEM = """---
title: 주문 시스템
---
flowchart LR
  user[사용자] -->|요청 HTTPS| api
  subgraph system [주문 시스템]
    api[API] -->|조회 SQL| db[(DB)]
  end
  subgraph legend [범례]
    l1[실행 단위]
  end
"""


def make(tmp_path, text, kind, name="a.mmd", **values):
    source = tmp_path / name
    source.write_text(text)
    render_source(source, NONE, FakeRun())
    path = tmp_path / "figure.json"
    data = json.loads(path.read_text())
    data.update(kind=kind, title="제목", alt="설명", evidence=["docs/a.md"])
    data.update(values)
    path.write_text(json.dumps(data, ensure_ascii=False))
    return tmp_path


def elements(*ids):
    return [{"id": i, "name": i} for i in ids]


def content(folder, level="error"):
    return [f.message for f in check_bundle(folder) if f.name == "내용" and f.level == level]


def test_flowchart_passes(tmp_path):
    folder = make(tmp_path, FLOW, "flowchart", elements=elements("start", "input", "ok", "done"))
    assert content(folder) == []
    assert content(folder, "warn") == []
    assert content(folder, "ok") == ["요소 4개 (상한 15개), 관계 4개"]
    assert main(["check", str(folder)]) == 0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("ok -->|실패| input", ""), "판단 ok: 분기가 2개 미만"),
        (("-->|통과|", "-->"), "판단 ok: 조건 표기 없는 분기"),
        (("start([시작])", "start[시작]"), "시작 없음"),
        (("done([끝])", "done[끝]"), "끝 없음"),
        (("  ok -->|실패| input", "  ok -->|실패| input\n  lost[미연결] --> input"),
         "시작에서 닿지 않는 요소: lost"),
        (("  ok -->|실패| input", "  ok -->|실패| input\n  input --> stuck[막힘]"),
         "끝에 닿지 않는 요소: stuck"),
        (("start([시작]) --> input", "start([시작]) --- input"), "단방향이 아닌 선: start — input"),
    ],
)  # fmt: skip
def test_flowchart_rules(tmp_path, change, message):
    listed = elements("start", "input", "ok", "done", "lost", "stuck")
    folder = make(tmp_path, FLOW.replace(*change), "flowchart", elements=listed)
    assert any(message in m for m in content(folder))
    assert main(["check", str(folder)]) == 1


def test_identifiers_and_limit(tmp_path):
    folder = make(tmp_path, FLOW, "flowchart")
    assert "elements 없음: 원본의 요소를 식별자와 이름으로 기록" in content(folder)
    listed = [{"id": "start"}, {"id": "input", "name": "입력"}, {"id": "ghost", "name": "x"}]
    folder = make(tmp_path, FLOW, "flowchart", elements=listed)
    assert "원본에 없는 요소: ghost" in content(folder)
    assert "elements 에 없는 원본 요소: ok, done" in content(folder)
    assert "이름 없는 요소: start" in content(folder, "warn")
    (tmp_path / "domyeon.toml").write_text("[figures]\nmax_elements = 3\n")
    assert "요소 4개: 상한 3개 초과, 개요와 상세로 분할" in content(folder)


def test_missing_title_and_evidence_warn(tmp_path):
    text = FLOW.split("---\n", 2)[2]
    listed = elements("start", "input", "ok", "done")
    folder = make(tmp_path, text, "flowchart", elements=listed, evidence=[])
    assert content(folder, "warn") == ["그림 안에 제목 없음", "근거 경로(evidence) 없음"]
    assert main(["check", str(folder)]) == 0


def test_system_architecture(tmp_path):
    listed = elements("user", "api", "db", "system")
    folder = make(tmp_path, SYSTEM, "system-architecture", elements=listed, level="container")
    assert content(folder) == []
    assert content(folder, "warn") == []

    folder = make(tmp_path, SYSTEM, "system-architecture", elements=listed, level="")
    assert any("level 없음" in m for m in content(folder))
    folder = make(tmp_path, SYSTEM, "system-architecture", elements=listed, level="top")
    assert any("level 을 알 수 없음: top" in m for m in content(folder))

    plain = SYSTEM.replace("-->|조회 SQL|", "-->")
    folder = make(tmp_path, plain, "system-architecture", elements=listed, level="container")
    assert "프로토콜·수단 표기 없는 화살표: api → db" in content(folder)

    flat = "flowchart LR\n  user -->|요청 HTTPS| api\n"
    listed = elements("user", "api")
    folder = make(tmp_path, flat, "system-architecture", elements=listed, level="container")
    assert "시스템 경계 없음: 경계를 묶음으로 표시" in content(folder)
    assert "그림 안에 범례 없음" in content(folder, "warn")
    folder = make(tmp_path, flat, "system-architecture", elements=listed, level="context")
    assert content(folder) == []


def test_software_architecture(tmp_path):
    text = "flowchart TD\n  cli --> core\n  core -->|읽기| store\n  store -->|알림| core\n"
    listed = elements("cli", "core", "store")
    folder = make(tmp_path, text, "software-architecture", elements=listed, level="component")
    assert content(folder) == []
    warnings = content(folder, "warn")
    assert "표기 없는 화살표: cli → core" in warnings
    assert "서로 의존: core ↔ store" in warnings
    both = text.replace("cli --> core", "cli <--> core")
    folder = make(tmp_path, both, "software-architecture", elements=listed, level="component")
    assert "단방향이 아닌 선: cli — core" in content(folder)


def test_other_declarations_are_skipped(tmp_path):
    folder = make(tmp_path, "sequenceDiagram\n  A->>B: hi\n", "flowchart")
    assert content(folder, "warn") == [
        "내용 검사 안 함: mermaid sequenceDiagram 선언은 대상이 아님 (flowchart, erDiagram 지원)"
    ]
    assert main(["check", str(folder)]) == 0


def test_drawio_source(tmp_path):
    model = (
        '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
        '<mxCell id="title" value="흐름" style="text;" vertex="1" parent="1"/>'
        '<mxCell id="start" value="시작" style="ellipse;" vertex="1" parent="1"/>'
        '<mxCell id="done" value="끝" style="ellipse;" vertex="1" parent="1"/>'
        '<mxCell id="e1" edge="1" parent="1" source="start" target="done"/>'
        '<mxCell id="e2" edge="1" parent="1" source="start"/>'
        "</root></mxGraphModel>"
    )
    listed = elements("start", "done")
    folder = make(tmp_path, model, "flowchart", name="a.drawio", elements=listed)
    assert content(folder) == ["양 끝이 연결되지 않은 선: e2"]
    (tmp_path / "a.drawio").write_text(
        model.replace('source="start"/>', 'source="start" target="done"/>')
    )
    assert content(folder) == []
