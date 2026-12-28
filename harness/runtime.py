"""Task deadlines and diagnostic hygiene shared by both model adapters."""
import os
import re
import time


class Deadline:
    def __init__(self, started, seconds):
        self.until = None
        if seconds is not None:
            now = time.time()
            if now < started:
                raise ValueError("Clock moved before task start")
            self.until = started + seconds
            self.monotonic = time.monotonic() + self.until - now

    def remaining(self, limit):
        if self.until is None:
            return limit
        left = min(self.until-time.time(), self.monotonic-time.monotonic())
        if left <= 0:
            raise TimeoutError("Task time budget exhausted")
        return min(left, limit)

    def expired(self):
        try:
            self.remaining(1)
            return False
        except TimeoutError:
            return True


def redact(text):
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    for key, value in os.environ.items():
        if len(value) >= 6 and key.upper().endswith(("_TOKEN", "_PASSWORD", "_API_KEY", "_SECRET")):
            text = text.replace(value, "[redacted]")
    text = re.sub(r"(?i)(https?://)[^/\s@]+@", r"\1[redacted]@", text)
    text = re.sub(r"(?i)\b(authorization|private-token|password|api[_-]?key|access[_-]?token)"
                  r"""["']?\s*[:=]\s*["']?[^\r\n]+""", r"\1=[redacted]", text)
    text = re.sub(r"(?i)\b(?:bearer\s+|glpat-|sk-(?:proj-|ant-)?)[a-z0-9_./+=-]{8,}", "[redacted]", text)
    return re.sub(r"(?i)[a-z]:[\\/]users[\\/][^\\/\s]+", "[home]", text)


def failure_text(text):
    return re.sub(r"Ran (\d+) tests? in [\d.]+s", r"Ran \1 tests", text)
