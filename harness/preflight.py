"""Local capability checks for each delivery stage. Never push, upload or sign."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit

from .adapters import Settings
from .claude import ClaudeSettings
from .doctor import baseline, container_checks, diagnose, probe
from .project_gate import ui_image
from .receive import openssl


def browser_environment():
    return {k:v for k,v in os.environ.items() if k.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE",
        "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL", "XDG_RUNTIME_DIR", "XDG_CACHE_HOME",
        "NODE_PATH", "ODH_BROWSER", "PLAYWRIGHT_BROWSERS_PATH"}}


def local_ui():
    code = ("const p=require('playwright'); const fs=require('node:fs');"
            "const exe=process.env.ODH_BROWSER||p.chromium.executablePath();"
            "console.log(fs.existsSync(exe)&&fs.statSync(exe).isFile()?'browser':'module')")
    result = (probe("node", "-e", code, env=browser_environment()) or "").strip()
    return {"playwright":result in ("module","browser"), "browser_executable": result=="browser"}


def signing_config():
    try:
        server = urlsplit(os.environ.get("SONAR_HOST_URL", ""))
        valid_url = (server.scheme == "https" and bool(server.hostname) and server.username is None
                     and not server.query and not server.fragment and server.port != 0)
    except ValueError:
        valid_url = False
    return dict(SONAR_HOST_URL=valid_url, SONAR_TOKEN=bool(os.environ.get("SONAR_TOKEN")),
                ODH_SONAR_PROJECT=bool(re.fullmatch("[a-zA-Z0-9_.:-]+", os.environ.get("ODH_SONAR_PROJECT",""))))


def stage(checks):
    missing = sorted(key for key, value in checks.items() if not value)
    return dict(status="BLOCKED" if missing else "AVAILABLE", missing=missing)


def exercise_browser(mode):
    """Return a fixed failure code or None. Never include child output in reports."""
    cmd = [sys.executable, "-B", "-m", "harness.browser"]
    if mode:
        cmd.append(mode)
    try:
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                                env=browser_environment(), timeout=105)
    except subprocess.TimeoutExpired:
        return "exercise_timeout"
    except PermissionError:
        return "runner_permission_denied"
    except (OSError, subprocess.SubprocessError):
        return "runner_error"
    if result.returncode == 0:
        return None
    for line in result.stderr.splitlines():
        if line.startswith(b"browserType.launch:"):
            if re.search(rb"\bspawn (EPERM|EACCES)\b", line):
                return "browser_permission_denied"
            if b"Timeout" in line:
                return "browser_launch_timeout"
            return "browser_launch_failed"
        if line.startswith(b"Playwright check failed:") and b"timed out after" in line:
            return "node_timeout"
        if line in (b"RuntimeError: Service exited", b"Playwright check failed: Startup timeout"):
            return "service_startup_failed"
    return "check_failed"


STAGES = ("offline_project", "browser", "codex", "claude", "generated_project",
          "sign_template", "sign_generated", "publisher_tools")


def inspect(exercise=False, selected=None):
    if selected is not None and selected not in STAGES:
        raise ValueError("Unknown stage")
    wanted = set(STAGES if selected is None else [selected])
    stages, executed, failures = {}, {}, {}

    def run_check(name, mode):
        failure = exercise_browser(mode)
        if failure is not None:
            failures[name] = failure
        executed[name] = failure is None
        return executed[name]

    for name, settings in (("codex", Settings), ("claude", ClaudeSettings)):
        if name in wanted:
            stages[name] = stage(diagnose(settings()))
    if wanted - {"codex", "claude"}:
        basic = baseline()
    if wanted & {"offline_project", "browser", "sign_template"}:
        node = probe("node", "--version") is not None
        local = dict(basic, node=node)
        if exercise and node:
            local["script"] = run_check("script", "--script-only")
        if "offline_project" in wanted:
            stages["offline_project"] = stage(local)
    if wanted & {"browser", "sign_template"}:
        ui = local_ui() if node else dict(playwright=False, browser_executable=False)
        if exercise and ui["playwright"]:
            ui["http"] = run_check("http", "--api-only")
        if exercise and ui["browser_executable"]:
            ui["ui"] = run_check("ui", None)
        if "browser" in wanted:
            stages["browser"] = stage({**local, **ui})
    if wanted & {"sign_template", "sign_generated", "publisher_tools"}:
        try:
            crypto = bool(openssl("version"))
        except (OSError, KeyError, subprocess.SubprocessError):
            crypto = False
        if "publisher_tools" in wanted:
            stages["publisher_tools"] = stage(dict(basic, openssl=crypto, ssh=bool(shutil.which("ssh"))))
    if wanted & {"sign_template", "sign_generated", "generated_project"}:
        containers = container_checks()
    if wanted & {"sign_template", "sign_generated"}:
        scanners = {name:bool(shutil.which(name)) for name in ("trivy", "gitleaks", "sonar-scanner")}
        strict = dict(scanners, **signing_config(), openssl=crypto)
        if "sign_template" in wanted:
            stages["sign_template"] = stage({**local, **ui, **containers, **strict})
    if wanted & {"generated_project", "sign_generated"}:
        try:
            image = ui_image()
            ready = (probe("docker", "image", "inspect", "--format", "{{.Id}}", image) or "").strip() == image
        except ValueError:
            ready = False
        isolated = {**basic, **containers, "ODH_UI_IMAGE":ready}
        if "generated_project" in wanted:
            stages["generated_project"] = stage(isolated)
        if "sign_generated" in wanted:
            stages["sign_generated"] = stage({**isolated, **strict})
    return dict(stages=stages, exercises=executed, exercise_failures=failures,
                external_services_verified=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exercise", action="store_true", help="Test trusted local browser fixtures")
    parser.add_argument("--stage", choices=STAGES)
    args = parser.parse_args()
    report = inspect(args.exercise, args.stage)
    print(json.dumps(report, indent=2))
    return int(any(row["missing"] for row in report["stages"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
