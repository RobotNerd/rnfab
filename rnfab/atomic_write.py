"""Write a file whole, so a failure leaves the old content and no stray file."""

import contextlib
import os
import stat
import tempfile

# What a new file gets when the caller gives no mode.
DEFAULT_MODE = 0o644


def write_file_atomically(path, data, mode=None):
    """Replace the file with `data`, written to a new file in the same folder first.

    An existing file keeps its permissions. A new file gets `mode`, or the default. The new file's name is
    unpredictable and made exclusively, so it never opens or follows anything already there.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        permissions = stat.S_IMODE(path.stat().st_mode)
    except OSError:
        permissions = DEFAULT_MODE if mode is None else mode
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.chmod(name, permissions)
        os.replace(name, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name)
        raise


def create_file_exclusively(path, data, mode):
    """Create the file whole with `data`. Anything already at the path, even a dangling link, raises FileExistsError."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.chmod(name, mode)
        # A hard link, unlike a rename, never replaces what is at the path.
        os.link(name, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name)
