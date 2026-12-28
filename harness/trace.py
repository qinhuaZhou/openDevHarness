"""Export a finished run as OTLP JSON on disk. No collector or network access."""
import argparse
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re

from .quality import digest
from .state import atomic_write


def timestamp(value):
    if type(value) not in (int, Decimal) or not 0 <= value < 18_446_744_073:
        raise ValueError("Invalid timestamp")
    return int(value * 1_000_000_000)


def attributes(fields):
    result = []
    for key, value in fields.items():
        if value is None:
            continue
        if type(value) is int and 0 <= value < 2**63:
            encoded = {"intValue": str(value)}
        elif isinstance(value, str):
            encoded = {"stringValue": value}
        else:
            raise ValueError("Invalid numeric attribute")
        result.append(dict(key=key, value=encoded))
    return result


def convert(report, task):
    if (not re.fullmatch("[0-9a-f]{12}", task) or report["task_id"] != task
            or report["schema_version"] != 1 or report["phase"] != "DONE"
            or report["agent"] not in ("demo", "codex", "claude")
            or not isinstance(report["rounds"], list) or not 1 <= len(report["rounds"]) <= 4
            or report["status"] != report["rounds"][-1]["status"]):
        raise ValueError("Expected a finished run")
    trace_id = digest(("odh/run/" + task).encode())[:32]

    def span(item, name, identity, fields):
        start = timestamp(item["started_at"])
        end = start + timestamp(item["elapsed_s"])
        status = item["status"]
        if not start or end >= 2**64 or status not in ("PASS", "BLOCKED", "ERROR"):
            raise ValueError("Invalid span")
        return dict(traceId=trace_id, spanId=digest(identity.encode())[:16], name=name, kind=1,
                    startTimeUnixNano=str(start), endTimeUnixNano=str(end),
                    status={"code":1 if status == "PASS" else 2},
                    attributes=attributes({"odh.status":status, **fields}))

    tokens = report.get("tokens")
    if tokens is not None and type(tokens) is not int:
        raise ValueError("Invalid tokens")
    root = span(report, "harness.run", task, {"odh.task":task, "odh.agent":report["agent"],
                                             "odh.tokens":tokens})
    spans = [root]
    previous_end = int(root['startTimeUnixNano'])
    for index, item in enumerate(report["rounds"]):
        identity = f"{task}:{index}"
        if (item["round_id"] != identity or type(item["attempt"]) is not int or item["attempt"] != index
                or (index < len(report["rounds"])-1 and item["status"] != "BLOCKED")):
            raise ValueError("Invalid run sequence")
        child = span(item, "harness.generate" if not index else "harness.repair", identity,
                     {"odh.attempt":index})
        # Durations in report.json are rounded independently to milliseconds.
        start = int(child["startTimeUnixNano"])
        end = int(child["endTimeUnixNano"])
        if (start < int(root["startTimeUnixNano"]) or start + 500_000 < previous_end
                or end > int(root["endTimeUnixNano"]) + 1_000_000):
            raise ValueError("Invalid round timeline")
        previous_end = end
        child["parentSpanId"] = root["spanId"]
        spans.append(child)
    return {"resourceSpans":[{"resource":{"attributes":attributes({"service.name":"OpenDevHarness"})},
                              "scopeSpans":[{"scope":{"name":"harness.trace"}, "spans":spans}]}]}


def export(folder):
    source = folder / "report.json"
    output = folder / "trace.json"
    if (folder.is_symlink() or source.is_symlink() or source.stat().st_size > 2**20
            or output.is_symlink() or (folder / "trace.json.tmp").is_symlink()):
        raise ValueError("Unsupported report path")
    data = json.loads(source.read_bytes(), parse_float=Decimal)
    result = convert(data, folder.name)
    atomic_write(output, json.dumps(result, indent=2).encode())
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    try:
        print(export(parser.parse_args().folder))
    except (ValueError, OSError, IndexError, KeyError, TypeError, RecursionError, InvalidOperation):
        parser.error("Expected a valid completed task folder")
