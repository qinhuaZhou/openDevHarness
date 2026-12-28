"""Launch the checkout or a ZIP containing this file at its root."""
import sys
import zipfile
from pathlib import Path

from harness import __main__ as cli
from harness.scratch import demo_directory


def launch():
    archive = Path(sys.argv[0])
    if archive.is_dir() or sys.argv[1:2] in (["doctor"], ["verify"], ["eval"]):
        return cli.main()
    with demo_directory() as tmp, zipfile.ZipFile(archive) as bundle:
        for name in ("acceptance.py", "requirement.md", "broken.py", "fixed.py"):
            bundle.extract("example/" + name, tmp)
        cli.EXAMPLE = Path(tmp) / "example"
        return cli.main()


if __name__ == "__main__":
    sys.exit(launch())
