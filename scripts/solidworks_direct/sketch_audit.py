"""SW2024 swConstrainedStatus_e, swSketchRelationFilterType_e and swConstraintType_e."""

import json
from collections import Counter
from pathlib import Path

from .core import com, features, get, pc, ref, require

STATES = {
    1: "unknown",
    2: "under",
    3: "full",
    4: "over",
    5: "no_solution",
    6: "invalid",
    7: "autosolve_off",
}
KINDS = ("ProfileFeature", "3DProfileFeature")


def status(sk):
    try:
        code = get(sk, "GetConstrainedStatus")
    except Exception:
        code = None
    return code, STATES.get(code, "unknown")


def allowed(row, mode):
    require(mode in ("strict", "engineering", "relaxed"), "invalid constraint policy")
    if row["error"] or row.get("conflicts") or row.get("dangling"):
        return False
    return row["state"] == "full" or (
        row["state"] == "under"
        and (mode == "relaxed" or mode == "engineering" and row.get("controlled", False))
    )


def read(f, part, proof=None, linked=()):
    sk = get(f, "GetSpecificFeature2")
    code, state = status(sk)
    w = ref(pc.VT_BOOL)
    err = f.GetErrorCode2(w)
    row = dict(
        part=part,
        name=f.Name,
        kind=f.GetTypeName2,
        code=code,
        state=state,
        error=bool(err or w.value),
        feature_code=err,
        dof=None,
        controlled=False,
    )
    issues = {}

    def query(k, fn):
        try:
            row[k] = fn()
        except Exception as exc:
            row[k] = None
            issues[k] = str(exc)[:140]

    query("entities", lambda: len(get(sk, "GetSketchSegments") or ()))
    query("points", lambda: len(get(sk, "GetSketchPoints2") or ()))

    def rels():
        rm = sk.RelationManager
        for key, index in [
            ("relations", 0),
            ("dangling", 1),
            ("conflicts", 2),
            ("external", 3),
            ("context", 4),
            ("broken", 6),
        ]:
            query(key, lambda: rm.GetRelationsCount(index))
        kinds = Counter(get(com.Dispatch(x), "GetRelationType") for x in (rm.GetRelations(0) or ()))
        row.update(fixed=kinds[17] + kinds[74], coincident=kinds[9], relation_types=dict(kinds))
        return sum(v for k, v in kinds.items() if k not in (1, 2, 3, 15, 43))

    query("geometric", rels)

    def dims():
        dd = get(f, "GetFirstDisplayDimension")
        ds = {}
        while dd is not None:
            dim = dd.GetDimension2(0)
            if dim:
                key = dim.FullName.split("@")
                if len(key) > 1 and key[1] == f.Name:
                    ds[key[0]] = dict(state=dim.DrivenState, si=dim.SystemValue)
            dd = f.GetNextDisplayDimension(dd)
        row.update(
            driving=sum(x["state"] == 2 for x in ds.values()),
            driven=sum(x["state"] == 1 for x in ds.values()),
        )
        row["equation_dimensions"] = [k for k in ds if k + "@" + row["name"] in linked]
        return ds

    query("dimensions", dims)
    query(
        "closed",
        lambda: sum(bool(get(com.Dispatch(c), "IsClosed")) for c in get(sk, "GetSketchContours") or ()),
    )
    row["has_external"] = bool(row["external"]) if row.get("external") is not None else None
    if row.get("broken") or row.get("dangling") or row.get("conflicts"):
        row["error"] = True
    if row.get("equation_dimensions"):
        row["equation_linked"] = True
    if proof:
        row.update(controlled=bool(proof.get("reproducible")), control=proof)
    row["method"] = (
        "SDK coordinates + native datum"
        if row["controlled"]
        else "native equations"
        if row.get("equation_linked")
        else "native dimensions"
        if row.get("driving")
        else "native relations"
        if row["state"] == "full"
        else "unverified"
    )
    row["advice"] = (
        "none"
        if state == "full" and not row["error"]
        else "regenerate from recorded section parameters"
        if row["controlled"] and state == "under"
        else "add origin and size dimensions"
        if state == "under"
        else "inspect solver, conflicting and dangling relations"
    )
    if issues:
        row["unavailable"] = issues
    return row


def sketches(doc):
    seen = set()

    def visit(f, depth):
        require(depth < 64, "feature nesting")
        key = (f.Name, f.GetTypeName2)
        if key in seen:
            return
        seen.add(key)
        if key[1] in KINDS:
            yield f
            return
        child = get(f, "GetFirstSubFeature")
        while child:
            yield from visit(child, depth + 1)
            child = get(child, "GetNextSubFeature")

    for f in features(doc):
        yield from visit(f, 0)


def summarize(rows, mode="engineering"):
    counts = Counter(r["state"] for r in rows)
    n = len(rows)
    for r in rows:
        r["accepted"] = allowed(r, mode)
    return dict(
        total=n,
        **{k: counts[k] for k in STATES.values()},
        conflict=sum(bool(r.get("conflicts")) for r in rows),
        full_pct=round(100 * counts["full"] / n, 2) if n else None,
        failed=sum(not r["accepted"] for r in rows),
        exceptions=sum(r["state"] == "under" and r["accepted"] for r in rows),
    )


def audit(doc, mode="engineering", proofs=None):
    require(doc and doc.GetType in (1, 2), "activate a part or assembly")
    rows = []
    missing = []
    parts = {}
    seen = set()

    def scan(d):
        key = d.GetPathName or d.GetTitle
        if key in seen:
            return
        seen.add(key)
        local = []
        from .parameters import graph

        try:
            linked = {r["key"] for r in graph(d)}
        except Exception:
            linked = set()
        for f in sketches(d):
            try:
                r = read(f, key, (proofs or {}).get(Path(key).stem, {}).get(f.Name), linked)
            except Exception as exc:
                r = dict(
                    part=key,
                    name=f.Name,
                    kind=f.GetTypeName2,
                    state="unknown",
                    error=True,
                    reason=str(exc)[:200],
                )
            local.append(r)
        if local or d.GetType == 1:
            parts[key] = summarize(local, mode)
        rows.extend(local)

    scan(doc)
    if doc.GetType == 2:
        for c in doc.GetComponents(False) or ():
            d = get(c, "GetModelDoc2")
            if d is None:
                missing.append(c.Name2)
            else:
                scan(d)
    summary = summarize(rows, mode)
    return dict(
        summary=summary,
        mode=mode,
        parts=parts,
        rows=rows,
        unresolved=missing,
        passed=not missing and not summary["failed"],
    )


def report(doc, path, mode):
    info = audit(doc, mode, verified_proofs(doc))
    with Path(path).open("x", encoding="utf8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    return dict(
        info["summary"],
        passed=info["passed"],
        path=str(path),
        issues=[r["name"] for r in info["rows"] if not r["accepted"]][:12],
    )


def verified_proofs(doc):
    from .constraints import proof
    from .geometry import section
    from .master import digest, fingerprint, resolve

    if not doc.GetPathName:
        return {}
    root = Path(doc.GetPathName).parent
    if not all((root / k).exists() for k in ["manifest.json", "task.json", "progress.json"]):
        return {}
    src = json.loads((root / "manifest.json").read_text(encoding="utf8"))["sources"]
    task = json.loads((root / "task.json").read_text(encoding="utf8"))
    if fingerprint(task) != json.loads((root / "progress.json").read_text(encoding="utf8"))["job"]:
        return {}
    _, job = resolve(task)
    docs = [doc] + (
        [get(c, "GetModelDoc2") for c in doc.GetComponents(False)] if doc.GetType == 2 else []
    )
    proofs = {}
    for d in docs:
        if d is None or d.GetType != 1 or d.GetSaveFlag:
            continue
        path = Path(d.GetPathName)
        if path.parent != root or path.stem in proofs or src.get(path.name) != digest(path):
            continue
        entry = job["parts"].get(path.stem, {})
        out = {}
        for op, key, *args in entry.get("ops", []):
            if op != "foil":
                continue
            base, params, *frame = args
            u, lower = section(**params)
            out[key] = proof(params, base, frame[0] if frame else None, u[::-1] + lower[1:])
        proofs[path.stem] = out
    return proofs

