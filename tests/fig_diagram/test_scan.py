import json

from test_content import FLOW, elements, make

from domyeon.figure.check import check_bundle
from domyeon.figure.scan import scan


def test_secret_kinds_are_named_without_values():
    key = "AKIA" + "A" * 16
    findings = scan([f"label {key}", "-----BEGIN RSA PRIVATE KEY-----"], [])
    assert [(f.level, f.message) for f in findings] == [
        ("error", "비밀 형태 문자열: 개인 키, AWS 접근 키")
    ]
    assert key not in findings[0].message


def test_assignment_and_addresses_warn():
    findings = scan(
        ["db password=hunter2x"], ["10.0.12.7 https://a.example/x db.corp 1.2.3 999.1.1.1"]
    )
    assert [(f.level, f.message) for f in findings] == [
        ("warn", "비밀값 대입 형태 문자열 (password=, token= 등)"),
        ("warn", "주소 형태 문자열: 10.0.12.7, https://a.example/x, db.corp (공개 범위 확인)"),
    ]
    assert scan(["토큰 검증", "token 확인"], ["버전 1.2.3"]) == []


def test_check_scans_source_and_figure(tmp_path):
    text = FLOW.replace("[입력]", "[입력 10.1.2.3]")
    folder = make(tmp_path, text, "flowchart", elements=elements("start", "input", "ok", "done"))
    found = [(f.level, f.message) for f in check_bundle(folder) if f.name == "보안"]
    assert found == [("warn", "주소 형태 문자열: 10.1.2.3 (공개 범위 확인)")]
    path = folder / "figure.json"
    data = json.loads(path.read_text())
    data["assumptions"] = ["ghp_" + "a" * 36]
    path.write_text(json.dumps(data))
    assert ("error", "비밀 형태 문자열: GitHub 토큰") in [
        (f.level, f.message) for f in check_bundle(folder)
    ]
