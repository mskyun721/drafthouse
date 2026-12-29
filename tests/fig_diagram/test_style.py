import json
import subprocess
from itertools import pairwise
from pathlib import Path

import pytest

from domyeon.figure.drawio import cells_of, first_model, parse_drawio, parse_xml, style_parts
from domyeon.figure.render import render_source
from domyeon.figure.route import Link, Scene, route_links
from domyeon.figure.style import MMDC_CONFIG, apply_style, has_own_look, styles_source

ONLY_DRAWIO = lambda exe: "/bin/drawio" if exe == "drawio" else None  # noqa: E731


def vertex(number, name, label, look, box, parent="1"):
    x, y, w, h = box
    return (
        f'<UserObject label="{label}" mermaidId="n:{name}" id="{number}">'
        f'<mxCell parent="{parent}" style="{look}" vertex="1">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
        "</mxCell></UserObject>"
    )


def edge(number, source, target, label="", look="curved=1;startArrow=none;endArrow=block;"):
    return (
        f'<UserObject label="{label}" mermaidId="e:{number}" id="{number}">'
        f'<mxCell parent="1" style="{look}exitX=0.5;exitY=1;" edge="1" '
        f'source="{source}" target="{target}">'
        '<mxGeometry relative="1" as="geometry"/></mxCell></UserObject>'
    )


def sheet(*cells):
    return (
        '<mxfile><diagram id="d" name="p"><mxGraphModel><root><mxCell id="0"/>'
        f'<mxCell id="1" parent="0"/>{"".join(cells)}</root></mxGraphModel></diagram></mxfile>'
    )


STEP = "html=1;whiteSpace=wrap;fillColor=#ECECFF;"
ROUND = "html=1;rounded=1;arcSize=50;"
DIAMOND = "rhombus;html=1;"
STORE = "html=1;shape=cylinder3;size=10;"

FLOW = sheet(
    vertex(2, "start", "시작", ROUND, (60, 60, 80, 40)),
    vertex(3, "ask", "맞는가", DIAMOND, (40, 160, 120, 120)),
    vertex(4, "work", "처리", STEP, (45, 360, 110, 54)),
    vertex(5, "done", "완료", ROUND, (60, 480, 80, 40)),
    vertex(6, "legend", "범례", STEP, (300, 60, 200, 200)),
    vertex(7, "legend_step", "단계", STEP, (30, 40, 90, 54), parent="6"),
    vertex(8, "legend_store", "저장소", STORE, (30, 120, 90, 60), parent="6"),
    edge(9, 2, 3),
    edge(10, 3, 4, "맞음"),
    edge(11, 3, 5, "틀림", "curved=1;dashed=1;startArrow=none;endArrow=block;"),
    edge(12, 4, 5),
    '<mxCell id="13" parent="1" style="text;html=1;" value="확인 흐름" vertex="1">'
    '<mxGeometry x="60" y="10" width="300" height="30" as="geometry"/></mxCell>',
)


def cells(text):
    return {c["id"]: c for c in cells_of(first_model(text))}


def absolute(found, name):
    at = found[name]["at"]
    x, y, parent = at.x, at.y, found[name]["parent"]
    while parent in found and found[parent]["at"]:
        x, y = x + found[parent]["at"].x, y + found[parent]["at"].y
        parent = found[parent]["parent"]
    return x, y, at.width, at.height


def bends(text):
    """선마다 꺾이는 점."""
    root = parse_xml(text).find(".//root")
    return {
        item.get("id"): [(float(p.get("x")), float(p.get("y"))) for p in item.iter("mxPoint")]
        for item in root
        if item.find("mxCell") is not None and item.find("mxCell").get("edge")
    }


def crosses(a, b, box):
    x, y, w, h = box
    return (
        max(a[0], b[0]) > x
        and min(a[0], b[0]) < x + w
        and max(a[1], b[1]) > y
        and min(a[1], b[1]) < y + h
    )


def test_style_keeps_content():
    before, after = parse_drawio(FLOW), parse_drawio(apply_style(FLOW))
    assert before.node_ids() == after.node_ids()
    assert {n.id: (n.label, n.shape, n.group) for n in before.nodes} == {
        n.id: (n.label, n.shape, n.group) for n in after.nodes
    }
    assert sorted(map(repr, before.edges)) == sorted(map(repr, after.edges))


def test_style_is_repeatable():
    assert apply_style(FLOW) == apply_style(FLOW)


def test_kinds_differ_by_shape_not_only_by_color():
    found = cells(apply_style(FLOW))
    assert "rhombus" in found["3"]["flags"]
    assert found["2"]["values"]["arcSize"] == "50"
    assert found["8"]["values"]["shape"] == "cylinder3"
    fills = {found[i]["values"]["fillColor"] for i in ("2", "3", "4", "8")}
    assert len(fills) == 4


def test_line_goes_around_the_box_between():
    """판단에서 완료로 바로 가는 선이 사이의 처리 도형을 지나지 않는다."""
    text = apply_style(FLOW)
    found = cells(text)
    points = bends(text)["11"]
    assert len(points) >= 2
    assert not any(crosses(a, b, absolute(found, "4")) for a, b in pairwise(points))


def test_legend_moves_below_and_title_above():
    found = cells(apply_style(FLOW))
    lowest = max(sum(absolute(found, i)[1::2]) for i in ("2", "3", "4", "5"))
    assert absolute(found, "6")[1] > lowest
    assert absolute(found, "13")[1] < absolute(found, "2")[1]
    legend = absolute(found, "6")
    for sample in ("7", "8"):
        x, y, w, h = absolute(found, sample)
        assert legend[0] < x and x + w < legend[0] + legend[2]
        assert legend[1] < y and y + h < legend[1] + legend[3]


def test_boxes_do_not_overlap_after_growing():
    row = [
        vertex(i, f"n{i}", "이름이 조금 긴 요소", STEP, (i * 60, 0, 50, 40)) for i in range(2, 7)
    ]
    found = cells(apply_style(sheet(*row, edge(20, 2, 3))))
    spans = sorted((absolute(found, str(i))[0], absolute(found, str(i))[2]) for i in range(2, 7))
    assert all(x + w <= next_x for (x, w), (next_x, _) in pairwise(spans))


def test_aligned_boxes_are_joined_by_a_straight_line():
    text = sheet(
        vertex(2, "a", "질문과 종류와 요소 정하기", STEP, (10.5, 0, 181, 40)),
        vertex(3, "b", "작성", STEP, (50.5, 120, 101, 40)),
        edge(4, 2, 3),
    )
    assert bends(apply_style(text))["4"] == []


def test_nested_groups_hold_their_children():
    text = sheet(
        vertex(2, "out", "바깥", STEP, (0, 0, 400, 300)),
        vertex(3, "in", "안쪽 묶음", STEP, (30, 40, 300, 200), parent="2"),
        vertex(4, "a", "첫째", STEP, (30, 40, 100, 50), parent="3"),
        vertex(5, "b", "둘째", STEP, (30, 140, 100, 50), parent="3"),
        vertex(6, "c", "밖", STEP, (500, 100, 100, 50)),
        edge(7, 4, 5),
        edge(8, 6, 2),
    )
    found = cells(apply_style(text))
    for child, parent in (("4", "3"), ("5", "3"), ("3", "2")):
        x, y, w, h = absolute(found, child)
        px, py, pw, ph = absolute(found, parent)
        assert px < x and py < y and x + w < px + pw and y + h < py + ph


def test_meaningful_line_looks_survive():
    found = cells(apply_style(FLOW))
    assert found["11"]["values"]["dashed"] == "1"
    assert "dashed" not in found["10"]["values"]
    relation = "curved=1;startArrow=ERmandOne;endArrow=ERzeroToMany;"
    table = "shape=table;startSize=40;html=1;"
    text = sheet(
        vertex(2, "customer", "customer", table, (0, 0, 181, 81)),
        '<mxCell id="3" parent="2" style="shape=tableRow;fillColor=#F1F1FF;" vertex="1">'
        '<mxGeometry y="40" width="180" height="40" as="geometry"/></mxCell>',
        '<mxCell id="4" parent="3" value="id" style="shape=partialRectangle;fontSize=16;" '
        'vertex="1"><mxGeometry width="180" height="40" as="geometry"/></mxCell>',
        vertex(5, "orders", "orders", table, (0, 200, 180, 40)),
        edge(6, 2, 5, "places", relation),
    )
    found = cells(apply_style(text))
    assert found["6"]["values"]["startArrow"] == "ERmandOne"
    assert found["6"]["values"]["endArrow"] == "ERzeroToMany"
    assert found["2"]["values"]["shape"] == "table"
    assert found["3"]["values"]["shape"] == "tableRow"
    assert absolute(found, "2")[2:] == (181, 81)
    assert found["4"]["values"]["fontSize"] == "14"


def test_other_shapes_keep_their_form():
    hexagon = "html=1;shape=hexagon;perimeter=hexagonPerimeter2;fillColor=#ECECFF;"
    text = sheet(
        vertex(2, "a", "육각", hexagon, (0, 0, 62, 39)),
        vertex(3, "b", "네모", STEP, (0, 120, 80, 40)),
        edge(4, 2, 3),
    )
    _, values = style_parts(parse_xml(apply_style(text)).find(".//*[@id='2']/").get("style"))
    assert values["shape"] == "hexagon" and values["fillColor"] == "#FFFFFF"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<x",
        "out:/bin/drawio",
        "<mxfile/>",
        sheet(),
        sheet(edge(2, 8, 9)),
        sheet(vertex(2, "a", "가", STEP, (0, 0, 80, 40)), edge(3, 2, 99)),
    ],
)
def test_unreadable_model_is_left_alone(text):
    assert apply_style(text) is None


def test_source_with_its_own_look_is_left_alone():
    plain = "---\ntitle: 흐름\n---\nflowchart TD\n  a[class 이름] --> b\n"
    assert styles_source(plain)
    assert styles_source("erDiagram\n  a ||--o{ b : has\n")
    assert not styles_source("sequenceDiagram\n  a->>b: 호출\n")
    for line in (
        "classDef hot fill:#f00",
        "style a fill:#f00",
        "linkStyle 0 stroke:#f00",
        "a:::hot --> c",
    ):
        assert has_own_look(plain + f"  {line}\n")
    assert has_own_look("%%{init: {'theme': 'dark'}}%%\n" + "flowchart TD\n  a --> b\n")
    assert has_own_look("---\nconfig:\n  theme: dark\n---\nflowchart TD\n  a --> b\n")


def test_route_is_straight_when_nothing_is_in_the_way():
    scene = Scene({"a": (0, 0, 100, 40), "b": (0, 120, 100, 40)})
    route = route_links(scene, {"x": Link("a", "b", (30, 18))})["x"]
    assert route.points == ((50, 40), (50, 120))
    assert route.label_at == 0.5


GATE = Scene(
    {
        "dev": (554, 43, 178, 44),
        "work": (686, 133, 170, 44),
        "verify": (423, 133, 186, 44),
        "gate": (556, 223, 174, 44),
        "push": (455, 313, 176, 44),
        "ci": (684, 313, 120, 44),
    }
)
GATE_LINKS = {
    "dev-work": Link("dev", "work", (63, 18)),
    "dev-verify": Link("dev", "verify", (109, 18)),
    "verify-gate": Link("verify", "gate", (32, 18)),
    "work-gate": Link("work", "gate", (117, 18)),
    "gate-push": Link("gate", "push", (95, 18)),
    "gate-ci": Link("gate", "ci", (21, 18)),
}


def test_route_avoids_tiny_steps():
    for route in route_links(GATE, GATE_LINKS).values():
        steps = [abs(p[0] - q[0]) + abs(p[1] - q[1]) for p, q in pairwise(route.points)]
        assert min(steps) >= 12


def test_corners_of_unrelated_lines_stay_apart():
    routes = route_links(GATE, GATE_LINKS)
    for p in routes["dev-verify"].points[1:-1]:
        for q in routes["work-gate"].points[1:-1]:
            assert abs(p[0] - q[0]) >= 16 or abs(p[1] - q[1]) >= 16


def test_two_branches_leave_by_different_sides():
    scene = Scene(
        {"ask": (100, 0, 120, 76), "a": (0, 160, 100, 40), "b": (220, 160, 100, 40)},
        middle_only={"ask"},
    )
    routes = route_links(scene, {"x": Link("ask", "a", (30, 18)), "y": Link("ask", "b", (30, 18))})
    assert routes["x"].leave != routes["y"].leave


class Tool:
    """xml 요청에는 정한 내용을, 나머지에는 받은 파일의 내용을 돌려주는 가짜 drawio."""

    def __init__(self):
        self.given = []

    def __call__(self, argv):
        wanted = argv[argv.index("-f") + 1]
        output = Path(argv[argv.index("-o") + 1])
        self.given.append(Path(argv[-1]).name)
        output.write_text(FLOW if wanted == "xml" else Path(argv[-1]).read_text())
        return subprocess.CompletedProcess(argv, 0, "", "")


def test_render_uses_styled_copy_and_leaves_source_alone(tmp_path):
    source = tmp_path / "flow.mmd"
    source.write_text("flowchart TD\n  a --> b\n")
    tool = Tool()
    render_source(source, ONLY_DRAWIO, tool)
    assert tool.given == ["flow.mmd", "flow.drawio", "flow.drawio"]
    assert (tmp_path / "flow.svg").read_text() == apply_style(FLOW)
    assert source.read_text() == "flowchart TD\n  a --> b\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "figure.json",
        "flow.mmd",
        "flow.png",
        "flow.svg",
    ]
    note = json.loads((tmp_path / "figure.json").read_text())["render"]["note"]
    assert note == "drawio 로 렌더: mermaid 문법 오류를 잡지 못함"


def test_render_keeps_the_look_written_in_source(tmp_path):
    source = tmp_path / "flow.mmd"
    source.write_text("flowchart TD\n  a --> b\n  style a fill:#f00\n")
    tool = Tool()
    render_source(source, ONLY_DRAWIO, tool)
    assert tool.given == ["flow.mmd", "flow.mmd"]


def test_mmdc_config_is_json():
    assert json.loads(MMDC_CONFIG)["theme"] == "base"
