"""Isolated copies with native reference replacement. The source must be clean and active."""

import uuid
from pathlib import Path

from .core import Owned, get, ref, require
from .parameters import equations, graph, rebuild, suppress


def owned_saved(session, doc, path, kind=Owned):
    require(doc and Path(doc.GetPathName).resolve() == Path(path).resolve(), "document path mismatch")
    obj = kind.__new__(kind)
    obj.doc = doc
    obj.session = session
    obj.path = Path(path).resolve()
    obj.title = doc.GetTitle
    obj.saved = True
    obj.names = []
    obj.events = []
    obj.guard()
    return obj


def isolated(session, source, folder):
    src = Path(source).resolve(strict=True)
    dest = Path(folder).resolve()
    require(src.suffix.lower() in (".sldprt", ".sldasm") and not dest.exists(), "require fresh folder")
    d = session.app.ActiveDoc
    require(
        d and Path(d.GetPathName).resolve() == src and not d.GetSaveFlag,
        "active source must match and be saved",
    )
    deps = session.app.GetDocumentDependencies2(str(src), True, False, False) or []
    require(len(deps) % 2 == 0 and (deps or src.suffix.lower() == ".sldprt"), "missing dependencies")
    names = list(dict.fromkeys([str(src), *deps[1::2]]))
    prefix = "C" + uuid.uuid4().hex[:8] + "_"
    require(
        all(Path(n).is_absolute() for n in names)
        and len(set(Path(n).name.lower() for n in names)) == len(names),
        "ambiguous references",
    )
    sources = [Path(n).resolve(strict=True) for n in names]
    require(
        src in sources and all(p.suffix.lower() in (".sldprt", ".sldasm") for p in sources),
        "unsupported references",
    )
    require(
        not any(r["dirty"] and Path(r["path"]) in sources for r in session.documents()),
        "unsaved reference",
    )
    dest.mkdir(parents=True)
    mapping = {p.name: dest / (prefix + p.name) for p in sources}
    import shutil

    for p in sources:
        with p.open("rb") as reader, mapping[p.name].open("xb") as writer:
            shutil.copyfileobj(reader, writer)
    for p in sources:
        refs = session.app.GetDocumentDependencies2(str(p), False, False, False) or []
        for x in dict.fromkeys(refs[1::2]):
            old = Path(x).resolve(strict=True)
            require(old in sources, "unresolved reference " + x)
            require(
                session.app.ReplaceReferencedDocument(str(mapping[p.name]), x, str(mapping[old.name])),
                "redirect failed " + x,
            )
    for p in mapping.values():
        require(
            p.is_file() and not p.is_symlink() and p.resolve().parent == dest,
            "missing local file " + str(p),
        )
        refs = session.app.GetDocumentDependencies2(str(p), True, False, False) or []
        require(len(refs) % 2 == 0 and (p.suffix.lower() != ".sldasm" or refs), "missing dependencies")
        for x in refs[1::2]:
            require(
                Path(x).is_absolute() and Path(x).resolve(strict=True) in mapping.values(),
                "external reference " + x,
            )
    return mapping


def edit_copy(session, job):
    # Journal only files the transaction can write, never the source chain.
    import shutil
    import tempfile

    paths = isolated(session, job["source"], job["directory"])
    keys = set(job["changes"]) | {Path(job["source"]).name}
    require(keys <= paths.keys(), "unrecognized target")
    with tempfile.TemporaryDirectory() as temp:
        backup = {paths[k]: Path(temp) / paths[k].name for k in keys}
        for path, tmp in backup.items():
            shutil.copyfile(path, tmp)
        try:
            return apply_changes(session, job, paths)
        except Exception as exc:
            for d in sorted(get(session.app, "GetDocuments") or (), key=lambda d: -d.GetType):
                if Path(d.GetPathName) in paths.values():
                    session.app.CloseDoc(d.GetTitle)
            require(
                not any(Path(r["path"]) in paths.values() for r in session.documents()),
                "copy still open, rollback blocked",
            )
            from .master import digest

            for path, tmp in backup.items():
                require(
                    path.resolve() == path and path.is_file() and not path.is_symlink(),
                    "unsafe rollback target",
                )
                shutil.copyfile(tmp, path)
                require(digest(tmp) == digest(path), "copy rollback mismatch")
            raise RuntimeError("copy rolled back: " + str(exc)) from exc


def apply_changes(session, job, paths):
    root = Path(job["source"]).name
    results = {}
    order = [k for k in job["changes"] if k != root] + [root]
    for key in order:
        path = paths[key]
        ops = job["changes"].get(key, {})
        require(set(ops) <= {"equations", "expectSI", "mm", "suppress"}, "unknown change")
        typ = 1 if path.suffix.lower() == ".sldprt" else 2
        e, w = ref(), ref()
        d = session.app.OpenDoc6(str(path), typ, 1, "", e, w)
        require(d and not e.value and not w.value, "copy open errors/warnings")
        owner = owned_saved(session, d, path)
        require(
            not get(d, "GetEquationMgr").LinkToFile, "linked equations cannot be edited in isolation"
        )
        if typ == 2:
            require(not ops.get("mm"), "use named equations on assembly")
            require(
                all(Path(c.GetPathName).resolve() in paths.values() for c in d.GetComponents(False)),
                "external component",
            )
        from .sketch_audit import audit

        before = rebuild(d)
        baseline = audit(d, "relaxed")
        require(baseline["passed"], "unresolved or faulty input sketches")
        fully = {(x["part"], x["name"]) for x in baseline["rows"] if x["state"] == "full"}
        if ops.get("equations"):
            equations(owner, ops["equations"], ops.get("expectSI"))
        if ops.get("mm"):
            owner.set_mm(ops["mm"])
        if ops.get("suppress"):
            suppress(owner, ops["suppress"])
        after = rebuild(d)
        current = audit(d, "relaxed")
        require(
            current["passed"]
            and not any(
                (r["part"], r["name"]) in fully and r["state"] != "full" for r in current["rows"]
            ),
            "constraint regression",
        )
        if typ == 1 and not ops.get("suppress"):
            require(before["solids"] == after["solids"], "solid count changed")
        if typ == 2:
            from .motion import interferences

            require(not interferences(owner), "assembly interference")
        after["sketches"] = current["summary"]
        for k, v in ops.get("expectSI", {}).items():
            require(abs(d.Parameter(k).SystemValue - v) < 1e-8, "copy dimension " + k)
        results[key] = dict(before=before, after=after, graph=graph(d))
        owner.save()
        if key != root:
            session.app.CloseDoc(owner.title)
    log = paths[root].with_suffix(".changes.json")
    import json

    log.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf8")
    return dict(copy=str(paths[root]), references=len(paths) - 1, log=str(log))
