"""Serial native fixtures. Always new, unique filenames."""
import json,uuid,time
from pathlib import Path
from solidworks_direct.core import require,project_path
from assembly import assemble

def stack(prefix,count,instances):
    require(2<=count<=instances,"counts")
    parts={prefix+str(i):dict(ops=[["circle","Profile",5+i/100],["boss","Disk","Profile",2]]) for i in range(count)}
    items=[]
    mates=[]
    for i in range(instances):
        key="D"+str(i)
        items.append([key,prefix+str(i%count),0,0,i*2])
        if i:
            prev="D"+str(i-1)
            mates.extend([["concentric","D0",[5,0,0],key,[5+(i%count)/100,0,0],True],
                          ["coincident",prev,[2],key,[0]]])
    return dict(parts=parts,items=items,mates=mates)

def qualify(options,pid,plan):
    if options.get("family"):
        from family import family
        return family(options,pid)
    tag="Q"+uuid.uuid4().hex[:8]
    n=options["files"]
    job=stack(tag,n,options.get("instances",n))
    folder=project_path("SW090_"+tag,"task.json").parent
    job.update(bulk=options.get("bulk",False),directory=str(folder),file=tag+"_Stack.SLDASM",mode="strict",views={},
               visualization="batch",resource_limits=options.get("resource_limits",{}))
    folder.mkdir(parents=True)
    (folder/"task.json").write_text(json.dumps(job),encoding="utf8")
    print(str(folder),flush=True)
    result=assemble(job,pid,plan)
    data=json.loads(Path(result["path"]).with_suffix(".json").read_text(encoding="utf8"))
    samples=[json.loads(line) for f in (folder/".sw-direct").glob("*.jsonl") for line in f.read_text(encoding="utf8").splitlines()]
    rows=[x for x in samples if "windows" in x]
    summary=dict(result,files=len({Path(v["path"]) for v in data["main"]["components"].values() if Path(v["path"]).is_file()}),instances=data["main"]["instance_count"],
                 reopened=data["main"]["reopened"],full=sum(x["sketch_audit"]["summary"]["full"] for x in data["parts"].values()),
                 peak_project_windows=max(x["project_windows"] for x in rows),
                 resources={k:[rows[0][k],max(x[k] for x in rows),rows[-1][k]] for k in ("rss_mb","handles","gdi","user","windows","loaded","com_ms")},
                 timings={k:sum(x["seconds"] for x in samples if k in x) for k in ("save","reopen")})
    require(summary["files"]==n and summary["full"]==n and summary["instances"]==options.get("instances",n),"qualification totals")
    (folder/".sw-direct"/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
    return summary
