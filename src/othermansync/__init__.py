"""Mirror Otherman Records releases from archive.org to a local directory."""

from importlib.metadata import version

from .archive import ArchiveClient, ArchiveFile
from .http import HttpClient, OthermanSyncError
from .label import LabelClient, Release, ReleaseSummary, Track
from .sync import Mode, Syncer, SyncResult

__version__ = version("othermansync")

__all__ = [
    "ArchiveClient",
    "ArchiveFile",
    "HttpClient",
    "LabelClient",
    "Mode",
    "OthermanSyncError",
    "Release",
    "ReleaseSummary",
    "SyncResult",
    "Syncer",
    "Track",
    "__version__",
]
