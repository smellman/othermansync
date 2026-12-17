"""Small HTTP layer: JSON requests and resumable, verified downloads."""

import hashlib
import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from importlib.metadata import version
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 256
RETRY_STATUSES = {408, 429, 500, 502, 503, 504}


class OthermanSyncError(Exception):
    """Base class for expected failures (network, missing files, bad data)."""


def file_md5(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "md5").hexdigest()


class HttpClient:
    def __init__(self, timeout: float = 60, retries: int = 4, backoff: float = 2):
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.user_agent = f"othermansync/{version('othermansync')}"

    def _open(self, url: str, headers: dict[str, str] | None = None):
        request = urllib.request.Request(
            url, headers={"User-Agent": self.user_agent, **(headers or {})}
        )
        return urllib.request.urlopen(request, timeout=self.timeout)

    def _retry(self, url: str, action):
        for attempt in range(self.retries + 1):
            try:
                return action()
            except (OSError, http.client.HTTPException, ValueError) as e:
                # HTTPError and URLError are both OSError subclasses.
                permanent = (
                    isinstance(e, urllib.error.HTTPError)
                    and e.code not in RETRY_STATUSES
                )
                if permanent or attempt == self.retries:
                    raise OthermanSyncError(f"{url}: {e}") from e
                delay = self.backoff * 2**attempt
                log.warning("%s: %s; retrying in %gs", url, e, delay)
                time.sleep(delay)

    def get_json(self, url: str) -> Any:
        def action():
            with self._open(url) as response:
                return json.load(response)

        return self._retry(url, action)

    def download(
        self, url: str, dest: Path, size: int | None = None, md5: str | None = None
    ) -> None:
        """Download url to dest.

        Data goes to "<dest>.part" first, which is resumed after an interruption
        and only renamed to dest once its size and MD5 have been checked.
        """
        part = dest.with_name(dest.name + ".part")

        def action():
            self._fetch(url, part, size)
            actual_size = part.stat().st_size
            if size is not None and actual_size < size:
                # Keep the partial file so that the next attempt resumes it.
                raise ValueError(f"got {actual_size} of {size} bytes")
            if (size is not None and actual_size != size) or (
                md5 and file_md5(part) != md5
            ):
                part.unlink()
                raise ValueError("downloaded file is corrupt")

        self._retry(url, action)
        part.replace(dest)

    def _fetch(self, url: str, part: Path, size: int | None) -> None:
        # Without a known size there is no way to tell whether a partial file is
        # already complete, so start over.
        offset = part.stat().st_size if size is not None and part.exists() else 0
        if size is not None and offset >= size:
            if offset == size and offset > 0:
                return
            offset = 0
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        with self._open(url, headers) as response:
            # A server that ignores Range answers 200 with the whole file.
            mode = "ab" if offset and response.status == 206 else "wb"
            with part.open(mode) as f:
                while chunk := response.read(CHUNK_SIZE):
                    f.write(chunk)
