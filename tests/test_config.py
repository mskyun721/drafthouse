import pytest

import drafthouse as dh

SAMPLE = '''
# 주석
docs = ["docs", 'research']  # 끝 주석
templates = [
  "templates",
  "more#1",
]
flag = true
count = 3

[kinds]
"docs/reports/*" = "report"
plain = "a \\"b\\""
'''
EXPECTED = {
    "docs": ["docs", "research"],
    "templates": ["templates", "more#1"],
    "flag": True,
    "count": 3,
    "kinds": {"docs/reports/*": "report", "plain": 'a "b"'},
}


def test_subset_parser():
    assert dh.parse_toml_subset(SAMPLE) == EXPECTED


def test_subset_matches_tomllib():
    tomllib = pytest.importorskip("tomllib")
    assert dh.parse_toml_subset(SAMPLE) == tomllib.loads(SAMPLE)


@pytest.mark.parametrize("text", ["docs = [1, 2]", "x = 1.5", "no equals", "[a]\n[a.b]"])
def test_subset_rejects_with_line_number(text):
    with pytest.raises(dh.ConfigError, match="행"):
        dh.parse_toml_subset(text)


def test_defaults_without_file(tmp_path):
    config = dh.load_config(tmp_path)
    assert (config.docs, config.templates, config.kinds) == (["docs"], ["templates"], {})


def test_load_config(tmp_path):
    (tmp_path / "drafthouse.toml").write_text(SAMPLE, encoding="utf-8")
    config = dh.load_config(tmp_path)
    assert config.docs == ["docs", "research"]
    assert list(config.kinds.items())[0] == ("docs/reports/*", "report")


@pytest.mark.parametrize(
    "text",
    ['docs = "docs"', "docs = []", 'docs = ["/abs"]', 'templates = ["../out"]', "[kinds]\na = 1", "docs = ["],
)
def test_invalid_config(tmp_path, text):
    (tmp_path / "drafthouse.toml").write_text(text, encoding="utf-8")
    with pytest.raises(dh.ConfigError):
        dh.load_config(tmp_path)


def test_doctor_reports_broken_config(tmp_path, monkeypatch, capsys):
    (tmp_path / "drafthouse.toml").write_text('docs = "x"\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert dh.main(["doctor"]) == 1
    assert "fail: drafthouse.toml" in capsys.readouterr().out
