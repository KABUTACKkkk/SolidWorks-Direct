"""Native sketch policies and geometric checks. Coordinates in mm."""

import hashlib
import json
import math

from .core import NULL, features, get, require
from .geometry import read_points, section, xyz
from .sketch_audit import status

REL = {
    "horizontal": "HORIZONTAL2D",
    "vertical": "VERTICAL2D",
    "coincident": "COINCIDENT",
    "tangent": "TANGENT",
    "parallel": "PARALLEL",
    "perpendicular": "PERPENDICULAR",
    "concentric": "CONCENTRIC",
    "symmetric": "SYMMETRIC",
    "fixed": "FIXED",
    "collinear": "COLINEAR",
    "equal": "SAMELENGTH",
    "midpoint": "ATMIDDLE",
    "coradial": "CORADIAL",
    "alongX": "ALONGX3D",
    "alongY": "ALONGY3D",
    "alongZ": "ALONGZ3D",
    "mergePoints": "MERGEPOINTS",
    "pierce": "ATPIERCE",
    "horizontalPoints": "HORIZONTALPOINTS2D",
    "verticalPoints": "VERTICALPOINTS2D",
}


def prepare(items, tol=1e-5):
    from .sketch import primitives

    rows = []
    points = []
    seen = set()
    edges = []

    def snap(p):
        t = xyz(p)
        for u in points:
            if math.dist(t, u) < tol:
                return u
        points.append(t)
        return t

    for kind, args in primitives(items):
        a = list(args)
        if kind in ("line", "center", "arc", "arc3"):
            i = 1 if kind == "arc" else 0
            p, q = map(snap, a[i : i + 2])
            a[i : i + 2] = [p, q]
            require(p != q, "zero edge")
            if kind in ("line", "center"):
                key = frozenset((p, q))
                require(key not in seen, "duplicate edge")
                seen.add(key)
                if kind == "line":
                    edges.append((p, q))
        elif kind == "spline":
            ps = read_points(a[0], **(a[1] if len(a) > 1 else {}))
            ps[0] = snap(ps[0])
            ps[-1] = snap(ps[-1])
            require(all(math.dist(p, q) > tol for p, q in zip(ps, ps[1:])), "duplicate spline point")
            require(len(a) <= 4, "unexpected spline options")
            a = [ps, {}, len(a) > 2 and a[2], a[3] if len(a) == 4 else {}]
        rows.append((kind, a))

    def det(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    for i, (a, b) in enumerate(edges):
        for c, d in edges[:i]:
            if len({x[2] for x in (a, b, c, d)}) == 1:
                require(
                    not (det(a, b, c) * det(a, b, d) < 0 and det(c, d, a) * det(c, d, b) < 0),
                    "crossing straight segments",
                )
    return rows


def validate_relations(rows, relations):
    pinned = set()
    for kind, *ids in relations:
        require(kind in REL and ids, f"invalid sketch relation {kind}")
        if kind == "fixed":
            for item in ids:
                pinned.add(item if isinstance(item, int) else item[0])
    require(len(pinned) <= 1 and len(pinned) < len(rows), "batch/all fixed is forbidden")


def control_spline(spline, options, local):
    """Explicit native handle edits. Handle IDs are SW SplinePointNumber values."""
    require(set(options) <= {"points", "handles"}, "unknown spline control")
    for key, point in options.get("points", {}).items():
        index = int(key)
        require(index >= 0 and spline.ModifyControlPoint(index, *local(point)), f"spline point {key}")
    if options.get("handles"):
        handles = {h.SplinePointNumber: h for h in get(spline, "GetSplineHandles") or ()}
        for key, spec in options["handles"].items():
            require(int(key) in handles and spec and set(spec) <= {"radial", "polar", "radius"},
                    f"spline handle {key}, available {list(handles)}")
            h = handles[int(key)]
            h.Editable = True
            for item, value in spec.items():
                require(math.isfinite(value), "invalid spline handle")
                if item == "radius":
                    require(value > 0, "radius must be positive")
                    h.CurvatureControlled = True
                    h.RadiusOfCurvature = value / 1000
                    require(abs(h.RadiusOfCurvature - value / 1000) < 1e-7, f"handle {key} radius")
                else:
                    h.TangentDriving = True
                    attr = "TangentRadialDirection" if item == "radial" else "TangentPolarDirection"
                    angle = math.radians(value)
                    setattr(h, attr, angle)
                    require(abs(math.remainder(getattr(h, attr) - angle, math.tau)) < 1e-7,
                            f"handle {key} {item}")


def planned_dimensions(rows, dims):
    """Greedy external lanes for automatic dimension text, including manual obstacles."""
    anchors = []
    for kind, a in rows:
        if kind == "circle":
            x, y = a[0][:2]
            anchors += [(x - a[1], y - a[1]), (x + a[1], y + a[1])]
        elif kind == "spline":
            anchors.extend(p[:2] for p in a[0])
        else:
            anchors.extend(p[:2] for p in a if isinstance(p, (list, tuple)))
    require(anchors, "no sketch geometry")
    xs, ys = zip(*anchors)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    pitch = max(5.0, 0.08 * max(x1 - x0, y1 - y0))
    occupied = [pos[:2] for _, pos, *_ in dims if pos is not None]
    for ids, pos, value, *tail in dims:
        require(len(tail) <= 2, "dimension arguments")
        if pos is None:
            k = tail[0] if tail else "length"
            for i in range(1, len(occupied) * 2 + 3):
                if k == "vertical":
                    pos = [x0 - pitch * i, (y0 + y1) / 2]
                elif k in ("diameter", "radius", "angle"):
                    pos = [x1 + pitch * i, y1 + pitch * i]
                else:
                    pos = [(x0 + x1) / 2, y0 - pitch * i]
                if all(math.dist(pos, p) >= pitch * 0.99 for p in occupied):
                    break
            occupied.append(pos)
        yield [ids, pos, value, *tail]


def native_dimensions(d, select, dims, local):
    used = set()
    for ids, pos, value, *kind in dims:
        k = kind[0] if kind else "length"
        token = (k, json.dumps(ids))
        require(token not in used, "duplicate dimension")
        used.add(token)
        select(ids)
        fn = {
            "length": "AddDimension2",
            "horizontal": "AddHorizontalDimension2",
            "vertical": "AddVerticalDimension2",
            "diameter": "AddDiameterDimension2",
            "radius": "AddRadialDimension2",
            "angle": "AddDimension2",
        }[k]
        dd = getattr(d, fn)(*local(pos))
        require(dd, "failed dimension " + k)
        dim = dd.GetDimension2(0)
        if len(kind) == 2:
            label = kind[1]
            require(label and "@" not in label, "dimension name")
            dim.Name = label
            require(dim.Name == label, f"dimension rename {label}")
        target = math.radians(value) if k == "angle" else value / 1000
        require(
            dim.DrivenState == 2
            and dim.SetSystemValue3(target, 1, None) == 0
            and abs(dim.SystemValue - target) < 1e-7,
            "not driving " + k,
        )


def finish(part, name, space=False, curved=False, anchor=None, auto_define=True):
    d = part.doc
    sm = d.SketchManager
    sk = sm.ActiveSketch
    d.ClearSelection2(True)
    before = status(sk)
    auto = None
    if before[0] == 2 and not curved and not space and auto_define:
        # Infer H/V, tangency, coincidence, concentricity, avoiding spurious equal sizes.
        auto = sm.FullyDefineSketch(True, True, 2 | 4 | 8 | 64 | 512, True, 0, NULL, 0, NULL, 0, 0)
        d.ClearSelection2(True)
        if status(sk)[0] == 2:
            locate(part, sk, anchor)
    code, state = status(sk)
    part.events.append(["solve", name, before[1], state, auto])
    require(
        code == 3
        or (
            code == 2
            and (part.mode == "relaxed" or (part.mode == "engineering" and name in part.proofs))
        ),
        f"{name} native {state}, auto={auto}",
    )
    if code == 2:
        part.flex.add(name)


def proof(params, plane, frame, ps):
    u, lower = section(**params)
    other = u[::-1] + lower[1:]
    require(ps == other, "coordinate mismatch")
    return dict(
        reproducible=True,
        parameters=params,
        plane=plane,
        frame=frame,
        leading=u[0],
        trailing=[u[-1], lower[-1]],
        points=len(ps),
        sha256=hashlib.sha256(json.dumps(ps).encode()).hexdigest(),
        reason="free spline handles, regenerate from section coordinates",
    )


def locate(part, sk, anchor):
    d = part.doc
    app = part.session.app
    pts = get(sk, "GetSketchPoints2")
    if not pts:
        return
    pt = (
        min(pts, key=lambda p: math.hypot(p.X - anchor[0], p.Y - anchor[1]))
        if anchor is not None
        else min(pts, key=lambda p: math.hypot(p.X, p.Y))
    )
    origin = next(f for f in features(d) if f.GetTypeName2 == "OriginProfileFeature")
    op = get(origin.GetSpecificFeature2, "GetSketchPoints2")[0]
    old = app.GetUserPreferenceToggle(10)
    try:
        app.SetUserPreferenceToggle(10, False)

        def pair():
            d.ClearSelection2(True)
            require(pt.Select4(False, NULL) and op.Select4(True, NULL), "origin selection")

        x, y = pt.X, pt.Y
        if abs(x) + abs(y) < 1e-8:
            pair()
            d.SketchAddConstraints("sgCOINCIDENT")
        else:
            for i, v in enumerate((x, y)):
                if status(sk)[0] != 2:
                    break
                pair()
                if abs(v) < 1e-8:
                    d.SketchAddConstraints(("sgVERTICALPOINTS2D", "sgHORIZONTALPOINTS2D")[i])
                else:
                    dim = (d.AddHorizontalDimension2 if i == 0 else d.AddVerticalDimension2)(
                        x + 0.004, y + 0.004, 0.0
                    )
                    require(dim and dim.GetDimension2(0).DrivenState == 2, "origin dimension")
    finally:
        d.ClearSelection2(True)
        app.SetUserPreferenceToggle(10, old)


def position_points(part, feature):
    d = part.guard()
    sketch = feature.GetFirstSubFeature
    while sketch:
        if sketch.GetTypeName2 == "ProfileFeature":
            sk = sketch.GetSpecificFeature2
            if (
                status(sk)[0] == 2
                and not get(sk, "GetSketchSegments")
                and len(get(sk, "GetSketchPoints2") or ()) == 1
            ):
                d.ClearSelection2(True)
                require(sketch.Select2(False, 0), "hole position")
                get(d, "EditSketch")
                sm = d.SketchManager
                require(sm.ActiveSketch, "hole sketch")
                try:
                    locate(part, sm.ActiveSketch, None)
                finally:
                    sm.InsertSketch(True)
                require(status(sketch.GetSpecificFeature2)[0] == 3, "hole location underdefined")
                return
        sketch = sketch.GetNextSubFeature

