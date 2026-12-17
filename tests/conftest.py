import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import pytest

from othermansync import ArchiveClient, HttpClient, LabelClient, Syncer


class FakeSites:
    """Serves both the label API and archive.org from one local server."""

    def __init__(self):
        self.releases = {}
        self.files = {}  # (identifier, name) -> bytes
        self.extra = {}  # (identifier, name) -> metadata overrides
        self.requests = []  # (path, Range header)
        self.truncate_once = set()  # names whose next response is cut in half
        self.page_size = 2

    def add_release(self, id, *, tracks, jacket="", archive="", **fields):
        self.releases[id] = {
            "id": id,
            "artist1": "Artist",
            "artist2": "",
            "artist_glue": "",
            "artist_name": "Artist",
            "title": "Title",
            "date": "2010/01/30",
            "taglist": ["breakcore"],
            "archive": archive,
            "jacket": jacket,
            "tracklist": [
                {"title": unquote(u.rsplit("/", 1)[-1].removesuffix(".mp3")), "url": u}
                for u in tracks
            ],
            **fields,
        }

    def downloads(self):
        return [r for r in self.requests if r[0].startswith("/download/")]

    def respond(self, path):
        parts = path.strip("/").split("/")
        if path.startswith("/index.php/api/releases/list/"):
            start = int(parts[4]) * self.page_size
            page = list(self.releases.values())[start : start + self.page_size]
            return {"count": len(self.releases), **dict(enumerate(page))}
        if path.startswith("/index.php/api/releases/id/"):
            return self.releases.get(parts[4])
        if path.startswith("/metadata/"):
            files = [
                {
                    "name": name,
                    "source": "original",
                    "format": "VBR MP3",
                    "size": str(len(body)),
                    "md5": hashlib.md5(body).hexdigest(),
                    **self.extra.get((item, name), {}),
                }
                for (item, name), body in self.files.items()
                if item == parts[1]
            ]
            return {"files": files} if files else {}
        if path.startswith("/download/"):
            return self.files.get((parts[1], unquote(parts[2])))
        return None


@pytest.fixture
def sites():
    fake = FakeSites()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            range_header = self.headers.get("Range")
            fake.requests.append((self.path, range_header))
            body = fake.respond(self.path)
            if body is None:
                self.send_error(404)
                return
            status = 200
            if isinstance(body, dict):
                body = json.dumps(body).encode()
            elif range_header:
                status = 206
                body = body[int(range_header.removeprefix("bytes=").rstrip("-")) :]
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            name = unquote(self.path.rsplit("/", 1)[-1])
            if name in fake.truncate_once:
                fake.truncate_once.remove(name)
                body = body[: len(body) // 2]
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fake.url = f"http://127.0.0.1:{server.server_port}"
    yield fake
    server.shutdown()
    server.server_close()


@pytest.fixture
def make_syncer(sites, tmp_path):
    def make(mode="tracks", **options):
        http = HttpClient(retries=2, backoff=0)
        return Syncer(
            tmp_path,
            mode,
            http=http,
            label=LabelClient(http, sites.url),
            archive=ArchiveClient(http, sites.url),
            **options,
        )

    return make
