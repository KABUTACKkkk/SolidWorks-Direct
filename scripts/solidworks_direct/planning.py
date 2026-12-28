"""Planning is explicit. Never silently rewrite CAD topology or tolerances."""
import re
from math import isfinite
from .core import require

RULES = {
    "manufacturing": "拿去加工 实际生产 出零件图 加工图纸 生产制造 完整BOM 生产加工模式",
    "schematic": "示意图 论文插图 展示模型 大概外形 设备布局 原理展示 简单画一下 示意模式 示意建模模式",
    "engineering": "设计一下 按照图纸建模 画个装配体 结构优化 设备改造 安装验证 工程设计模式",
}
FIELDS = "modeling_mode intent precision visualization window_limit structure resource_limits".split()
def select(text, explicit=None):
    if explicit is not None:
        require(explicit in RULES, "invalid modeling_mode")
        return explicit
    text = re.sub(r"完整\s+bom","完整BOM",text,flags=re.I)
    text = re.sub(r"(?:不要|不需要|无需|不用|不做|不用于|不)[^，。；,;]{0,15}?(?="+
                  "|".join(" ".join(RULES.values()).split())+r")(?:"+"|".join(" ".join(RULES.values()).split())+")","",text,flags=re.I)
    for m in RULES:
        if re.search(m+r"\s*模式|"+RULES[m].split()[-1],text,re.I) or m=="schematic" and "示意模式" in text:
            return m
    return next((m for m,words in RULES.items() if any(w.lower() in text.lower() for w in words.split())), "engineering")

def planning(job):
    text = job.get("intent","")
    mode = select(text,job.get("modeling_mode"))
    visual = job.get("visualization","balanced")
    if re.search(r"全程可见|现在这个\s*(SW|SolidWorks)\s*窗口|当前窗口|就在.*窗口里画",text,re.I):
        visual="visible"
    require(visual in ("visible","balanced","batch"),"invalid visualization")
    audit = job.get("mode","engineering")
    require(audit in ("engineering","strict","relaxed"),"invalid sketch mode")
    if re.search(r"(全部|所有|每个|每张)草图.{0,6}(全定义|完全定义)",text):
        audit="strict"
    limit = job.get("window_limit",2)
    require(type(limit) is int and limit>=1,"window_limit")
    for k,v in job.get("resource_limits",{}).items():
        require(k in ("rss_mb","gdi","user","handles","com_ms","cpu_pct") and isfinite(v) and v>0,"resource_limits")
    structure=job.get("structure",{})
    plan={}
    parts=job.get("parts",{})
    for name,d in structure.get("components",parts or {job.get("file","part"):job}).items():
        spec=parts.get(name,{})
        component_mode=select("",d.get("modeling_mode",spec.get("modeling_mode",mode)))
        unit=d.get("unit",name)
        reason="独立管理"
        if d.get("purchase"):
            unit,reason=d["purchase"],"采购单元"
        elif d.get("moving") or d.get("independent") or d.get("service") and component_mode!="schematic":
            unit,reason=name,"运动、拆装或维护"
        elif component_mode=="schematic":
            unit,reason=d.get("display_group",d.get("weld_group",unit)),"按展示功能合并"
        elif component_mode=="engineering":
            unit,reason=d.get("weld_group",unit),"按功能及固定焊接关系"
        else:
            unit,reason=d.get("manufacturing_unit",unit),"加工或切割清单单元"
        plan[name]=dict(modeling_mode=component_mode,file_group=d.get("split_as",unit),
                        reason=d.get("reason","指定拆分" if "split_as" in d else reason),
                        kind=d.get("kind"),solids=spec.get("solids",d.get("solids",1)))
    groups={}
    for key,row in plan.items():
        groups.setdefault(row["file_group"],[]).append(key)
    return dict(modeling_mode=mode,visualization=visual,mode=audit,precision=job.get("precision"),
                intent=text,window_limit=limit,components=plan,groups=groups,
                subassemblies=list(job.get("subassemblies",{})),structure=structure,
                sequence=[*parts,*job.get("subassemblies",{}),job.get("file")],
                motion=job.get("motion",job.get("rotating")),mates=job.get("mates",[]),
                parameters=job.get("params",{}),expect=job.get("expect",{}),
                checks=["sketch","feature","part","pose","mates","module interference","assembly","reopen"],
                production_confirmed=False)


def compile_structure(job):
    """Compile authored fragments with common local origins into independent part jobs."""
    from .core import project_path
    layout=planning(job)
    require("parts" not in job and "ops" not in job,"keep existing explicit topology")
    components=job["structure"]["components"]
    parts={}
    for group,keys in layout["groups"].items():
        project_path("check",group+".SLDPRT")
        ops=[]
        count=0
        for key in keys:
            fragment=components[key]
            require(fragment.get("ops") and fragment.get("solids",1)>0,"missing independent ops "+key)
            actions=[list(action) for action in fragment["ops"]]
            first=next((a for a in actions if a[0] in ("boss","loft","sweep","revolve","separate","separateRevolve","separateLoft","separateSweep")),None)
            require(first is not None,"missing initial solid "+key)
            if ops:
                first[0]={"boss":"separate","loft":"separateLoft","sweep":"separateSweep","revolve":"separateRevolve"}.get(first[0],first[0])
                require(not any(a[0] in ("cut","hollow","sweepCut","revolveCut","combine","shell","wizard") for a in actions),
                        "use explicit body scope for "+key)
            ops.extend(actions)
            count+=fragment.get("solids",1)
        parts[group]=dict(ops=ops,solids=count,**job["structure"].get("group_settings",{}).get(group,{}))
    result={k:v for k,v in job.items() if k!="structure"}
    result["modeling_mode"]=layout["modeling_mode"]
    result["mode"]=layout["mode"]
    result["visualization"]=layout["visualization"]
    result["structure"]={k:v for k,v in job["structure"].items() if k not in ("components","group_settings")}
    result["structure"]["groups"]=layout["groups"]
    if len(parts)==1 and "items" not in result:
        group=next(iter(parts))
        result.setdefault("file",group+".SLDPRT")
        result.update(parts[group])
    else:
        require("items" in result and "file" in result,"author assembly items, datums and mates")
        result["parts"]=parts
    return result
