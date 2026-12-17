import pytest

from othermansync.naming import MAX_BYTES, name_key, safe_filename, track_filename


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("01 Track (A Remix).mp3", "01 Track (A Remix).mp3"),
        ("../../etc/passwd", "..-..-etc-passwd"),
        ("..", "_"),
        ("", "_"),
        ('a:b*c?"d".mp3', "a-b-c--d-.mp3"),
    ],
)
def test_safe_filename(name, expected):
    assert safe_filename(name) == expected


def test_long_names_keep_their_extension():
    name = safe_filename("静" * 200 + ".mp3")
    assert name.endswith("静.mp3")
    assert len(name.encode()) <= MAX_BYTES


@pytest.mark.parametrize(
    ("number", "title", "expected"),
    [
        (1, "01 Ca5 - cyberSP", "01 Ca5 - cyberSP"),
        (1, "1. Song", "01 Song"),
        (1, "01.Song", "01 Song"),
        (1, "01 - Song", "01 Song"),
        (1, "01 ...", "01 ..."),
        (6, "3 little words", "06 3 little words"),
        (1, "100 Hours", "01 100 Hours"),
        (1, "1", "01 1"),
        (1, "01 the artist - Song", "01 Song"),
        (12, "What / Why?", "12 What - Why-"),
    ],
)
def test_track_filename(number, title, expected):
    name = track_filename("The Artist", "Album", number, title, ".mp3")
    assert name == f"The Artist - Album - {expected}.mp3"


def test_name_key_ignores_case_and_normalization():
    assert name_key("すてらべえ DJ") == name_key("すてらへ\u3099え dj")
