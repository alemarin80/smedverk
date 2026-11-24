import re

from smedverk.evals import _marker_layout


def _labels(svg):
    return re.findall(r'<text class="axis" x="([\d.]+)" y="([\d.-]+)"( text-anchor="end")?>([^<]+)</text>', svg)


def test_changes_at_the_same_x_share_one_label():
    svg, T, H = _marker_layout([(100.0, "E07", "a"), (100.0, "E08", "b"), (100.0, "E09", "c")], 22, 190, 26, 640)
    assert [l[3] for l in _labels(svg)] == ["E07 E08 E09"]
    assert "E07: a; E08: b; E09: c" in svg


def test_close_labels_go_on_different_rows_and_the_chart_grows():
    svg, T, H = _marker_layout([(100.0, "E01", "a"), (110.0, "E02", "b"), (120.0, "E03", "c")], 22, 190, 26, 640)
    ys = {l[3]: float(l[1]) for l in _labels(svg)}
    assert len(set(ys.values())) == 3
    assert T > 22 and H - T == 190 - 22


def test_a_label_at_the_right_edge_stays_inside_the_chart():
    svg, _, _ = _marker_layout([(636.0, "E37", "x")], 22, 190, 26, 640)
    (x, _y, anchor, text), = _labels(svg)
    assert anchor and float(x) < 636
