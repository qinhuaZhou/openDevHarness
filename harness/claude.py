"""Explicit, non-interactive Claude Code adapter. No provider fallback."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

FLAGS = ("--print", "--bare", "--no-session-persistence", "--output-format",
         "--tools", "--disallowedTools", "--strict-mcp-config")


@dataclass(frozen=True)
class ClaudeSettings:
    model: str | None = None

    def __post_init__(self):
        if self.model is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]*", self.model):
            raise ValueError("Invalid model name")

    def environment(self):
        allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE",
                   "APPDATA", "LOCALAPPDATA", "COMSPEC", "TEMP", "TMP", "TMPDIR", "LANG",
                   "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "HTTPS_PROXY", "NO_PROXY",
                   "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE"}
        return {k: v for k, v in os.environ.items() if k.upper() in allowed}


def parse_result(data):
    result = json.loads(data)
    if (not isinstance(result, dict) or result.get("type") != "result"
            or result.get("subtype") != "success" or result.get("is_error") is not False
            or not isinstance(result.get("result"), str) or result.get("earlier_results")):
        raise ValueError("Claude Code returned no single successful result")
    source = result["result"].strip()
    if source.startswith("```") and source.endswith("```"):
        source = source.partition("\n")[2][:-3].strip()
    if not source:
        raise ValueError("Empty Claude Code response")
    usage = result.get("usage")
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
    if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0 for k in keys):
        return source, None
    return source, dict(input_tokens=sum(usage[k] for k in keys[:3]),
                        cached_input_tokens=usage["cache_read_input_tokens"],
                        cache_creation_input_tokens=usage["cache_creation_input_tokens"],
                        output_tokens=usage["output_tokens"])


class ClaudeAdapter:
    def __init__(self, settings):
        self.settings = settings

    def generate(self, prompt, timeout):
        exe = shutil.which("claude")
        if not exe:
            raise ValueError("Claude Code CLI not found")
        env = self.settings.environment()
        if not env.get("ANTHROPIC_API_KEY"):
            raise ValueError("Expected ANTHROPIC_API_KEY for bare mode")
        args = [exe, "--print", "--bare", "--no-session-persistence", "--output-format", "json",
                "--tools", "", "--disallowedTools", "mcp__*", "--strict-mcp-config"]
        if self.settings.model:
            args.extend(["--model", self.settings.model])
        try:
            with tempfile.TemporaryDirectory() as tmp:
                env["CLAUDE_CONFIG_DIR"] = str(Path(tmp).resolve() / "config")
                response = subprocess.run(args, cwd=tmp, env=env, input=prompt.encode(),
                                          timeout=timeout, capture_output=True, check=True)
                return parse_result(response.stdout)
        except subprocess.TimeoutExpired:
            raise ValueError("Claude Code timeout") from None
        except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
            raise ValueError("Claude Code execution or response failed") from None
