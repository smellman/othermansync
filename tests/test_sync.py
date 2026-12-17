import json

import pytest

from othermansync import LabelClient, OthermanSyncError
from othermansync.sync import STATE_FILENAME

A = "//www.archive.org/download"


@pytest.fixture
def release(sites, tmp_path):
    """A release that has every quirk seen in the label's real data."""
    sites.add_release(
        "OTMN001",
        title="Inner / Monster",
        tracks=[
            f"{A}/OTMN001/01 raw name.mp3",
            f"{A}/OTMN001/02%20%e9%9d%99.mp3",
            "://www.archive.org/download/OTMN001/03 broken scheme!!.mp3",
        ],
        jacket="//ia700403.us.archive.org/5/items/OTMN001/Jacket.JPG",
        archive=f"{A}/OTMN001/all.zip",
    )
    for name in ("01 raw name.mp3", "02 静.mp3", "03 broken scheme!!.mp3"):
        sites.files["OTMN001", name] = name.encode() * 1000
    sites.files["OTMN001", "Jacket.JPG"] = b"jpeg"
    sites.files["OTMN001", "all.zip"] = b"zip"
    sites.files["OTMN001", "01 raw name.ogg"] = b"ogg"
    sites.extra["OTMN001", "01 raw name.ogg"] = {"source": "derivative"}
    sites.files["OTMN001", "OTMN001_files.xml"] = b"xml"
    sites.extra["OTMN001", "OTMN001_files.xml"] = {"format": "Metadata"}
    return tmp_path / "Artist" / "Inner - Monster"


def names(directory):
    return {p.name for p in directory.iterdir()} - {STATE_FILENAME}


FIRST = "Artist - Inner - Monster - 01 raw name.mp3"
TRACKS = {
    FIRST,
    "Artist - Inner - Monster - 02 静.mp3",
    "Artist - Inner - Monster - 03 broken scheme!!.mp3",
}
ORIGINALS = {"01 raw name.mp3", "02 静.mp3", "03 broken scheme!!.mp3"}


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("tracks", TRACKS | {"cover.jpg"}),
        ("zip", {"all.zip"}),
        ("originals", ORIGINALS | {"Jacket.JPG", "all.zip"}),
    ],
)
def test_modes(release, make_syncer, mode, expected):
    result = make_syncer(mode).sync()
    assert not result.failed
    assert names(release) == expected


def test_second_run_downloads_nothing(sites, release, make_syncer):
    make_syncer().sync()
    sites.requests.clear()
    result = make_syncer().sync()
    assert (result.downloaded, result.unchanged) == ([], 4)
    assert not sites.downloads()


def test_interrupted_download_is_resumed(sites, release, make_syncer):
    sites.truncate_once.add("01 raw name.mp3")
    result = make_syncer().sync()
    assert not result.failed
    data = sites.files["OTMN001", "01 raw name.mp3"]
    assert (release / FIRST).read_bytes() == data
    ranges = [r for path, r in sites.downloads() if "01%20raw" in path]
    assert ranges == [None, f"bytes={len(data) // 2}-"]


def test_corrupt_download_is_rejected(sites, release, make_syncer):
    sites.extra["OTMN001", "01 raw name.mp3"] = {"md5": "0" * 32}
    result = make_syncer().sync()
    assert "corrupt" in result.failed["OTMN001"]
    assert not names(release)


def test_local_edits_are_kept_unless_forced(sites, release, make_syncer):
    make_syncer().sync()
    track = release / FIRST
    track.write_bytes(b"retagged")
    assert make_syncer().sync().downloaded == []

    # Still kept when the file also changes on archive.org.
    sites.files["OTMN001", "01 raw name.mp3"] = b"new upload"
    result = make_syncer().sync()
    assert (result.kept, result.downloaded) == ([track], [])
    assert track.read_bytes() == b"retagged"

    assert make_syncer(force=True).sync().downloaded == [track]
    assert track.read_bytes() == b"new upload"


def test_unedited_file_is_updated(sites, release, make_syncer):
    make_syncer().sync()
    sites.files["OTMN001", "01 raw name.mp3"] = b"new upload"
    make_syncer().sync()
    assert (release / FIRST).read_bytes() == b"new upload"


def test_renamed_directory_is_recognized(release, make_syncer, tmp_path):
    make_syncer().sync()
    (tmp_path / "Someone").mkdir()
    release.rename(tmp_path / "Someone" / "my name")
    assert make_syncer().sync().downloaded == []
    assert not release.exists()


def test_damaged_state_is_rebuilt(release, make_syncer):
    make_syncer().sync()
    (release / STATE_FILENAME).write_text("{")
    assert make_syncer().sync().downloaded == []
    state = json.loads((release / STATE_FILENAME).read_text(encoding="utf-8"))
    assert {f["path"] for f in state["files"].values()} == TRACKS | {"cover.jpg"}


def test_dry_run_writes_nothing(sites, release, make_syncer, tmp_path):
    result = make_syncer(dry_run=True).sync()
    assert len(result.downloaded) == 4
    assert not sites.downloads()
    assert list(tmp_path.iterdir()) == []


def test_selection_and_failure_isolation(sites, release, make_syncer):
    sites.add_release("GONE", tracks=[f"{A}/GONE/1.mp3"])  # not on archive.org
    sites.add_release("LAST", tracks=[f"{A}/LAST/1.mp3"])
    sites.files["LAST", "1.mp3"] = b"last"
    result = make_syncer().sync(ignore=["OTMN001"])
    assert set(result.failed) == {"GONE"}
    assert [p.parent.name for p in result.downloaded] == ["Title"]
    result = make_syncer().sync(only=["LAST", "TYPO"])
    assert (result.unchanged, set(result.failed)) == (1, {"TYPO"})


def test_track_listed_twice_is_reported(sites, make_syncer, caplog):
    sites.add_release("DUP", tracks=[f"{A}/DUP/9.mp3", f"{A}/DUP/9.mp3"])
    sites.files["DUP", "9.mp3"] = b"nine"
    sites.files["DUP", "10.mp3"] = b"ten"
    assert len(make_syncer().sync().downloaded) == 1
    assert "track 2 to '9.mp3'" in caplog.text


def test_list_releases_pages_and_joins_artists(sites):
    for i, glue in enumerate(["", "vs", ""]):
        sites.add_release(
            f"R{i}", tracks=[], artist2="" if i == 0 else "B", artist_glue=glue
        )
    releases = list(LabelClient(site_url=sites.url).list_releases())
    assert [(r.id, r.artist) for r in releases] == [
        ("R0", "Artist"),
        ("R1", "Artist vs B"),
        ("R2", "Artist & B"),
    ]


def test_unknown_release_is_an_error(sites):
    with pytest.raises(OthermanSyncError, match="404"):
        LabelClient(site_url=sites.url).get_release("NOPE")


def test_shares_artist_directory_with_bandcampsync(release, make_syncer, tmp_path):
    (tmp_path / "ARTIST" / "Other").mkdir(parents=True)
    make_syncer().sync()
    assert names(tmp_path / "ARTIST" / "Inner - Monster") == TRACKS | {"cover.jpg"}
    assert not release.parent.exists()


def test_foreign_release_directory_is_left_alone(release, make_syncer):
    release.mkdir(parents=True)
    (release / "bandcamp_item_id.txt").write_text("1")
    for _ in range(2):
        make_syncer().sync()
    assert names(release) == {"bandcamp_item_id.txt"}
    other = release.with_name("Inner - Monster [OTMN001]")
    assert names(other) == TRACKS | {"cover.jpg"}
    assert len(list(release.parent.iterdir())) == 2


def test_directory_is_reused_after_first_download_fails(sites, release, make_syncer):
    sites.extra["OTMN001", "01 raw name.mp3"] = {"md5": "0" * 32}
    assert make_syncer().sync().failed
    sites.extra.clear()
    assert not make_syncer().sync(only=["OTMN001"]).failed
    assert TRACKS <= names(release)
    assert len(list(release.parent.iterdir())) == 1


def test_corrected_title_does_not_download_again(sites, release, make_syncer):
    make_syncer().sync()
    sites.releases["OTMN001"]["tracklist"][0]["title"] = "01 corrected"
    assert make_syncer().sync().downloaded == []
