"""Parametric family stress path. One independent native Save As per variant, never one file N times."""
import time, json, math, uuid
from pathlib import Path
from solidworks_direct.core import connect, get, require, project_path, ref, NULL
from solidworks_direct.domains import check_solid
from solidworks_direct.master import digest
from solidworks_direct.sketch_audit import audit
from assembly import make

def family(options,pid):
    n=options["files"]
    size=options.get("instances",n)
    require(type(n)==type(size)==int and 2<=n<=size,"file/instance count")
    prefix="F"+uuid.uuid4().hex[:8]
    out=project_path("SW090_"+prefix,prefix+".SLDASM")
    out.parent.mkdir(parents=True)
    print(str(out.parent),flush=True)
    paths={prefix+"_"+str(i):out.parent/(prefix+"_"+str(i)+".SLDPRT") for i in range(n)}
    keys=list(paths)
    def height(i):
        return 2+(i%n)*.01
    j=dict(file=out.name,parts={k:{} for k in keys},items=[],mates=[],bulk=True,mode="strict",
           visualization="batch",resource_limits=options.get("resource_limits",{}))
    z=0
    for i in range(size):
        name="D"+str(i)
        j["items"].append([name,keys[i%n],0,0,z])
        if i:
            j["mates"].extend([["concentric","D0",[5,0,0],name,[5,0,0],True],
                              ["coincident","D"+str(i-1),[height(i-1)],name,[0]]])
        z+=height(i)
    s=connect(pid)
    old=s.app.CommandInProgress
    t=time.perf_counter()
    try:
        s.app.CommandInProgress=True
        m=s.manager
        m.configure(j,out.parent)
        require(not any(Path(d["title"]).stem.startswith(prefix) for d in s.documents()),"name collision")
        first=paths[keys[0]]
        p=s.new_part(first)
        p.mode="strict"
        p.circle("Profile",5)
        p.extrude("Disk","Profile",2)
        p.audit()
        p.save()
        require(p.events[-1][2:]==[0,0],"initial save warning")
        for i in range(1,n):
            target=paths[keys[i]]
            d=p.guard()
            require(d.Parameter("D1@Disk").SetSystemValue3(height(i)/1000,1,None)==0,"disk parameter")
            require(d.ForceRebuild3(False),"disk rebuild")
            require(abs(d.Parameter("D1@Disk").SystemValue*1000-height(i))<1e-6,"disk height")
            e,w=ref(),ref()
            start=time.perf_counter()
            require(not target.exists() and d.Extension.SaveAs(str(target),0,3,NULL,e,w)
                    and not e.value and not w.value and target.is_file(),"disk copy")
            m.record(target)
            m.write(dict(save=target.name,seconds=time.perf_counter()-start))
            m.sample("variant "+str(i))
        require(d.Parameter("D1@Disk").SetSystemValue3(.002,1,None)==0,"restore")
        p.audit()
        p.save()
        require(p.events[-1][2:]==[0,0],"restore save")
        del d,p
        m.release(first)
        require(len({digest(f) for f in paths.values()})==n,"identical disk data")
        built=time.perf_counter()
        a,r=make(s,j,paths,out)
        require(not any(x[2] or x[3] for x in a.events),"assembly save/reopen warning")
        checked=time.perf_counter()
        report=audit(a.guard(),"strict")
        require(report["passed"] and report["summary"]["full"]==n,"sketch audit")
        for i in range(n):
            doc=get(a.components["D"+str(i)],"GetModelDoc2")
            require(Path(doc.GetPathName)==paths[keys[i]] and not doc.GetSaveFlag,"reference changed")
            b,=doc.GetBodies2(0,False)
            require(abs(check_solid(b)["volume_mm3"]-math.pi*25*height(i))<.001,"actual cylinder volume")
        m.sample("complete")
        rows=[json.loads(x) for x in m.log.read_text(encoding="utf8").splitlines()]
        samples=[x for x in rows if "windows" in x]
        data=dict(files=n,instances=r["instance_count"],mates=len(r["mates"]),reopened=r["reopened"],
                  interference=r["interference"],full=report["summary"]["full"],peak_project_windows=m.peak,
                  resources={k:[samples[0][k],max(x[k] for x in samples),samples[-1][k]]
                             for k in ("rss_mb","gdi","user","handles","windows","loaded","com_ms")},
                  times=dict(parts=built-t,assembly=checked-built,total=time.perf_counter()-t),
                  timings={k:sum(x["seconds"] for x in rows if k in x) for k in ("save","reopen")})
        (m.log.parent/"evidence.json").write_text(json.dumps(dict(job=j,assembly=r,sketches=report),ensure_ascii=False),encoding="utf8")
        (m.log.parent/"summary.json").write_text(json.dumps(data,indent=2),encoding="utf8")
        if options.get("release"):
            require(not a.guard().GetSaveFlag and not any(d["dirty"] and Path(d["path"]) in paths.values() for d in s.documents()),"dirty test documents")
            a.components.clear()
            a.face_cache.clear()
            m.release(out)
        return data
    except Exception:
        import traceback
        (out.parent/"failure.txt").write_text(traceback.format_exc(),encoding="utf8")
        raise
    finally:
        s.app.CommandInProgress=old
