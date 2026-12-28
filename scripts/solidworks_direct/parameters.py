"""Native equations, explicit SI checks, current configuration."""

import re

from .core import NULL, features, geometry, get, pc, ref, require


def indexed(obj, key, i, *value):
    ole = obj._oleobj_
    return ole.Invoke(
        ole.GetIDsOfNames(key),
        0,
        pc.DISPATCH_PROPERTYPUT if value else pc.DISPATCH_PROPERTYGET,
        not value,
        i,
        *value,
    )


def graph(d):
    eq = get(d, "GetEquationMgr")
    rows = []
    for i in range(get(eq, "GetCount")):
        raw = indexed(eq, "Equation", i)
        lhs, rhs = raw.split("=", 1)
        rows.append(
            dict(
                index=i,
                key=lhs.strip(' "'),
                expression=raw,
                depends=re.findall(r'"([^"]+)"', rhs),
                value=indexed(eq, "Value", i),
                status=eq.Status,
            )
        )
    return rows


def rebuild(d):
    require(d.ForceRebuild3(False), "rebuild failed")
    for f in features(d):
        w = ref(pc.VT_BOOL)
        code = f.GetErrorCode2(w)
        require(not code and not w.value, f"{f.Name}: {code}/{w.value}")
        if f.GetTypeName2 == "MateGroup":
            sub = f.GetFirstSubFeature
            while sub:
                warning = ref(pc.VT_BOOL)
                code = sub.GetErrorCode2(warning)
                require(not code and not warning.value, "mate " + sub.Name)
                sub = sub.GetNextSubFeature
    if d.GetType == 1:
        from .sketch_audit import sketches, status

        for f in sketches(d):
            code, state = status(f.GetSpecificFeature2)
            require(code in (2, 3), f"{f.Name} {state}")
        from .domains import check_solid

        bodies = d.GetBodies2(0, False) or ()
        require(bodies, "missing solids")
        for body in bodies:
            check_solid(body)
        return geometry(d)
    return {}


def equations(owner, table, expect=None):
    d = owner.guard()
    eq = get(d, "GetEquationMgr")
    require(not eq.LinkToFile, "external equation file")
    from .sketch_audit import sketches, status

    prior = {f.Name: status(f.GetSpecificFeature2)[0] for f in sketches(d)} if d.GetType == 1 else {}
    count = len(d.GetBodies2(0, False) or ()) if d.GetType == 1 else None
    old = graph(d)
    by = {r["key"]: r for r in old}
    order = equation_order(table, old)
    added = []
    changed = []
    try:
        for key in order:
            expr = table[key]
            line = f'"{key}" = {expr}'
            if key in by:
                r = by[key]
                changed.append(r)
                indexed(eq, "Equation", r["index"], line)
            else:
                i = eq.Add2(-1, line, True)
                require(i >= 0, "equation rejected " + line)
                added.append(i)
        get(eq, "EvaluateAll")
        result = rebuild(d)
        if count is not None:
            require(count == result["solids"], "body count changed")
            for f in sketches(d):
                if prior.get(f.Name) == 3:
                    require(status(f.GetSpecificFeature2)[0] == 3, "lost constraints " + f.Name)
        state = graph(d)
        require(
            set(table) <= {r["key"] for r in state} and all(r["status"] >= 0 for r in state),
            f"equation error {state}",
        )
        for k, v in (expect or {}).items():
            p = d.Parameter(k)
            require(p and abs(p.SystemValue - v) < 1e-8, "dimension mismatch " + k)
        return dict(geometry=result, equations=state)
    except Exception:
        owner.guard()
        for i in reversed(added):
            eq.Delete(i)
        for r in reversed(changed):
            indexed(eq, "Equation", r["index"], r["expression"])
        get(eq, "EvaluateAll")
        restored = rebuild(d)
        if count is not None:
            require(restored["solids"] == count, "rollback changed solid count")
            require({f.Name: status(f.GetSpecificFeature2)[0] for f in sketches(d)} == prior,
                    "rollback changed sketch state")
        require(
            [r["expression"] for r in graph(d)] == [r["expression"] for r in old], "rollback mismatch"
        )
        raise


def diameter(owner, sketch, radius):
    d = owner.guard()
    from .sketch_audit import read

    for row in (read(d.FeatureByName(sketch), d.GetTitle).get("dimensions") or {}).items():
        if abs(row[1]["si"] - 0.002 * radius) < 1e-8:
            return row[0] + "@" + sketch
    app = owner.session.app
    sm = d.SketchManager
    old = app.GetUserPreferenceToggle(10)
    d.ClearSelection2(True)
    owner._pick(sketch)
    get(d, "EditSketch")
    require(sm.ActiveSketch, "edit " + sketch)
    try:
        app.SetUserPreferenceToggle(10, False)
        seg = next(
            x
            for x in get(sm.ActiveSketch, "GetSketchSegments")
            if get(x, "GetType") == 1 and abs(get(x, "GetRadius") * 1000 - radius) < 1e-5
        )
        d.ClearSelection2(True)
        require(seg.Select4(False, NULL), "circle selection")
        dd = d.AddDiameterDimension2(radius * 0.0012, 0.01, 0.0)
        require(dd, "diameter dimension")
        dim = dd.GetDimension2(0)
        require(abs(dim.SystemValue - 0.002 * radius) < 1e-7, "diameter value")
        return dim.FullName.split("@")[0] + "@" + sketch
    finally:
        app.SetUserPreferenceToggle(10, old)
        sm.InsertSketch(True)


def suppress(owner, states):
    d = owner.guard()
    initial = {}
    before = geometry(d) if d.GetType == 1 else {}

    def set_state(name, state):
        f = d.FeatureByName(name)
        require(f and f.SetSuppression2(0 if state else 1, 1, None), "suppression " + name)

    try:
        for k, v in states.items():
            initial[k] = bool(get(d.FeatureByName(k), "IsSuppressed"))
            set_state(k, v)
        return before, rebuild(d)
    except Exception:
        owner.guard()
        for k, v in reversed(list(initial.items())):
            set_state(k, v)
        rebuild(d)
        raise

def equation_order(table, old=()):
    """Order new assignments and reject cycles touching them before COM mutation."""
    from graphlib import TopologicalSorter
    edges = {r["key"]: r["depends"] for r in old}
    for name, expr in table.items():
        require(name.strip() and not any(ch in name for ch in ['"', '=', '\n', '\r']),
                "invalid equation name")
        edges[name] = re.findall(r'"([^"]+)"', str(expr))
    needed, pending = {}, list(table)
    while pending:
        name = pending.pop()
        if name in needed:
            continue
        needed[name] = [x for x in edges[name] if x in edges]
        pending.extend(needed[name])
    return [k for k in TopologicalSorter(needed).static_order() if k in table]

