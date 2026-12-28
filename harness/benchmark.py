"""Paired, anonymized evaluation on frozen tasks. Default is an offline fixture exercise."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
from types import SimpleNamespace
import uuid

from . import __main__ as cli
from .adapters import Settings
from .claude import ClaudeSettings
from .doctor import diagnose
from .gate import check
from .quality import digest
from .scanners import LocalScanners
from .state import atomic_write

NAMES = ("requirement.md", "acceptance.py", "fixed.py", "broken.py")
CASES = {
    "events": (
        "282241983cbae7c8bbffbb27c6f61518c4555821f646f72143feca8dd14e5091",
        "a82b9f7162ad5f95d453b724b04401876e2ff13c90b8e89cfde42d0258fc0d56",
        "33c3186fb812b31be030e6f01bc5114a28653f000a2055783ec4efc8f3d15d27",
        "b7248d24a1dfb7d952cb333454382c7974a1f5827144cceddee2b08d2f99109e"),
    "registration": (
        "513cfd77651e5be364b6e560ad40f3c4056cebe5778f54c58afa08e35ab0bfd6",
        "afdaff1559cf6647171a29b706fee78a0eccd0826745bbe18cce9ec7f8105539",
        "801742b8cda92d6e28aed6522ad0069d5e11f897d63667792a4c99f7687cfc6a",
        "26ae6c584ebd339b5b64b7eca50274529284dfdd58e66e1f359ba5309360db42"),
    "intervals": (
        "f39811f55d7c9ca75241142f6fe8191cba0bbdbe5df33c59dc850fb753716132",
        "b104c84fae8374f46375857f544e71a2300e4e0dee7cbc08ed631e92141ee6de",
        "8862a5d9cb7b3a42e257bdca0f05023a931149550dde965105434d4d51189796",
        "a6555185cea8e8a93659769184c2c65b1c0ffdcba380b1e321127df8ec0ccdd4"),
}


def snapshot(root, name):
    source = cli.EXAMPLE if name == "registration" else cli.EXAMPLE / name
    root.mkdir(parents=True)
    for filename, expected in zip(NAMES, CASES[name], strict=True):
        data = (source / filename).read_bytes().replace(b"\r\n", b"\n")
        if digest(data) != expected:
            raise ValueError("Benchmark fixture changed")
        (root / filename).write_bytes(data)


def offline(case, repairs):
    results = []
    for filename in ("broken.py", "fixed.py")[:repairs+1]:
        source = (case / filename).read_text(encoding="utf8")
        status, _ = check(source, (case / "acceptance.py").read_bytes(), docker=False)
        results.append(status)
        if status != "BLOCKED":
            break
    return dict(status=results[-1], first=results[0], attempts=len(results), tokens=None)


def evaluate_one(root, args):
    with redirect_stdout(StringIO()):
        cli.run(args, output=root)
    path, = root.glob("*/report.json")
    report = json.loads(path.read_bytes())
    rounds = report["rounds"]
    return dict(status=report["status"], first=rounds[0]["status"],
                attempts=len(rounds), tokens=report["tokens"])


def summary(rows):
    total = len(rows)
    passed = sum(r["status"] == "PASS" for r in rows)
    first_blocked = sum(r["first"] == "BLOCKED" for r in rows)
    repaired = sum(r["status"] == "PASS" and r["first"] == "BLOCKED" for r in rows)
    return dict(tasks=total, passed=passed, success_rate=passed / total,
                first_pass_rate=sum(r["first"] == "PASS" for r in rows) / total,
                errors=sum(r["status"] == "ERROR" for r in rows),
                repaired=repaired, repair_rate=repaired / first_blocked if first_blocked else None,
                tokens=None if any(r["tokens"] is None for r in rows) else sum(r["tokens"] for r in rows))


def run(output, *, models=None, repairs=1, timeout=180, max_tokens=30000):
    if repairs not in range(4) or min(timeout, max_tokens) <= 0:
        raise ValueError("Invalid budget")
    live = models is not None
    image = None
    agents = ["codex", "claude"]
    if live:
        if set(models) != set(agents) or not all(models.values()):
            raise ValueError("Both model names are required")
        settings = dict(codex=Settings(model=models["codex"]), claude=ClaudeSettings(models["claude"]))
        for agent in agents:
            if not all(diagnose(settings[agent]).values()):
                raise ValueError("Preflight failed for " + agent)
        image = LocalScanners().image()
        if not re.fullmatch("sha256:[0-9a-f]{64}", image):
            raise ValueError("Expected pinned image")
        secrets.SystemRandom().shuffle(agents)
    root = output / uuid.uuid4().hex
    private = root / "private"
    for name in CASES:
        snapshot(private / name, name)
    mapping = dict(zip(("A", "B"), agents)) if live else {"fixture": "offline"}
    atomic_write(private / "key.json", json.dumps(dict(agents=mapping, models=models)).encode())
    rows = {label: [] for label in mapping}
    report = dict(mode="paired" if live else "offline-fixture", dataset="registration-intervals-events-v2",
                  image=image, repairs=repairs, timeout=timeout, max_tokens_per_task=max_tokens,
                  rows=rows, complete=False)
    path = root / "blind.json"
    atomic_write(path, json.dumps(report, indent=2).encode())
    for i, name in enumerate(CASES):
        case = private / name
        for label in list(mapping)[::(-1 if i % 2 else 1)]:
            agent = mapping[label]
            try:
                if live:
                    args = SimpleNamespace(action=agent, case=case, settings=settings[agent],
                                           repairs=repairs, timeout=timeout, max_tokens=max_tokens, image=image)
                    row = evaluate_one(case / label, args)
                else:
                    row = offline(case, repairs)
            except (OSError, ValueError, KeyError, IndexError, sqlite3.Error, subprocess.SubprocessError):
                row = dict(status="ERROR", first="ERROR", attempts=0, tokens=None)
            rows[label].append(dict(case=name, **row))
            atomic_write(path, json.dumps(report, indent=2).encode())
    report.update(complete=True, summary={k: summary(v) for k, v in rows.items()})
    atomic_write(path, json.dumps(report, indent=2).encode())
    return path, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--codex-model")
    parser.add_argument("--claude-model")
    parser.add_argument("--repairs", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--max-tokens", type=int, default=30000)
    args = parser.parse_args()
    if args.live != bool(args.codex_model) or args.live != bool(args.claude_model):
        parser.error("Use --live with both model names")
    try:
        models = dict(codex=args.codex_model, claude=args.claude_model) if args.live else None
        path, result = run(Path("runs"), models=models, repairs=args.repairs,
                           timeout=args.timeout, max_tokens=args.max_tokens)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print("Benchmark blocked", type(exc).__name__)
        return 2
    print(result["mode"], path)
    print(json.dumps(result["summary"], indent=2))
    return int(any(s["errors"] for s in result["summary"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
