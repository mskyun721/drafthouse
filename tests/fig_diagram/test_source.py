import base64
import zlib
from urllib.parse import quote

import pytest

from domyeon.figure.source import check_drawio, check_mermaid, check_source

MODEL = '<mxGraphModel><root><mxCell id="0"/></root></mxGraphModel>'


def level(findings):
    return [f.level for f in findings]


@pytest.mark.parametrize(
    "text",
    [
        "flowchart TD\n  a --> b\n",
        "graph LR; a-->b\n",
        "---\ntitle: 예시\n---\n%%{init: {}}%%\n%% 주석\nerDiagram\n  A ||--o{ B : has\n",
        "stateDiagram-v2\n  [*] --> s\n",
    ],
)
def test_mermaid_ok(text):
    assert level(check_mermaid(text)) == ["ok"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "내용 없음"),
        ("%% 주석만\n", "내용 없음"),
        ("---\ntitle: x\n", "닫히지 않음"),
        ("a --> b\n", "선언을 알 수 없음"),
        ("flowchart\n", "뒤에 내용 없음"),
    ],
)
def test_mermaid_errors(text, message):
    findings = check_mermaid(text)
    assert level(findings) == ["error"]
    assert message in findings[0].message


def test_drawio_ok_plain_compressed_and_bare_model():
    assert level(check_drawio(f"<mxfile><diagram>{MODEL}</diagram></mxfile>")) == ["ok"]
    assert level(check_drawio(MODEL)) == ["ok"]
    deflate = zlib.compressobj(wbits=-15)
    packed = deflate.compress(quote(MODEL, safe="").encode()) + deflate.flush()
    payload = base64.b64encode(packed).decode()
    assert level(check_drawio(f"<mxfile><diagram>{payload}</diagram></mxfile>")) == ["ok"]


def test_drawio_multiple_pages_warns():
    text = f"<mxfile><diagram>{MODEL}</diagram><diagram>{MODEL}</diagram></mxfile>"
    assert level(check_drawio(text)) == ["ok", "warn"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("<mxfile>", "읽을 수 없음"),
        ("<svg/>", "mxfile 이 아님"),
        ("<mxfile/>", "페이지(diagram) 없음"),
        ("<mxfile><diagram/></mxfile>", "모델(mxGraphModel) 없음"),
        ("<mxfile><diagram>not-base64!</diagram></mxfile>", "모델(mxGraphModel) 없음"),
        ('<!DOCTYPE x [<!ENTITY a "b">]><mxfile/>', "DTD"),
    ],
)
def test_drawio_errors(text, message):
    findings = check_drawio(text)
    assert level(findings) == ["error"]
    assert message in findings[0].message


def test_check_source_file_cases(tmp_path):
    assert "지원하지 않는" in check_source(tmp_path / "a.txt")[0].message
    assert "원본 파일 없음" in check_source(tmp_path / "a.mmd")[0].message
    (tmp_path / "b.mmd").write_bytes(b"\xff\xfe")
    assert "UTF-8" in check_source(tmp_path / "b.mmd")[0].message
