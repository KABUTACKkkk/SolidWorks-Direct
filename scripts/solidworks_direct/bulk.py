"""Native one-call placement, strictly checking transforms and references."""
from pathlib import Path
from .core import get,pc,com,require,NULL
from .frames import Transform
from .geometry import matrix,BASIS

def insert(asm,items,files):
    d=asm.guard()
    transforms=[]
    names=[]
    for k,kind,x,y,z,*rot in items:
        names.append(str(files[kind]))
        transforms.extend(Transform((x,y,z),matrix(rot[0]) if rot else BASIS).array())
    def arr(typ,values):
        return com.VARIANT(pc.VT_ARRAY|typ,values)
    d._FlagAsMethod("AddComponents3")
    added=d.AddComponents3(arr(pc.VT_BSTR,names),arr(pc.VT_R8,transforms),arr(pc.VT_BSTR,[""]*len(names)))
    require(added and len(added)==len(names),"bulk count")
    asm.components={}
    for comp,(k,kind,x,y,z,*rot) in zip(added,items):
        require(comp and Path(get(comp,"GetPathName"))==files[kind] and get(comp,"GetModelDoc2") is not None,"bulk reference "+k)
        Transform.sw(comp.Transform2.ArrayData).verify((x,y,z),rot[0] if rot else BASIS)
        if not asm.components and not get(comp,"IsFixed"):
            d.ClearSelection2(True)
            require(comp.Select4(False,NULL,False),"bulk base")
            get(d,"FixComponent")
        else:
            require(not asm.components or not get(comp,"IsFixed"),"unexpected fixed "+k)
        asm.components[k]=comp
    d.ClearSelection2(True)
    asm.session.manager.sample("native bulk insert")

