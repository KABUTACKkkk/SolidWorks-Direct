"""Project checkpoint guards and a closed-set portable delivery bundle."""
import json
import os
import tempfile
import zipfile
from pathlib import Path
from collections import defaultdict
from hashlib import sha256

from solidworks_direct.core import connect, require, get
from solidworks_direct.master import digest, dependencies, fingerprint, resolve


def read(path):
    return Path(path).read_text(encoding="utf-8-sig")


def write(path, data):
    # A unique same-volume temporary file keeps the prior checkpoint readable on failure.
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.is_symlink(), "refuse linked state " + str(path))
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8") as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False, indent=1, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def local(root, name):
    p = root / name
    require(Path(name).name == name and ":" not in name and p.resolve().parent == root
            and p.is_file() and not p.is_symlink(), "unsafe or missing file " + name)
    return p


def verify_files(root, table):
    require(len({n.casefold() for n in table}) == len(table), "ambiguous filenames")
    for name, h in table.items():
        require(digest(local(root, name)) == h, "changed file " + name)


def preflight(root, state, expected, docs):
    require(not state.get("root") or Path(state["root"]) == root, "checkpoint moved")
    table = state["files"]
    names = {p.name for p in expected}
    require(set(table) <= names, "unexpected checkpoint file")
    verify_files(root, table)
    for p in expected:
        require(p.parent == root and not p.is_symlink(), "invalid target " + str(p))
        require(not p.exists() or p.name in table, "untracked output " + p.name)
    for d in docs:
        path = Path(d["path"])
        require(path not in expected, "close checkpoint document before resume " + str(path))


def compare_part(row, actual):
    require(row["solids"] == actual["solids"], "changed solid count")
    require(abs(row["volume_mm3"] - actual["volume_mm3"]) < .001, "changed volume")
    require(all(abs(a-b) < .001 for a,b in zip(sum(row["bounds_mm"], []),
                                               sum(actual["bounds_mm"], []), strict=True)),
            "changed extents")
    require(row["features"] == actual["features"] and row["sketches"] == actual["sketches"],
            "changed feature or sketch")


def package(root):
    root = Path(root).resolve(strict=True)
    manifest = json.loads(read(local(root, "manifest.json")))
    task = json.loads(read(local(root, "task.json")))
    progress = json.loads(read(local(root, "progress.json")))
    require(fingerprint(task) == progress["job"], "task no longer matches project")
    table = {**manifest["sources"], **manifest["derived"]}
    require(manifest["sources"] and not set(manifest["sources"]) & set(manifest["derived"]),
            "invalid manifest")
    allowed = {".sldprt", ".sldasm", ".slddrw", ".x_t", ".step", ".stp", ".stl", ".igs", ".iges", ".dxf", ".png", ".pdf"}
    require(all(Path(name).suffix.lower() in allowed for name in table), "unsupported payload")
    verify_files(root, table)
    for n in ["manifest.json", "task.json", "progress.json"]:
        table[n] = digest(local(root, n))
    out = root.with_name(root.name + "-delivery.zip")
    with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as z:
        for n in table:
            z.write(local(root, n), n)
        z.writestr("checksums.json", json.dumps(table, ensure_ascii=False))
    with zipfile.ZipFile(out) as z:
        for n, expected in table.items():
            with z.open(n) as f:
                h = sha256()
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
                require(h.hexdigest() == expected, "archive changed " + n)
    return dict(path=str(out), files=len(table), sha256=digest(out), references="run check-pack after extraction")


def verify_refs(root, table, app, job=None):
    refs, duplicates = {}, defaultdict(list)
    models = {root / n for n in table if Path(n).suffix.lower() in (".sldasm", ".sldprt", ".slddrw")}
    require(models, "no CAD sources")
    for p in sorted(models):
        duplicates[table[p.name]].append(p.name)
        raw = app.GetDocumentDependencies2(str(p), False, True, False) or ()
        require(len(raw) % 2 == 0 and (raw or p.suffix.lower() == ".sldprt"),
                "missing dependencies " + p.name)
        refs[p.name] = []
        for item in raw[1::2]:
            path = Path(item)
            require(path.is_absolute() and path.resolve(strict=True) in models,
                    "missing or external link " + item)
            refs[p.name].append(path.name)
    if job is not None:
        sub = job.get("subassemblies", {})
        for name, block in [(k+".SLDASM",v) for k,v in sub.items()] + [(job["file"], job)]:
            wanted = {row[1]+(".SLDASM" if row[1] in sub else ".SLDPRT") for row in block["items"]}
            require(name in refs and {x.lower() for x in refs[name]} == {x.lower() for x in wanted},
                    "dependency set mismatch " + name)
    return dict(models=len(models), links=sum(map(len,refs.values())),
                duplicates=[v for v in duplicates.values() if len(v)>1])


def command(action, path, pid=None):
    root = Path(path).resolve(strict=True)
    if action == "dependencies":
        return dependencies(json.loads(read(root)))
    if action == "pack":
        return package(root)
    require(action in ("check-pack","relocate"), "unknown command")
    table = json.loads(read(local(root, "checksums.json")))
    verify_files(root, table)
    require({"task.json", "progress.json", "manifest.json"} <= set(table), "missing package control files")
    manifest = json.loads(read(root/"manifest.json"))
    require(all(table.get(n) == h for n,h in {**manifest["sources"], **manifest["derived"]}.items()),
            "package and manifest differ")
    task = json.loads(read(root/"task.json"))
    require(fingerprint(task) == json.loads(read(root/"progress.json"))["job"], "mismatched task")
    s=connect(pid)
    if action=="relocate":
        return relocate(s,root,table,manifest,resolve(task)[1])
    return verify_refs(root, table, s.app, resolve(task)[1])


def relocate(s,root,table,manifest,job):
    """Retarget only a new delivery copy. Never touch inputs, open models or unrelated references."""
    from shutil import copyfileobj
    from uuid import uuid4
    target=root.with_name(root.name+"_linked_"+uuid4().hex[:8])
    names={n.casefold():n for n in manifest["sources"]}
    require(not any(Path(r["path"] or r["title"]).name.casefold() in names for r in s.documents()),
            "close same-name documents before relocation")
    target.mkdir()
    hashes=dict(table)
    for n,h in table.items():
        with local(root,n).open("rb") as src,(target/n).open("xb") as dst:
            copyfileobj(src,dst)
        require(digest(target/n)==h,"damaged migration copy")
    changed=[]
    for n in manifest["sources"]:
        path=target/n
        refs=s.app.GetDocumentDependencies2(str(path),False,False,False) or ()
        require(len(refs)%2==0,"invalid dependency list")
        for old in dict.fromkeys(refs[1::2]):
            key=Path(old).name.casefold()
            require(key in names,"unlisted reference "+old)
            new=target/names[key]
            if Path(old)==new:
                continue
            require(Path(old).is_absolute() and not any(Path(x["path"]) in (path,new) for x in s.documents()),
                    "unsafe reference replacement")
            require(s.app.ReplaceReferencedDocument(str(path),old,str(new)),"redirect failed "+old)
            changed.append([n,new.name])
        hashes[n]=digest(path)
        manifest["sources"][n]=hashes[n]
    result=verify_refs(target,hashes,s.app,job)
    write(target/"manifest.json",manifest)
    hashes["manifest.json"]=digest(target/"manifest.json")
    write(target/"checksums.json",hashes)
    verify_files(target,hashes)
    verify_files(root,table)
    return dict(result,folder=str(target),redirected=changed)
