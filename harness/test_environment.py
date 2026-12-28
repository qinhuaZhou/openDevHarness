"""Opt-in ephemeral test image on the local Docker daemon after a GitLab audit."""
import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import uuid

from . import project_audit, project_delivery, project_gate
from .gate import container_command
from .quality import digest, resource
from .scanners import dependencies, invoke

IMAGE = re.compile("sha256:[0-9a-f]{64}")


def local_daemon():
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT", "default") != "default":
        raise ValueError("Use a dedicated local default Docker context")
    endpoint = invoke(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}",
                       "default"]).decode().strip()
    current = invoke(["docker", "context", "show"]).strip()
    if current != b"default" or endpoint not in ("unix:///var/run/docker.sock", "npipe:////./pipe/docker_engine"):
        raise ValueError("Expected local Docker daemon")


def provisioned(protected, iid, merged, project, base):
    expected = dict(environment="ephemeral-test", iid=iid, merge_commit=merged,
                    project=project, base_image=base)
    if json.loads((protected / "deployment.json").read_bytes()) != expected:
        raise ValueError("Unexpected deployment approval")


@contextmanager
def build_image(base, archive, report):
    if not IMAGE.fullmatch(base):
        raise ValueError("Expected pinned base")
    metadata = json.loads(invoke(["docker", "image", "inspect", base]))
    info, = metadata
    if info["Id"] != base or info["Config"].get("Volumes") or info["Config"].get("Entrypoint"):
        raise ValueError("Unexpected base image configuration")
    label = "odh.fixture=" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        root.chmod(0o755)
        for name in ("service.pyz", "ui_worker.py", "registration.cjs"):
            path = root / name
            path.write_bytes(archive if name == "service.pyz" else resource(name))
            path.chmod(0o644)
        cid = invoke(["docker", "create", "--network=none", "--pull=never", "--label", label,
                      "--user=65534:65534", base, "python", "-I", "-B", "/app/ui_worker.py"]).decode().strip()
        if not re.fullmatch("[0-9a-f]{64}", cid):
            raise ValueError("Invalid build container")
        report["builder_removed"] = False
        image = None
        try:
            try:
                invoke(["docker", "cp", str(root) + "/.", cid + ":/app"])
                built = invoke(["docker", "commit", cid], timeout=90).decode().strip()
                if not IMAGE.fullmatch(built) or built == base:
                    raise ValueError("Unexpected test image")
                image = built
                report.update(test_image=image, image_removed=False)
            finally:
                invoke(["docker", "rm", cid])
                report["builder_removed"] = True
            yield image
        finally:
            if image:
                invoke(["docker", "image", "rm", "--no-prune", image])
                report["image_removed"] = True


def exercise(files, archive, report, recheck):
    report.update(mode="ephemeral-test", approval="audited")
    step = report["steps"].append
    step("image")
    with build_image(report["ui_image"], archive, report) as image:
        step("dependencies")
        if not dependencies(image):
            raise ValueError("Test image scan failed")
        step("audit")
        recheck()
        step("container")
        name = "odh-" + uuid.uuid4().hex
        command = container_command(None, name, image, "ui_worker.py", ui=True)
        checksum = digest(archive)
        command.extend(["--artifact", checksum, digest(files["index.html"].encode()),
                        digest(files["openapi.json"].encode())])
        report["container_removed"] = False
        try:
            lines = invoke(command, timeout=110).splitlines()
        except subprocess.TimeoutExpired:
            invoke(["docker", "rm", "-f", name], timeout=15)
            report["container_removed"] = True
            raise
        report["container_removed"] = True
        if lines != [b"Playwright HTTP PASS", b"Playwright UI PASS", b"Artifact PASS "+checksum.encode()]:
            raise ValueError("Unverified test artifact")
        report["running_image"] = image
        step("audit")
        recheck()


def run(repo, folder, merged, iid, protected, token_file, output):
    base = project_gate.ui_image()
    project = json.loads((protected / "destination.json").read_bytes())["project"]
    if not project_audit.positive(project) or not project_audit.positive(iid):
        raise ValueError("Invalid deployment target")

    def audit():
        provisioned(protected, iid, merged, project, base)
        local_daemon()
        result = project_audit.audit(repo, folder, protected, token_file, iid, merged)
        if result["project"] != project or result["status"] != "AUDITED":
            raise ValueError("Incorrect project")
        return result

    approved = audit()

    def deploy(files, archive, report):
        if (any(report[k] != approved[k] for k in ("merge_commit", "candidate", "tree", "review"))
                or report["ui_image"] != base):
            raise ValueError("Deployment candidate changed")
        report.update(iid=iid, project=project, pipeline=approved["pipeline"])

        def recheck():
            try:
                current = audit()
            except (http.client.HTTPException, sqlite3.Error) as exc:
                raise ValueError("Audit unavailable") from exc
            if approved != current:
                raise ValueError("Approval changed")

        exercise(files, archive, report, recheck)

    return project_delivery.run(repo, folder, merged, output, isolated=True, test_environment=deploy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("merge_sha")
    parser.add_argument("--iid", type=int, required=True)
    parser.add_argument("--protected", type=Path, required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--deploy-test", action="store_true", required=True)
    args = parser.parse_args()
    try:
        result = run(args.repo, args.folder, args.merge_sha, args.iid, args.protected, args.token_file, Path("runs"))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.Error,
            OverflowError, RecursionError, subprocess.SubprocessError, http.client.HTTPException) as exc:
        print("Test deployment blocked", type(exc).__name__, file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
