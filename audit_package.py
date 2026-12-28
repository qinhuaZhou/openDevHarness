"""Check local package evidence against this trusted checkout. No publication."""
import ast
from io import BytesIO
import json
import re
import sys
import zipfile

from harness.bundle import ROOT, bundle, verify
from harness.quality import digest
from verify_package import plan


def dependencies(data):
    python, node = set(), set()
    with zipfile.ZipFile(BytesIO(data)) as package:
        for name in package.namelist():
            if name.endswith(".py"):
                for stmt in ast.walk(ast.parse(package.read(name), filename=name)):
                    if isinstance(stmt, ast.Import):
                        python.update(alias.name.partition(".")[0] for alias in stmt.names)
                    elif isinstance(stmt, ast.ImportFrom) and not stmt.level:
                        python.add(stmt.module.partition(".")[0])
            elif name.endswith(".cjs"):
                source = package.read(name).decode("utf8")
                node.update(re.findall(r"""\brequire\s*\(\s*['"]([^'"]+)['"]\s*\)""", source))
    local = {"harness", "acceptance", "solution"}
    return dict(python_stdlib=sorted(python & sys.stdlib_module_names),
                python_local=sorted(python & local),
                python_unclassified=sorted(python - sys.stdlib_module_names - local),
                node_requires=sorted(node))


def validate_results(report, checksum, groups):
    if (not isinstance(report, dict) or report.get("sha256") != checksum
            or report.get("passed") is not True or not isinstance(report.get("groups"), list)):
        raise ValueError("Missing, unsuccessful or unrelated regression report")
    expected = {tuple(names): count for names, count in groups}
    total = sum(expected.values())
    for row in report["groups"]:
        if not isinstance(row, dict) or not isinstance(row.get("modules"), list) or not all(
                isinstance(name, str) for name in row["modules"]):
            raise ValueError("Invalid regression group")
        count = expected.pop(tuple(row["modules"]), None)
        if (count is None or row.get("passed") is not True or row.get("rebuilt") is not True
                or any(type(row.get(key)) is not int or row[key] != value
                       for key, value in (("expected", count), ("tests", count), ("exit_code", 0)))):
            raise ValueError("Unexpected, duplicate or unsuccessful regression group")
    if expected or type(report.get("tests")) is not int or report["tests"] != total:
        raise ValueError("Incomplete regression coverage")
    return total


def audit():
    source = bundle(ROOT)
    checksum = digest(source)
    archive = ROOT / "runs" / "packages" / ("OpenDevHarness-" + checksum[:16] + ".zip")
    report = archive.with_suffix(".regression.json")
    for path in (archive, report):
        if path.resolve() != path or not path.is_file():
            raise ValueError("Missing or unexpected path for " + path.name)
    data = archive.read_bytes()
    if data != source:
        raise ValueError("Archive differs from checkout")
    verify(data)
    groups = plan()
    total = validate_results(json.loads(report.read_text(encoding="utf8")), checksum, groups)
    imports = dependencies(data)
    unknown = set(imports["node_requires"]) - {"node:assert/strict", "node:vm", "node:crypto", "playwright"}
    return dict(sha256=checksum, groups=len(groups), tests=total, dependencies=imports,
                dependency_review_required=bool(unknown or imports["python_unclassified"]),
                external_scans_verified=False, publication_authorized=False)


if __name__ == "__main__":
    try:
        result = audit()
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print("BLOCKED", exc, file=sys.stderr)
        raise SystemExit(1)
    print(json.dumps(result, indent=2))
    raise SystemExit(int(result["dependency_review_required"]))
