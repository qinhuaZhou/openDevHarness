"""Offline project acceptance and opt-in signed multi-file release gate."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

from . import project
from .browser import exercise
from .form_contract import validate
from .gate import check, container_command, valid_result
from .mr import git
from .quality import TTL, Revision, Target, digest, policy_digest, resource
from .receive import sign_claim
from .scanners import LocalScanners, dependencies, invoke, registration, secrets, sonar, trivy
from .state import atomic_write
from .scratch import demo_directory


def policy(plan, repository):
    suite = digest(b"".join(resource(name) for name in
                            ("worker.py", "probe.py", "registration.cjs", "browser.py", "form_contract.py")))
    rules = digest(policy_digest().encode() + resource("project_gate.py") + resource("project.py"))
    if "implementation" in plan:
        rules = digest(rules.encode() + resource("ui_worker.py") + ui_image().encode())
    return dict(repository=repository, target_ref="refs/heads/" + plan["target"],
                prefix=plan["prefix"], base=plan["base"], tree=plan["tree"],
                review=plan["sha256"], suite=suite, policy=rules)


def ui_image():
    image = os.environ.get("ODH_UI_IMAGE", "")
    if not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("Expected a pinned ODH_UI_IMAGE")
    return image


def isolated_ui(files, *, script_only, archive=None, timeout=100):
    image = ui_image()
    name = "odh-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        root.chmod(0o755)
        contents = {name:resource(name) for name in ("ui_worker.py", "registration.cjs")}
        if archive is None:
            for filename in ("solution.py", "__main__.py", "index.html", "openapi.json"):
                contents[filename] = files[filename].encode()
        else:
            contents["service.pyz"] = archive
        for filename, data in contents.items():
            path = root / filename
            path.write_bytes(data)
            path.chmod(0o644)
        cmd = container_command(root, name, image, "ui_worker.py", ui=True)
        if script_only:
            cmd.append("--script-only")
        if archive is not None:
            cmd.extend(["--artifact", digest(archive), digest(files["index.html"].encode()),
                        digest(files["openapi.json"].encode())])
        try:
            lines = invoke(cmd, timeout=timeout).splitlines()
        except subprocess.TimeoutExpired:
            invoke(["docker", "rm", "-f", name], timeout=10)
            raise
        expected = ([b"Node form script PASS (simulated DOM)"] if script_only else
                    [b"Playwright HTTP PASS", b"Playwright UI PASS"])
        if archive is not None:
            expected.append(b"Artifact PASS " + digest(archive).encode())
        if lines != expected:
            raise ValueError("Missing isolated browser results")


def materialize(repo, tree, root):
    """Write raw tracked files only. No checkout filters, links or submodules."""
    entries = git(repo, "ls-tree", "-rlz", tree, raw=True).split(b"\0")[:-1]
    total = 0
    paths = {}
    for entry in entries:
        meta, raw = entry.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        parts = raw.decode().split("/")
        if (mode not in (b"100644", b"100755") or kind != b"blob" or
                any(part in ("", ".", "..") or part.casefold() == ".git" or part.endswith((" ", "."))
                    or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
                    or re.fullmatch("(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", part.split(".")[0])
                    for part in parts)):
            raise ValueError("Unsupported project entry")
        total += int(size)
        if total > 64 * 1024 * 1024 or len(entries) > 5000:
            raise ValueError("Project exceeds snapshot limits")
        path = root.joinpath(*parts)
        if str(path).casefold() in paths:
            raise ValueError("Project path collision")
        paths[str(path).casefold()] = (path, oid, mode)
    data = git(repo, "cat-file", "--batch", data=b"".join(oid+b"\n" for _, oid, _ in paths.values()), raw=True)
    offset = 0
    for path, oid, mode in paths.values():
        end = data.index(b"\n", offset)
        actual, kind, size = data[offset:end].split()
        if actual != oid or kind != b"blob":
            raise ValueError("Unexpected project object")
        offset = end + 1
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data[offset:offset+int(size)])
        path.chmod(0o755 if mode == b"100755" else 0o644)
        offset += int(size) + 1
    root.chmod(0o755)


def syntax_check(root):
    count = 0
    for path in root.rglob("*.py"):
        try:
            compile(path.read_bytes(), path.relative_to(root).as_posix(), "exec", dont_inherit=True)
        except (SyntaxError, ValueError, RecursionError) as error:
            raise ValueError("Project Python syntax failed") from error
        count += 1
    return count


def project_tests(root, image):
    token = uuid.uuid4().hex
    name = "odh-" + token
    cmd = container_command(root, name, image, "-c")
    cmd.extend([resource("worker.py").decode(), "--project", token])
    try:
        result = invoke(cmd, timeout=60)
    except subprocess.TimeoutExpired:
        invoke(["docker", "rm", "-f", name], timeout=10)
        raise
    if not valid_result(result, token):
        raise ValueError("No passing project suite")


def strict_checks(repo, plan, files, commit, ref, steps):
    image = LocalScanners().image()
    if not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("Missing pinned image")
    if check(files["solution.py"], files["acceptance.py"].encode(), image=image)[0] != "PASS":
        raise ValueError("Module acceptance failed")
    steps.append("module_tests")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        materialize(repo, plan["tree"], root)
        syntax_check(root)
        steps.append("project_syntax")
        project_tests(root, image)
        steps.append("project_tests")
        if not dependencies(image):
            raise ValueError("Image scan failed")
        steps.append("image")
        report = json.loads(trivy("fs", str(root), invoke))
        if (report.get("SchemaVersion") != 2 or report.get("ArtifactType") != "filesystem"
                or not isinstance(report.get("Results"), list)
                or any(not isinstance(item, dict) or not item.get("Target")
                       or item.get("Vulnerabilities", []) != [] for item in report["Results"])):
            raise ValueError("Dependency scan failed")
        steps.append("dependencies")
        if not secrets(root, runner=invoke):
            raise ValueError("Secret scan failed")
        steps.append("secrets")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for name, content in files.items():
            (root / name).write_bytes(content.encode())
        target = Target(ref, plan["base"], commit, plan["tree"], plan["sha256"],
                        plan["files"]["acceptance.py"], policy_digest(), image)
        if not sonar(root, target, sources="."):
            raise ValueError("Module quality gate failed")
        steps.append("sonarqube")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "solution.py").write_bytes(files["solution.py"].encode())
        if not registration(root, image, resource("probe.py")):
            raise ValueError("Independent probe failed")
        steps.append("registration")
    return image


def revision(repo, plan):
    ref = "refs/heads/candidate/" + plan["sha256"][:24]
    stamp = git(repo, "show", "-s", "--format=%cI", plan["base"]).decode()
    commit = git(repo, "commit-tree", plan["tree"], "-p", plan["base"],
                 "-m", "Reviewed module " + plan["sha256"], dates=stamp).decode()
    return Revision(ref, plan["base"], commit, plan["tree"], plan["sha256"])


def verify(repo, folder, signing=None, steps=None):
    steps = [] if steps is None else steps
    plan, files = project.checked_project(folder, repo, allow_generated=True)
    generated = "implementation" in plan
    validate(files)
    paired = "page" in plan.get("implementation", {})
    if generated:
        ui_image()
    steps.append("review")
    report = dict(steps=steps, review=plan["sha256"], base=plan["base"], tree=plan["tree"])
    if signing:
        config, key, grants = signing
        settings = json.loads(config.read_bytes())
        if (not isinstance(settings["repository"], str) or not settings["repository"].strip()
                or settings["repository"] == "<repository>" or settings != policy(plan, settings["repository"])):
            raise ValueError("Protected approval mismatch")
    start, timer = time.time(), time.monotonic()
    if signing:
        rev = revision(repo, plan)
        ref, commit = rev.ref, rev.commit
        image = strict_checks(repo, plan, files, commit, ref, steps)
    else:
        with demo_directory() as tmp:
            root = Path(tmp).resolve()
            materialize(repo, plan["tree"], root)
            report["python_files"] = syntax_check(root)
        steps.append("project_syntax")
        if check(files["solution.py"], files["acceptance.py"].encode(), docker=generated)[0] != "PASS":
            raise ValueError("Module acceptance failed")
        steps.append("module_tests")
    if generated:
        if signing and not dependencies(ui_image()):
            raise ValueError("UI image scan failed")
        isolated_ui(files, script_only=not signing and not paired)
        report["ui_image"] = ui_image()
    else:
        exercise(files, script_only=not signing)
    steps.append("browser" if signing or paired else "script")
    if project.checked_project(folder, repo, allow_generated=True)[0] != plan:
        raise ValueError("Review changed during verification")
    if not signing:
        return dict(report, status="LOCAL_PASS", approval_template=policy(plan, "<repository>"))
    if json.loads(config.read_bytes()) != settings or policy(plan, settings["repository"]) != settings:
        raise ValueError("Policy changed during verification")
    now = time.time()
    if not start <= now < start + TTL or time.monotonic() - timer >= TTL:
        raise ValueError("Expired checks")
    claim = dict(settings, version=3, ref=ref, old="0"*len(commit), new=commit,
                 issued=now, expires=start+TTL, nonce=uuid.uuid4().hex, image=image)
    if project.branch(repo, plan["target"]) != plan["base"]:
        raise ValueError("Target moved")
    sign_claim(claim, key, grants)
    return dict(report, status="AUTHORIZED", grant=claim)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--authorize", action="store_true")
    for field in ("config", "key", "grants"):
        parser.add_argument("--" + field, type=Path)
    args = parser.parse_args()
    signing = (args.config, args.key, args.grants)
    if (args.authorize and not all(signing)) or (not args.authorize and any(signing)):
        parser.error("Use --authorize --config FILE --key FILE --grants DIR together")
    out = Path("runs") / uuid.uuid4().hex
    out.mkdir(parents=True)
    steps = []
    try:
        report = verify(args.repo, args.folder, signing if args.authorize else None, steps)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, SyntaxError, RuntimeError,
            subprocess.SubprocessError) as error:
        report = dict(steps=steps, status="BLOCKED", error=type(error).__name__)
    atomic_write(out / "gate.json", json.dumps(report, indent=2).encode())
    print(report["status"], out / "gate.json")
    return int(report["status"] == "BLOCKED")


if __name__ == "__main__":
    sys.exit(main())

