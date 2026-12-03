"""Tests for draw_digit.py's image preprocessing and reply parsing (NAN-80).

    python -m pytest software/programs/test_draw_digit.py
"""

from draw_digit import CANVAS, SIZE, parse_reply, preprocess


def blank():
    return [0] * (CANVAS * CANVAS)


def fill(ink, top, left, h, w):
    for r in range(top, top + h):
        for c in range(left, left + w):
            ink[r * CANVAS + c] = 1


def bbox(pixels):
    lit = [k for k, v in enumerate(pixels) if v]
    rows = [k // SIZE for k in lit]
    cols = [k % SIZE for k in lit]
    return min(rows), max(rows), min(cols), max(cols)


def test_empty_drawing_is_all_zero():
    assert preprocess(blank()) == [0] * 784


def test_solid_square_scales_to_20_and_centers():
    ink = blank()
    fill(ink, 10, 30, 100, 100)          # small, off-center square
    out = preprocess(ink)
    assert len(out) == 784 and max(out) == 255 and min(out) == 0
    top, bottom, left, right = bbox(out)
    assert (bottom - top + 1, right - left + 1) == (20, 20)
    assert (top, left) == (4, 4)          # centered: 4 + 20 + 4 = 28


def test_tall_stroke_keeps_aspect_ratio():
    ink = blank()
    fill(ink, 20, 200, 200, 40)           # 5:1 vertical bar, near the edge
    top, bottom, left, right = bbox(preprocess(ink))
    assert bottom - top + 1 == 20
    assert right - left + 1 == 4
    assert abs((left + right) / 2 - 13.5) <= 1   # horizontally centered


def test_parse_reply():
    assert parse_reply("DIGIT=7 NPU=1234 CPU=56789\n") == (7, 1234, 56789)
    assert parse_reply("READY\n") is None
    assert parse_reply("DIGIT=x NPU=1 CPU=2") is None
