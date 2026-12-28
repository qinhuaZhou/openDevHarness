"""Model execution interfaces. No provider fallback or shell command strings."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

OPTIONS = ("--ephemeral", "--skip-git-repo-check", "--sandbox", "--json",
           "--output-last-message", "--ignore-user-config", "--model")


@dataclass(frozen=True)
class Settings:
    home: Path | None = None
    model: str | None = None
    use_user_config: bool = False

    def __post_init__(self):
        if self.use_user_config and self.home is None:
            raise ValueError("--use-user-config requires --codex-home")
        if self.home is not None and not self.home.is_dir():
            raise ValueError("--codex-home must be an existing directory")
        if self.model is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]*", self.model):
            raise ValueError("Invalid model name")

    def environment(self):
        env = os.environ.copy()
        for key in ("SONAR_TOKEN", "GITLAB_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
            env.pop(key, None)
        if self.home is not None:
            env["CODEX_HOME"] = str(self.home.resolve())
        return env


class Adapter(Protocol):
    def generate(self, prompt: str, timeout: int) -> tuple[str, dict | None]: ...


class MockAdapter:
    def __init__(self, answers):
        self.answers = iter(answers)

    def generate(self, prompt, timeout):
        try:
            return next(self.answers), None
        except StopIteration:
            raise ValueError("Mock responses exhausted") from None


def parse_usage(stdout):
    totals = {}
    complete = {"input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"}
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if not isinstance(event, dict):
            raise ValueError("Invalid CLI event")
        if event.get("type") in ("turn.failed", "error"):
            raise ValueError("CLI reported failure")
        if event.get("type") != "turn.completed":
            continue
        usage = event.get("usage")
        for key in complete.copy():
            count = usage.get(key) if isinstance(usage, dict) else None
            if type(count) is int and count >= 0:
                totals[key] = totals.get(key, 0) + count
            else:
                complete.remove(key)
                totals.pop(key, None)
    return totals or None


class CodexAdapter:
    def __init__(self, settings):
        self.settings = settings

    def generate(self, prompt, timeout):
        executable = shutil.which("codex")
        if not executable:
            raise ValueError("Codex CLI not found")
        command = [executable, "exec", "--ephemeral", "--skip-git-repo-check",
                   "--sandbox", "read-only", "--json"]
        if not self.settings.use_user_config:
            command.append("--ignore-user-config")
        if self.settings.model:
            command.extend(["--model", self.settings.model])
        try:
            with tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp).resolve() / "answer.txt"
                command.extend(["--output-last-message", output.name, "-"])
                result = subprocess.run(command, input=prompt.encode(), cwd=tmp,
                                        env=self.settings.environment(), capture_output=True,
                                        timeout=timeout, check=True)
                usage = parse_usage(result.stdout)
                answer = output.read_text(encoding="utf-8").strip() if output.is_file() else ""
        except subprocess.TimeoutExpired:
            raise ValueError("Codex timeout") from None
        except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
            raise ValueError("Codex execution or response failed") from None
        if answer.startswith("```") and answer.endswith("```"):
            answer = answer.partition("\n")[2][:-3].strip()
        if not answer:
            raise ValueError("Empty Codex response")
        return answer, usage
