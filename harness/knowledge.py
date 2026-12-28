"""Read only approved Git blobs at one fixed revision, filtered before retrieval."""
import argparse
import ast
from collections import Counter
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

from .mr import git
from .quality import digest

IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
OID = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
KINDS = {"api", "python", "adr", "guide", "defect"}
FAILURES = (ValueError, TypeError, AttributeError, KeyError, OSError, subprocess.SubprocessError,
            RecursionError, OverflowError)


def terms(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    for word in re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", text):
        if word.isascii():
            yield word
        else:
            yield from word
            for i in range(len(word)-1):
                yield word[i:i+2]


def permitted(settings):
    if (not IDENT.fullmatch(settings["project"]) or not IDENT.fullmatch(settings["role"])
            or not OID.fullmatch(settings["commit"]) or not Path(settings["repo"]).is_absolute()
            or not isinstance(settings["documents"], list) or len(settings["documents"]) > 100):
        raise ValueError("Invalid knowledge configuration")
    seen = set()
    for doc in settings["documents"]:
        path = doc["path"]
        roles = doc["roles"]
        if (not isinstance(roles, list) or not roles or not all(IDENT.fullmatch(r) for r in roles)
                or not IDENT.fullmatch(doc["project"]) or doc["kind"] not in KINDS
                or len(path) > 256 or not all(IDENT.fullmatch(p) for p in path.split("/"))
                or path.casefold() in seen):
            raise ValueError("Invalid document rule")
        seen.add(path.casefold())
        if doc["project"] == settings["project"] and settings["role"] in roles:
            yield doc


def documents(settings):
    repo = Path(settings["repo"])
    commit = settings["commit"]
    rules = list(permitted(settings))
    if not rules:
        return
    if git(repo, "cat-file", "-t", commit) != b"commit":
        raise ValueError("Expected commit")
    total = 0
    for rule in rules:
        path = rule["path"]
        raw = git(repo, "ls-tree", "-lz", commit, "--", path, raw=True)
        meta, actual = raw.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        if (mode not in (b"100644", b"100755") or kind != b"blob"
                or actual != path.encode() + b"\0" or int(size) > 131072):
            raise ValueError("Invalid document")
        total += int(size)
        if total > 2**20:
            raise ValueError("Knowledge snapshot too large")
        data = git(repo, "cat-file", "blob", oid.decode(), raw=True)
        if len(data) != int(size) or b"\0" in data:
            raise ValueError("Invalid text")
        text = data.decode("utf8")
        symbols = []
        if rule["kind"] == "python":
            try:
                symbols = [node.name for node in ast.parse(text).body
                           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            except SyntaxError:
                pass
        yield dict(path=path, kind=rule["kind"], blob=oid.decode(), sha256=digest(data)), text, symbols


def search(config, query, *, limit=5, budget=4096, expected_config=None, for_model=False):
    if (not isinstance(query, str) or not 1 <= len(query) <= 160 or type(limit) is not int
            or not 1 <= limit <= 10 or type(budget) is not int or not 512 <= budget <= 16384):
        raise ValueError("Invalid search parameters")
    words = set(terms(query))
    if not words:
        raise ValueError("Expected searchable terms")
    raw = config.read_bytes()
    if expected_config is not None and raw != expected_config:
        raise ValueError("Knowledge permissions changed")
    settings = json.loads(raw)
    if for_model:
        settings["documents"] = [doc for doc in permitted(settings) if doc.get("send_to_model") is True]
    items = []
    counts = Counter()
    for meta, text, symbols in documents(settings):
        frequency = Counter(terms(text))
        counts.update(frequency.keys() & words)
        items.append((meta, text, symbols, frequency))
    n = len(items)
    avg = sum(item[3].total() for item in items) / max(n, 1) or 1
    ranked = []
    for meta, text, symbols, frequency in items:
        length = frequency.total()
        score = 0.0
        for word in sorted(words & frequency.keys()):
            tf = frequency[word]
            score += math.log(1+(n-counts[word]+0.5)/(counts[word]+0.5)) * (
                tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length/avg)))
        if not score:
            continue
        if words.intersection(s.casefold() for s in symbols):
            score += 3
        if meta["kind"] in ("api", "python"):
            score *= 1.25
        lines = text.splitlines()
        i = max(range(len(lines)), key=lambda j: len(words.intersection(terms(lines[j]))))
        line = lines[i]
        pos = min((index for w in words if (index := line.casefold().find(w)) >= 0), default=0)
        snippet = "\n".join([line[max(0,pos-80):], *lines[i+1:i+4]])[:500]
        ranked.append((-score, meta["path"], dict(meta, line=i+1, excerpt=snippet)))
    report = dict(project=settings["project"], commit=settings["commit"], results=[])
    for _, _, hit in sorted(ranked)[:limit]:
        report["results"].append(hit)
        while len(encode(report)) > budget and len(hit["excerpt"]) > 16:
            hit["excerpt"] = hit["excerpt"][:len(hit["excerpt"])//2]
        if len(encode(report)) > budget:
            report["results"].pop()
            break
    if config.read_bytes() != raw:
        raise ValueError("Knowledge permissions changed")
    return report


def encode(report):
    return json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode()


def model_context(config, query, agent, model):
    """Reading a document does not by itself allow disclosure to a model."""
    try:
        raw = config.read_bytes()
        policy = json.loads(raw)["model_context"]
        if (agent not in ("claude", "codex") or not model or policy["agent"] != agent
                or policy["model"] != model):
            raise ValueError
        result = search(config, query, expected_config=raw, for_model=True, budget=policy["budget"])
        if not result["results"]:
            raise ValueError
        data = encode(result)
        metadata = dict(config=digest(raw), query=digest(query.encode()), content=digest(data),
                        commit=result["commit"], documents=len(result["results"]), bytes=len(data))
        return metadata, data.decode()
    except FAILURES:
        raise ValueError("No approved model context available") from None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("query")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--budget", type=int, default=4096, help="Maximum result size in UTF-8 bytes")
    args = parser.parse_args()
    try:
        result = search(args.config, args.query, limit=args.limit, budget=args.budget)
        sys.stdout.buffer.write(encode(result) + b"\n")
    except FAILURES:
        print("Knowledge search unavailable", file=sys.stderr)
        raise SystemExit(1)
