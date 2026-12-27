import json
import subprocess
from pathlib import Path

import pytest

from domyeon.cli import main
from domyeon.errors import DomyeonError
from domyeon.figure.convert import convert_source, restore_ids
from domyeon.figure.drawio import parse_drawio
from domyeon.figure.render import render_source

ONLY_DRAWIO = lambda exe: "/bin/drawio" if exe == "drawio" else None  # noqa: E731
NONE = lambda exe: None  # noqa: E731

MMD = """---
title: 로그인 흐름
---
flowchart TD
  start([시작]) --> ask{맞는가}
  subgraph box [처리]
    ask -->|맞음| done([완료])
  end
  ask -->|틀림| start
"""

# draw.io 가 mermaid 원본에서 만드는 XML 의 모양: 번호 식별자와 mermaidId 속성
EXPORTED = """<mxfile host="Electron"><diagram id="d" name="p"><mxGraphModel><root>
<mxCell id="0" /><mxCell id="1" parent="0" />
<UserObject label="처리" mermaidId="n:box" id="2">
  <mxCell parent="1" style="html=1;verticalAlign=top;" vertex="1" /></UserObject>
<UserObject label="시작" mermaidId="n:start" id="3">
  <mxCell parent="1" style="html=1;rounded=1;arcSize=50;" vertex="1" /></UserObject>
<UserObject label="맞는가" mermaidId="n:ask" id="4">
  <mxCell parent="2" style="rhombus;html=1;" vertex="1" /></UserObject>
<UserObject label="완료" mermaidId="n:done" id="5">
  <mxCell parent="2" style="html=1;rounded=1;arcSize=50;" vertex="1" /></UserObject>
<UserObject label="" mermaidId="e:start-&gt;ask#0" id="6">
  <mxCell edge="1" parent="1" source="3" target="4" style="endArrow=block;" /></UserObject>
<UserObject label="맞음" mermaidId="e:ask-&gt;done#0" id="7">
  <mxCell edge="1" parent="2" source="4" target="5" style="endArrow=block;" /></UserObject>
<UserObject label="틀림" mermaidId="e:ask-&gt;start#0" id="8">
  <mxCell edge="1" parent="1" source="4" target="3" style="endArrow=block;" /></UserObject>
<mxCell id="9" parent="1" style="text;strokeColor=none;" value="로그인 흐름" vertex="1" />
</root></mxGraphModel></diagram></mxfile>
"""


class FakeDrawio:
    def __init__(self, text=EXPORTED, returncode=0):
        self.text = text
        self.returncode = returncode
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        if self.returncode == 0:
            Path(argv[argv.index("-o") + 1]).write_text(self.text, encoding="utf-8")
        return subprocess.CompletedProcess(argv, self.returncode, "", "Error: 변환 불가")


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "login"
    folder.mkdir()
    path = folder / "login.mmd"
    path.write_text(MMD, encoding="utf-8")
    return path


def test_restore_ids_brings_back_source_identifiers():
    diagram = parse_drawio(restore_ids(EXPORTED, "로그인 흐름"))
    assert diagram.node_ids() == {"start", "ask", "done"}
    assert diagram.group_ids() == {"box"}
    assert diagram.title == "로그인 흐름"
    assert {(e.source, e.target, e.label) for e in diagram.edges} == {
        ("start", "ask", ""),
        ("ask", "done", "맞음"),
        ("ask", "start", "틀림"),
    }
    assert {n.id: n.shape for n in diagram.nodes} == {
        "start": "terminal",
        "ask": "decision",
        "done": "terminal",
    }


def test_restore_ids_refuses_clashing_identifiers():
    clashing = EXPORTED.replace('mermaidId="n:done"', 'mermaidId="n:start"')
    with pytest.raises(DomyeonError, match="식별자가 겹쳐"):
        restore_ids(clashing, "")
    numeric = EXPORTED.replace('mermaidId="n:done"', 'mermaidId="n:9"')
    with pytest.raises(DomyeonError, match="식별자가 겹쳐 변환하지 않음: 9"):
        restore_ids(numeric, "")


def test_convert_writes_drawio_next_to_source(source):
    run = FakeDrawio()
    result = convert_source(source, ONLY_DRAWIO, run)
    assert result.target == source.with_suffix(".drawio")
    assert run.calls[0][:5] == ["/bin/drawio", "-x", "-f", "xml", "-u"]
    assert parse_drawio(result.target.read_text(encoding="utf-8")).node_ids() == {
        "start",
        "ask",
        "done",
    }
    assert sorted(p.name for p in source.parent.iterdir()) == ["login.drawio", "login.mmd"]
    assert result.notes == ("원래 원본 login.mmd 은 남겨 둠: 두 원본을 함께 고치지 않도록 정리",)


def test_convert_switches_bundle_source_and_asks_for_render(source):
    render_source(source, NONE)
    path = source.parent / "figure.json"
    figure = json.loads(path.read_text())
    figure.update(kind="flowchart", title="로그인 흐름", visual_check=True)
    path.write_text(json.dumps(figure))
    result = convert_source(source, ONLY_DRAWIO, FakeDrawio())
    after = json.loads(path.read_text())
    assert after["source"] == "login.drawio"
    assert (after["kind"], after["title"]) == ("flowchart", "로그인 흐름")
    assert after["render"]["rendered"] is False
    assert after["visual_check"] is False
    assert "figure.json 의 원본을 login.drawio 로 바꿈: render 다시 실행" in result.notes


def test_convert_refuses_and_writes_nothing(source):
    def untouched():
        return [p.name for p in source.parent.iterdir()] == ["login.mmd"]

    with pytest.raises(DomyeonError, match="drawio 없음"):
        convert_source(source, NONE, FakeDrawio())
    with pytest.raises(DomyeonError, match="drawio 변환 실패: Error: 변환 불가"):
        convert_source(source, ONLY_DRAWIO, FakeDrawio(returncode=1))
    lost = EXPORTED.replace('mermaidId="n:done"', 'mermaidId="n:other"')
    with pytest.raises(DomyeonError, match="원본과 달라 쓰지 않음: 요소 식별자 다름"):
        convert_source(source, ONLY_DRAWIO, FakeDrawio(lost))
    moved = EXPORTED.replace(
        '<mxCell parent="2" style="rhombus;', '<mxCell parent="1" style="rhombus;'
    )
    with pytest.raises(DomyeonError, match="요소가 속한 묶음 다름"):
        convert_source(source, ONLY_DRAWIO, FakeDrawio(moved))
    assert untouched()
    source.with_suffix(".drawio").write_text("x")
    with pytest.raises(DomyeonError, match="이미 있음: login.drawio"):
        convert_source(source, ONLY_DRAWIO, FakeDrawio())
    assert source.with_suffix(".drawio").read_text() == "x"


def test_convert_reports_label_differences(source):
    changed = EXPORTED.replace('label="틀림"', 'label="아님"').replace('label="완료"', 'label="끝"')
    result = convert_source(source, ONLY_DRAWIO, FakeDrawio(changed))
    assert "관계의 표기·방향·선 모양이 원본과 다름: 그림에서 확인" in result.notes
    assert "이름 표기가 원본과 다른 요소: done" in result.notes


def test_convert_supports_flowchart_only(tmp_path, capsys):
    er = tmp_path / "data.mmd"
    er.write_text("erDiagram\n  a ||--o{ b : has\n")
    with pytest.raises(DomyeonError, match="erDiagram 선언은 변환 대상이 아님"):
        convert_source(er, ONLY_DRAWIO, FakeDrawio())
    other = tmp_path / "net.drawio"
    other.write_text("<mxGraphModel><root/></mxGraphModel>")
    assert main(["convert", str(other)]) == 1
    assert "mermaid 원본(.mmd)만 변환" in capsys.readouterr().err
