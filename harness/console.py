"""Build a local, read-only report snapshot from allowlisted fields."""
import argparse
from datetime import datetime
import json
import math
from pathlib import Path
import re
import secrets

from .quality import resource
from .state import atomic_write

REPORTS = {"report":"开发", "gate":"门禁", "delivery":"交付", "review":"审核", "blind":"盲测"}
STATES = {"RUNNING","GENERATING","CHECKING","BLOCKED","PASS","ERROR","REVIEW","CONFIRMED",
          "AUTHORIZED","LOCAL_PASS","COMPLETE","INCOMPLETE","UNKNOWN"}
STEPS = set("fixture gate preview delivery review audit container module_tests project_tests project_syntax image dependencies secrets sonarqube registration "
            "script browser merge recheck build start health assets e2e target".split())
AGENTS = {"demo":"离线示例", "claude":"Claude Code", "codex":"Codex"}


def number(value):
    if type(value) in (int, float) and 0 <= value <= 10**12 and math.isfinite(value):
        return value
    return None


def safe_state(value):
    return value if value in STATES else "UNKNOWN"


def extract(kind, data):
    row = dict(kind=REPORTS[kind], status=safe_state(data.get("status")), events=[],
               tokens=None, elapsed=None, note="", changes=[])
    if kind == "report":
        row.update(note=AGENTS.get(data["agent"], "未知执行器"), elapsed=number(data.get("elapsed_s")),
                   tokens=number(data.get("tokens")))
        rounds = data["rounds"]
        if not isinstance(rounds, list) or len(rounds) > 15:
            raise ValueError
        if row["status"] == "PASS" and (not rounds or rounds[-1]["status"] != "PASS"
                or any(item["status"] != "BLOCKED" for item in rounds[:-1])):
            row.update(status="ERROR", note="轮次与结果不一致")
        for i, item in enumerate(rounds):
            row["events"].append(["首次生成" if not i else f"修复 {i}", safe_state(item["status"]),
                                  number(item.get("elapsed_s"))])
    elif kind in ("gate", "delivery"):
        steps = data.get("steps", [])
        if not isinstance(steps, list) or len(steps) > 32:
            raise ValueError
        failed = data.get("failed_step")
        if failed is not None:
            row["status"] = "ERROR"
        failure = max((i for i, name in enumerate(steps) if name == failed), default=-1)
        for i, name in enumerate(steps):
            if name in STEPS:
                state = "ERROR" if i == failure else "PASS"
                row["events"].append([name, state, None])
        if failed not in (None, "cleanup") and (failure < 0 or failed not in STEPS):
            row["events"].append(["其他步骤", "ERROR", None])
        if row["status"] in ("PASS", "LOCAL_PASS", "AUTHORIZED") and not row["events"]:
            row["status"] = "UNKNOWN"
        if kind == "delivery":
            row["note"] = {"local-merge-check":"本地合并复验", "offline-project":"多文件演练", "ephemeral-test":"临时镜像验收",
                           "isolated-merge-check":"隔离合并复验"}.get(
                data.get("mode"), "本地演练")
            if data.get("cleaned") is True:
                row["events"].append(["清理", "PASS", None])
            elif data.get("cleaned") is False:
                row["status"] = "ERROR"
                row["events"].append(["清理", "ERROR", None])
            elif row["status"] == "PASS":
                row["status"] = "UNKNOWN"
                row["events"].append(["清理", "UNKNOWN", None])
        elif row["status"] == "LOCAL_PASS":
            row["note"] = "本地通过，未授权"
        elif row["status"] == "AUTHORIZED":
            row["note"] = "历史签发记录"
        else:
            row["note"] = "项目验收"
    elif kind == "review":
        row["note"] = "项目补丁" if data.get("mode") == "project" else "原型草稿"
        for path, change in data.get("changes", {}).items():
            name = path.split("/")[-1]
            if name in {"index.html","openapi.json","solution.py","acceptance.py","__main__.py"} and change in ("A","M"):
                row["changes"].append(["新增" if change == "A" else "修改", name])
    else:
        row["note"] = "双执行器" if data.get("mode") == "paired" else "离线演练"
        row["status"] = "COMPLETE" if data.get("complete") is True else "INCOMPLETE"
        for label, tasks in data["rows"].items():
            if label not in {"A", "B", "fixture"}:
                continue
            for task in tasks[:100]:
                if task["case"] in {"events", "registration", "intervals"}:
                    row["events"].append([label+" / "+task["case"], safe_state(task["status"]), None])
    return row


def snapshot(root):
    if not root.is_dir():
        raise ValueError("Missing runs directory")
    rows = []
    excluded = 0
    for folder in root.iterdir():
        if (not re.fullmatch("[a-f0-9]{12}([a-f0-9]{20})?", folder.name)
                or folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != root.resolve()):
            continue
        for kind in REPORTS:
            path = folder / (kind + ".json")
            try:
                if not path.is_file():
                    continue
                if path.is_symlink() or path.stat().st_size > 2**20:
                    raise ValueError
                row = extract(kind, json.loads(path.read_bytes()))
                stamp = datetime.fromtimestamp(path.stat().st_mtime)
                rows.append(dict(row, id=folder.name, time=stamp.isoformat(timespec="seconds")))
            except (OSError, ValueError, TypeError, KeyError, RecursionError, AttributeError, OverflowError):
                excluded += 1
    rows.sort(key=lambda r: (r["time"], r["id"]), reverse=True)
    return dict(rows=rows[:500], excluded=excluded, omitted=max(0,len(rows)-500),
                generated=datetime.now().strftime("%Y-%m-%d %H:%M"))


def build(root):
    report = snapshot(root)
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    html = resource("console.html").decode().replace("@@NONCE@@", secrets.token_hex(16))
    destination = root / "console.html"
    if destination.is_symlink() or destination.with_suffix(".html.tmp").is_symlink():
        raise ValueError("Unsafe output path")
    atomic_write(destination, html.replace("@@DATA@@", payload).encode())
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("runs"))
    print(build(parser.parse_args().root).resolve())
