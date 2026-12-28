from io import BytesIO
from pathlib import Path
import subprocess
import sys
import unittest
import zipfile

from harness import bundle
from harness.scratch import demo_directory


class Package(unittest.TestCase):
    def test_source_inventory(self):
        for folder in ("harness", "tests"):
            for path in (bundle.ROOT / folder).glob("*.py"):
                self.assertIn(path.relative_to(bundle.ROOT).as_posix(), bundle.FILES)

    def test_reproducible_and_launch(self):
        data = bundle.bundle(bundle.ROOT)
        self.assertEqual(data, bundle.bundle(bundle.ROOT))
        bundle.verify(data)
        with demo_directory() as tmp:
            path = Path(tmp).resolve() / "demo.zip"
            path.write_bytes(data)
            result = subprocess.run([sys.executable, "-I", "-B", path, "demo"],
                                    cwd=tmp, capture_output=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b"Round 1: PASS", result.stdout)
            with zipfile.ZipFile(path) as package:
                self.assertTrue(all(not name.startswith(("runs/","handoff/","odh-",".env"))
                                    for name in package.namelist()))

    def test_reject_injected_member(self):
        stream = BytesIO(bundle.bundle(bundle.ROOT))
        with zipfile.ZipFile(stream, "a") as package:
            package.writestr("runs/extra", b"example")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            bundle.verify(stream.getvalue())

    def test_sensitive_marker(self):
        for marker in (b"-----BEGIN " + b"EC PRIVATE KEY-----", b"glpat-" + b"x"*30,
                       b"C:" + b"/Users/example/secret"):
            self.assertTrue(bundle.PATTERN.search(marker))
