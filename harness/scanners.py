"""Local scanner adapters. Candidate files are materialized from Git, never executed on host."""
import http.client
import json
from datetime import datetime
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from .gate import IMAGE, container_command
from .quality import Evidence, digest, resource, verify_observations


def invoke(command, cwd=None, timeout=60):
    env = os.environ.copy()
    for key in list(env):
        name = key.upper()
        if (name in {"GITLAB_TOKEN", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"}
                or name.startswith("GITLEAKS_")
                or (name.startswith("TRIVY_") and name not in {"TRIVY_CACHE_DIR", "TRIVY_DB_REPOSITORY"})):
            env.pop(key)
    if command[0] != "sonar-scanner":
        env.pop("SONAR_TOKEN", None)
    elif os.name == "nt":
        # The Windows scanner distribution uses a .bat entry point.
        executable = shutil.which("sonar-scanner")
        if not executable:
            raise FileNotFoundError("sonar-scanner")
        command = [executable, *command[1:]]
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, stdin=subprocess.DEVNULL,
                          check=True, timeout=timeout).stdout


def secrets(root, *, runner=None):
    with tempfile.TemporaryDirectory() as tmp:
        control = Path(tmp).resolve()
        config = control / "gitleaks.toml"
        config.write_bytes(b"[extend]\nuseDefault = true\n")
        ignore = control / ".gitleaksignore"
        ignore.write_bytes(b"")
        command = ["gitleaks", "dir", str(root.resolve()), "--config", str(config),
                   "--gitleaks-ignore-path", str(ignore), "--ignore-gitleaks-allow",
                   "--redact", "--exit-code", "1", "--report-format", "json",
                   "--report-path", "-", "--no-banner"]
        return json.loads((runner or invoke)(command, control)) == []


def trivy(kind, target, runner):
    with tempfile.TemporaryDirectory() as tmp:
        control = Path(tmp).resolve()
        ignore = control / ".trivyignore"
        ignore.write_bytes(b"")
        command = ["trivy", kind, "--scanners", "vuln", "--severity", "HIGH,CRITICAL",
                   "--exit-code", "1", "--format", "json", "--ignorefile", str(ignore)]
        if kind == "image":
            command.extend(["--image-src", "docker"])
        return runner([*command, target], control)


def dependencies(image):
    raw = trivy("image", image, invoke)
    report = json.loads(raw)
    if not isinstance(report, dict) or report.get("SchemaVersion") != 2:
        return False
    results = report.get("Results")
    return (isinstance(results, list) and bool(results)
            and all(isinstance(row, dict) and row.get("Target")
                    and row.get("Vulnerabilities", []) == [] for row in results)
            and any(row.get("Class") == "os-pkgs" for row in results)
            and isinstance(report.get("Metadata"), dict)
            and report["Metadata"].get("ImageID") == image)


def sonar_get(server, path):
    connection = http.client.HTTPSConnection(server.hostname, server.port, timeout=10)
    try:
        connection.request("GET", server.path.rstrip("/") + path,
                           headers={"Authorization": "Bearer " + os.environ["SONAR_TOKEN"]})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("SonarQube API failed")
        result = json.loads(response.read(1024 * 1024))
        if not isinstance(result, dict):
            raise ValueError("Invalid SonarQube response")
        return result
    except http.client.HTTPException:
        raise ValueError("SonarQube transport failed") from None
    finally:
        connection.close()


def sonar(root, target, sources="solution.py"):
    url = os.environ.get("SONAR_HOST_URL", "")
    project = os.environ.get("ODH_SONAR_PROJECT", "")
    server = urlsplit(url)
    if (server.scheme != "https" or not server.hostname or server.username or server.query
            or server.fragment or not re.fullmatch(r"[a-zA-Z0-9_./-]+", target.ref)
            or not re.fullmatch(r"[a-zA-Z0-9_.:-]+", project) or not os.environ.get("SONAR_TOKEN")):
        raise ValueError("Missing trusted SonarQube configuration")
    started = int(time.time())
    task = root / "report-task.txt"
    invoke(["sonar-scanner", "-Dsonar.projectKey=" + project, "-Dsonar.sources=" + sources,
            "-Dsonar.scm.revision=" + target.commit, "-Dsonar.branch.name=" + target.ref[11:],
            "-Dsonar.qualitygate.wait=true", "-Dsonar.qualitygate.timeout=90",
            "-Dsonar.scanner.metadataFilePath=report-task.txt"], root, 120)
    metadata = dict(line.split("=", 1) for line in task.read_text(encoding="utf8").splitlines()
                    if "=" in line)
    task_id = metadata.get("ceTaskId", "")
    if (metadata.get("projectKey") != project or metadata.get("serverUrl") != url.rstrip("/")
            or not re.fullmatch(r"[A-Za-z0-9_-]+", task_id)):
        return False
    job = sonar_get(server, "/api/ce/task?id=" + task_id).get("task")
    if (not isinstance(job, dict) or job.get("id") != task_id or job.get("status") != "SUCCESS"
            or job.get("componentKey") != project or job.get("type") != "REPORT"):
        return False
    submitted_at = datetime.fromisoformat(job["submittedAt"])
    if submitted_at.tzinfo is None:
        return False
    submitted = submitted_at.timestamp()
    analysis = job.get("analysisId", "")
    if not started <= submitted <= time.time() or not re.fullmatch(r"[A-Za-z0-9_-]+", analysis):
        return False
    query = urlencode({"project": project, "branch": target.ref[11:], "ps": 1})
    records = sonar_get(server, "/api/project_analyses/search?" + query).get("analyses")
    if (not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict)
            or records[0].get("key") != analysis or records[0].get("revision") != target.commit):
        return False
    gate = sonar_get(server, "/api/qualitygates/project_status?analysisId=" + analysis)
    status = gate.get("projectStatus")
    return (isinstance(status, dict) and status.get("status") == "OK"
            and isinstance(status.get("conditions"), list)
            and status.get("ignoredConditions") is False and bool(status.get("conditions"))
            and all(isinstance(c, dict) and c.get("status") == "OK" for c in status["conditions"]))


def registration(root, image, probe):
    (root / "probe.py").write_bytes(probe)
    root.chmod(0o755)
    for path in root.iterdir():
        path.chmod(0o644)
    name = "odh-" + uuid.uuid4().hex
    try:
        output = invoke(container_command(root, name, image, "probe.py"), root, 25)
    except subprocess.TimeoutExpired:
        invoke(["docker", "rm", "-f", name], timeout=10)
        raise
    return verify_observations(output)


class LocalScanners:
    def __init__(self):
        self.probe = resource("probe.py")

    def image(self):
        return invoke(["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE]).decode().strip()

    def scan(self, name, target, data):
        if digest(data) != target.candidate:
            raise ValueError("Unexpected scanner input")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / "solution.py"
            source.write_bytes(data)
            if name == "secrets":
                passed = secrets(root)
            elif name == "dependencies":
                passed = dependencies(target.image)
            elif name == "sonarqube":
                passed = sonar(root, target)
            elif name == "registration":
                if digest(self.probe + resource("quality.py")) != target.suite:
                    raise ValueError("Verification suite changed")
                passed = registration(root, target.image, self.probe)
            else:
                raise ValueError("Unknown scanner")
            return Evidence(name, target, time.time(), passed and source.read_bytes() == data)
