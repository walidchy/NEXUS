"""Where the desktop, the documents and the other folders of a user are.

They need not be in the user's folder. With OneDrive the desktop on the screen is `OneDrive\\Desktop`, or `OneDrive\\Bureau`
where Windows speaks French, and what is written to `C:\\Users\\sara\\Desktop` is seen by nobody. Windows knows where they are.
"""

import os
import sys
from pathlib import Path
from uuid import UUID

USUAL = {
    "desktop": "Desktop",
    "documents": "Documents",
    "downloads": "Downloads",
    "pictures": "Pictures",
    "music": "Music",
    "videos": "Videos",
}
_KNOWN_TO_WINDOWS = {
    "desktop": UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641"),
    "documents": UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7"),
    "downloads": UUID("374DE290-123F-4565-9164-39C4925E467B"),
    "pictures": UUID("33E28130-4E1E-4676-835A-98395C3BC3BB"),
    "music": UUID("4BD8D571-6D19-48D3-BE97-422220080E43"),
    "videos": UUID("18989B1D-99B5-455B-841C-AB7C74E4DDFC"),
}
_THE_USER = UUID("5E6C858F-0E22-4760-9AFE-EA3317B67173")


def usual_folders(home: Path) -> dict[str, Path]:
    """The folders of the user whose own folder this is, by their English names in small letters."""
    folders = {name: home / title for name, title in USUAL.items()}
    if sys.platform == "darwin":
        folders["videos"] = home / "Movies"
    if sys.platform == "win32" and _place_of(_THE_USER) == home:
        folders |= {name: place for name, known in _KNOWN_TO_WINDOWS.items() if (place := _place_of(known))}
    return folders


def _place_of(folder: UUID) -> Path | None:
    """Where Windows has this folder now, or nothing when it has none."""
    if sys.platform != "win32":
        return None
    import ctypes

    found = ctypes.c_wchar_p()
    failed = ctypes.windll.shell32.SHGetKnownFolderPath(folder.bytes_le, 0, None, ctypes.byref(found))
    try:
        return Path(os.path.realpath(found.value)) if not failed and found.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)
