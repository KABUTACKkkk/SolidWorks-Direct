"""Single-process entry point for the installed SolidWorks Direct skill."""

import argparse
import inspect
import json
import sys
import traceback
from pathlib import Path
from time import perf_counter

from solidworks_direct import Part, connect
from solidworks_direct.core import get, project_path, require
from solidworks_direct.geometry import expand

START = perf_counter()
OPS = {
    "circle": "circle",
    "slot": "curved_slot",
    "boss": "extrude",
    "cut": "extrude",
    "pattern": "circular",
    "axis": "axis",
    "loft": "loft",
    "hollow": "loft",
}


OPS.update(
    {
        k: k
        for k in "coordinates sketch datum normal plane3 direction foil revolve edge_finish sweep helix thin linear reflect shell wizard combine".split()
    }
)
OPS.update(
    fillet="edge_finish",
    chamfer="edge_finish",
    revolveCut="revolve",
    sweepCut="sweep",
    separate="extrude",
)


from solidworks_direct.bodies import NATIVE_OPS
from solidworks_direct.planning import planning, FIELDS
OPS.update(NATIVE_OPS)

def plan(job):
    planning(job)
    require(
        set(job)
        <= set(
            "project file directory ops params edits expect equations solids diameter expectSI exports mode material custom_properties standard_views".split()+FIELDS
        ),
        "未知任务字段",
    )
    file = job["file"]
    target = project_path(job.get("project", "Custom") if "directory" in job else job["project"], file)
    if "directory" in job:
        folder = Path(job["directory"])
        require(folder.is_absolute(), "需要绝对目录")
        target = folder.resolve() / file
    require(target.suffix.lower() == ".sldprt", "需要 SLDPRT")
    require(
        not any(target.with_suffix(s).exists() for s in (".SLDPRT", ".png", ".json")), "同名输出已存在"
    )
    checks = job.get("expect", {})
    require(set(checks) <= set(("size", "cylinders")), "未知验收字段")
    if "size" in checks:
        require(len(checks["size"]) == 3, "需要三个轴向尺寸")
    actions = []
    names = set()
    for op, name, *args in expand(job["ops"], job.get("params")):
        require(
            op in OPS and isinstance(name, str) and name and name.casefold() not in names,
            f"未知操作或重复名称 {op} {name}",
        )
        kwargs = (
            {"cut": True}
            if op in ("cut", "hollow", "revolveCut", "sweepCut")
            else {"chamfer": True}
            if op == "chamfer"
            else {"merge": False}
            if op == "separate"
            else {}
        )
        if op in ("boss", "cut", "pattern", "loft", "hollow"):
            refs = args[0] if op in ("loft", "hollow") else args[: 2 if op == "pattern" else 1]
            require(
                all(v.casefold() in names for k in refs for v in (k if isinstance(k, list) else [k])),
                "缺失前置引用 " + name,
            )
        if op in ("boss", "cut", "axis"):
            require(
                len(args) in {"loft": [1], "hollow": [1], "boss": [2], "cut": [1, 2], "axis": [0]}[op],
                "操作参数错误",
            )
        if op in ("loft", "hollow"):
            require(1 <= len(args) <= 2 and len(args[0]) >= 2, "profile count or guide arguments")
        if op in ("loft", "hollow") and len(args) > 1:
            kwargs.update(guides=args[1])
            args = args[:1]
        method = getattr(Part, OPS[op])
        inspect.signature(method).bind(None, name, *args, **kwargs)
        from solidworks_direct.bodies import validate_native
        validate_native(op,args)
        actions.append((method, name, args, kwargs))
        names.add(name.casefold())
    require(actions, "空任务")
    return target, actions


def verify(part, row, expected):
    if "size" in expected:
        require(
            all(abs(a - b) < 0.001 for a, b in zip(row["size_mm"], expected["size"])),
            f"包围盒不符 {row['size_mm']}",
        )
    if expected.get("cylinders"):
        bodies = part.guard().GetBodies2(0, False)
        diameters = []
        for face in (f for body in bodies for f in get(body,"GetFaces")):
            surface = get(face, "GetSurface")
            if get(surface, "IsCylinder"):
                diameters.append(round(get(surface, "CylinderParams")[6] * 2000, 5))
        row["cylinders_mm"] = diameters
        for diameter, count in expected["cylinders"]:
            actual = sum(abs(x - diameter) < 0.001 for x in diameters)
            require(actual == count, f"直径 {diameter} 的圆柱面为 {actual}，预期 {count}")


def build(job, pid):
    path, actions = plan(job)
    audit = {"job": job, "times": {}}
    previous = START

    def mark(key):
        nonlocal previous
        now = perf_counter()
        audit["times"][key] = round(now - previous, 3)
        previous = now

    def check(row):
        verify(part, row, job.get("expect", {}))
        for key, value in job.get("edits", {}).items():
            v = part.doc.Parameter(key).SystemValue * 1000
            require(abs(v - value) < 0.0001, "尺寸不符 " + key)
            row.setdefault("parameters_mm", {})[key] = v

    s = connect(pid)
    audit["planning"]=s.manager.configure(job,path.parent)
    before = s.documents()
    part = s.new_part(path)
    part.mode = audit["planning"]["mode"]
    audit.update(before=before, pid=s.pid, version=s.version, events=part.events)
    mark("connect_new")
    try:
        for method, name, args, kwargs in actions:
            audit["step"] = name
            method(part, name, *args, **kwargs)
            s.manager.refresh(part.doc)
        if job.get("diameter"):
            from solidworks_direct.parameters import diameter

            diameter(part, *job["diameter"])
        if job.get("equations"):
            from solidworks_direct.parameters import equations

            audit["native"] = equations(part, job["equations"], job.get("expectSI"))
        if job.get("material"):
            from solidworks_direct.materials import assign, properties

            assign(part, job["material"])
            audit["properties"] = properties(part.doc)
        from solidworks_direct.production import annotate
        annotate(part,job)
        mark("build")
        audit["step"] = "audit"
        if job.get("edits"):
            audit["initial"] = part.audit(job.get("solids", 1))
            final = part.set_mm(job["edits"])
        else:
            final = part.audit(job.get("solids", 1))
        audit["final"] = final
        check(final)
        mark("check")
        audit["step"] = "reopen"
        part.save()
        part.reopen()
        again = part.audit(job.get("solids", 1))
        audit["reopened"] = again
        check(again)
        require(abs(final["volume_mm3"] - again["volume_mm3"]) < 0.001, "重开体积变化")
        require(
            final["features"] == again["features"] and final["sketches"] == again["sketches"],
            "重开特征变化",
        )
        mark("reopen_check")
        audit["step"] = "export"
        from solidworks_direct.exchange import export_list

        audit["exports"] = export_list(part, job.get("exports", []))
        for label,number in job.get("standard_views",{}).items():
            project_path("views",label+".png")
            part.capture(path.parent/(label+".png"),number)
        audit["image"] = part.capture(path.with_suffix(".png"), 7)
        part.save()
        audit["after"] = s.documents()
        require(all(x in audit["after"] for x in before), "已有文档状态变化")
        require(
            not any(ev[2] or ev[3] for ev in part.events if ev[0] in ("save", "open")),
            "文件操作存在警告",
        )
        mark("export_save")
        audit["step"] = "pass"
        audit["seconds"] = round(perf_counter() - START, 3)
        return dict(
            path=str(path),
            features=len(final["features"]),
            sketches=len(final["sketches"]),
            solids=final["solids"],
            size=[round(x, 4) for x in final["size_mm"]],
            seconds=audit["seconds"],
            times=audit["times"],
        )
    except Exception:
        audit["error"] = traceback.format_exc()
        raise
    finally:
        with path.with_suffix(".json").open("x", encoding="utf8") as stream:
            json.dump(audit, stream, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "pack","check-pack","relocate","dependencies","repair","plan","diagnose","drawing","production","qualify",
            "build",
            "inspect",
            "assemble",
            "copyedit",
            "validate",
            "audit-sketches",
            "project",
            "sync",
            "mass",
            "databases",
            "stale",
        ],
    )
    parser.add_argument("job", nargs="?")
    parser.add_argument("--pid", type=int)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--mode", choices=["strict", "engineering", "relaxed"], default="engineering")
    parser.add_argument("--resume")
    parser.add_argument("--output",type=Path,help="plan: compile structural fragments to a NEW job")
    args = parser.parse_args()
    try:
        if args.action=="diagnose":
            from solidworks_direct.runtime import diagnostics
            result=diagnostics(args.pid)
        elif args.action in ("pack","check-pack","relocate","dependencies"):
            from workflow import command
            result=command(args.action,args.job,args.pid)
        elif args.action in ("plan","drawing","production","qualify"):
            data=json.loads(Path(args.job).read_text(encoding="utf-8-sig"))
            if args.action=="plan":
                if "master" in data:
                    from solidworks_direct.master import resolve
                    params,data=resolve(data)
                    data["params"]=params
                result=planning(data)
                if args.output:
                    from solidworks_direct.planning import compile_structure
                    import tempfile
                    compiled=compile_structure(data)
                    with tempfile.TemporaryDirectory() as tmp:
                        probe=dict(compiled,directory=tmp)
                        if "parts" in probe:
                            from assembly import validate
                            validate(probe,plan)
                        else:
                            plan(probe)
                    with args.output.open("x",encoding="utf8") as stream:
                        json.dump(compiled,stream,ensure_ascii=False,indent=1)
                    result=dict(output=str(args.output),groups=result["groups"],modeling_mode=result["modeling_mode"])
            elif args.action=="drawing":
                from solidworks_direct.drawing import analyze
                result=analyze(data)
            elif args.action=="production":
                from solidworks_direct.production import production
                result=production(data,args.pid)
            else:
                from qualify import qualify
                result=qualify(data,args.pid,plan)
        elif args.action in ("project", "sync", "stale","repair"):
            from project import run

            from solidworks_direct.master import stale

            path = Path(args.job).resolve()
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if args.action=="repair":
                from project import repair
                result=repair(data,args.resume,args.pid,plan)
            elif args.action == "sync":
                from project import sync

                result = sync(data, path.parent, args.pid, plan)
            else:
                result = (
                    run(data, args.pid, plan, args.resume)
                    if args.action == "project"
                    else stale(path.parent, data)
                )
        elif args.action in ("mass", "databases"):
            from solidworks_direct.materials import databases, properties

            s = connect(args.pid)
            if args.action == "databases":
                result = {k: len(v) for k, v in databases(s.app, args.job or "").items()}
            else:
                info = properties(s.app.ActiveDoc)
                if args.job:
                    with Path(args.job).open("x", encoding="utf8") as f:
                        json.dump(info, f, ensure_ascii=False, indent=1)
                result = {
                    k: info.get(k)
                    for k in ["material", "mass_kg", "issues", "volume_m3", "density_kg_m3"]
                }
        elif args.action == "audit-sketches":
            from solidworks_direct.sketch_audit import report

            app = connect(args.pid).app
            old = app.CommandInProgress
            try:
                app.CommandInProgress = True
                result = report(app.ActiveDoc, args.job or "sketch-audit.json", args.mode)
            finally:
                app.CommandInProgress = old
        elif args.action == "inspect":
            result = connect(args.pid).inspect(args.full)
        elif args.action == "copyedit":
            from solidworks_direct.copyedit import edit_copy

            result = edit_copy(
                connect(args.pid), json.loads(Path(args.job).read_text(encoding="utf-8-sig"))
            )
        elif args.action == "validate":
            job = json.loads(Path(args.job).read_text(encoding="utf-8-sig"))
            if "master" in job:
                from solidworks_direct.master import resolve

                _, job = resolve(job)
            import tempfile

            planning(job)
            with tempfile.TemporaryDirectory() as folder:
                if "parts" in job:
                    from assembly import validate

                    validate(dict(job, directory=folder), plan)
                    result = dict(parts=len(job["parts"]), items=len(job["items"]), status="syntax")
                else:
                    result = dict(operations=len(plan(dict(job, directory=folder))[1]), status="syntax")
        elif args.action == "assemble":
            from assembly import assemble

            result = assemble(json.loads(Path(args.job).read_text(encoding="utf-8-sig")), args.pid, plan)
        else:
            result = build(json.loads(Path(args.job).read_text(encoding="utf-8-sig")), args.pid)
        print(json.dumps(result, ensure_ascii=False))
        if args.action == "audit-sketches" and not result["passed"]:
            sys.exit(2)
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
