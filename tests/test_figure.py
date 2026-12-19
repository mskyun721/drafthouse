import json

import drafthouse as dh

from test_check import messages, project

ALT = "입력을 확인하는 흐름"
CAPTION = "그림 1. 로그인 흐름"
IMAGE = f"![{ALT}](fig/login/login.svg)\n\n{CAPTION}\n"


def bundle(**changes):
    data = {
        "format_version": 1,
        "kind": "flowchart",
        "title": "로그인 흐름",
        "alt": ALT,
        "caption": CAPTION,
        "source": "login.mmd",
        "elements": [{"id": "input", "name": "입력"}, {"id": "verify"}],
        "render": {"rendered": True, "tool": "mmdc", "svg": "login.svg", "png": None},
        "visual_check": True,
    }
    data.update(changes)
    return json.dumps(data, ensure_ascii=False)


def figure_project(tmp_path, text, figure=None):
    files = {"docs/a.md": text, "docs/fig/login/login.svg": "<svg/>"}
    if figure is not None:
        files["docs/fig/login/figure.json"] = figure
    return project(tmp_path, files)


def test_image_without_bundle_passes(tmp_path):
    assert messages(figure_project(tmp_path, "![](fig/login/login.svg)\n")) == []


def test_matching_bundle_passes(tmp_path):
    assert messages(figure_project(tmp_path, IMAGE, bundle())) == []


def test_not_rendered_warns_once(tmp_path):
    figure = bundle(render={"rendered": False, "tool": "", "svg": None, "png": None}, visual_check=False)
    assert messages(figure_project(tmp_path, IMAGE, figure)) == ["warn: 그림 렌더 안 함: fig/login/login.svg"]


def test_visual_check_missing_warns(tmp_path):
    found = messages(figure_project(tmp_path, IMAGE, bundle(visual_check=False)))
    assert found == ["warn: 그림 육안 확인 안 함: fig/login/login.svg"]


def test_alt_missing_or_different_warns(tmp_path):
    text = f"![](fig/login/login.svg)\n\n{CAPTION}\n"
    assert messages(figure_project(tmp_path, text, bundle())) == [
        "warn: 대체 텍스트 없음, 그림 묶음의 alt 사용: fig/login/login.svg"
    ]
    text = f"![다른 설명](fig/login/login.svg)\n\n{CAPTION}\n"
    assert messages(figure_project(tmp_path, text, bundle())) == [
        "warn: 대체 텍스트가 그림 묶음과 다름: fig/login/login.svg"
    ]


def test_caption_missing_warns_only_when_bundle_has_one(tmp_path):
    text = f"![{ALT}](fig/login/login.svg)\n"
    assert messages(figure_project(tmp_path, text, bundle())) == [f"warn: 그림 캡션 없음: {CAPTION}"]
    assert messages(figure_project(tmp_path, text, bundle(caption=""))) == []


def test_component_table_matches(tmp_path):
    table = "\n| ID | 설명 |\n|---|---|\n| `input` | 입력 |\n| verify | 확인 |\n"
    assert messages(figure_project(tmp_path, IMAGE + table, bundle())) == []


def test_component_table_mismatch(tmp_path):
    table = "\n| 식별자 | 설명 |\n| :-- | --- |\n| input | 입력 |\n| audit | 감사 |\n"
    assert messages(figure_project(tmp_path, IMAGE + table, bundle())) == [
        "error: 구성요소 표의 식별자가 그림에 없음: audit",
        "warn: 그림의 요소가 구성요소 표에 없음: verify",
    ]


def test_unrelated_id_table_is_not_a_component_table(tmp_path):
    table = "\n| ID | 뜻 |\n|---|---|\n| E001 | 입력 오류 |\n| E002 | 시간 초과 |\n"
    assert messages(figure_project(tmp_path, IMAGE + table, bundle())) == []


def test_component_table_under_subheading_and_bold_header(tmp_path):
    text = "## 흐름\n\n" + IMAGE + "\n### 구성요소\n\n| **ID** | 설명 |\n|---|---|\n| input | 입력 |\n| ghost | 없음 |\n"
    assert messages(figure_project(tmp_path, text, bundle())) == [
        "error: 구성요소 표의 식별자가 그림에 없음: ghost",
        "warn: 그림의 요소가 구성요소 표에 없음: verify",
    ]


def test_caption_number_may_differ(tmp_path):
    text = f"![{ALT}](fig/login/login.svg)\n\n그림 3. 로그인 흐름\n"
    assert messages(figure_project(tmp_path, text, bundle())) == []


def test_other_image_in_bundle_folder_is_ignored(tmp_path):
    root = figure_project(tmp_path, "![](fig/login/other.png)\n", bundle(visual_check=False))
    (root / "docs/fig/login/other.png").write_bytes(b"x")
    assert messages(root) == []


def test_non_integer_format_version_is_rejected(tmp_path):
    assert messages(figure_project(tmp_path, IMAGE, bundle(format_version="2"))) == [
        "warn: 그림 묶음 형식 버전을 알 수 없음: fig/login/login.svg"
    ]


def test_figure_output_with_spaces_and_brackets_round_trips(tmp_path, capsys):
    root = project(tmp_path, {"docs/my fig/login.svg": "<svg/>", "docs/my fig/figure.json": bundle(alt="입력[ID] 확인", caption="")})
    assert dh.main(["figure", str(root / "docs/my fig"), "--doc", str(root / "docs/a.md")]) == 0
    out = capsys.readouterr().out
    (root / "docs/a.md").write_text(out, encoding="utf-8")
    assert messages(root) == []
    (root / "docs/my fig/login.svg").unlink()
    assert messages(root) == [f"error: 그림 파일 없음: my fig/login.svg"]


def test_table_without_id_column_or_in_other_section_is_ignored(tmp_path):
    other = "\n| 이름 | 값 |\n|---|---|\n| audit | 1 |\n\n## 다음\n\n| ID | 설명 |\n|---|---|\n| REQ-1 | 요구 |\n"
    assert messages(figure_project(tmp_path, IMAGE + other, bundle())) == []


def test_bundle_without_elements_skips_table(tmp_path):
    table = "\n| ID | 설명 |\n|---|---|\n| audit | 감사 |\n"
    assert messages(figure_project(tmp_path, IMAGE + table, bundle(elements=[]))) == []


def test_unreadable_or_newer_bundle_warns_and_skips(tmp_path):
    table = "\n| ID | 설명 |\n|---|---|\n| audit | 감사 |\n"
    assert messages(figure_project(tmp_path, IMAGE + table, "{")) == [
        "warn: 그림 묶음 읽을 수 없음: fig/login/login.svg"
    ]
    assert messages(figure_project(tmp_path, IMAGE + table, bundle(format_version=2))) == [
        "warn: 그림 묶음 형식 버전 2 는 지원하지 않음: fig/login/login.svg"
    ]


def test_image_in_code_block_is_ignored(tmp_path):
    text = "```\n![](fig/login/login.svg)\n```\n"
    assert messages(figure_project(tmp_path, text, bundle(visual_check=False))) == []


def test_figure_command_prints_snippet(tmp_path, capsys):
    root = figure_project(tmp_path, "", bundle())
    assert dh.main(["figure", str(root / "docs/fig/login"), "--doc", str(root / "docs/a.md")]) == 0
    assert capsys.readouterr().out == f"![{ALT}](fig/login/login.svg)\n\n{CAPTION}\n"


def test_figure_command_accepts_image_and_reports_missing(tmp_path, capsys):
    root = figure_project(tmp_path, "", bundle(caption=""))
    image = root / "docs/fig/login/login.svg"
    assert dh.main(["figure", str(image), "--doc", str(root / "b.md")]) == 0
    assert capsys.readouterr().out == f"![{ALT}](docs/fig/login/login.svg)\n"
    assert dh.main(["figure", str(root / "docs")]) == 2
    image.unlink()
    assert dh.main(["figure", str(root / "docs/fig/login")]) == 2
