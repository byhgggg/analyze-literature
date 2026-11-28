"""Create a private build location without exporting a Windows private DACL."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import shutil
import stat
import tempfile


@contextmanager
def staging_directory(parent, prefix):
    """Yield a random sibling that can be renamed into a new published destination.

    Windows gives mode-0700 temporary directories a private DACL that persists
    after rename. A normal mkdir inherits the destination parent's ACL instead.
    Unix keeps TemporaryDirectory's restricted mode while the build is in flight.
    """
    parent = Path(parent).resolve()
    if os.name != "nt":
        with tempfile.TemporaryDirectory(prefix=prefix, dir=parent) as name:
            yield Path(name)
        return

    for _ in range(20):
        stage = parent / f"{prefix}{secrets.token_hex(12)}"
        try:
            os.mkdir(stage)  # default Windows creation inherits the parent's DACL
            break
        except FileExistsError:
            continue
    else:
        raise FileExistsError("Could not reserve a unique publishing directory")
    try:
        yield stage
    finally:
        try:
            metadata = stage.lstat()
        except FileNotFoundError:
            pass  # The complete stage was renamed to its published destination.
        else:
            # st_file_attributes exists on Windows 3.10+. Reject all reparse
            # points, including junctions on Python versions without is_junction.
            reparse = (getattr(metadata, "st_file_attributes", 0)
                       & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
            if (stat.S_ISLNK(metadata.st_mode) or reparse
                    or stage.resolve().parent != parent):
                raise OSError(f"Unsafe publishing-stage cleanup target: {stage}")
            shutil.rmtree(stage)
