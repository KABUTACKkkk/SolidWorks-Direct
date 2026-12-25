"""Native poses and geometric mates for native SolidWorks parts, mm."""

import json
import math
from pathlib import Path
from time import perf_counter

import pythoncom as pc
import win32com.client as com

from solidworks_direct import connect
from solidworks_direct.core import (
    NULL,
    Owned,
    features,
    get,
    project_path,
    ref,
    require,
)
from solidworks_direct.geometry import matrix
from solidworks_direct.motion import sample
from solidworks_direct.parameters import diameter, equations


def paths(job):
    folder = job.get("directory")

    def target(name):
        path = project_path(job.get("project", "Custom"), name)
        if folder is not None:
            require(Path(folder).is_absolute(), "absolute directory required")
            path = Path(folder).resolve() / name
        return path

    output = target(job["file"])
    require(output.suffix.lower() == ".sldasm", "SLDASM required")
    return output, {k: target(k + ".SLDPRT") for k in job["parts"]}


def reuse_file(spec):
    import hashlib

    path = Path(spec["reuse"]).resolve(strict=True)
    require(
        path.suffix.lower() == ".sldprt" and set(spec) == {"reuse", "sha256"},
        "reuse needs only SLDPRT path and sha256",
    )
    with path.open("rb") as src:
        require(
            hashlib.file_digest(src, "sha256").hexdigest() == spec["sha256"].lower(),
            "component hash mismatch",
        )
    return path


def build_parts(session, job, files, plan):
    result = {}
    for key, spec in job["parts"].items():
        path = files[key]
        if "reuse" in spec:
            import shutil

            from solidworks_direct.core import geometry

            source = reuse_file(spec)
            require(
                not session.app.GetDocumentDependencies2(str(source), True, False, False),
                "reuse only independent files",
            )
            with source.open("rb") as src, path.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            e, w = ref(), ref()
            d = session.app.OpenDoc6(str(path), 1, 1, "", e, w)
            require(
                d and not e.value and not w.value and Path(d.GetPathName) == path,
                "cannot load reused part",
            )
            require(d.ForceRebuild3(False), "reused part rebuild")
            result[key] = dict(geometry(d), reuse=str(source))
            continue
        _, actions = plan(
            dict(directory=str(path.parent), file=path.name, params=spec.get("params"), ops=spec["ops"])
        )
        t = perf_counter()
        part = session.new_part(path)
        part.mode = spec.get("mode", job.get("mode", "engineering"))
        for method, name, args, kwargs in actions:
            method(part, name, *args, **kwargs)
        if spec.get("diameter"):
            diameter(part, *spec["diameter"])
        if spec.get("equations"):
            equations(part, spec["equations"], spec.get("expectSI"))
        if spec.get("material"):
            from solidworks_direct.materials import assign

            assign(part, spec["material"])
        row = part.audit(spec.get("solids", 1))
        if "color" in spec:
            values = list(spec["color"]) + [0.3, 0.8, 0.35, 0.3, 0.0, 0.0]
            part.doc.MaterialPropertyValues = com.VARIANT(pc.VT_ARRAY | pc.VT_R8, values)
        from solidworks_direct.exchange import export_list

        if spec.get("image"):
            row["image"] = part.capture(path.with_suffix(".png"), spec["image"])
        part.save()
        require(part.events[-1][2:] == [0, 0], "part save warning")
        row["exports"] = export_list(part, spec.get("exports", []))
        row["events"] = part.events
        row["seconds"] = round(perf_counter() - t, 3)
        result[key] = row
    return result


def new_assembly(s, out):
    template = s.app.GetDocumentTemplate(2, "", 0, 0.0, 0.0)
    require(template and not out.exists(), "template missing or output exists")
    doc = s.app.NewDocument(template, 0, 0.0, 0.0)
    require(doc is not None and doc.GetType == 2 and not doc.GetPathName, "assembly creation failed")
    return Assembly(s, doc, out)


class Assembly(Owned):
    def insert(self, items, files):
        self.components = {}
        for key, kind, x, y, z, *rot in items:
            d = self.guard()
            comp = d.AddComponent5(str(files[kind]), 0, "", False, "", x / 1000, y / 1000, z / 1000)
            require(comp is not None, "insert " + key)
            self.components[key] = comp
            arr = list(comp.Transform2.ArrayData)
            if rot or any(abs(v * 1000 - w) > 0.001 for v, w in zip(arr[9:12], (x, y, z))):
                if get(comp, "IsFixed"):
                    d.ClearSelection2(True)
                    require(comp.Select4(False, NULL, False), "select base")
                    get(d, "UnfixComponent")
                if rot:
                    arr[:9] = [x for row in matrix(rot[0]) for x in row]
                arr[9:12] = [x / 1000, y / 1000, z / 1000]
                comp.Transform2 = self.transform(arr)
            if len(self.components) == 1 and not get(comp, "IsFixed"):
                d.ClearSelection2(True)
                require(comp.Select4(False, NULL, False), "select base")
                get(d, "FixComponent")
        d.ClearSelection2(True)

    def transform(self, arr):
        vals = com.VARIANT(pc.VT_ARRAY | pc.VT_R8, arr)
        t = get(get(self.session.app, "GetMathUtility"), "CreateTransform")
        t.ArrayData = vals
        return t

    def component(self, key):
        key, *children = key.split("/")
        comp = self.components[key]
        for child in children:
            comp = next(c for c in get(comp, "GetChildren") if Path(get(c, "GetPathName")).stem == child)
        return comp

    def face(self, key, spec):
        comp = self.component(key)
        part = get(comp, "GetModelDoc2")
        if isinstance(spec, dict):
            from solidworks_direct.features import faces

            found = faces(part, spec)
            require(len(found) == 1, f"{key}: expected one face, got {len(found)}")
            return comp.GetCorrespondingEntity(found[0])
        cache = self.__dict__.setdefault("face_cache", {})
        path = get(part, "GetPathName")
        if path not in cache:
            faces = []
            for body in part.GetBodies2(0, False):
                for f in get(body, "GetFaces"):
                    su = get(f, "GetSurface")
                    if get(su, "IsCylinder"):
                        a = get(su, "CylinderParams")
                        if abs(a[5]) > 0.99999:
                            faces.append((f, [a[6], a[0], a[1]]))
                    elif get(su, "IsPlane"):
                        a = get(su, "PlaneParams")
                        if abs(a[2]) > 0.99999:
                            faces.append((f, [a[5]]))
            cache[path] = faces
        candidates = []
        for face, vals in cache[path]:
            if len(vals) == len(spec) and all(abs(v * 1000 - w) < 0.001 for v, w in zip(vals, spec)):
                candidates.append(face)
        require(candidates, f"missing face {key} {spec}")
        target = max(candidates, key=lambda f: get(f, "GetArea"))
        ent = comp.GetCorrespondingEntity(target)
        require(ent is not None, "assembly face " + key)
        return ent

    def mate(self, kind, a, fa, b, fb, lock=False):
        d = self.guard()
        d.ClearSelection2(True)
        sel = get(d.SelectionManager, "CreateSelectData")
        sel.Mark = 1
        for key, spec in [(a, fa), (b, fb)]:
            if kind == "lock":
                require(self.components[key].Select4(True, sel, False), "select " + key)
            else:
                ent = self.face(key, spec)
                require(ent.Select4(True, sel), "select " + key)
        err = ref()
        opt = lock if isinstance(lock, dict) else {"lock": lock}
        v = opt.get("value", 0)
        lo = opt.get("min", v)
        hi = opt.get("max", v)
        require(lo <= v <= hi and (kind != "limitAngle" or lo < hi), "mate limits")
        dist = [x / 1000 for x in (v, hi, lo)] if kind == "distance" else [0.0] * 3
        ang = [math.radians(x) for x in (v, hi, lo)] if kind in ("angle", "limitAngle") else [0.0] * 3
        mate = d.AddMate5(
            {
                "concentric": 1,
                "coincident": 0,
                "lock": 16,
                "parallel": 3,
                "perpendicular": 2,
                "distance": 5,
                "angle": 6,
                "limitAngle": 6,
            }[kind],
            opt.get("align", 2),
            opt.get("flip", False),
            *dist,
            0.0,
            0.0,
            *ang,
            False,
            opt.get("lock", False),
            0,
            err,
        )
        d.ClearSelection2(True)
        require(mate is not None and err.value == 1, f"{a}/{b} {kind} error {err.value}")
        return err.value

    def audit_assembly(self, job, files):
        d = self.guard()
        require(d.ForceRebuild3(False), "assembly rebuild failed")
        parts = d.GetComponents(True)
        require(len(parts) == len(job["items"]), "component count")
        positions = {}
        for key, kind, x, y, z, *rot in job["items"]:
            comp = self.components[key]
            require(Path(get(comp, "GetPathName")) == files[kind], "reference mismatch " + key)
            require(not get(comp, "IsSuppressed"), "suppressed " + key)
            arr = comp.Transform2.ArrayData
            xyz = [round(v * 1000, 6) for v in arr[9:12]]
            require(
                max(abs(v - w) for v, w in zip(xyz, (x, y, z))) < 0.001,
                "position mismatch " + key + str(xyz),
            )
            if rot:
                require(
                    max(abs(a - b) for a, b in zip(arr, [x for row in matrix(rot[0]) for x in row]))
                    < 1e-6,
                    "orientation " + key,
                )
            positions[key] = dict(
                xyz=xyz, fixed=get(comp, "IsFixed"), status=get(comp, "GetConstrainedStatus")
            )
        group = next(f for f in features(d) if f.GetTypeName2 == "MateGroup")
        f = group.GetFirstSubFeature
        mates = {}
        while f:
            w = ref(pc.VT_BOOL)
            err = f.GetErrorCode2(w)
            mates[f.Name] = [f.GetTypeName2, err, w.value]
            require(not err and not w.value, "mate error " + f.Name)
            f = f.GetNextSubFeature
        require(len(mates) == len(job["mates"]), str(mates))
        return dict(components=positions, mates=mates)

    def interference(self):
        manager = self.guard().InterferenceDetectionManager
        try:
            manager.TreatCoincidenceAsInterference = False
            result = get(manager, "GetInterferences")
            count = get(manager, "GetInterferenceCount")
            require(count == 0 and not result, "interferences " + str(count))
            return count
        finally:
            get(manager, "Done")

    def spin(self, rotating, degrees=15):
        d = self.guard()
        tracked = dict(self.components)
        tracked.update({k: self.component(k) for k in rotating})
        before = {k: list(c.GetTotalTransform(False).ArrayData) for k, c in tracked.items()}
        driver = self.components[rotating[0]]
        arr = before[rotating[0]].copy()
        angle = math.radians(degrees)
        co, si = math.cos(angle), math.sin(angle)
        arr[:6] = [co, si, 0.0, -si, co, 0.0]
        require(driver.SetTransformAndSolve2(self.transform(arr)), "rotation failed")
        require(d.ForceRebuild3(False), "rotation rebuild")
        measured = {}
        for k, c in tracked.items():
            now = c.GetTotalTransform(False).ArrayData
            delta = math.atan2(now[1], now[0]) - math.atan2(before[k][1], before[k][0])
            measured[k] = round(math.degrees(math.remainder(delta, math.tau)), 5)
        require(driver.SetTransformAndSolve2(self.transform(before[rotating[0]])), "restore failed")
        require(d.ForceRebuild3(False), "restore rebuild")
        for k, c in tracked.items():
            require(
                max(abs(x - y) for x, y in zip(c.GetTotalTransform(False).ArrayData, before[k])) < 1e-6,
                "restore mismatch " + k,
            )
            require(abs(measured[k] - (degrees if k in rotating else 0)) < 0.001, str(measured))
        return measured


def make(s, job, files, out):
    asm = new_assembly(s, out)
    asm.insert(job["items"], files)
    codes = [asm.mate(*args) for args in job["mates"]]
    result = asm.audit_assembly(job, files)
    result["mate_codes"] = codes
    result["events"] = asm.events
    names = {k: c.Name2 for k, c in asm.components.items()}
    asm.save()
    asm.reopen()
    opened = {c.Name2: c for c in asm.doc.GetComponents(True)}
    asm.components = {k: opened[n] for k, n in names.items()}
    asm.face_cache = {}
    check = asm.audit_assembly(job, files)
    require(check["components"] == result["components"], "changed component state")
    if job.get("motion"):
        result["samples"] = sample(asm, **job["motion"])
        result["interference"] = sum(len(r["hits"]) for r in result["samples"])
    else:
        result["interference"] = asm.interference()
    if job.get("rotating"):
        result["angle_deg"] = asm.spin(job["rotating"])
    asm.audit_assembly(job, files)
    if job.get("motion"):
        from solidworks_direct.motion import dofs

        result["dof"] = dofs(asm.components[job["motion"]["driver"]])
    asm.save()
    return asm, result


def validate(job, plan):
    out, files = paths(job)
    subs = job.get("subassemblies", {})
    for name in subs:
        require(name not in files, "duplicate part name")
        project_path("check", name + ".SLDASM")
        files[name] = out.parent / (name + ".SLDASM")
    allfiles = [
        out,
        *files.values(),
        out.with_suffix(".json"),
        out.with_suffix(".png"),
        out.with_name(out.stem + "_front.png"),
    ]
    require(
        len(set(allfiles)) == len(allfiles) and not any(x.exists() for x in allfiles), "duplicate output"
    )
    for key, spec in job["parts"].items():
        if "reuse" in spec:
            reuse_file(spec)
            continue
        plan(
            dict(
                directory=str(out.parent),
                file=files[key].name,
                params=spec.get("params"),
                ops=spec["ops"],
            )
        )
    available = set(job["parts"])
    for name, block in [*subs.items(), (out.stem, job)]:
        keys = set()
        for k, kind, x, y, z, *rot in block["items"]:
            require(k not in keys and kind in available and "/" not in k, "invalid item " + k)
            require(len(rot) <= 1, "too many rotations")
            if rot:
                matrix(rot[0])
            keys.add(k)
        for op, left, fa, right, fb, *opt in block["mates"]:
            require(
                op
                in (
                    "concentric",
                    "coincident",
                    "lock",
                    "distance",
                    "angle",
                    "limitAngle",
                    "parallel",
                    "perpendicular",
                )
                and left.split("/")[0] in keys
                and right.split("/")[0] in keys
                and len(opt) <= 1,
                "invalid mate",
            )
        available.add(name)
    if job.get("cavity"):
        spec = job["cavity"]
        plan(dict(file=spec["file"], ops=spec["ops"], directory=str(out.parent)))
    return out, files, subs


def assemble(job, pid, plan):
    start = perf_counter()
    if job.get("versioned"):
        base = paths(job)[0].parent
        for i in range(1, 10000):
            dest = base if i == 1 else base.with_name(base.name + f"_v{i}")
            if not dest.exists():
                job = dict(job, directory=str(dest))
                break
        else:
            raise ValueError("no available version")
    out, files, subs = validate(job, plan)
    s = connect(pid)
    before = s.documents()
    existing = {Path(r["title"]).stem.casefold() for r in before}
    require(
        not any(x.stem.casefold() in existing for x in [out, *files.values()]),
        "component name already open",
    )
    result = dict(before=before, version=s.version, pid=s.pid, job=job, subassemblies={})
    old = s.app.CommandInProgress
    try:
        s.app.CommandInProgress = True
        out.parent.mkdir(parents=True, exist_ok=True)
        result["parts"] = build_parts(s, job, files, plan)
        parts_done = perf_counter()
        for key, spec in subs.items():
            _, result["subassemblies"][key] = make(s, spec, files, files[key])
        asm, main = make(s, job, files, out)
        result["main"] = main
        assembled = perf_counter()
        from solidworks_direct.exchange import export_list, view

        result["exports"] = export_list(asm, job.get("exports", []))
        for key, options in job.get(
            "views", {out.stem + "_front": dict(standard=1), out.stem: dict(standard=7)}
        ).items():
            project_path("check", key + ".png")
            result.setdefault("images", {})[key] = view(asm, out.parent / (key + ".png"), **options)
        if job.get("cavity"):
            from solidworks_direct.domains import prepare

            result["domains"] = prepare(asm, job["cavity"], plan)
        asm.guard()
        if job.get("views"):
            asm.doc.ShowNamedView2("", 7)
            get(asm.doc, "ViewZoomtofit2")
        generated = {Path(get(doc, "GetPathName")): doc for doc in get(s.app, "GetDocuments")}
        for path in files.values():
            doc = generated[path]
            if get(doc, "GetSaveFlag"):
                e, w = ref(), ref()
                require(
                    doc.Save3(1, e, w) and not e.value and not w.value, "component save " + path.name
                )
        asm.save()
        after = s.documents()
        result["after"] = after
        require(all(x in after for x in before), "input documents changed")
        require(
            all(
                not e[2] and not e[3]
                for block in [main, *result["subassemblies"].values()]
                for e in block["events"]
            ),
            "save or reopen warning",
        )
        result["times"] = dict(
            parts=round(parts_done - start, 3),
            assembly=round(assembled - parts_done, 3),
            total=round(perf_counter() - start, 3),
        )
        result["status"] = "pass"
    except Exception as exc:
        import traceback

        result["trace"] = traceback.format_exc()
        result.update(status="fail", error=str(exc))
        raise
    finally:
        s.app.CommandInProgress = old
        if out.parent.is_dir():
            with out.with_suffix(".json").open("x", encoding="utf8") as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
    return dict(
        path=str(out),
        times=result["times"],
        mates=len(main["mates"]),
        interference=main["interference"],
        motion=main.get("angle_deg"),
        samples=len(main.get("samples", [])),
    )
