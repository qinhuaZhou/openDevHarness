"""Scratch space for bundled trusted examples and local tests only."""
import os
import shutil
import stat
from tempfile import TemporaryDirectory
import uuid
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def demo_directory():
    if os.name != "nt":
        with TemporaryDirectory() as tmp:
            yield tmp
        return
    # Windows restricted tokens can lose access to mode 0700 directories.
    # Inherit the trusted working directory ACL for offline fixtures only.
    folder = Path.cwd() / ("odh-" + uuid.uuid4().hex)
    folder.mkdir()
    try:
        yield str(folder)
    finally:
        shutil.rmtree(folder, onerror=_retry_readonly)


def _retry_readonly(operation, path, error):
    if operation not in (os.remove, os.unlink) or not isinstance(error[1], PermissionError):
        raise error[1]
    os.chmod(path, stat.S_IWRITE)
    operation(path)
