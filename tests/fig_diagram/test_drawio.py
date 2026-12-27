import base64
import zlib
from urllib.parse import quote

from domyeon.figure.drawio import parse_drawio

MODEL = """<mxGraphModel><root>
<mxCell id="0"/><mxCell id="1" parent="0"/>
<mxCell id="title" value="주문 처리" style="text;html=1;" vertex="1" parent="1"/>
<mxCell id="note" value="메모" style="text;html=1;" vertex="1" parent="1"/>
<mxCell id="system" value="시스템" style="swimlane;" vertex="1" parent="1"/>
<mxCell id="api" value="&lt;b&gt;API&lt;/b&gt;&lt;br&gt;서버" style="rounded=0;" vertex="1" parent="system"/>
<object id="db" label="DB"><mxCell style="shape=cylinder3;" vertex="1" parent="system"/></object>
<mxCell id="start" value="시작" style="ellipse;" vertex="1" parent="1"/>
<mxCell id="ok" value="확인" style="rhombus;" vertex="1" parent="1"/>
<mxCell id="e1" value="조회 SQL" style="endArrow=classic;" edge="1" parent="1" source="api" target="db"/>
<mxCell id="e2" style="dashed=1;" edge="1" parent="1" source="start" target="ok"/>
<mxCell id="e2l" value="예" style="edgeLabel;" vertex="1" connectable="0" parent="e2"/>
<mxCell id="e3" style="endArrow=none;startArrow=classic;" edge="1" parent="1" source="ok" target="api"/>
<mxCell id="e4" style="startArrow=classic;" edge="1" parent="1" source="ok" target="db"/>
<mxCell id="e5" style="endArrow=none;" edge="1" parent="1" source="ok" target="start"/>
<mxCell id="e6" edge="1" parent="1" source="ok"/>
<mxCell id="legend" value="범례" style="group;" vertex="1" parent="1"/>
<mxCell id="l1" value="단계" vertex="1" parent="legend"/>
</root></mxGraphModel>"""  # noqa: E501


def test_cells_become_nodes_edges_groups():
    diagram = parse_drawio(f'<mxfile><diagram name="p">{MODEL}</diagram></mxfile>')
    assert diagram.title == "주문 처리"
    assert diagram.has_legend
    assert {n.id: (n.label, n.shape, n.group) for n in diagram.nodes} == {
        "api": ("API 서버", "other", "system"),
        "db": ("DB", "other", "system"),
        "start": ("시작", "terminal", None),
        "ok": ("확인", "decision", None),
    }
    assert [(g.id, g.label) for g in diagram.groups] == [("system", "시스템")]
    assert [(e.source, e.target, e.label, e.direction, e.dashed) for e in diagram.edges] == [
        ("api", "db", "조회 SQL", "forward", False),
        ("start", "ok", "예", "forward", True),
        ("api", "ok", "", "forward", False),
        ("ok", "db", "", "both", False),
        ("ok", "start", "", "none", False),
    ]
    assert diagram.dangling == ("e6",)


def test_compressed_page_and_bare_model():
    raw = quote(MODEL, safe="").encode()
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    payload = base64.b64encode(packer.compress(raw) + packer.flush()).decode()
    packed = parse_drawio(f"<mxfile><diagram>{payload}</diagram></mxfile>")
    assert packed == parse_drawio(MODEL)
    assert len(packed.nodes) == 4


def test_unreadable_returns_none():
    assert parse_drawio("<mxfile><diagram>!!</diagram></mxfile>") is None
    assert parse_drawio("<mxfile/>") is None
