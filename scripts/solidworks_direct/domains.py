"""Derived solids in model coordinates. No neutral file import."""

from pathlib import Path

from .core import com, get, ref, require
from .exchange import export
from .geometry import mm, unit
from .sketch import doubles


def cylinder(session, origin, axis, radius, height):
    require(radius > 0 and height > 0, "cylinder dimensions")
    modeler = get(session.app, "GetModeler")
    modeler._FlagAsMethod("CreateBodyFromCyl", "CreateBodyFromBox3")
    b = modeler.CreateBodyFromCyl(doubles([*mm(origin), *unit(axis), radius / 1000, height / 1000]))
    require(b is not None, "cylinder creation")
    return b


def envelope(session, low, high, pad=0):
    size = [(b - a + 2 * pad) / 1000 for a, b in zip(low, high, strict=True)]
    require(len(size) == 3 and min(size) > 0, "envelope size")
    center = [(a + b) / 2000 for a, b in zip(low, high)]
    center[2] -= size[2] / 2
    modeler = get(session.app, "GetModeler")
    modeler._FlagAsMethod("CreateBodyFromCyl", "CreateBodyFromBox3")
    b = modeler.CreateBodyFromBox3(doubles([*center, 0.0, 0.0, 1.0, *size]))
    require(b is not None, "box envelope")
    return b


def operate(a, b, op="subtract"):
    result, code = get(a, "Copy").Operations2(
        {"add": 15903, "subtract": 15902, "intersect": 15901}[op], get(b, "Copy")
    )
    require(not code and result, f"{op} SW body operation {code}")
    return [com.Dispatch(x) for x in result]


def world_body(component, index=0):
    doc = get(component, "GetModelDoc2")
    require(doc and doc.GetType == 1, "expected resolved part")
    body = get(doc.GetBodies2(0, False)[index], "Copy")
    require(body.ApplyTransform(component.GetTotalTransform(False)), "component transform")
    return body


def volume(b):
    return b.GetMassProperties(1.0)[3] * 1e9


def check_solid(b):
    v = volume(b)
    typ = get(b, "GetType")
    require(typ == 0 and v > 0, "not solid")
    faults = get(b, "Check3")
    require(not faults or faults.Count == 0, f"body faults {faults}")
    return dict(volume_mm3=v, solid=typ == 0, faces=get(b, "GetFaceCount"), faults=0)


def derived(session, path, bodies, save=False):
    path = Path(path)
    require(path.suffix.lower() == ".x_t" and not path.exists(), "new x_t required")
    rows = [check_solid(b) for b in bodies]
    p = session.new_part(path.with_suffix(".SLDPRT"))
    for i, b in enumerate(bodies):
        p._record(p.doc.CreateFeatureFromBody3(get(b, "Copy"), False, 1), "Region" + str(i + 1))
    p.audit(len(rows))
    mass = get(p.doc.Extension, "CreateMassProperty2")
    mass.UseSystemUnits = True
    mass.AccuracyLevel = 2
    get(mass, "Recalculate")
    precise = mass.Volume * 1e9
    require(precise > 0 and mass.AccuracyLevel == 2, "mass accuracy")
    if not save:
        from uuid import uuid4
        p.path=path.parent/".sw-direct"/("derived_"+uuid4().hex+".SLDPRT")
        p.path.parent.mkdir(exist_ok=True)
    p.save()
    record = export(p, path)
    p.guard()
    require(not p.doc.GetSaveFlag,"dirty derived part")
    session.app.CloseDoc(p.title)
    return dict(record, bodies=rows, high_mm3=precise)


def domains(asm, stock, tools, split=None):
    fluid = get(stock, "Copy")
    trace = []
    for key in tools:
        b = world_body(asm.component(key))
        out = operate(fluid, b)
        trace.append([key, [volume(x) for x in out]])
        require(len(out) == 1, f"check disconnected pockets: {trace}")
        fluid = out[0]
    result = {"whole": fluid}
    if split:
        rotor = cylinder(asm.session, **split)
        (rotating,) = operate(fluid, rotor, "intersect")
        (fixed,) = operate(fluid, rotor)
        delta = abs(volume(fluid) - volume(rotating) - volume(fixed))
        trace.append(["balance_mm3", delta])
        result.update(rotating=rotating, stationary=fixed)
    return result, trace


def partition_check(whole, rotating, stationary):
    (joined,) = operate(rotating, stationary, "add")
    metrics = {"joined": check_solid(joined)}
    for name, a, b, code in [
        ("overlap", rotating, stationary, 15901),
        ("excess", joined, whole, 15902),
        ("missing", whole, joined, 15902),
    ]:
        solids, status = get(a, "Copy").Operations2(code, get(b, "Copy"))
        require(
            not status and not solids, f"partition {name} status={status} residuals={len(solids or [])}"
        )
        metrics[name] = 0
    return metrics


def prepare(asm, spec, plan):
    s = asm.session
    folder = asm.path.parent
    path, actions = plan(dict(directory=str(folder), file=spec["file"], ops=spec["ops"]))
    p = s.new_part(path)
    for method, name, args, kw in actions:
        method(p, name, *args, **kw)
    info = p.audit()
    p.save()
    stock = get(p.doc.GetBodies2(0, False)[0], "Copy")
    s.app.ActivateDoc3(asm.title, False, 2, ref())
    asm.guard()
    require(not p.doc.GetSaveFlag,"dirty blank")
    s.app.CloseDoc(p.title)
    s.app.ActivateDoc3(asm.title, False, 2, ref())
    asm.guard()
    regions, trace = domains(asm, stock, spec["tools"], spec.get("split"))
    result = dict(stock=info, trace=trace)
    if "rotating" in regions:
        result["checks"] = partition_check(**regions)
    for key, body in regions.items():
        result[key] = derived(s, folder / ("CFD_" + key + ".x_t"), [body], True)
    s.app.ActivateDoc3(asm.title, False, 2, ref())
    asm.guard()
    return result
