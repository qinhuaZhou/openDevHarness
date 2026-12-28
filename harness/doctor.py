"""Read-only local capability probes. Never forward tool output."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .adapters import OPTIONS
from .claude import ClaudeSettings, FLAGS
from .gate import IMAGE


def probe(tool, *args, env=None):
    executable = shutil.which(tool)
    if not executable:
        return None
    try:
        result = subprocess.run([executable, *args], env=env, capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=10, check=True)
        return result.stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None


def baseline():
    return {
        "python>=3.11": sys.version_info >= (3, 11),
        "working_directory": os.access(Path.cwd(), os.R_OK | os.W_OK | os.X_OK),
        "git": probe("git", "--version") is not None,
    }


def container_checks():
    return {"docker": probe("docker", "--version") is not None,
            IMAGE: probe("docker", "image", "inspect", IMAGE) is not None}


def diagnose(settings):
    env = settings.environment()
    claude = isinstance(settings, ClaudeSettings)
    tool = "claude" if claude else "codex"
    args = ["--help"] if claude else ["exec", "--help"]
    help_text = probe(tool, *args, env=env) or ""
    supported = set(re.findall(r"(?<![\w-])--[a-zA-Z0-9-]+", help_text))
    report = {**baseline(), **container_checks(), tool: probe(tool, "--version", env=env) is not None}
    if claude:
        report["ANTHROPIC_API_KEY"] = bool(env.get("ANTHROPIC_API_KEY"))
    for option in (FLAGS + ("--model",) if claude else OPTIONS):
        if option == "--model" and not settings.model:
            continue
        if option == "--ignore-user-config" and settings.use_user_config:
            continue
        report[option] = option in supported
    return report
