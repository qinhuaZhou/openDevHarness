"""Independent verifier for committed, single-file registration candidates."""
import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from importlib.resources import files

from .gate import smells

SCANS = ("secrets", "dependencies", "sonarqube", "registration")
TTL = 300


def digest(data):
    return hashlib.sha256(data).hexdigest()


def resource(name):
    return files("harness").joinpath(name).read_bytes()


def verify_observations(output):
    try:
        data = json.loads(output)
        if not isinstance(data, list) or len(data) != 3:
            return False
        for observed, expected, phones in zip(data, ([False, False], [True, True], [False, True]),
                                               ([], ["101", "102"], ["60123"])):
            results, accounts, events = observed
            if (not isinstance(results, list) or any(type(v) is not bool for v in results)
                    or sorted(results) != expected or accounts != phones or events != phones):
                return False
        return True
    except (ValueError, TypeError, RecursionError):
        return False


@dataclass(frozen=True)
class Revision:
    ref: str
    base: str
    commit: str
    tree: str
    candidate: str


@dataclass(frozen=True)
class Target(Revision):
    suite: str
    policy: str
    image: str


@dataclass(frozen=True)
class Evidence:
    name: str
    target: Target
    timestamp: float
    passed: bool


@dataclass(frozen=True)
class Receipt:
    target: Target
    evidence: tuple
    issued: float
    expires: float
    identifier: str


def snapshot(repo, ref, base, *, project=False):
    def git(*args):
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_") and k != "SONAR_TOKEN"}
        return subprocess.run(["git", "--no-replace-objects", *args], cwd=repo, env=env,
                              timeout=15, capture_output=True, check=True).stdout

    if not ref.startswith("refs/heads/") or git("symbolic-ref", "HEAD").decode().strip() != ref:
        raise ValueError("Unexpected branch")
    commit = git("rev-parse", "--verify", "HEAD").decode().strip()
    headers = git("cat-file", "commit", commit).split(b"\n\n", 1)[0].splitlines()
    parents = [line[7:].decode() for line in headers if line.startswith(b"parent ")]
    if parents != ([] if base == "0" * len(commit) else [base]):
        raise ValueError("Unexpected base or merge")
    tree = git("rev-parse", commit + "^{tree}").decode().strip()
    if project:
        if not parents or git("diff-tree", "--no-renames", "-r", "--name-only", "-z",
                              base, commit, "--") != b"solution.py\0":
            raise ValueError("Expected only solution.py to change")
    entry = git("ls-tree", "-z", tree, *(["--", "solution.py"] if project else []))
    if not re.fullmatch(rb"100644 blob [0-9a-f]+\tsolution\.py\x00", entry):
        raise ValueError("Expected exactly one regular solution.py")
    data = git("cat-file", "blob", commit + ":solution.py")
    return Revision(ref, base, commit, tree, digest(data)), data


def policy_digest():
    config = [os.environ.get(key, "") for key in ("SONAR_HOST_URL", "ODH_SONAR_PROJECT")]
    return digest(resource("scanners.py") + resource("gate.py") + resource("quality.py")
                  + json.dumps(config).encode())


class Verifier:
    def __init__(self, service, clock=time.time):
        self.service = service
        self.clock = clock

    def verify(self, repo, ref, base, *, project=False):
        revision, data = snapshot(repo, ref, base, project=project)
        if smells(data.decode()):
            raise ValueError("Static policy rejected candidate")
        start = self.clock()
        monotonic_start = time.monotonic()
        suite = digest(resource("probe.py") + resource("quality.py"))
        policy = policy_digest()
        try:
            image = self.service.image()
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
                raise ValueError("Invalid image identifier")
            target = Target(**vars(revision), suite=suite, policy=policy, image=image)
            evidence = []
            for name in SCANS:
                result = self.service.scan(name, target, data)
                if (not isinstance(result, Evidence) or result.target != target or result.name != name
                        or result.passed is not True or not start <= result.timestamp <= self.clock()):
                    raise ValueError(f"Missing or failed check: {name}")
                evidence.append(result)
        except (OSError, subprocess.SubprocessError, TypeError, RecursionError, KeyError):
            raise ValueError("Verification service unavailable") from None
        if (snapshot(repo, ref, base, project=project)[0] != revision or policy_digest() != policy
                or digest(resource("probe.py") + resource("quality.py")) != suite):
            raise ValueError("Git revision changed")
        now = self.clock()
        if (not max(item.timestamp for item in evidence) <= now < start + TTL
                or time.monotonic() - monotonic_start >= TTL):
            raise ValueError("Expired verification")
        return Receipt(target, tuple(evidence), now, start + TTL, uuid.uuid4().hex)
