import math as m

from .core import get, require
from .geometry import apply, check, mm, plus, rotation


def pose(arr, r, origin):
    vals = list(arr)
    for i in (0, 3, 6):
        vals[i : i + 3] = apply(arr[i : i + 3], r)
    o = mm(origin)
    vals[9:12] = plus(o, apply(plus(arr[9:12], o, -1), r))
    return vals


def angles(start, end, step):
    check(
        all(map(m.isfinite, [start, end, step]))
        and step != 0
        and (end - start) / step >= 0
        and (end - start) / step < 10000,
        "invalid sample range",
    )
    return [start + i * step for i in range(m.ceil((end - start) / step))] + [end]


def interferences(asm):
    manager = asm.guard().InterferenceDetectionManager
    try:
        manager.TreatCoincidenceAsInterference = False
        result = get(manager, "GetInterferences") or []
        require(get(manager, "GetInterferenceCount") == len(result), "interference data unavailable")
        return [
            dict(components=[c.Name2 for c in item.Components], volume_mm3=item.Volume * 1e9)
            for item in result
        ]
    finally:
        get(manager, "Done")


def sample(asm, driver, axis, start, end, step, origin=(0, 0, 0), followers=(), clearances=(),
           kind="rotation"):
    from .geometry import unit, xyz
    require(kind in ("rotation", "translation"), "unknown motion")
    direction = unit(xyz(axis))
    d = asm.guard()
    tracked = dict(asm.components)
    tracked.update({k: asm.component(k) for k in followers})

    def read():
        return {k: list(c.GetTotalTransform(False).ArrayData) for k, c in tracked.items()}

    before = read()
    results = []
    moving = {driver, *followers}

    def solve(a):
        require(tracked[driver].SetTransformAndSolve2(asm.transform(a)), "motion solve")
        require(d.ForceRebuild3(False), "motion rebuild")

    def compare(target):
        for k, arr in read().items():
            require(
                max(abs(x - y) for x, y in zip(arr, target[k])) < 1e-6,
                f"pose mismatch {k} {arr} {target[k]}",
            )

    try:
        for deg in angles(start, end, step):
            if kind == "rotation":
                r = rotation(direction, deg)
                target = {k: pose(v, r, origin) if k in moving else v for k, v in before.items()}
            else:
                target = {k: v.copy() for k, v in before.items()}
                for k in moving:
                    target[k][9:12] = plus(before[k][9:12], direction, deg / 1000)
            if deg:
                solve(target[driver])
            elif results:
                solve(before[driver])
            compare(target)
            row = dict(hits=interferences(asm))
            row["deg" if kind == "rotation" else "mm"] = deg
            for a, b, *limits in clearances:
                row.setdefault("gap_mm", {})[a + "/" + b] = distance(
                    d, asm.component(a), asm.component(b)
                )["mm"]
                if limits:
                    gap = row["gap_mm"][a + "/" + b]
                    require(len(limits) <= 2 and gap >= limits[0] and
                            (len(limits) == 1 or gap <= limits[1]), f"gap {gap} at {deg}")
            results.append(row)
    finally:
        asm.guard()
        solve(before[driver])
        compare(before)
    return results


def distance(d, a, b):
    from .core import com, pc

    p, q = [com.VARIANT(pc.VT_BYREF | pc.VT_VARIANT, None) for _ in range(2)]
    val = d.ClosestDistance(a, b, p, q)
    require(val >= 0 and p.value is not None and q.value is not None, "minimum distance unavailable")
    return dict(mm=val * 1000, points_mm=[[v * 1000 for v in t.value] for t in [p, q]])


def dofs(c):
    from .core import com, pc, ref

    args = [x for _ in range(6) for x in [ref(), com.VARIANT(pc.VT_BYREF | pc.VT_DISPATCH, None)]]
    result = c.GetRemainingDOFs(*args)
    info = {"status": result}
    for i, key in enumerate(("rPoint1", "rAxis1", "rPoint2", "rAxis2", "tAxis1", "tAxis2")):
        status, obj = args[i * 2].value, args[i * 2 + 1].value
        if status:
            info[key] = [status, list(com.Dispatch(obj).ArrayData) if obj is not None else None]
    return info
