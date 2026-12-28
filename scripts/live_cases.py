"""Optional serial smoke fixtures. Pass a dedicated running SW PID. No existing models."""
import sys,json,uuid,copy
from pathlib import Path
from run import plan
from solidworks_direct.core import require,project_path,connect,get
from solidworks_direct.runtime import Manager
from solidworks_direct.master import digest
from assembly import assemble
from project import run, sync

def tag():
    return "V"+uuid.uuid4().hex[:7]

def disk(r,h,x=0):
    return dict(ops=[["circle","Round",r,x],["boss","Solid","Round",h]])

def pattern(t,count=4):
    name=tag()
    a,b=name+"Base",name+"Pin"
    j=dict(file=name+".SLDASM",project="SW090_"+name,parts={a:disk(20,3),b:disk(2,4,12)},
           items=[["A",a,0,0,0],["B",b,0,0,3]],views={},mode="strict",
           mates=[["lock","A",[],"B",[],dict(reason="刚性焊接阵列种子，保持径向偏移")]])
    j["patterns"]=[dict(type=t,seed="B",count=count,**(dict(axis=["A",[20,0,0]]) if t=="circular"
                                                          else dict(direction=["A",[3]],spacing=8)))]
    return j

def nested():
    n=tag()
    a,b,sub=n+"Core",n+"End",n+"Module"
    return dict(file=n+".SLDASM",project="SW090_"+n,parts={a:disk(10,3),b:disk(5,2)},
        subassemblies={sub:dict(items=[["A",a,0,0,0],["B",b,0,0,3]],
           mates=[["concentric","A",[10,0,0],"B",[5,0,0],True],["coincident","A",[3],"B",[0]]])},
        items=[["Module",sub,0,0,0]],mates=[],views={},mode="strict")

def rotated():
    n=tag()
    a=n+"Pin"
    j=dict(file=n+".SLDASM",project="SW090_"+n,parts={a:disk(2,4,12)},
           items=[["A",a,0,0,0],["B",a,0,0,0,dict(axis=[0,0,1],deg=90)]],views={},mode="strict",
           mates=[["lock","A",[],"B",[],dict(reason="同原点异姿态刚性验证夹具")]])
    return j

def device(mode):
    n=tag()
    # Reduced external envelopes. Six coaxial members share exactly the same nominal geometry.
    members=[("支座",24,4),("平封头",20,3),("筒体",18,32),("法兰",23,4),("轴",3,8),("电机",11,16)]
    lengths={"schematic":[4,2],"engineering":[3,1,1,1],"manufacturing":[1]*6}[mode]
    j=dict(file=n+".SLDASM",project="SW090_"+n,modeling_mode=mode,parts={},items=[],mates=[],mode="strict",views={})
    z=i=0
    for length in lengths:
        group=members[i:i+length]
        key=n+group[0][0]
        ops=[]
        h=0
        for label,r,d in group:
            ops.extend([["circle",label+"截面",r,0,0,h],["separate" if h else "boss",label,label+"截面",d]])
            h+=d
        j["parts"][key]=dict(ops=ops,solids=length)
        j["items"].append([key,key,0,0,z])
        if i:
            j["mates"].extend([["concentric",prev,[members[i-1][1],0,0],key,[group[0][1],0,0],True],
                               ["coincident",prev,[height],key,[0]]])
        z+=h
        i+=length
        height,prev=h,key
    return j

def recovery(pid):
    from unittest.mock import patch
    n=tag()
    j=json.loads((Path(__file__).parent.parent/"references/workflow.md").read_text(encoding="utf8").split("~~~json".replace("~",chr(96)))[1].split(chr(96))[0])
    t=j["template"]
    t.update(project="SW090_"+n,file=n+".SLDASM")
    t["parts"]={n+k:v for k,v in t["parts"].items()}
    for item,k in zip(t["items"],t["parts"]):
        item[1]=k
    t["items"][1][4]=20
    t["mates"][1]=["coincident","base",[20],"shaft",[0]]
    root=project_path(t["project"],t["file"]).parent
    print(root,flush=True)
    original=Manager.release
    def stop(self,path,*args):
        original(self,path,*args)
        raise InterruptedError("test-stop-after-commit")
    with patch.object(Manager,"release",stop):
        try:
            run(j,pid,plan)
        except RuntimeError as e:
            if "test-stop-after-commit" not in str(e):
                raise
    r=run(j,pid,plan,root)
    print(r,flush=True)
    s=connect(pid)
    d=s.app.ActiveDoc
    require(Path(d.GetPathName)==root/t["file"] and not any(x["dirty"] for x in s.documents()
            if Path(x["path"]).parent==root),"dirty after reopen")
    s.app.CloseDoc(d.GetTitle)
    j["master"]["D"]=28
    return sync(j,root,pid,plan)

if __name__=="__main__":
    pid=int(sys.argv[1])
    for case in sys.argv[2:]:
        try:
            if case=="recovery":
                print(recovery(pid),flush=True)
                continue
            job=nested() if case=="nested" else rotated() if case=="rotated" else pattern(case) if case in ("linear","circular") else device(case)
            print(case,job["project"],flush=True)
            print(assemble(job,pid,plan),flush=True)
        except Exception:
            import traceback
            traceback.print_exc()
            if not any(x["pid"]==pid and x["signal"]=="registered" for x in __import__("solidworks_direct.runtime",fromlist=["diagnostics"]).diagnostics(pid)["processes"]):
                raise

