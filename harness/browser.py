"""Run Playwright against a freshly recreated, trusted registration demo."""
import argparse
import os
import json
from pathlib import Path
import subprocess
import sys

from .delivery import ready
from .prototype import DEFAULT, generate
from .pair import read_brief
from .form_contract import validate
from .scratch import demo_directory


def checked_files(folder):
    return read_brief(folder)[1]


def run(folder=None, api_only=False, repo=None, script_only=False):
    if repo is not None:
        from .project import checked_files as project_files
        if folder is None:
            raise ValueError("--repo requires a confirmed folder")
        files = project_files(folder, repo)
    else:
        files = checked_files(folder) if folder else generate(json.loads(DEFAULT.read_bytes()))[1]
    exercise(files, api_only=api_only, script_only=script_only)


def exercise(files, *, api_only=False, script_only=False):
    validate(files)
    with demo_directory() as tmp:
        root = Path(tmp).resolve()
        for name, text in files.items():
            (root / name).write_bytes(text.encode())
        env = {k: v for k, v in os.environ.items() if k not in ("SONAR_TOKEN", "GITLAB_TOKEN")}
        proc = subprocess.Popen([sys.executable, "-I", "-B", str(root)], cwd=root, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            port = ready(root, proc)
            command = ["node", str(Path(__file__).with_name("registration.cjs")), str(port)]
            if api_only:
                command.append("--api-only")
            if script_only:
                command.append("--script-only")
            subprocess.run(command, timeout=90, check=True, env=env)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path)
    parser.add_argument("--repo", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--api-only", action="store_true")
    mode.add_argument("--script-only", action="store_true")
    args = parser.parse_args()
    try:
        run(args.folder, args.api_only, args.repo, args.script_only)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Playwright check failed:", error, file=sys.stderr)
        sys.exit(1)
