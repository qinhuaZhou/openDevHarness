"""Exercise the T04 verifier on the bundled fixture, without publishing."""
import argparse
import json
import os
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path

from .gate import IMAGE
from .quality import Verifier, snapshot
from .scanners import LocalScanners, invoke
from .scratch import demo_directory

REF = "refs/heads/candidate/t04-smoke"
FIXED = Path(__file__).resolve().parents[1] / "example" / "fixed.py"


def fixture(repo):
    def git(*args):
        return invoke(["git", "-c", "core.autocrlf=false", "-c", "user.name=Harness",
                       "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                       *args], repo, 15)

    git("init", "-q", "-b", REF.removeprefix("refs/heads/"))
    source = FIXED.read_bytes()
    (repo / "solution.py").write_bytes(source)
    git("add", "solution.py")
    git("commit", "-qm", "T04 smoke test")
    base = "0" * len(git("rev-parse", "HEAD").strip())
    revision, data = snapshot(repo, REF, base)
    if data != source:
        raise ValueError("Git changed fixture bytes")
    return revision


class LiveScanners(LocalScanners):
    def __init__(self, checks):
        super().__init__()
        self.checks = checks

    def scan(self, name, target, data):
        self.checks[name] = "ERROR"
        evidence = super().scan(name, target, data)
        self.checks[name] = "PASS" if evidence.passed else "BLOCKED"
        return evidence


def run(live=False):
    checks = {}
    report = {"status": "BLOCKED", "checks": checks}
    for tool in ("git", "docker", "gitleaks", "trivy", "sonar-scanner"):
        checks[tool] = "FOUND" if shutil.which(tool) else "MISSING"
    for key in ("SONAR_HOST_URL", "ODH_SONAR_PROJECT", "SONAR_TOKEN"):
        checks[key] = "SET" if os.environ.get(key) else "MISSING"
    service = LiveScanners(checks)
    if checks["docker"] == "FOUND":
        try:
            service.image()
            checks[IMAGE] = "FOUND"
        except (OSError, subprocess.SubprocessError, ValueError):
            checks[IMAGE] = "UNAVAILABLE"
    if checks["git"] == "MISSING":
        return report
    if {key.upper() for key in os.environ} & {
            "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
            "GIT_OBJECT_DIRECTORY"}:
        checks["fixture"] = "GIT_ENV_CONFLICT"
        return report
    try:
        with demo_directory() as tmp:
            repo = Path(tmp)
            checks["fixture"] = "ERROR"
            revision = fixture(repo)
            report["revision"] = asdict(revision)
            checks["fixture"] = "PASS"
            if any(v in ("MISSING", "UNAVAILABLE") for v in checks.values()):
                return report
            if not live:
                report["status"] = "READY"
                return report
            receipt = Verifier(service).verify(repo, REF, revision.base)
            if receipt.target.commit != revision.commit:
                raise ValueError("Fixture changed")
            report["receipt"] = asdict(receipt)
            report["status"] = "PASS"
    except (ValueError, OSError, subprocess.SubprocessError, KeyError) as exc:
        report.pop("receipt", None)
        report["status"] = "ERROR"
        report["error"] = type(exc).__name__
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true",
                        help="Run all scans and upload example/fixed.py to configured SonarQube")
    report = run(parser.parse_args().live)
    print(json.dumps(report, indent=2))
    return 0 if report["status"] in ("READY", "PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
