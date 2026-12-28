"""Offline delivery rehearsal for the bundled trusted fixture only."""
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid
import zipfile

from .gate import check
from .mr import EXAMPLE, git, prepare
from .quality import digest, resource
from .scratch import demo_directory
from .state import atomic_write


def review_fixture(revision, data, suite):
    return (revision.candidate == digest(data)
            and check(data.decode(), suite, docker=False)[0] == "PASS")


def build(root, data):
    return package_files(root, {"__main__.py": resource("demo_service.py"), "solution.py": data})


def package_files(root, files):
    archive = root / "service.pyz"
    with zipfile.ZipFile(archive, "x") as package:
        for name, content in files.items():
            package.writestr(zipfile.ZipInfo(name), content)
    checksum = digest(archive.read_bytes())
    return archive.rename(root / (checksum + ".pyz")), checksum


def launch(archive, checksum):
    if digest(archive.read_bytes()) != checksum:
        raise ValueError("Unexpected archive digest")
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"SYSTEMROOT", "WINDIR", "TMP", "TEMP", "LANG"}}
    return subprocess.Popen([sys.executable, "-I", "-B", str(archive)], cwd=archive.parent,
                            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def ready(root, process):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Service exited")
        try:
            return int((root / "port").read_text(encoding="ascii"))
        except (FileNotFoundError, PermissionError):
            # The Windows rename can briefly hold the newly published file.
            pass
        time.sleep(0.05)
    raise TimeoutError("Startup timeout")


def request(port, path, payload=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        conn.request("GET" if payload is None else "POST", path,
                     None if payload is None else json.dumps(payload).encode(),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("HTTP check failed")
        return json.loads(response.read(4096))
    finally:
        conn.close()


def exercise(port, report):
    rejected = request(port, "/register", dict(phone="100", verified=False))
    barrier = threading.Barrier(2, timeout=5)

    def signup(phone):
        barrier.wait()
        return request(port, "/register", dict(phone=phone, verified=True))

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(signup, ["60-123", "60 123"]))
    report["results"] = results
    report["observations"] = request(port, "/records")
    if (rejected is not False or any(type(v) is not bool for v in results)
            or sum(results) != 1 or report["observations"] != {"accounts": ["60123"], "events": ["60123"]}):
        raise ValueError("Registration contract failed")


def rehearse(root, report):
    def step(name):
        report["steps"].append(name)

    step("review")
    data = (EXAMPLE / "fixed.py").read_bytes()
    suite = (EXAMPLE / "acceptance.py").read_bytes()
    repo = root / "project"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "--allow-empty", "-qm", "Fixture baseline")
    with prepare(repo, "main", data) as (_, rev):
        report.update(base=rev.base, candidate=rev.commit, tree=rev.tree, suite=digest(suite))
        if not review_fixture(rev, data, suite):
            raise ValueError("Review failed")
        step("merge")
        if git(repo, "rev-parse", "HEAD").decode() != rev.base:
            raise ValueError("Target moved")
        git(repo, "merge", "--no-ff", "--no-edit", rev.commit)
        merged = git(repo, "rev-parse", "HEAD").decode()
        report["merge_commit"] = merged
        step("recheck")
        parents = git(repo, "show", "-s", "--format=%P", merged).decode().split()
        tree = git(repo, "rev-parse", merged + "^{tree}").decode()
        content = git(repo, "cat-file", "blob", merged + ":solution.py", raw=True)
        if (parents != [rev.base, rev.commit] or tree != rev.tree or content != data
                or check(content.decode(), suite, docker=False)[0] != "PASS"):
            raise ValueError("Unverified merge")
    step("build")
    archive, checksum = build(root, content)
    verify_running(root, report, archive, checksum)


def verify_running(root, report, archive, checksum, assets=None):
    step = report["steps"].append
    report["artifact"] = checksum
    step("start")
    process = launch(archive, checksum)
    try:
        port = ready(root, process)
        step("health")
        health = request(port, "/health")
        if not isinstance(health, dict) or health.get("ok") is not True or health.get("artifact") != checksum:
            raise ValueError("Unexpected running version")
        report["running_artifact"] = checksum
        if assets is not None:
            step("assets")
            for path, name in (("/", "index.html"), ("/openapi.json", "openapi.json")):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=6)
                try:
                    conn.request("GET", path)
                    response = conn.getresponse()
                    if response.status != 200 or response.read(len(assets[name])+1) != assets[name]:
                        raise ValueError("Unexpected deployed asset")
                finally:
                    conn.close()
        step("e2e")
        exercise(port, report)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def run(output, *, scenario=rehearse, mode="trusted-local-demo", approval="simulated"):
    report = dict(id=uuid.uuid4().hex, mode=mode, approval=approval,
                  package="python-zipapp", status="ERROR", cleaned=False, steps=[])
    folder = output / report["id"]
    folder.mkdir(parents=True)
    root = None
    try:
        with demo_directory() as tmp:
            root = Path(tmp).resolve()
            scenario(root, report)
        report["status"] = "PASS"
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError,
            subprocess.SubprocessError, http.client.HTTPException) as exc:
        report["error"] = type(exc).__name__
        report["failed_step"] = report["steps"][-1] if report["steps"] else "setup"
    report["cleaned"] = (root is not None and not root.exists()
                         and all(report.get(k, True) for k in ("builder_removed","image_removed","container_removed")))
    if report["status"] == "PASS" and not report["cleaned"]:
        report.update(status="ERROR", failed_step="cleanup")
    atomic_write(folder / "delivery.json", json.dumps(report, indent=2).encode())
    return report


if __name__ == "__main__":
    result = run(Path("runs"))
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["status"] == "PASS" else 1)
