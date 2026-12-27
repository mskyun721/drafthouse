import pytest

import domyeon.config as config_module
from domyeon.config import Config, find_config, load_config, parse_toml_subset
from domyeon.errors import DomyeonError


def test_reads_values(tmp_path):
    (tmp_path / "domyeon.toml").write_text(
        '[figures]\ndir = "img"\nmax_elements = 20\nbody_width_px = 640\n'
    )
    assert load_config(tmp_path) == Config(figures_dir="img", max_elements=20, body_width_px=640)


def test_missing_keys_use_defaults(tmp_path):
    (tmp_path / "domyeon.toml").write_text("")
    assert load_config(tmp_path) == Config(
        figures_dir="figures", max_elements=15, body_width_px=720
    )


def test_missing_file(tmp_path):
    with pytest.raises(DomyeonError, match="domyeon.toml 없음"):
        load_config(tmp_path)


@pytest.mark.parametrize(
    "text",
    [
        "[figures",
        "figures = 1\n",
        "[figures]\ndir = 1\n",
        '[figures]\ndir = ""\n',
        '[figures]\ndir = "../out"\n',
        '[figures]\ndir = "/abs"\n',
        "[figures]\nmax_elements = 0\n",
        '[figures]\nmax_elements = "15"\n',
        "[figures]\nmax_elements = true\n",
        "[figures]\nbody_width_px = -1\n",
    ],
)
def test_broken_or_wrong_type(tmp_path, text):
    (tmp_path / "domyeon.toml").write_text(text)
    with pytest.raises(DomyeonError, match="domyeon.toml 을 읽을 수 없음"):
        load_config(tmp_path)


def test_min_font_and_find_config(tmp_path):
    (tmp_path / "domyeon.toml").write_text("[figures]\nmin_font_px = 11\n")
    nested = tmp_path / "docs" / "figures" / "a"
    nested.mkdir(parents=True)
    assert find_config(nested).min_font_px == 11
    (tmp_path / "domyeon.toml").write_text("[figures]\nmin_font_px = 0\n")
    with pytest.raises(DomyeonError):
        find_config(nested)


def test_find_config_defaults_without_file(tmp_path):
    assert find_config(tmp_path) == Config()


def test_subset_parser_matches_supported_values():
    text = '# 설정\n[figures]\ndir = "img" # 위치\nmax_elements = 20\n\n[other]\nflag = true\n'
    assert parse_toml_subset(text) == {
        "figures": {"dir": "img", "max_elements": 20},
        "other": {"flag": True},
    }


@pytest.mark.parametrize("text", ["[figures", "x = [1]\n", "x 1\n", "[a]\n[a]\n"])
def test_subset_parser_rejects_other_forms(text):
    with pytest.raises(ValueError):
        parse_toml_subset(text)


def test_load_config_without_tomllib(tmp_path, monkeypatch):
    monkeypatch.setattr(config_module, "tomllib", None)
    (tmp_path / "domyeon.toml").write_text('[figures]\ndir = "img"\nmax_lanes = 4\n')
    loaded = load_config(tmp_path)
    assert (loaded.figures_dir, loaded.max_lanes) == ("img", 4)
    (tmp_path / "domyeon.toml").write_text("[figures\n")
    with pytest.raises(DomyeonError, match="읽을 수 없음"):
        load_config(tmp_path)
