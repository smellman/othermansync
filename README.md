# othermansync

A Python module and command that mirrors every release of
[Otherman Records](https://www.otherman-records.com/) from
[archive.org](https://archive.org/) to a local directory.

The list of releases comes from the label's website, and the files are downloaded
from archive.org. Run it again at any time to fetch only what is new.

This is an unofficial tool. Its design is inspired by
[bandcampsync](https://github.com/meeb/bandcampsync).

## Installation

Python 3.11 or later and [uv](https://docs.astral.sh/uv/) are required. The package
is not on PyPI yet, so install it from GitHub:

```console
$ uv tool install git+https://github.com/smellman/othermansync
```

## Usage

```console
$ othermansync ~/Music
```

The whole catalogue (114 releases as of December 2026) takes about 9 GB.

```console
$ othermansync --list                           # show all releases
$ othermansync --dry-run ~/Music                # show what would be downloaded
$ othermansync -r OTMN001 -r OTMN002 ~/Music    # only these releases
$ othermansync -i OTMN001 ~/Music               # everything except this one
```

| Option | Description |
| --- | --- |
| `-l`, `--list` | List all releases (tab separated) and exit |
| `-m`, `--mode` | What to download, see below (default: `tracks`) |
| `-r`, `--release ID` | Only sync this release (repeatable) |
| `-i`, `--ignore ID` | Skip this release (repeatable) |
| `-n`, `--dry-run` | Only show what would be done |
| `-f`, `--force` | Check the MD5 of every local file and replace those that differ |
| `-q`, `--quiet` | Only show problems |

The exit status is 1 if any release failed.

### Modes

| Mode | Files |
| --- | --- |
| `tracks` | The tracks, and the cover art as `cover.*` |
| `zip` | The file offered for download on the label's website, not extracted |
| `originals` | Every file the label uploaded to archive.org, including the zip |

`tracks` follows the track list on the label's website. If that list names the same
file twice, a track is missing and a warning is shown. This is currently the case
for OTMN098, where track 10 links to track 9. Use `zip` or `originals` for such a
release.

### Directory layout

The layout matches [bandcampsync](https://github.com/meeb/bandcampsync), so both can
share one music directory:

```
Music/
└── Hawawa/
    └── Bananafish EP/
        ├── .othermansync.json
        ├── cover.jpg
        ├── Hawawa - Bananafish EP - 01 ....mp3
        └── ...
```

- An existing artist directory is reused, even if its upper and lower case differ.
- If the release directory already exists and was not created by othermansync, it is
  left alone and `Title [ID]` is used instead.
- In the `zip` and `originals` modes, files keep their names from archive.org.

`.othermansync.json` records what was downloaded. Keep it: it lets you rename the
artist or release directory without downloading it again.

### How files are handled

- Downloads are checked against the size and MD5 published by archive.org.
- Interrupted downloads continue where they stopped on the next run.
- Files you edited, for example to change their tags, are not overwritten unless you
  use `--force`.
- Files you deleted are downloaded again. Use `--ignore` to leave out a release.
- Nothing is ever deleted from your directory.

## Library

```python
from othermansync import LabelClient, Mode, Syncer

for release in LabelClient().list_releases():
    print(release.id, release.artist, release.title)

result = Syncer("/path/to/music", Mode.TRACKS).sync(only=["OTMN001"])
print(result.downloaded, result.failed)
```

## Development

```console
$ git clone https://github.com/smellman/othermansync
$ cd othermansync
$ uv sync
$ uv run pytest
$ uv run ruff check
$ uv run ruff format
$ uv build
```

The tests run against a local server and do not access the network.

## License

BSD 3-Clause, see [LICENSE](LICENSE). This covers the code only. The music belongs to
its artists and has its own license terms; check each release before you share it.
