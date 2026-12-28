from pathlib import Path
import json,csv
from .core import get,require,connect,ref,features,NULL
from .materials import properties


def annotate(part,spec):
    if spec.get("custom_properties"):
        part.custom_properties("metadata",spec["custom_properties"])

def collect(model):
    rows={}
    components=model.GetComponents(False) if model.GetType==2 else [None]
    for c in components:
        d=get(c,"GetModelDoc2") if c else model
        require(d and not d.GetSaveFlag and d.GetPathName,"dirty, suppressed or unresolved component")
        if d.GetType!=1:
            continue
        config=c.ReferencedConfiguration if c else d.ConfigurationManager.ActiveConfiguration.Name
        key=(d.GetPathName,config)
        if key not in rows:
            require(config==d.ConfigurationManager.ActiveConfiguration.Name,"inactive configuration")
            mass=properties(d)
            mgr=d.Extension.CustomPropertyManager("")
            props={k:mgr.Get(k) for k in get(mgr,"GetNames") or ()}
            cuts=[]
            for f in features(d):
                if f.GetTypeName2=="CutListFolder":
                    folder=get(f,"GetSpecificFeature2")
                    cuts.append(dict(name=f.Name,count=get(folder,"GetBodyCount"),
                                     bodies=[b.Name for b in get(folder,"GetBodies") or ()]))
            rows[key]=dict(path=key[0],configuration=config,quantity=0,material=mass.get("material"),
                           mass_kg=mass.get("mass_kg"),issues=mass["issues"],properties=props,cut_lists=cuts)
        rows[key]["quantity"]+=1
    require(rows,"no parts")
    return list(rows.values())

def production(job,pid):
    s=connect(pid)
    d=s.app.ActiveDoc
    source=Path(job["source"]).resolve(strict=True)
    require(d and Path(d.GetPathName)==source and not d.GetSaveFlag and d.GetType in (1,2),"activate saved source")
    rows=collect(d)
    dest=Path(job["output"]).resolve()
    dest.mkdir(parents=True)
    review=job.get("confirmed",{})
    unknown=[k for k in ("tolerances","materials","heat_treatment","weld","critical_dimensions",
                          "tool_access","assembly_space","holes","fits","interference") if not review.get(k)]
    data=dict(bom=rows,unknown=unknown,confirmed=review,estimates=job.get("estimates",[]),released=False)
    (dest/"review.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    with (dest/"BOM.csv").open("x",encoding="utf-8-sig",newline="") as f:
        out=csv.writer(f)
        out.writerow(rows[0].keys())
        for row in rows:
            out.writerow(["'"+str(x) if str(x).startswith(("=","+","-","@")) else x for x in row.values()])
    if job.get("drawing"):
        template=job.get("template") or s.app.GetDocumentTemplate(3,"",0,0.,0.)
        require(template and Path(template).is_file(),"drawing template required")
        path=dest/(source.stem+".SLDDRW")
        require(not any(Path(r["title"]).name.casefold()==path.name.casefold() for r in s.documents()),"drawing already open")
        dr=s.app.NewDocument(template,0,0.,0.)
        require(dr and dr.GetType==3 and not dr.GetPathName and dr.Create3rdAngleViews2(str(source)),"standard views")
        require(dr.ForceRebuild3(False) and get(dr,"GetViewCount")>=4,"drawing views")
        e,w=ref(),ref()
        require(not path.exists() and s.app.ActiveDoc._oleobj_==dr._oleobj_ and
                dr.Extension.SaveAs(str(path),0,1,NULL,e,w) and not e.value and not w.value and path.is_file(),"drawing save")
    return dict(folder=str(dest),rows=len(rows),unknown=unknown,released=False)
