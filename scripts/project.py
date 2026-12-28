"""Resumable native build. Only files from a matching unfinished job can be reused."""

import json
import shutil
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


from workflow import write, preflight, compare_part, verify_files, local, read


def recheck_part(s, d, path, spec, row, mode):
    owner = owned_saved(s, d, path)
    require(not d.GetSaveFlag, "unsaved checkpoint " + path.name)
    owner.names = list(row["features"])
    owner.flex = {k for k, code in row["sketches"].items() if code == 2}
    owner.proofs = row["proofs"]
    owner.mode = mode
    signature=digest(path)
    rebuild(d)
    result = owner.audit(spec.get("solids", 1))
    compare_part(row, result)
    if "body_spec" in row:
        from solidworks_direct.bodies import verify_body_record
        verify_body_record(d, row)
    measure(d, spec)
    if spec.get("equations"):
        current = graph(d)
        require([r["expression"] for r in current] == [r["expression"] for r in row["equations"]]
                and all(r["status"] >= 0 for r in current), "equations changed " + path.name)
    require(digest(path)==signature,"external change during verification")
    if d.GetSaveFlag:
        backup=path.parent/".sw-direct"/(signature+".SLDPRT")
        if not backup.exists():
            with backup.open("xb") as out,path.open("rb") as src:
                shutil.copyfileobj(src,out)
        require(digest(backup)==signature==digest(path),"checkpoint backup mismatch")
        owner.save()
        require(owner.events[-1][2:]==[0,0],"rebuild save warning")
    s.manager.record(path)


def recheck_assembly(a, rec, block, files):
    d = a.guard()
    opened = {c.Name2: c for c in d.GetComponents(True)}
    a.components = {k: opened[n] for k, n in rec["names"].items()}
    a.face_cache = {}
    check = a.audit_assembly(block, files)
    require(check["mates"] == rec["mates"], "changed mate set")
    if "pattern_members" in rec:
        for field in ("components", "pattern_members"):
            require(check[field] == rec[field], "changed " + field)
    require(not a.interference(), "interference on reopen")
    for c in d.GetComponents(False):
        model = get(c, "GetModelDoc2")
        require(model and Path(get(model, "GetPathName")) in files.values(),
                "missing or external reference " + c.Name2)
    return check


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
    expected = spec.get("expect", {})
    if expected:
        require(set(expected) <= {"size", "cylinders"} and len(expected.get("size", [0]*3)) == 3,
                "part checks must use size [x,y,z] or cylinders")
        from run import verify
        from solidworks_direct.core import geometry
        from types import SimpleNamespace
        geo = geometry(d)
        verify(SimpleNamespace(guard=lambda: d), geo, expected)
        data["size_mm"] = geo["size_mm"]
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


def build_one(s, path, spec, plan, mode, logs, in_progress):
    _, actions = plan(
        dict(directory=str(path.parent), file=path.name, ops=spec["ops"], params=spec.get("params"))
    )
    p = s.new_part(path)
    p.mode = mode
    t = time.perf_counter()
    key = "start"
    try:
        for fn, key, args, kw in actions:
            in_progress["operation"] = key
            fn(p, key, *args, **kw)
            s.manager.refresh(p.doc)
            in_progress["features"] = list(p.names)
        if spec.get("diameter"):
            from solidworks_direct.parameters import diameter
            diameter(p, *spec["diameter"])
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
        from solidworks_direct.production import annotate
        annotate(p, spec)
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
        require(not any(ev[2] or ev[3] for ev in p.events if ev[0] == "save"), "save warning")
        r.update(seconds=time.perf_counter() - t)
        return r
    except Exception as exc:
        write(
            logs / (path.stem + ".error.json"),
            dict(step=key, events=p.events, trace=traceback.format_exc()),
        )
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
    oldstate = json.loads(read(local(source, "progress.json")))
    source_job = json.loads(read(local(source, "task.json")))
    cache = {}
    if (fingerprint(source_job) == oldstate["job"]
            and fingerprint(source_job["template"]) == previous["template"]):
        oldjob = resolve(source_job)[1]
        for key, spec in oldjob["parts"].items():
            path = source / (key + ".SLDPRT")
            audit_file = source / ".sw-direct" / (key + ".audit.json")
            if not audit_file.is_file():
                audit_file = path.with_suffix(".audit.json")
            has_audit = audit_file.is_file()
            if has_audit and key in oldstate.get("audits", {}):
                require(digest(audit_file) == oldstate["audits"][key], "changed source audit " + key)
            if has_audit and path.is_file() and path.name in previous["sources"]:
                cache[key] = (path, fingerprint(spec), previous["sources"][path.name])
    return run(job, pid, plan, cache=cache)


def run(job, pid, plan, resume=None, cache=None):
    params, j = resolve(job)
    from solidworks_direct.planning import planning
    from solidworks_direct.master import dependencies
    layout = planning(j)
    mode=layout["mode"]
    links = dependencies(job)
    resolved_hash = fingerprint(j)
    folder = paths(j)[0].parent
    if resume:
        import tempfile
        with tempfile.TemporaryDirectory() as folder_check:
            validate(dict(j, directory=folder_check), plan)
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
    logs = root / ".sw-direct"
    require(not logs.is_symlink() and logs.resolve().parent == root, "linked logs")
    logs.mkdir(exist_ok=True)
    j["directory"] = str(root)
    out, files = paths(j)
    for k in j.get("subassemblies", {}):
        from solidworks_direct.core import project_path
        project_path("check", k + ".SLDASM")
        files[k] = root / (k + ".SLDASM")
    expected = [*files.values(), out]
    require(len(set(expected)) == len(expected) and len(set(p.stem.casefold() for p in expected)) == len(expected),
            "ambiguous output names")
    preflight(root, state, expected, [])
    outputs = state.setdefault("output_checksums", {})
    verify_files(root, outputs)

    def record_output(path):
        require(path.parent == root and path.is_file(), "output path")
        outputs[path.name] = digest(path)

    def exported(rows):
        for record in rows:
            record_output(root / record["file"])

    require(fingerprint(json.loads(read(local(root, "task.json")))) == state["job"], "changed task file")
    state.update(root=str(root), modeling_mode=layout["modeling_mode"], parameters=params,
                 status="running", failed=None, verified=False)
    stages = state.setdefault("stages", {})
    t = time.perf_counter()
    step = "connect"

    def checkpoint(saved=None):
        nonlocal t
        now = time.perf_counter()
        state["seconds"] += now - t
        t = now
        state["step"] = step
        if saved:
            state["last_saved"] = str(saved)
            if saved != out and saved.name in state["files"]:
                require(state["files"][saved.name] == digest(saved), "checkpoint changed during verification")
            state["files"][saved.name] = digest(saved)
        state["pending"] = [p.name for p in expected if p.name not in state["files"]]
        if state["status"] != "complete":
            if state["status"] == "failed" and step not in ("connect", "manifest") and step not in state["pending"]:
                state["pending"].append(step)
            state["pending"].extend(["final verification", "manifest"])
        write(root / "progress.json", state)

    def audit_path(path):
        name = path.stem + ".audit.json"
        return logs / name if (logs / name).exists() or not (root / name).exists() else root / name

    def reuse(path):
        if path.name not in state["files"]:
            return False
        require(digest(path) == state["files"][path.name], "changed checkpoint " + path.name)
        return True

    s = old = None
    checkpoint()
    try:
        write(logs / "parameters.json", links)
        s = connect(pid)
        old = s.app.CommandInProgress
        preflight(root, state, expected, s.documents())
        layout = s.manager.configure(j, root)
        write(logs / "planning.json", layout)
        state.update(pid=s.pid, modeling_mode=layout["modeling_mode"])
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
            policy = "strict" if mode == "strict" else spec.get("mode", mode)
            state["building"] = dict(part=key, features=[])
            if reuse(path):
                row = json.loads(read(audit_path(path)))
                require(row["proofs"] == state["parts"][key], "proof mismatch " + key)
                if key in state.get("audits", {}):
                    require(digest(audit_path(path)) == state["audits"][key], "changed audit " + key)
                d = active(s, path)
                recheck_part(s, d, path, spec, row, policy)
                state["files"][path.name]=digest(path)
                del d
            else:
                if "reuse" in spec:
                    from assembly import reuse_file
                    source = reuse_file({k:v for k,v in spec.items() if k != "solids"})
                    require(not s.app.GetDocumentDependencies2(str(source), True, False, False),
                            "linked reuse part")
                    with source.open("rb") as i, path.open("xb") as o:
                        shutil.copyfileobj(i, o)
                    require(digest(path) == spec["sha256"].lower(), "reused part changed")
                    owner = owned_saved(s, active(s, path), path)
                    require(not owner.doc.GetSaveFlag, "reused part dirty")
                    owner.mode = policy
                    owner.proofs = {}
                    rebuild(owner.doc)
                    row = owner.audit(spec.get("solids", 1))
                    row.update(proofs={}, measured=measure(owner.doc,spec),
                               reused=str(source), seconds=0)
                    require(digest(path)==spec["sha256"].lower(),"copy changed during verification")
                    if owner.doc.GetSaveFlag:
                        owner.save()
                        require(owner.events[-1][2:]==[0,0],"reused part save warning")
                    s.manager.record(path)
                    del owner
                elif cache and key in cache and cache[key][1] == fingerprint(spec):
                    source, _, signature = cache[key]
                    require(digest(source) == signature and not path.exists()
                            and not s.app.GetDocumentDependencies2(str(source), True, False, False),
                            "unsafe reuse")
                    with source.open("rb") as i, path.open("xb") as o:
                        shutil.copyfileobj(i, o)
                    require(digest(path) == signature, "copy changed")
                    report = source.parent / ".sw-direct" / (key + ".audit.json")
                    row = json.loads(read(report if report.exists() else source.with_suffix(".audit.json")))
                    row.update(reused=str(source), seconds=0)
                    recheck_part(s, active(s, path), path, spec, row, policy)
                else:
                    row = build_one(s, path, spec, plan, policy, logs, state["building"])
                write(logs / (key + ".audit.json"), row)
                state.setdefault("audits", {})[key] = digest(audit_path(path))
                state["parts"][key] = row["proofs"]
            stages[key] = dict(sketches=row["sketches"], features=list(row["features"]),
                               solids=row["solids"], dimensions=row["measured"]["dimensions"])
            state.pop("building", None)
            checkpoint(path)
            s.manager.release(path)
        for key, spec in j["parts"].items():
            step = "outputs " + key
            if not any(k in spec for k in ["image", "exports"]):
                continue
            path = files[key]
            owner = owned_saved(s, active(s, path), path)
            require(not owner.doc.GetSaveFlag, "dirty output " + key)
            if spec.get("image") and path.with_suffix(".png").name not in outputs:
                owner.capture(path.with_suffix(".png"), spec["image"])
                record_output(path.with_suffix(".png"))
                checkpoint()
            if spec.get("exports") and key not in state.setdefault("exports", {}):
                state["exports"][key] = export_list(owner, spec["exports"])
                exported(state["exports"][key])
                checkpoint()
            del owner
            s.manager.release(path)
        for key, block in [*j.get("subassemblies", {}).items(), (out.stem, j)]:
            step = key
            path = out if key == out.stem else files[key]
            if reuse(path):
                a = owned_saved(s, active(s, path), path, Assembly)
                rec = state["assemblies"][key]
                require(not a.doc.GetSaveFlag, "dirty assembly " + key)
                recheck_assembly(a, rec, block, files)
                if block.get("motion"):
                    from solidworks_direct.motion import sample
                    rec["samples"] = sample(a, **block["motion"])
                    rec["interference"] = sum(len(r["hits"]) for r in rec["samples"])
                    a.audit_assembly(block, files)
            else:
                a, rec = make(s, block, files, path)
                state["files"].update({f.name:h for f,h in s.manager.saved.items() if f in files.values() and f!=path})
                rec["names"] = {k: c.Name2 for k, c in a.components.items()}
                state["assemblies"][key] = rec
            require(rec["interference"] == 0, "interference " + key)
            stages[key] = dict(instances=rec.get("instance_count", len(rec["components"])),
                               mates=len(rec["mates"]), reopened=rec.get("reopened", True),
                               interference=0, scope="discrete" if block.get("motion") else "static")
            require(not any(ev[2] or ev[3] for ev in rec.get("events", ()) if ev[0] in ("save", "open")),
                    "assembly save or reopen warning")
            checkpoint(path)
            if path != out:
                del a
                s.manager.release(path)
        step = "assembly audit"
        if "minimumGap" in j:
            gaps = [v for r in rec["samples"] for v in r.get("gap_mm", {}).values()]
            require(gaps and abs(min(gaps) - j["minimumGap"]) < 0.001, "min clearance " + str(gaps))
        if not state.get("verified"):
            info = audit(a.guard(), mode, state["parts"])
            write(logs / "sketches.json", info)
            require(
                info["passed"],
                "sketch audit "
                + str([(r["name"], r["state"]) for r in info["rows"] if not r["accepted"]]),
            )
            state["summary"] = info["summary"]
            mass = properties(a.doc)
            write(logs / "mass.json", mass)
            state["verified"] = True
            checkpoint()
        step = "views"
        for key, options in j.get("views", {}).items():
            path = root / (key + ".png")
            require(path.resolve().parent == root, "image path")
            if path.name not in outputs:
                view(a, path, **options)
                record_output(path)
                checkpoint()
        step = "assembly export"
        if "main_exports" not in state:
            state["main_exports"] = export_list(a, j.get("exports", []))
            exported(state["main_exports"])
            checkpoint()
        if j.get("omit") and "simple" not in state:
            step = "simplify"
            state["simple"] = simplify(a, j["omit"], out.with_name(out.stem + "_Light.x_t"))
            exported([state["simple"]])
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
            write(logs / "flow.json", flow)
            for region in ["whole", "rotating", "stationary"]:
                if region in flow:
                    exported([flow[region]])
                    record_output((root / flow[region]["file"]).with_suffix(".SLDPRT"))
            record_output(root / j["cavity"]["file"])
            state["flow"] = True
            checkpoint()
        step = "save"
        a.guard()
        a.doc.ShowNamedView2("", 7)
        get(a.doc, "ViewZoomtofit2")
        verify_files(root, state["files"])
        state["files"].update(s.manager.save_generated_refs(files))
        checkpoint()
        require(not any(r["dirty"] and Path(r["path"]) in files.values() for r in s.documents()),
                "dirty reference, review in SW")
        a.save()
        checkpoint(out)
        step = "reopen"
        a.components = {}
        a.face_cache = {}
        a.reopen()
        require(not any(ev[2] or ev[3] for ev in a.events if ev[0] in ("save", "open")),
                "final save or reopen warning")
        recheck_assembly(a, rec, j, files)
        state["files"].update(s.manager.save_generated_refs(files))
        if a.doc.GetSaveFlag:
            a.save()
        checkpoint(out)
        final = audit(a.guard(), mode, state["parts"])
        require(final["passed"] and final["summary"] == state["summary"], "sketch change after reopen")
        stages[out.stem]["reopened"] = True
        verify_files(root, state["files"])
        step = "manifest"
        verify_files(root, outputs)
        manifest = dict(
            sources={p.name: digest(p) for p in [*files.values(), out]},
            derived=outputs,
            parameters=params,
            template=fingerprint(job["template"]),
            resolved=resolved_hash,
        )
        state.update(status="complete", step="manifest")
        checkpoint()
        write(root / "manifest.json", manifest)
        return dict(
            folder=str(root),
            seconds=round(state["seconds"], 2),
            summary=state["summary"],
            interference=rec["interference"],
        )
    except Exception as exc:
        state.update(status="failed", failed=str(exc)[:500])
        checkpoint()
        write(logs / "failure.json", dict(step=step, trace=traceback.format_exc()))
        raise RuntimeError(f"{root.name}/{step}: {str(exc)[:250]}") from exc
    finally:
        if old is not None:
            s.app.CommandInProgress = old

def repair(job, source, pid, plan):
    """Fork an interrupted job. Copy only compatible, checksum-verified part checkpoints."""
    require(source, "repair needs --resume <interrupted project directory>")
    root = Path(source).resolve(strict=True)
    require(not (root / "manifest.json").exists(), "use sync for finished projects")
    state = json.loads(read(local(root, "progress.json")))
    oldjob = json.loads(read(local(root, "task.json")))
    require(state["job"] == fingerprint(oldjob), "source task changed")
    require(not state.get("root") or Path(state["root"]) == root, "moved source job")
    before = resolve(oldjob)[1]
    after = resolve(job)[1]
    verify_files(root, state["files"])
    cache = {}
    for key, spec in before["parts"].items():
        name = key + ".SLDPRT"
        if name not in state["files"] or spec != after["parts"].get(key):
            continue
        report = root / ".sw-direct" / (key + ".audit.json")
        if not report.exists():
            report = root / (key + ".audit.json")
        if key in state.get("audits", {}):
            require(digest(report) == state["audits"][key], "changed audit " + key)
        require(json.loads(read(report))["proofs"] == state["parts"][key], "proof mismatch " + key)
        cache[key] = (local(root, name), fingerprint(spec), state["files"][name])
    result = run(job, pid, plan, cache=cache)
    return dict(result, repaired_from=str(root), copied=list(cache))

