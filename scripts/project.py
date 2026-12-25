"""Resumable native build. Only files from a matching unfinished job can be reused."""

import json
import os
import time
import traceback
from pathlib import Path

from assembly import Assembly, make, paths, validate

from solidworks_direct.copyedit import owned_saved
from solidworks_direct.core import com, connect, get, pc, ref, require
from solidworks_direct.domains import prepare
from solidworks_direct.exchange import export, export_list, view
from solidworks_direct.master import digest, fingerprint, resolve
from solidworks_direct.materials import assign, properties
from solidworks_direct.parameters import equations, graph, rebuild
from solidworks_direct.sketch_audit import audit


def write(path, data):
    tmp = path.with_suffix(".pending")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf8")
    os.replace(tmp, path)


def measure(d, spec):
    data = {}
    bodies = d.GetBodies2(0, False)
    if spec.get("cylinders"):
        diam = []
        for b in bodies:
            for f in get(b, "GetFaces"):
                surf = get(f, "GetSurface")
                if get(surf, "IsCylinder"):
                    a = get(surf, "CylinderParams")
                    if abs(a[5]) > 0.99999 and abs(a[0]) + abs(a[1]) < 1e-7:
                        diam.append(a[6] * 2000)
        data["cylinders"] = diam
        for x, n in spec["cylinders"]:
            count = sum(abs(v - x) < 0.001 for v in diam)
            require(count == n, f"cylindrical faces Ø{x}: {count} not {n}, found {diam[:16]}")
    if "outlet" in spec:
        z, target = spec["outlet"]
        circles = []
        for e in get(bodies[0], "GetEdges"):
            c = get(e, "GetCurve")
            if c and get(c, "IsCircle"):
                a = get(c, "CircleParams")
                if abs(a[2] * 1000 - z) < 0.001 and abs(a[5]) > 0.9999:
                    circles.append(a[6] * 2000)
        require(circles and abs(min(circles) - target) < 0.001, f"exit {circles}")
        data["exit_diameters"] = circles
    for name, n in spec.get("profiles", {}).items():
        actual = get(d.FeatureByName(name).GetDefinition, "GetProfileCount")
        require(actual == n, "loft profile count")
        data[name] = actual
    data["dimensions"] = {}
    for key, expected in spec.get("expectSI", {}).items():
        actual = d.Parameter(key).SystemValue
        data["dimensions"][key] = actual
        require(abs(actual - expected) < 1e-8, f"{key} measured {actual} expected {expected}")
    return data


def active(s, path):
    d = next((d for d in get(s.app, "GetDocuments") or () if Path(d.GetPathName) == path), None)
    if d is None:
        e, w = ref(), ref()
        d = s.app.OpenDoc6(str(path), 1 if path.suffix.lower() == ".sldprt" else 2, 1, "", e, w)
        require(d and not e.value and not w.value, "open " + path.name)
    d = s.app.ActivateDoc3(path.name, False, 2, ref())
    require(d and Path(d.GetPathName) == path, "wrong file " + path.name)
    return d


def build_one(s, path, spec, plan, mode):
    _, actions = plan(
        dict(directory=str(path.parent), file=path.name, ops=spec["ops"], params=spec.get("params"))
    )
    p = s.new_part(path)
    p.mode = mode
    t = time.perf_counter()
    key = "start"
    try:
        for fn, key, args, kw in actions:
            fn(p, key, *args, **kw)
        key = "equations"
        if spec.get("equations"):
            equations(p, spec["equations"], spec.get("expectSI"))
        key = "material"
        if spec.get("material"):
            assign(p, spec["material"])
        if "color" in spec:
            p.doc.MaterialPropertyValues = com.VARIANT(
                pc.VT_ARRAY | pc.VT_R8, spec["color"] + [0.3, 0.8, 0.35, 0.3, 0.0, 0.0]
            )
        key = "verify"
        r = p.audit(spec.get("solids", 1))
        r.update(
            measured=measure(p.doc, spec),
            material=properties(p.doc),
            proofs=p.proofs,
            equations=graph(p.doc),
            events=p.events,
        )
        if spec.get("material"):
            require(not r["material"]["issues"], "mass invalid " + str(r["material"]["issues"]))
        key = "save"
        p.save()
        r.update(seconds=time.perf_counter() - t)
        return r
    except Exception as exc:
        write(
            path.parent / (path.stem + ".error.json"),
            dict(step=key, events=p.events, trace=traceback.format_exc()),
        )
        if not p.saved and p.guard() and not p.doc.SketchManager.ActiveSketch:
            s.app.CloseDoc(p.title)
        raise RuntimeError(f"{path.stem}/{key}: {str(exc)[:220]}") from exc


def simplify(a, keys, path):
    changed = []
    try:
        for key in keys:
            c = a.component(key)
            require(not get(c, "IsSuppressed") and c.SetSuppression2(0) == 2, "suppress " + key)
            changed.append(c)
        require(
            a.guard().ForceRebuild3(False) and all(get(c, "IsSuppressed") for c in changed), "simplify"
        )
        return export(a, path)
    finally:
        a.guard()
        for c in changed:
            require(c.SetSuppression2(2) == 2, "restore component")
        require(
            a.doc.ForceRebuild3(False) and not any(get(c, "IsSuppressed") for c in changed), "restore"
        )


def sync(job, source, pid, plan):
    from solidworks_direct.master import stale

    change = stale(source, job)
    if not change["stale"]:
        return change
    previous = json.loads((source / "manifest.json").read_text(encoding="utf8"))
    require(
        not change["sources"],
        "CAD sources changed outside template. Reconcile geometry with master first.",
    )
    oldjob = resolve(dict(job, master={k: previous["parameters"][k] for k in job["master"]}))[1]
    oldstate = json.loads((source / "progress.json").read_text(encoding="utf8"))
    cache = {}
    if (
        fingerprint(job["template"]) == previous["template"]
        and fingerprint(dict(job, master={k: previous["parameters"][k] for k in job["master"]}))
        == oldstate["job"]
    ):
        for key, spec in oldjob["parts"].items():
            path = source / (key + ".SLDPRT")
            if path.is_file() and path.name in previous["sources"]:
                cache[key] = (path, fingerprint(spec), previous["sources"][path.name])
    return run(job, pid, plan, cache=cache)


def run(job, pid, plan, resume=None, cache=None):
    params, j = resolve(job)
    mode = j.get("mode", "engineering")
    folder = paths(j)[0].parent
    if resume:
        root = Path(resume).resolve(strict=True)
        require(root.parent == folder.parent and root.name.startswith(folder.name), "wrong resume root")
        state = json.loads((root / "progress.json").read_text(encoding="utf8"))
        require(
            not (root / "manifest.json").exists() and state["job"] == fingerprint(job),
            "only matching unfinished jobs",
        )
    else:
        root = folder
        i = 1
        while root.exists():
            i += 1
            root = folder.with_name(folder.name + f"_v{i}")
        validate(dict(j, directory=str(root)), plan)
        root.mkdir(parents=True)
        state = dict(job=fingerprint(job), parts={}, assemblies={}, files={}, seconds=0)
        write(root / "task.json", job)
    j["directory"] = str(root)
    out, files = paths(j)
    for k in j.get("subassemblies", {}):
        files[k] = root / (k + ".SLDASM")
    t = time.perf_counter()
    s = connect(pid)
    old = s.app.CommandInProgress
    step = "begin"

    def checkpoint():
        nonlocal t
        now = time.perf_counter()
        state["seconds"] += now - t
        t = now
        write(root / "progress.json", state)

    def reuse(path):
        if path.name not in state["files"]:
            return False
        require(digest(path) == state["files"][path.name], "changed checkpoint " + path.name)
        return True

    try:
        s.app.CommandInProgress = True
        targets = {p.stem.lower() for p in [out, *files.values()]}
        if j.get("cavity"):
            targets.add(Path(j["cavity"]["file"]).stem.lower())
        require(
            not any(
                Path(d["title"]).stem.lower() in targets and Path(d["path"]).parent != root
                for d in s.documents()
            ),
            "close same-name documents before a new version",
        )

        for key, spec in j["parts"].items():
            step = key
            path = files[key]
            if reuse(path):
                d = active(s, path)
                require(not d.GetSaveFlag, "unsaved part " + key)
                continue
            if cache and key in cache and cache[key][1] == fingerprint(spec):
                import shutil

                source, _, signature = cache[key]
                require(
                    digest(source) == signature
                    and not path.exists()
                    and not s.app.GetDocumentDependencies2(str(source), True, False, False),
                    "unsafe reuse",
                )
                with source.open("rb") as i, path.open("xb") as o:
                    shutil.copyfileobj(i, o)
                d = active(s, path)
                rebuild(d)
                row = json.loads(source.with_suffix(".audit.json").read_text(encoding="utf8"))
                row.update(reused=str(source), measured=measure(d, spec), seconds=0)
            else:
                row = build_one(s, path, spec, plan, mode)
            write(path.with_suffix(".audit.json"), row)
            state["parts"][key] = row["proofs"]
            state["files"][path.name] = digest(path)
            checkpoint()
        for key, spec in j["parts"].items():
            step = "outputs " + key
            if not any(k in spec for k in ["image", "exports"]):
                continue
            path = files[key]
            owner = owned_saved(s, active(s, path), path)
            if spec.get("image") and not path.with_suffix(".png").exists():
                owner.capture(path.with_suffix(".png"), spec["image"])
            if spec.get("exports") and key not in state.setdefault("exports", {}):
                state["exports"][key] = export_list(owner, spec["exports"])
                checkpoint()
        for key, block in [*j.get("subassemblies", {}).items(), (out.stem, j)]:
            step = key
            path = out if key == out.stem else files[key]
            if reuse(path):
                a = owned_saved(s, active(s, path), path, Assembly)
                rec = state["assemblies"][key]
                opened = {c.Name2: c for c in a.doc.GetComponents(True)}
                a.components = {k: opened[n] for k, n in rec["names"].items()}
                a.audit_assembly(block, files)
            else:
                a, rec = make(s, block, files, path)
                rec["names"] = {k: c.Name2 for k, c in a.components.items()}
                state["assemblies"][key] = rec
                state["files"][path.name] = digest(path)
                checkpoint()
            require(rec["interference"] == 0, "interference " + key)
        step = "assembly audit"
        if "minimumGap" in j:
            gaps = [v for r in rec["samples"] for v in r.get("gap_mm", {}).values()]
            require(gaps and abs(min(gaps) - j["minimumGap"]) < 0.001, "min clearance " + str(gaps))
        if not state.get("verified"):
            info = audit(a.guard(), mode, state["parts"])
            write(root / "sketches.json", info)
            require(
                info["passed"],
                "sketch audit "
                + str([(r["name"], r["state"]) for r in info["rows"] if not r["accepted"]]),
            )
            state["summary"] = info["summary"]
            mass = properties(a.doc)
            write(root / "mass.json", mass)
            state["verified"] = True
            checkpoint()
        step = "views"
        for key, options in j.get("views", {}).items():
            path = root / (key + ".png")
            require(path.resolve().parent == root, "image path")
            if not path.exists():
                view(a, path, **options)
        step = "assembly export"
        if "main_exports" not in state:
            state["main_exports"] = export_list(a, j.get("exports", []))
            checkpoint()
        if j.get("omit") and "simple" not in state:
            step = "simplify"
            state["simple"] = simplify(a, j["omit"], out.with_name(out.stem + "_Light.x_t"))
            a.audit_assembly(j, files)
            checkpoint()
        if "cavity" in j and "flow" not in state:
            step = "flow"
            flow = prepare(a, j["cavity"], plan)
            whole = flow["whole"]["high_mm3"]
            if "rotating" in flow:
                flow["relative_error"] = (
                    abs(whole - flow["stationary"]["high_mm3"] - flow["rotating"]["high_mm3"]) / whole
                )
                require(
                    flow["relative_error"] < 0.001
                    and abs(flow["checks"]["joined"]["volume_mm3"] - whole) < whole * 1e-5,
                    "volume mismatch",
                )
            write(root / "flow.json", flow)
            state["flow"] = True
            checkpoint()
        step = "save"
        a.guard()
        a.doc.ShowNamedView2("", 7)
        get(a.doc, "ViewZoomtofit2")
        docs = {Path(d.GetPathName): d for d in get(s.app, "GetDocuments")}
        for path in files.values():
            d = docs[path]
            if d.GetSaveFlag:
                e, w = ref(), ref()
                require(d.Save3(1, e, w) and not e.value and not w.value, "component save " + path.name)
        a.save()
        checkpoint()

        manifest = dict(
            sources={p.name: digest(p) for p in [*files.values(), out]},
            derived={p.name: digest(p) for p in root.glob("*.x_t")},
            parameters=params,
            template=fingerprint(job["template"]),
        )
        write(root / "manifest.json", manifest)
        return dict(
            folder=str(root),
            seconds=round(state["seconds"], 2),
            summary=state["summary"],
            interference=rec["interference"],
        )
    except Exception as exc:
        write(root / "failure.json", dict(step=step, trace=traceback.format_exc()))
        raise RuntimeError(f"{root.name}/{step}: {str(exc)[:250]}") from exc
    finally:
        s.app.CommandInProgress = old
