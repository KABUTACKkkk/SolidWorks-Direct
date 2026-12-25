"""Safe arithmetic for parameter templates, no Python eval."""

import ast
import hashlib
import json
import math
import operator
from pathlib import Path

from .core import require

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def value(expr, params):
    def calc(n):
        if isinstance(n, ast.Constant) and type(n.value) in (float, int):
            return n.value
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id == "sqrt"
            and len(n.args) == 1
            and not n.keywords
        ):
            return math.sqrt(calc(n.args[0]))
        if isinstance(n, ast.Name):
            return params[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -calc(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](calc(n.left), calc(n.right))
        raise ValueError("unsupported master expression " + expr)

    v = calc(ast.parse(expr, mode="eval").body)
    require(math.isfinite(v), "nonfinite expression")
    return v


def resolve(job):
    p = dict(job["master"])
    require(
        all(k.isidentifier() and type(v) in (float, int) and math.isfinite(v) for k, v in p.items()),
        "invalid master values",
    )
    pending = dict(job.get("derived", {}))
    require(not p.keys() & pending.keys(), "duplicate variables")
    while pending:
        for k, e in list(pending.items()):
            try:
                p[k] = value(e, p)
            except KeyError:
                continue
            del pending[k]
            break
        else:
            raise ValueError("cycle or missing parameter " + str(list(pending)))
    for k, limit in job.get("limits", {}).items():
        lo, hi, *flags = limit
        require(lo <= p[k] <= hi and (not flags or int(p[k]) == p[k]), "range or count " + k)
        if flags:
            p[k] = int(p[k])
    for e in job.get("positive", []):
        require(value(e, p) > 0, "design limit " + e)

    def fill(obj):
        if isinstance(obj, dict):
            return {k: fill(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [fill(x) for x in obj]
        if isinstance(obj, str) and obj.startswith("="):
            return value(obj[1:], p)
        if isinstance(obj, str) and "{" in obj:
            return obj.format_map(p)
        return obj

    return p, fill(job["template"])


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def stale(root, job):
    root = Path(root)
    data = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    changed = [
        k for k, h in data["sources"].items() if not (root / k).is_file() or digest(root / k) != h
    ]
    params = resolve(job)[0]
    different = data["parameters"] != params or data["template"] != fingerprint(job["template"])
    missing = [
        k for k, v in data["derived"].items() if not (root / k).is_file() or digest(root / k) != v
    ]
    return dict(
        stale=bool(changed or different or missing),
        sources=changed,
        master_changed=different,
        derived=missing,
    )
