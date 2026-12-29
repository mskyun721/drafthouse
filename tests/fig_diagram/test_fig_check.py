import json

import pytest
from test_render import BOTH, NONE, ONLY_DRAWIO, FakeRun

from domyeon.cli import main
from domyeon.figure.check import check_bundle
from domyeon.figure.render import render_source

SOURCE = "---\ntitle: 로그인\n---\nflowchart TD\n  start([시작]) --> input[입력] --> done([완료])\n"
SVG = '<svg viewBox="0 0 400 300"><text style="font-size: 16px">입력</text></svg>'


@pytest.fixture
def bundle(tmp_path):
    source = tmp_path / "login.mmd"
    source.write_text(SOURCE)
    (tmp_path / "domyeon.toml").write_text("")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "login.md").write_text("로그인")
    render_source(source, BOTH, FakeRun())
    (tmp_path / "login.svg").write_text(SVG)
    edit(
        tmp_path,
        kind="flowchart",
        title="로그인",
        alt="로그인 흐름",
        elements=[{"id": i, "name": i} for i in ("start", "input", "done")],
        evidence=["docs/login.md"],
        visual_check=True,
    )
    return tmp_path


def edit(folder, **values):
    path = folder / "figure.json"
    data = json.loads(path.read_text())
    render = values.pop("render", {})
    data.update(values)
    data["render"].update(render)
    path.write_text(json.dumps(data))


def found(findings):
    return [(f.level, f.name) for f in findings]


def messages(findings, level="error"):
    return [f.message for f in findings if f.level == level]


def test_complete_bundle_is_all_ok(bundle):
    findings = check_bundle(bundle)
    assert found(findings) == [
        ("ok", "묶음"),
        ("ok", "원본"),
        ("ok", "내용"),
        ("ok", "근거"),
        ("ok", "렌더"),
        ("ok", "글자"),
    ]
    assert check_bundle(bundle / "figure.json") == findings
    assert check_bundle(bundle / "login.mmd") == findings
    assert main(["check", str(bundle)]) == 0


def test_missing_figure_json(tmp_path, capsys):
    (tmp_path / "a.mmd").write_text("flowchart TD\n  a --> b\n")
    assert messages(check_bundle(tmp_path)) == ["figure.json 없음: domyeon render <원본> 실행"]
    assert found(check_bundle(tmp_path / "a.mmd")) == [("error", "묶음"), ("ok", "원본")]
    assert main(["check", str(tmp_path)]) == 1
    assert main(["check", str(tmp_path / "none")]) == 1
    assert "경로 없음" in capsys.readouterr().err


def test_new_bundle_needs_kind_title_alt(tmp_path):
    source = tmp_path / "a.mmd"
    source.write_text("flowchart TD\n  a --> b\n")
    render_source(source, NONE, FakeRun())
    findings = check_bundle(tmp_path)
    assert messages(findings) == [
        "kind 없음",
        "title 없음",
        "alt 없음",
        "elements 없음: 원본의 요소를 식별자와 이름으로 기록",
    ]
    assert messages(findings, "warn") == [
        "그림 안에 제목 없음",
        "근거 경로(evidence) 없음",
        "mmdc 또는 drawio 없음: mermaid 원본은 렌더 안 함",
    ]


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"kind": "chart"}, "kind 를 알 수 없음: chart"),
        ({"title": 1}, "title: 문자열이 아님"),
        ({"evidence": [1]}, "evidence: 문자열 목록이 아님"),
        ({"elements": [{"name": "x"}]}, "elements[0]: id 없음"),
        ({"elements": [{"id": "a"}, {"id": "a"}]}, "elements: 식별자 중복 a"),
        ({"visual_check": "yes"}, "visual_check: 참·거짓이 아님"),
        ({"format_version": 2}, "지원하지 않는 형식 버전"),
        ({"format_version": True}, "format_version: 1 이상의 정수가 아님"),
        ({"source": "../x.mmd"}, "source: 묶음 폴더 안의"),
        ({"source": "x.txt"}, "source: 묶음 폴더 안의"),
        ({"source": "gone.mmd"}, "원본 파일 없음: gone.mmd"),
        ({"render": {"svg": "../../x.svg"}}, "render.svg: 파일 이름이 아님"),
        ({"render": {"png": "gone.png"}}, "렌더 결과 없음: gone.png"),
        ({"render": {"rendered": False}}, "렌더하지 않았는데 육안 확인으로 기록됨"),
    ],
)
def test_errors(bundle, values, message):
    edit(bundle, **values)
    assert any(message in m for m in messages(check_bundle(bundle)))
    assert main(["check", str(bundle)]) == 1


def test_warnings_do_not_fail(bundle):
    edit(bundle, visual_check=False)
    (bundle / "login.mmd").write_text(SOURCE.replace("[입력]", "[값 입력]"))
    findings = check_bundle(bundle)
    assert messages(findings, "warn") == [
        "렌더 후 원본이 바뀜: domyeon render 재실행",
        "육안 확인 안 함",
    ]
    assert main(["check", str(bundle)]) == 0


def test_drawio_fallback_note_is_reported(tmp_path):
    source = tmp_path / "a.mmd"
    source.write_text("flowchart TD\n  a --> b\n")
    render_source(source, ONLY_DRAWIO, FakeRun())
    warnings = messages(check_bundle(tmp_path), "warn")
    assert any("mermaid 문법 오류를 잡지 못함" in warning for warning in warnings)


def test_wrong_source_and_broken_json(bundle):
    (bundle / "other.mmd").write_text("flowchart TD\n  a --> b\n")
    assert "이 묶음의 원본은 login.mmd: other.mmd 이 아님" in messages(
        check_bundle(bundle / "other.mmd")
    )
    (bundle / "figure.json").write_text("[")
    assert messages(check_bundle(bundle)) == ["figure.json 을 읽을 수 없음"]
    (bundle / "figure.json").write_text("[]")
    assert messages(check_bundle(bundle)) == ["최상위가 객체가 아님"]
