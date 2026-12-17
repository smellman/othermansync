"""Mirror releases into a local directory."""

import json
import logging
from collections.abc import Collection
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from .archive import ArchiveClient, ArchiveFile, find_file
from .http import HttpClient, OthermanSyncError, file_md5
from .label import LabelClient, Release, ReleaseSummary
from .naming import name_key, safe_filename, safe_name, track_filename

log = logging.getLogger(__name__)

STATE_FILENAME = ".othermansync.json"


class Mode(StrEnum):
    TRACKS = "tracks"  # tracks and cover art
    ZIP = "zip"  # the archive offered for download on the label's site
    ORIGINALS = "originals"  # every file the label uploaded


@dataclass
class SyncResult:
    downloaded: list[Path] = field(default_factory=list)
    unchanged: int = 0
    kept: list[Path] = field(default_factory=list)  # local changes left alone
    failed: dict[str, str] = field(default_factory=dict)  # release id -> error


class Syncer:
    """Mirror releases into media_dir, as "Artist/Title/Artist - Title - 01 Track.mp3".

    Each release directory has a state file with the MD5 of every file that was
    downloaded. It makes repeated runs cheap, and tells files edited by the user
    (e.g. retagged) apart from files that changed on archive.org.
    """

    def __init__(
        self,
        media_dir: Path | str,
        mode: Mode = Mode.TRACKS,
        *,
        dry_run: bool = False,
        force: bool = False,
        label: LabelClient | None = None,
        archive: ArchiveClient | None = None,
        http: HttpClient | None = None,
    ):
        http = http or HttpClient()
        self.http = http
        self.media_dir = Path(media_dir)
        self.mode = Mode(mode)
        self.dry_run = dry_run
        self.force = force
        self.label = label or LabelClient(http)
        self.archive = archive or ArchiveClient(http)

    def sync(
        self, only: Collection[str] = (), ignore: Collection[str] = ()
    ) -> SyncResult:
        """Sync all releases, or those in only, except those in ignore.

        A release that fails is recorded in the result and does not stop the rest.
        """
        result = SyncResult()
        releases = list(self.label.list_releases())
        for unknown in sorted(set(only) - {r.id for r in releases}):
            result.failed[unknown] = "no such release"
            log.error("%s: no such release", unknown)
        selected = [
            r for r in releases if (not only or r.id in only) and r.id not in ignore
        ]
        directories = self._find_directories()
        for n, summary in enumerate(selected, 1):
            log.info(
                "(%d/%d) %s: %s - %s",
                n,
                len(selected),
                summary.id,
                summary.artist,
                summary.title,
            )
            try:
                self._sync_release(summary, directories.get(summary.id), result)
            except (OthermanSyncError, OSError) as e:
                log.error("%s: %s", summary.id, e)
                result.failed[summary.id] = str(e)
        return result

    def _find_directories(self) -> dict[str, Path]:
        """Map release ids to existing directories, even if they were renamed."""
        found = {}
        for path in sorted(self.media_dir.glob(f"*/*/{STATE_FILENAME}")):
            release_id = _read_state(path.parent).get("id")
            if release_id:
                found[release_id] = path.parent
        return found

    def _new_directory(self, release: Release) -> Path:
        """Choose "Artist/Title" without touching directories of other tools."""
        artist = safe_name(release.artist)
        if self.media_dir.is_dir() and not (self.media_dir / artist).is_dir():
            # Join an existing artist directory even if its spelling differs a bit.
            for path in sorted(self.media_dir.iterdir()):
                if name_key(path.name) == name_key(artist) and path.is_dir():
                    artist = path.name
                    break
        parent = self.media_dir / artist
        title = safe_name(release.title)
        existing = (
            {name_key(p.name): p for p in parent.iterdir()} if parent.is_dir() else {}
        )
        taken = existing.get(name_key(title))
        if taken is None:
            return parent / title
        if (taken / STATE_FILENAME).exists() and not _read_state(taken).get("id"):
            return taken  # Ours, but the state file is damaged.
        return parent / safe_name(release.title, f" [{release.id}]")

    def _sync_release(
        self, summary: ReleaseSummary, directory: Path | None, result: SyncResult
    ) -> None:
        release = self.label.get_release(summary.id)
        # The label uses its release ids as archive.org identifiers.
        wanted = self._select(release, self.archive.get_files(release.id))
        if directory is None:
            directory = self._new_directory(release)
        # Remote file name -> {"path": local file name, "md5": ...}
        known: dict[str, dict[str, str]] = _read_state(directory).get("files", {})

        for local_name, remote in wanted.items():
            entry = known.get(remote.name, {})
            # Stick to the first name if the label corrects a title later.
            local_name = entry.get("path", local_name)
            path = directory / local_name
            if path.exists():
                status = self._compare(path, remote, entry.get("md5"))
                if status == "same":
                    result.unchanged += 1
                    if remote.md5 and entry.get("md5") != remote.md5:
                        known[remote.name] = {"path": local_name, "md5": remote.md5}
                        self._write_state(directory, release, known)
                    continue
                if status == "modified" and not self.force:
                    log.warning("%s: differs from archive.org, keeping it", path)
                    result.kept.append(path)
                    continue
            if self.dry_run:
                log.info("would download %s", path)
            else:
                log.info("downloading %s", path)
                if not directory.exists():
                    # Claim the directory first, so that an interrupted run is
                    # recognized and resumed.
                    directory.mkdir(parents=True)
                    self._write_state(directory, release, known)
                self.http.download(remote.url, path, remote.size, remote.md5)
                known[remote.name] = {
                    "path": local_name,
                    "md5": remote.md5 or file_md5(path),
                }
                self._write_state(directory, release, known)
            result.downloaded.append(path)

    def _select(
        self, release: Release, files: dict[str, ArchiveFile]
    ) -> dict[str, ArchiveFile]:
        """Return the files to mirror, keyed by local file name."""
        if self.mode is Mode.ORIGINALS:
            return {safe_filename(f.name): f for f in files.values() if f.is_upload}
        if self.mode is Mode.ZIP:
            file = _require_file(files, release.archive_url)
            return {safe_filename(file.name): file}

        wanted: dict[str, ArchiveFile] = {}
        for number, track in enumerate(release.tracks, 1):
            file = _require_file(files, track.url)
            if file in wanted.values():
                log.warning(
                    "%s: the label links track %d to %r, which is another track; "
                    "try --mode zip or originals to get it",
                    release.id,
                    number,
                    file.name,
                )
                continue
            name = track_filename(
                release.artist,
                release.title,
                number,
                track.title,
                Path(file.name).suffix.lower(),
            )
            wanted[name] = file
        # Some releases have no cover art on archive.org.
        cover = find_file(files, release.jacket_url)
        if cover:
            # Music players pick up "cover.*" automatically.
            wanted["cover" + Path(cover.name).suffix.lower()] = cover
        else:
            log.info("%s: no cover art on archive.org", release.id)
        return wanted

    def _compare(self, path: Path, remote: ArchiveFile, known: str | None) -> str:
        """Return "same", "outdated" (changed remotely) or "modified" (locally)."""
        if not self.force and known and known == remote.md5:
            return "same"  # Downloaded earlier; local edits are fine.
        if remote.md5 is None:
            return "same" if path.stat().st_size == remote.size else "modified"
        local = file_md5(path)
        if local == remote.md5:
            return "same"
        return "outdated" if local == known else "modified"

    def _write_state(
        self, directory: Path, release: Release, known: dict[str, dict[str, str]]
    ) -> None:
        if self.dry_run:
            return
        state = {
            "id": release.id,
            "artist": release.artist,
            "title": release.title,
            "date": release.date,
            "tags": release.tags,
            "files": known,
        }
        path = directory / STATE_FILENAME
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(
            json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(path)


def _require_file(files: dict[str, ArchiveFile], url: str) -> ArchiveFile:
    file = find_file(files, url)
    if file is None:
        raise OthermanSyncError(f"not found on archive.org: {url!r}")
    return file


def _read_state(directory: Path) -> dict:
    try:
        state = json.loads((directory / STATE_FILENAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as e:
        log.warning("%s: ignoring damaged state file: %s", directory, e)
        return {}
    return state if isinstance(state, dict) else {}
