"""Turn remote names into safe local file and directory names."""

import re
import unicodedata

MAX_BYTES = 200  # Most file systems allow 255; leave room for ".part".

_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')


def safe_name(name: str, suffix: str = "") -> str:
    """Return name + suffix as a single path component valid on any platform."""
    name = re.sub(r"\s+", " ", _UNSAFE.sub("-", name))
    limit = MAX_BYTES - len(suffix.encode())
    name = name.encode()[:limit].decode(errors="ignore").strip()
    if not suffix:
        name = name.rstrip(". ")
    return (name or "_") + suffix


def safe_filename(name: str) -> str:
    stem, dot, extension = name.rpartition(".")
    if not stem or not extension or len(extension) > 10:
        return safe_name(name)
    return safe_name(stem, dot + _UNSAFE.sub("-", extension))


def name_key(name: str) -> str:
    """Names with the same key are treated as the same directory.

    bandcampsync decomposes characters such as "べ", so compare normalized names.
    """
    return unicodedata.normalize("NFKD", name).casefold()


def track_filename(
    artist: str, album: str, number: int, title: str, extension: str
) -> str:
    """Follow Bandcamp's naming: "Artist - Album - 01 Title.mp3"."""
    # Most titles repeat the track number ("01 Title", "1. Title", "01 - Title").
    # Only strip the right number: "3 little words" is track 6.
    title = title.strip()
    title = re.sub(rf"^0*{number}(?:\.(?!\.)\s*|\s+-\s+|\s+)(?=\S)", "", title)
    # Some also repeat the release artist.
    prefix = f"{artist} - "
    if title.casefold().startswith(prefix.casefold()) and len(title) > len(prefix):
        title = title[len(prefix) :]
    return safe_name(f"{artist} - {album} - {number:02d} {title}", extension)
