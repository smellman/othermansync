"""Command line interface."""

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .http import OthermanSyncError
from .label import LabelClient
from .sync import Mode, Syncer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="othermansync",
        description="Mirror Otherman Records releases from archive.org.",
    )
    parser.add_argument(
        "directory", nargs="?", type=Path, help="directory to store releases in"
    )
    parser.add_argument(
        "-l", "--list", action="store_true", help="list all releases and exit"
    )
    parser.add_argument(
        "-m",
        "--mode",
        choices=[m.value for m in Mode],
        default=Mode.TRACKS.value,
        help="what to download: tracks and cover art, the release zip, or every "
        "file the label uploaded (default: %(default)s)",
    )
    parser.add_argument(
        "-r",
        "--release",
        action="append",
        default=[],
        metavar="ID",
        help="only sync this release, e.g. OTMN001 (repeatable)",
    )
    parser.add_argument(
        "-i",
        "--ignore",
        action="append",
        default=[],
        metavar="ID",
        help="skip this release (repeatable)",
    )
    parser.add_argument(
        "-n", "--dry-run", action="store_true", help="only show what would be done"
    )
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="check the MD5 of every local file and replace those that differ, "
        "including files you edited",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="only show problems")
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.list and args.directory is None:
        parser.error("a directory is required unless --list is given")
    logging.basicConfig(
        level=logging.WARNING if args.quiet else logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    try:
        if args.list:
            for r in LabelClient().list_releases():
                print(f"{r.id}\t{r.date}\t{r.artist}\t{r.title}")
            return 0
        syncer = Syncer(
            args.directory, Mode(args.mode), dry_run=args.dry_run, force=args.force
        )
        result = syncer.sync(only=args.release, ignore=args.ignore)
    except OthermanSyncError as e:
        print(f"othermansync: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("othermansync: interrupted, run again to resume", file=sys.stderr)
        return 130
    if not args.quiet:
        verb = "to download" if args.dry_run else "downloaded"
        print(
            f"{len(result.downloaded)} {verb}, {result.unchanged} unchanged, "
            f"{len(result.kept)} kept, {len(result.failed)} releases failed"
        )
    return 1 if result.failed else 0
