import json
from pathlib import Path

import pytest

from domyeon.cli import main
from domyeon.figure.bundle import new_figure
from domyeon.figure.diff import compare
from domyeon.figure.mermaid import parse_er, parse_flowchart

ROOT = Path(__file__).resolve().parents[2]

BEFORE = """flowchart TD
  start([시작]) --> ask{맞는가}
  ask -->|맞음| done([완료])
  ask -->|틀림| start
"""


def flow(text, title=""):
    return parse_flowchart(text.strip().splitlines(), title)


def er(text):
    return parse_er(text.strip().splitlines())


def write_bundle(folder, text=BEFORE, name="login.mmd", **values):
    folder.mkdir(parents=True)
    (folder / name).write_text(text, encoding="utf-8")
    figure = {**new_figure(name), "kind": "flowchart", **values}
    (folder / "figure.json").write_text(json.dumps(figure), encoding="utf-8")
    return folder


def test_same_content_has_no_changes():
    reordered = """flowchart LR
  ask{맞는가} -->|틀림| start([시작])
  start --> ask
  ask -->|맞음| done([완료])
"""
    assert compare(flow(BEFORE), flow(reordered)) == []


def test_added_and_removed_elements_and_edges():
    after = BEFORE.replace("ask -->|틀림| start", "ask -->|틀림| lock[잠금]")
    assert compare(flow(BEFORE), flow(after)) == [
        "요소 추가: lock (잠금)",
        "관계 삭제: ask → start [틀림]",
        "관계 추가: ask → lock [틀림]",
    ]


def test_changed_label_shape_and_group():
    after = """flowchart TD
  start([시작]) --> ask[확인]
  subgraph box [처리]
    done([완료])
  end
  ask -->|맞음| done
  ask -->|틀림| start
"""
    assert compare(flow(BEFORE), flow(after)) == [
        "묶음 추가: box (처리)",
        "요소 변경: ask 이름 맞는가 → 확인",
        "요소 변경: ask 도형 decision → other",
        "요소 변경: done 묶음 없음 → box",
    ]


def test_changed_edge_is_not_reported_as_remove_and_add():
    after = BEFORE.replace("ask -->|틀림| start", "ask -.->|다시| start")
    assert compare(flow(BEFORE), flow(after)) == [
        "관계 변경: ask → start [틀림] ⇒ ask → start [다시] (점선)",
    ]


def test_parallel_edges_are_matched_by_content_first():
    before = flow("flowchart TD\n  a -->|1| b\n  a -->|2| b\n  a -->|3| b")
    after = flow("flowchart TD\n  a -->|3| b\n  a -->|1| b")
    assert compare(before, after) == ["관계 삭제: a → b [2]"]


def test_renamed_id_with_same_name_does_not_cascade_to_edges():
    after = BEFORE.replace("ask", "verify")
    assert compare(flow(BEFORE), flow(after)) == ["요소 식별자 변경: ask → verify (맞는가)"]


def test_renamed_group_id_does_not_cascade_to_members():
    before = flow("flowchart TD\n  subgraph old [처리]\n    a[가]\n  end")
    after = flow("flowchart TD\n  subgraph new [처리]\n    a[가]\n  end")
    assert compare(before, after) == ["묶음 식별자 변경: old → new (처리)"]


def test_ambiguous_names_are_not_treated_as_renamed():
    before = flow("flowchart TD\n  a[확인]\n  b[확인]")
    after = flow("flowchart TD\n  c[확인]")
    assert compare(before, after) == [
        "요소 삭제: a (확인)",
        "요소 삭제: b (확인)",
        "요소 추가: c (확인)",
    ]


def test_title_change():
    assert compare(flow(BEFORE, "옛 제목"), flow(BEFORE)) == ["제목 변경: 옛 제목 → 없음"]


def test_undirected_edge_written_backwards_is_the_same():
    before = flow("flowchart TD\n  a --- b")
    after = flow("flowchart TD\n  b --- a")
    assert compare(before, after) == []


def test_er_columns_and_relation_counts():
    before = er("erDiagram\n  A ||--o{ B : has\n  A {\n    int id PK\n    int old\n  }")
    same = er("erDiagram\n  B }o--|| A : has\n  A {\n    int id PK\n    int old\n  }")
    after = er("erDiagram\n  A ||--|| B : has\n  A {\n    bigint id PK\n    int a_id FK\n  }")
    assert compare(before, same) == []
    assert compare(before, after) == [
        "요소 변경: A 열 삭제 old",
        "요소 변경: A 열 추가 a_id",
        "요소 변경: A 열 id int PK → bigint PK",
        "관계 변경: A — B [has] (one:many) ⇒ A — B [has] (one:one)",
    ]


def test_command_compares_bundles(tmp_path, capsys):
    old = write_bundle(
        tmp_path / "old",
        elements=[{"id": "ask", "name": "확인", "type": "판단"}],
        evidence=["a.py"],
    )
    new = write_bundle(
        tmp_path / "new",
        elements=[{"id": "ask", "name": "확인", "type": "규칙"}],
        evidence=["b.py"],
    )
    assert main(["diff", str(old), str(new)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "차이 3건",
        "- 기록 변경: ask type 판단 → 규칙",
        "- 기록 삭제: evidence a.py",
        "- 기록 추가: evidence b.py",
    ]


def test_command_reports_no_difference(tmp_path, capsys):
    old = write_bundle(tmp_path / "old")
    assert main(["diff", str(old), str(old / "login.mmd")]) == 0
    assert capsys.readouterr().out.strip() == "차이 없음"


def test_command_accepts_a_source_without_figure_json(tmp_path, capsys):
    folder = write_bundle(tmp_path / "new")
    lone = tmp_path / "old.mmd"
    lone.write_text(BEFORE, encoding="utf-8")
    assert main(["diff", str(lone), str(folder)]) == 0
    out = capsys.readouterr().out
    assert "차이 없음" in out
    assert "figure.json" in out


def test_command_warns_about_unread_statements(tmp_path, capsys):
    old = write_bundle(tmp_path / "old")
    new = write_bundle(tmp_path / "new", text=BEFORE + "  ??? 알 수 없음\n")
    assert main(["diff", str(old), str(new)]) == 0
    assert "읽지 못한 문장" in capsys.readouterr().out


def test_command_masks_secret_shaped_text(tmp_path, capsys):
    secret = "ghp_" + "a" * 36
    old = write_bundle(tmp_path / "old")
    new = write_bundle(tmp_path / "new", text=BEFORE.replace("맞는가", secret))
    assert main(["diff", str(old), str(new)]) == 0
    out = capsys.readouterr().out
    assert secret not in out
    assert "요소 변경: ask" in out


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("erDiagram\n  A ||--o{ B : has\n", "ERD"),
        ("sequenceDiagram\n  A->>B: hi\n", "sequenceDiagram"),
        ("nothing\n", "선언"),
    ],
)
def test_command_refuses_what_it_cannot_compare(tmp_path, capsys, text, message):
    old = write_bundle(tmp_path / "old")
    new = write_bundle(tmp_path / "new", text=text)
    assert main(["diff", str(old), str(new)]) == 1
    assert message in capsys.readouterr().err


def test_command_refuses_missing_path(tmp_path, capsys):
    old = write_bundle(tmp_path / "old")
    assert main(["diff", str(old), str(tmp_path / "none")]) == 1
    assert "경로 없음" in capsys.readouterr().err


def test_command_refuses_source_outside_the_bundle(tmp_path, capsys):
    old = write_bundle(tmp_path / "old")
    new = write_bundle(tmp_path / "new", source="../old/login.mmd")
    assert main(["diff", str(old), str(new)]) == 1
    assert "source" in capsys.readouterr().err


def test_drawio_source_compares_with_itself(capsys):
    folder = ROOT / "examples" / "sample-network"
    assert main(["diff", str(folder), str(folder)]) == 0
    assert capsys.readouterr().out.strip() == "차이 없음"
