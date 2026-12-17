"""Client for the release API of www.otherman-records.com."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from .http import HttpClient, OthermanSyncError

SITE_URL = "https://www.otherman-records.com"


@dataclass(frozen=True)
class ReleaseSummary:
    id: str
    artist: str
    title: str
    date: str  # "YYYY/MM/DD"


@dataclass(frozen=True)
class Track:
    title: str
    creator: str
    number: str
    url: str


@dataclass(frozen=True)
class Release(ReleaseSummary):
    archive_url: str
    jacket_url: str
    tags: tuple[str, ...]
    tracks: tuple[Track, ...]


def _artist(data: dict[str, Any]) -> str:
    """Join both artists; "artist_name" has no separator when the glue is empty."""
    first, second = (str(data.get(k) or "").strip() for k in ("artist1", "artist2"))
    if not second:
        return first or str(data.get("artist_name") or "").strip()
    glue = str(data.get("artist_glue") or "").strip() or "&"
    return f"{first} {glue} {second}"


def _summary_fields(data: dict[str, Any]) -> dict[str, str]:
    return {
        "id": data["id"],
        "artist": _artist(data),
        "title": data["title"].strip(),
        "date": data["date"],
    }


class LabelClient:
    def __init__(self, http: HttpClient | None = None, site_url: str = SITE_URL):
        self.http = http or HttpClient()
        self.api_url = f"{site_url}/index.php/api/releases"

    def list_releases(self) -> Iterator[ReleaseSummary]:
        """Yield every release, oldest first."""
        seen: set[str] = set()
        page = 0
        while True:
            data = self.http.get_json(f"{self.api_url}/list/{page}/sort/release-asc")
            try:
                # Releases are stored under "0", "1", ... next to "count".
                new = [
                    ReleaseSummary(**_summary_fields(item))
                    for item in data.values()
                    if isinstance(item, dict) and item["id"] not in seen
                ]
                count = data["count"]
            except (AttributeError, KeyError, TypeError) as e:
                raise OthermanSyncError(f"unexpected release list: {e!r}") from e
            yield from new
            seen.update(r.id for r in new)
            if len(seen) >= count:
                return
            if not new:
                raise OthermanSyncError(
                    f"release list ended early: got {len(seen)} of {count}"
                )
            page += 1

    def get_release(self, release_id: str) -> Release:
        data = self.http.get_json(f"{self.api_url}/id/{quote(release_id, safe='')}")
        try:
            return Release(
                **_summary_fields(data),
                archive_url=data.get("archive") or "",
                jacket_url=data.get("jacket") or "",
                tags=tuple(data.get("taglist") or ()),
                tracks=tuple(
                    Track(
                        title=t.get("title") or "",
                        creator=t.get("creator") or "",
                        number=t.get("track") or "",
                        url=t["url"],
                    )
                    for t in data["tracklist"]
                ),
            )
        except (AttributeError, KeyError, TypeError) as e:
            raise OthermanSyncError(f"{release_id}: unexpected data: {e!r}") from e
