"""Static policy and independent execution of the acceptance suite."""
import ast
import json
import subprocess
import sys
import tempfile
import uuid
from importlib.resources import files
from pathlib import Path

from .scratch import demo_directory
from .runtime import redact

IMAGE = "python:3.12-slim"


def smells(source):
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [str(exc)]
    issues = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            issues.append(f"L{node.lineno} bare except")
        if isinstance(node, ast.FunctionDef) and node.end_lineno - node.lineno >= 50:
            issues.append(f"L{node.lineno} function exceeds 50 lines")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"eval", "exec"}:
                issues.append(f"L{node.lineno} dynamic execution")
    return issues


def container_command(root, name, image, worker, *, ui=False):
    memory, pids, scratch = ("1g", 256, "256m") if ui else ("256m", 48, "32m")
    mount = [] if root is None else ["--mount", f"type=bind,src={root},dst=/app,readonly"]
    return [
        "docker", "run", "--name", name, "--rm", "--pull=never",
        "--network=none", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user=65534:65534",
        "--cpus=1", f"--memory={memory}", f"--pids-limit={pids}",
        f"--tmpfs=/tmp:rw,noexec,nosuid,size={scratch},mode=1777",
        *mount,
        "-w", "/app", image, "python", "-I", "-B", worker,
    ]


def check(source, suite, docker=True, *, image=IMAGE, timeout=25):
    issues = smells(source)
    if issues:
        return "BLOCKED", "\n".join(issues)
    with (tempfile.TemporaryDirectory() if docker else demo_directory()) as tmp:
        root = Path(tmp)
        (root / "solution.py").write_bytes(source.encode("utf-8"))
        (root / "worker.py").write_bytes(files("harness").joinpath("worker.py").read_bytes())
        (root / "acceptance.py").write_bytes(suite)
        command = [sys.executable, "-I", "-B", "worker.py"]
        if docker:
            root.chmod(0o755)
            for path in root.iterdir():
                path.chmod(0o644)
            name = "odh-" + uuid.uuid4().hex
            command = container_command(root, name, image, "worker.py")
        token = uuid.uuid4().hex
        command.append(token)
        try:
            proc = subprocess.run(command, cwd=root, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            if docker:
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=10)
            return "ERROR", "Test timeout"
        output = proc.stdout.replace(f"ODH_RESULT_{token}=".encode(), b"ODH_RESULT=")
        log = redact((output + proc.stderr).decode(errors="replace"))[-4000:]
        if docker and proc.returncode in (125, 126, 127):
            return "ERROR", log
        passed = proc.returncode == 0 and valid_result(proc.stdout, token)
        return ("PASS" if passed else "BLOCKED"), log


def valid_result(stdout, token):
    fields = {"planned", "ran", "passed", "failures", "errors", "skipped",
              "expectedFailures", "unexpectedSuccesses"}
    prefix = f"ODH_RESULT_{token}=".encode()
    records = [line for line in stdout.splitlines() if line.startswith(prefix)]
    if len(records) != 1 or stdout.splitlines()[-1] != records[0]:
        return False
    try:
        result = json.loads(records[0].split(b"=", 1)[1])
    except (ValueError, RecursionError):
        return False
    if not isinstance(result, dict) or result.keys() != fields:
        return False
    if any(type(value) is not int or value < 0 for value in result.values()):
        return False
    return (result["planned"] == result["ran"] == result["passed"] > 0
            and all(result[key] == 0 for key in fields - {"planned", "ran", "passed"}))
