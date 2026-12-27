import pytest

from domyeon.figure.layout import check_layout, read_path

HEAD = '<mxCell id="0"/><mxCell id="1" parent="0"/>'


def shape(cell_id, x, y, width=80, height=40, parent="1", style="html=1;"):
    return (
        f'<mxCell id="{cell_id}" value="{cell_id}" style="{style}" vertex="1" parent="{parent}">'
        f'<mxGeometry x="{x}" y="{y}" width="{width}" height="{height}" as="geometry"/></mxCell>'
    )


def line(cell_id, source, target, parent="1", geometry='<mxGeometry relative="1" as="geometry"/>'):
    return (
        f'<mxCell id="{cell_id}" edge="1" parent="{parent}" source="{source}" target="{target}">'
        f"{geometry}</mxCell>"
    )


def model(*cells):
    return f"<mxGraphModel><root>{HEAD}{''.join(cells)}</root></mxGraphModel>"


def svg(**cells):
    """셀마다 그려진 내용. 원본보다 왼쪽 위로 (10, 20) 옮겨진 그림."""
    body = "".join(
        f'<g data-cell-id="{i.replace("_", "-")}"><g transform="translate(0.5,0.5)">{item}</g></g>'
        for i, item in cells.items()
    )
    return (
        '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://example.invalid/svg11.dtd">'
        f'<svg xmlns="http://www.w3.org/2000/svg">{body}</svg>'
    )


def rect(x, y, width=80, height=40):
    return f'<rect x="{x - 10}" y="{y - 20}" width="{width}" height="{height}"/>'


def path(*points):
    steps = " L ".join(f"{x - 10} {y - 20}" for x, y in points)
    return f'<path d="M {steps}" fill="none"/>'


def label(x, y, width, height):
    return f'<image x="{x - 10}" y="{y - 20}" width="{width}" height="{height}"/>'


def found(text, picture=None):
    return [(f.level, f.message) for f in check_layout(text, picture)]


A, B = shape("a", 100, 100), shape("b", 500, 100)
AB = line("a-b", "a", "b")
DRAWN = {"a": rect(100, 100), "b": rect(500, 100)}


def test_clean_figure():
    picture = svg(**DRAWN, a_b=path((180, 120), (500, 120)))
    assert found(model(A, B, AB), picture) == [("ok", "도형 2개, 선 1개: 겹침 없음")]


def test_line_through_a_shape_between_its_ends():
    middle = shape("mid", 300, 100)
    picture = svg(**DRAWN, mid=rect(300, 100), a_b=path((180, 120), (500, 120)))
    assert found(model(A, B, middle, AB), picture) == [("warn", "다른 도형을 지나는 선: a-b → mid")]


def test_line_around_a_shape_is_fine():
    middle = shape("mid", 300, 100)
    around = path((180, 120), (240, 120), (240, 200), (440, 200), (440, 120), (500, 120))
    picture = svg(**DRAWN, mid=rect(300, 100), a_b=around)
    assert found(model(A, B, middle, AB), picture)[0][0] == "ok"


def test_empty_corner_of_a_decision_is_not_inside():
    decision = shape("ok", 300, 110, 80, 80, style="rhombus;html=1;")
    corner = path((180, 120), (310, 120), (310, 60), (540, 60), (540, 100))
    assert found(model(A, B, decision, AB), svg(**DRAWN, a_b=corner))[0][0] == "ok"
    middle = svg(**DRAWN, a_b=path((180, 150), (500, 150)))
    assert found(model(A, B, decision, AB), middle) == [("warn", "다른 도형을 지나는 선: a-b → ok")]


def test_crossing_lines_and_lines_on_top_of_each_other():
    cells = [A, B, shape("c", 300, 0), shape("d", 300, 300), AB, line("c-d", "c", "d")]
    crossed = svg(**DRAWN, a_b=path((180, 120), (500, 120)), c_d=path((340, 40), (340, 300)))
    assert found(model(*cells), crossed) == [("warn", "서로 교차하는 선: a-b · c-d")]
    stacked = svg(
        **DRAWN,
        a_b=path((180, 120), (500, 120)),
        c_d=path((340, 40), (340, 120), (400, 120), (400, 300)),
    )
    assert found(model(*cells), stacked) == [("warn", "같은 자리에 겹친 선: a-b · c-d")]


def test_lines_that_share_an_end_may_run_together():
    cells = [A, B, shape("c", 100, 200), AB, line("c-b", "c", "b")]
    picture = svg(
        **DRAWN,
        a_b=path((180, 120), (500, 120)),
        c_b=path((180, 220), (300, 220), (300, 120), (500, 120)),
    )
    assert found(model(*cells), picture)[0][0] == "ok"


def test_line_over_another_label_but_not_its_own():
    cells = [A, B, shape("c", 300, 0), shape("d", 300, 300), AB, line("c-d", "c", "d")]
    picture = svg(
        **DRAWN,
        a_b=path((180, 120), (290, 120)) + label(200, 110, 60, 20),
        c_d=path((230, 40), (230, 300)),
    )
    messages = [m for _, m in found(model(*cells), picture)]
    assert "글자를 지나는 선: c-d → a-b" in messages


def test_text_hidden_by_a_shape_and_by_other_text():
    title = shape("title", 60, 90, 200, 30, style="text;html=1;")
    note = shape("note", 60, 60, 200, 30, style="text;html=1;")
    picture = svg(**DRAWN, title=label(62, 92, 150, 20), note=label(62, 80, 30, 20))
    assert found(model(title, note, A, B), picture) == [
        ("warn", "도형과 겹친 글자: title · a"),
        ("warn", "서로 겹친 글자: title · note"),
    ]


def test_line_along_a_group_border():
    group = shape("box", 200, 100, 200, 100, style="swimlane;")
    cells = [A, B, group, shape("in", 20, 40, 40, 40, parent="box"), AB]
    along = path((180, 120), (190, 120), (190, 100), (450, 100), (450, 120), (500, 120))
    picture = svg(**DRAWN, a_b=along)
    assert found(model(*cells), picture)[0] == (
        "warn",
        "묶음 테두리를 따라 겹친 선: a-b → box",
    )


def test_line_into_a_group_is_fine():
    group = shape("box", 480, 60, 200, 120, style="swimlane;")
    inner = shape("b", 20, 40, parent="box")
    picture = svg(**DRAWN, a_b=path((180, 120), (500, 120)))
    assert found(model(A, group, inner, AB), picture)[0][0] == "ok"


def test_overlapping_shapes_use_absolute_positions():
    group = shape("box", 200, 100, 200, 200, style="swimlane;")
    inner = shape("in", 10, 40, parent="box")
    assert found(model(group, inner, shape("x", 20, 40)))[0][0] == "ok"
    # 묶음과 겹친 것 하나로 알리고 그 안의 요소는 다시 알리지 않음
    assert found(model(group, inner, shape("x", 250, 150))) == [("warn", "겹친 도형: box · x")]


def test_touching_shapes_do_not_overlap():
    assert found(model(shape("a", 0, 0), shape("b", 80, 0)))[0][0] == "ok"


def test_child_outside_its_group():
    group = shape("box", 200, 100, 200, 100, style="swimlane;")
    assert found(model(group, shape("in", 150, 40, parent="box"))) == [
        ("warn", "묶음 밖으로 나간 요소: in (box 밖으로 30px)")
    ]


def test_legend_is_one_box():
    legend = shape("legend", 0, 300, 200, 100, style="swimlane;")
    inside = [shape("l1", 10, 30, parent="legend"), shape("l2", 20, 40, parent="legend")]
    assert found(model(A, legend, *inside))[0][0] == "ok"
    assert found(model(shape("a", 150, 320), legend, *inside)) == [
        ("warn", "겹친 도형: a · legend")
    ]


def test_lines_are_not_judged_without_a_render():
    assert found(model(A, B, AB)) == [("warn", "판정하지 못한 선 1개: 렌더 후 다시 검사")]


def test_svg_without_cell_ids_or_readable_paths():
    message = "판정하지 못한 선 1개: SVG 에서 경로를 읽지 못함"
    assert found(model(A, B, AB), "<svg/>") == [("warn", message)]
    assert found(model(A, B, AB), "not xml") == [("warn", message)]
    arc = svg(**DRAWN, a_b='<path d="M 0 0 A 1 1 0 0 0 5 5" fill="none"/>')
    assert found(model(A, B, AB), arc) == [("warn", message)]


def test_rotated_shape_is_reported_as_not_judged():
    turned = shape("t", 100, 100, style="rotation=45;html=1;")
    assert found(model(A, turned)) == [("warn", "판정하지 못한 도형: t (회전 또는 상대 좌표)")]


@pytest.mark.parametrize(
    ("cells", "message"),
    [
        ([A, A], "셀 식별자 중복: a"),
        ([shape("a", 0, 0, parent="none")], "없는 셀을 parent 로 지정: a"),
        ([shape("a", 0, 0, parent="a")], "자기 자신을 parent 로 지정: a"),
        ([A, line("e", "a", "ghost")], "없는 요소에 연결된 선: e"),
        ([A, B, line("e", "a", "b", geometry="")], "위치 정보(mxGeometry)가 없는 선: e"),
        ([shape("a", 0, 0, 0, 40)], "크기가 없는 도형: a"),
        ([shape("a", 0, 0, "넓게", 40)], "크기가 없는 도형: a"),
    ],
)
def test_broken_references_are_errors(cells, message):
    assert found(model(*cells)) == [("error", message)]


def test_read_path():
    assert read_path("M 0 0 L 10 0 M 5 5 L 5 9") == [[(0, 0), (10, 0)], [(5, 5), (5, 9)]]
    assert read_path("M0,0L10,0Z") == [[(0, 0), (10, 0), (0, 0)]]
    curve = read_path("M 0 0 Q 10 0 10 10")[0]
    assert curve[0] == (0, 0) and curve[-1] == (10, 10) and len(curve) == 9
    assert read_path("m 0 0 l 1 1") is None
    assert read_path("L 1 1") is None
    assert read_path("M 1") is None
