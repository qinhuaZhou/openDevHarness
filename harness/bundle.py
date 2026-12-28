"""Reproducible, local-only source ZIP with an explicit file list."""
from io import BytesIO
from pathlib import Path
import re
import zipfile

from .quality import digest

ROOT = Path(__file__).resolve().parent.parent
MODULES = """__init__ __main__ adapters benchmark browser bundle claude console delivery demo_service doctor
form_contract gate knowledge knowledge_mcp live mr pair prd preflight probe project project_audit project_delivery project_gate
project_mr prototype quality receive rehearsal review_page runtime scanners scratch signer state test_environment trace ui_worker worker""".split()
TESTS = """adapters audit benchmark bundle claude console delivery flow gate generated knowledge live mr prd
pair preflight project project_gate prototype quality receive rehearsal review_page signer state environment trace""".split()
FILES = frozenset([
    "README.md", "README.zh-CN.md", "CONTRIBUTING.md", "CHANGELOG.md",
    "LICENSE", ".gitignore", ".gitlab-ci.yml", "__main__.py", "docs/README.md",
    *(f"docs/{lang}/{guide}.md" for lang in ("en", "zh-CN")
      for guide in ("quickstart", "architecture", "configuration", "deployment", "dependencies")),
    "harness/console.html", "harness/review.html", "harness/registration.cjs", "tests/__init__.py",
    "example/prototype.json", "example/registration.md", "example/registration.html",
    *("harness/" + name + ".py" for name in MODULES),
    *("tests/test_" + name + ".py" for name in TESTS),
    *("example/" + sub + name for sub in ("","intervals/","events/")
      for name in ("acceptance.py","requirement.md","fixed.py","broken.py")),
])
PATTERN = re.compile(rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:glpat-|sk-proj-)[a-zA-Z0-9_-]{16,}"
                     rb"|[A-Za-z]:[\\/]Users[\\/][^\s/\\]+[\\/]", re.I)


def collect(root):
    root = root.resolve()
    result = {}
    for name in sorted(FILES):
        source = root / name
        if (source.is_symlink() or source.resolve() != source or not source.is_file()
                or source.stat().st_size > 2**20):
            raise ValueError("Unsafe or missing source " + name)
        data = source.read_bytes()
        if b"\0" in data or PATTERN.search(data):
            raise ValueError("Review sensitive or binary content in " + name)
        data.decode("utf8")
        result[name] = data
    return result


def manifest(contents):
    return "".join(digest(data) + "  " + name + "\n"
                   for name, data in sorted(contents.items())).encode()


def bundle(root):
    contents = collect(root)
    contents["SHA256SUMS"] = manifest(contents)
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as package:
        for name, data in sorted(contents.items()):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            package.writestr(info, data)
    return stream.getvalue()


def verify(data):
    with zipfile.ZipFile(BytesIO(data)) as package:
        if package.namelist() != sorted(FILES | {"SHA256SUMS"}):
            raise ValueError("Unexpected source archive members")
        if any(info.file_size > 2**20 or info.compress_type != zipfile.ZIP_STORED
               or info.external_attr != 0o100644 << 16 for info in package.infolist()):
            raise ValueError("Invalid archive entry")
        expected = manifest({name:package.read(name) for name in FILES})
        if package.read("SHA256SUMS") != expected:
            raise ValueError("Source manifest mismatch")


def build(root=ROOT):
    data = bundle(root)
    verify(data)
    folder = root / "runs" / "packages"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder.absolute():
        raise ValueError("Unexpected package directory")
    target = folder / ("OpenDevHarness-" + digest(data)[:16] + ".zip")
    if target.is_symlink():
        raise ValueError("Unexpected package path")
    if not target.exists():
        with target.open("xb") as stream:
            stream.write(data)
    if target.read_bytes() != data:
        raise ValueError("Existing archive differs")
    return target, digest(data)


if __name__ == "__main__":
    target, checksum = build()
    print(target)
    print(checksum)
