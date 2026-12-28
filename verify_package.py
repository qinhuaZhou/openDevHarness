"""Workspace-only regression runner. Only tests an archive rebuilt from this checkout."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
import zipfile

from harness.bundle import ROOT, TESTS, build
from harness.scratch import demo_directory
from harness.state import atomic_write


def ids(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from ids(item)
        else:
            yield item.id()


def plan():
    groups = [["project_gate", "signer"], ["receive", "mr", "project", "rehearsal"],
              ["delivery", "flow", "generated", "environment", "gate"]]
    groups.append(sorted(set(TESTS) - set(sum(groups, []))))
    loader = unittest.TestLoader()
    discovered = sorted(ids(loader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))))
    batches = []
    selected = []
    for group in groups:
        names = ["tests.test_" + module for module in group]
        cases = list(ids(loader.loadTestsFromNames(names)))
        if not cases:
            raise ValueError("Empty test group")
        selected.extend(cases)
        batches.append((names, len(cases)))
    if loader.errors or sorted(selected) != discovered or len(selected) != len(set(selected)):
        raise ValueError("Package test inventory mismatch")
    return batches


def check(archive, checksum, batch):
    names, count = batch
    with demo_directory() as tmp:
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        python = [sys.executable, "-B"]
        rebuilt = subprocess.check_output(python + ["-m", "harness.bundle"], cwd=tmp, timeout=90)
        if rebuilt.strip().splitlines()[-1] != checksum.encode("ascii"):
            raise ValueError("Rebuilt archive differs")
        result = subprocess.run(python + ["-m", "unittest", "-v", *names], cwd=tmp,
                                capture_output=True, timeout=2000)
        log = result.stderr.decode(errors="replace")
        totals = re.findall(r"(?m)^Ran (\d+) tests? in ", log)
        ok = result.returncode == 0 and totals == [str(count)] and log.strip().endswith("\nOK")
        return dict(modules=names, expected=count, tests=int(totals[-1]) if totals else 0,
                    exit_code=result.returncode, rebuilt=True, passed=ok)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--plan", action="store_true", help="Check discovery and list groups only")
    args = parser.parse_args()
    groups = plan()
    if args.plan:
        print(json.dumps(groups, indent=2))
        return 0
    archive, checksum = build()
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(check, archive, checksum, group) for group in groups]
        results = []
        for future in as_completed(futures):
            row = future.result()
            results.append(row)
            print(row["modules"][0], row["tests"], "PASS" if row["passed"] else "CHECK", flush=True)
    passed = all(r["passed"] for r in results)
    report = dict(sha256=checksum, tests=sum(r["tests"] for r in results),
                  passed=passed, groups=sorted(results, key=lambda r:r["modules"]))
    target = archive.with_suffix(".regression.json")
    if target.is_symlink() or Path(str(target) + ".tmp").is_symlink():
        raise ValueError("Unexpected report path")
    atomic_write(target, json.dumps(report, indent=2).encode())
    print(target)
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
