from domyeon.config import Config
from domyeon.figure.legibility import check_legibility, measure


def svg(width, body):
    return f'<svg xmlns="x" width="{width}px" viewBox="0 0 {width} 300">{body}</svg>'


LABELS = '<div style="font-size: 0"><div style="font-size: 16px">a</div></div>' * 3
FALLBACK = '<text font-size="10px" x="50%" y="100%">Text is not SVG</text>'


def test_measure_uses_most_common_size():
    assert measure(svg(483, LABELS + FALLBACK)) == (483.0, 16.0)
    assert measure('<svg width="200"><text font-size="12px"/></svg>') == (200.0, 12.0)
    assert measure("<svg></svg>") == (0.0, 0.0)


def test_narrow_figure_is_ok_and_wide_figure_warns(tmp_path):
    path = tmp_path / "a.svg"
    path.write_text(svg(600, LABELS))
    (found,) = check_legibility(path, Config())
    assert (found.level, found.message) == (
        "ok",
        "본문 폭 720px 에서 글자 약 16.0px (그림 폭 600px)",
    )
    path.write_text(svg(1600, LABELS))
    (found,) = check_legibility(path, Config())
    assert found.level == "warn"
    assert "글자 약 7.2px (그림 폭 1600px): 최소 9px 미만" in found.message
    path.write_text("out")
    assert [f.level for f in check_legibility(path, Config())] == ["warn"]
