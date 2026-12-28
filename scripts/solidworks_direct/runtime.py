"""One STA, one SW process. No process launches or blanket close calls."""
from contextlib import closing
import ctypes as c
import gc, json, os, time, uuid
from pathlib import Path
import win32api as api, win32gui as gui, win32process as proc, win32ts as ts, win32security as sec
from .core import get, ref, require, pc, SWError
from .planning import planning

def elevation(pid):
    with closing(api.OpenProcess(4096,False,pid)) as h:
        with closing(sec.OpenProcessToken(h,8)) as token:
            return sec.GetTokenInformation(token,sec.TokenElevation)

def diagnostics(pid=None):
    result=dict(session=ts.ProcessIdToSessionId(os.getpid()), elevated=elevation(os.getpid()), processes=[],rot=[])
    ctx=pc.CreateBindCtx(0)
    for mon in pc.GetRunningObjectTable():
        try:
            name=mon.GetDisplayName(ctx,None)
            if name.lower().startswith("solidworks_pid_"):
                result["rot"].append(name.lower())
        except pc.com_error:
            continue
    for session,p,name,_ in ts.WTSEnumerateProcesses():
        if name.lower()!="sldworks.exe" or pid and p!=pid:
            continue
        r=dict(pid=p,session=session,rot=f"solidworks_pid_{p}" in result["rot"],windows=[])
        result["processes"].append(r)
        def visit(h,_):
            if proc.GetWindowThreadProcessId(h)[1]==p and gui.IsWindowVisible(h):
                r["windows"].append(dict(title=gui.GetWindowText(h),dialog=gui.GetClassName(h)=="#32770",
                                        hung=bool(c.windll.user32.IsHungAppWindow(c.c_void_p(h)))))
        gui.EnumWindows(visit,None)
        try:
            r["elevated"]=elevation(p)
        except (OSError,api.error):
            r["elevated"]=None
        r["signal"]=("other_session" if session!=result["session"] else
                     "elevation_mismatch" if r["elevated"]!=result["elevated"] else
                     "dialog_possible" if any(w["dialog"] for w in r["windows"]) else
                     "not_responding" if any(w["hung"] for w in r["windows"]) else
                     "registered" if r["rot"] else "starting_or_no_pid_rot")
    return result

def gui_count(h,kind):
    c.windll.kernel32.SetLastError(0)
    count=c.windll.user32.GetGuiResources(c.c_void_p(int(h)),kind)
    if not count and c.windll.kernel32.GetLastError():
        return None
    return count

class Meter:
    def __init__(self,pid):
        self.pid=pid
        self.last=None
    def read(self):
        with closing(api.OpenProcess(1040,False,self.pid)) as h:
            n=c.c_ulong()
            require(c.windll.kernel32.GetProcessHandleCount(c.c_void_p(int(h)),c.byref(n)),"handle count")
            times=proc.GetProcessTimes(h)
            cpu=(times["UserTime"]+times["KernelTime"])*1e-7
            now=time.monotonic()
            pct=None if not self.last else round(100*(cpu-self.last[1])/max(1e-6,now-self.last[0])/os.cpu_count(),3)
            self.last=(now,cpu)
            return dict(pid=self.pid,rss_mb=round(proc.GetProcessMemoryInfo(h)["WorkingSetSize"]/1048576,2),
                        gdi=gui_count(h,0),user=gui_count(h,1),
                        handles=n.value,cpu_pct=pct,python_com=pc._GetInterfaceCount())

class Manager:
    def __init__(self,s):
        self.s=s
        self.meter=Meter(s.pid)
        self.root=self.log=None
        self.visual="balanced"
        self.limit=2
        self.limits={}
        self.initial=set()
        self.paths=set()
        self.peak=0
        self.saved={}

    def configure(self,job,root):
        plan=planning(job)
        self.root=Path(root).resolve()
        self.visual=plan["visualization"]
        self.saved.clear()
        self.peak=0
        self.limit=plan["window_limit"]
        self.limits=job.get("resource_limits",{})
        self.initial={(d["path"] or d["title"]).casefold() for d in self.s.documents()}
        if job.get("parts") and self.limit==1:
            require(self.visual!="visible" and job.get("bulk") and
                    all(v.get("bulk") for v in job.get("subassemblies",{}).values()),
                    "one-window assemblies need bulk=true throughout and non-visible policy")
        self.paths={self.root/(k+".SLDPRT") for k in job.get("parts",{})}
        self.paths.update(self.root/(k+".SLDASM") for k in job.get("subassemblies",{}))
        if job.get("file"):
            self.paths.add(self.root/job["file"])
        if self.visual=="visible":
            self.s.app.Visible=True
            require(self.s.app.Visible,"SW hidden")
        directory=self.root/".sw-direct"
        directory.mkdir(parents=True,exist_ok=True)
        require(directory.resolve().parent==self.root,"log path")
        self.log=directory/(uuid.uuid4().hex+".jsonl")
        self.write(dict(plan=plan,initial=sorted(self.initial)))
        self.baseline=self.sample("start")
        return plan

    def write(self,data):
        if self.log:
            with self.log.open("a",encoding="utf8") as f:
                f.write(json.dumps(dict(time=time.time(),**data),ensure_ascii=False)+"\n")

    def sample(self,event,check=True):
        start=time.perf_counter()
        app=self.s.app
        frame=get(app,"Frame")
        hung=[]
        def check_window(hwnd,_):
            if gui.IsWindowVisible(hwnd) and proc.GetWindowThreadProcessId(hwnd)[1]==self.s.pid:
                hung.append(bool(c.windll.user32.IsHungAppWindow(c.c_void_p(hwnd))))
        gui.EnumWindows(check_window,None)
        responding=not any(hung)
        docs=get(app,"GetDocumentCount")
        active=app.ActiveDoc
        windows=get(frame,"ModelWindows") or ()
        visible=[w.ModelDoc for w in windows if w.ModelDoc and w.ModelDoc.Visible]
        row=dict(event=event,loaded=docs,visible_docs=len({d.GetTitle for d in visible}),windows=len(windows),
                 active=active.GetTitle if active else None,
                 project_windows=0 if self.root is None else sum((d.GetPathName or d.GetTitle).casefold() not in self.initial
                                     and (Path(d.GetPathName) in self.paths or not d.GetPathName) for d in visible),
                 com_ms=round((time.perf_counter()-start)*1000,3),responding=responding,**self.meter.read())
        self.peak=max(self.peak,row["project_windows"])
        row["pause"]=[k for k,v in self.limits.items() if row.get(k)!=None and row[k]>=v]
        if not responding:
            row["pause"].append("not_responding")
        if row["project_windows"]>self.limit:
            row["pause"].append("window_limit")
        baseline=getattr(self,"baseline",None)
        if baseline and event.startswith("after ") and row["loaded"]<=baseline["loaded"]:
            row["residual"]={k:round(row[k]-baseline[k],3) for k in ("rss_mb","gdi","user","handles","python_com")
                             if row[k] is not None and baseline[k] is not None}
            if row["residual"].get("handles",0)>0 and row["residual"].get("rss_mb",0)>0:
                row["notice"]="residual handles and working set; inspect trend before scaling up"
        self.write(row)
        if check:
            require(not row["pause"],"resource pause, preserve checkpoint: "+str(row["pause"]))
        return row

    def refresh(self,doc):
        if self.visual=="visible":
            require(self.s.app.Visible and doc.Visible,"visible mode lost")
            doc.ActiveView.EnableGraphicsUpdate=True
            get(doc,"ViewZoomtofit2")
            get(doc,"GraphicsRedraw2")

    def find(self,path):
        require(path.parent==self.root and path in self.paths and path.is_file(),"not a job file: "+str(path))
        doc=self.s.app.GetOpenDocumentByName(str(path))
        require(not doc or Path(doc.GetPathName)==path,"ambiguous source")
        return doc

    def record(self,path):
        if self.log and path in self.paths:
            from .master import digest
            self.saved[path]=digest(path)

    def save_generated_refs(self,files):
        # A recursive SW rebuild can dirty an invisible reference. Only this run's own saves qualify.
        from .master import digest
        updated={}
        for doc in sorted(get(self.s.app,"GetDocuments") or (),key=lambda x:x.GetType):
            path=Path(doc.GetPathName)
            if path not in files.values() or not doc.GetSaveFlag:
                continue
            require(not doc.Visible and path in self.saved and str(path).casefold() not in self.initial
                    and self.saved[path]==digest(path),"changed reference retained "+path.name)
            e,w=ref(),ref()
            require(doc.Save3(1,e,w) and not e.value and not w.value and not doc.GetSaveFlag,"save generated reference "+path.name)
            self.record(path)
            updated[path.name]=self.saved[path]
        self.write(dict(rebuilt_references=updated))
        return updated

    def load(self,path):
        path=Path(path).resolve()
        old=self.find(path)
        if path in self.saved:
            from .master import digest
            require(self.saved[path]==digest(path),"source changed after save "+path.name)
        if old is not None:
            return old
        app=self.s.app
        a=app.ActiveDoc
        e,w=ref(),ref()
        doc=app.OpenDoc6(str(path),1 if path.suffix.lower()==".sldprt" else 2,1,"",e,w)
        require(doc and not e.value and not w.value and Path(doc.GetPathName)==path,"insert source "+path.name)
        if a and app.ActiveDoc._oleobj_!=a._oleobj_:
            active=app.ActivateDoc3(a.GetTitle,False,2,e)
            require(active and active._oleobj_==a._oleobj_ and not e.value,"restore assembly")
        self.sample("load "+path.name)
        return doc

    def release(self,path,component=None):
        path=Path(path).resolve()
        doc=self.find(path)
        if doc and doc.Visible and str(path).casefold() not in self.initial:
            before=self.sample("before "+path.name,False)
            title=doc.GetTitle
            require(title and sum(d.GetTitle.casefold()==title.casefold() for d in get(self.s.app,"GetDocuments"))==1,"ambiguous title")
            require(not doc.GetSaveFlag and Path(doc.GetPathName)==path,"保留未保存文档 "+title)
            app=self.s.app
            main=app.ActiveDoc if component is not None else None
            app.CloseDoc(title)
            if main is not None and (not app.ActiveDoc or app.ActiveDoc._oleobj_!=main._oleobj_):
                err=ref()
                back=app.ActivateDoc3(main.GetTitle,False,2,err)
                require(back and not err.value and back._oleobj_==main._oleobj_,"assembly focus lost")
            del doc
            gc.collect(0)
            loaded=self.find(path)
            require(loaded is None or not loaded.Visible,"window not released "+title)
            after=self.sample("after "+path.name)
            self.write(dict(closed=title,still_loaded=loaded is not None,
                            delta={k:after[k]-before[k] if None not in (after[k],before[k]) else None for k in ("windows","rss_mb","handles","gdi","user")}))
        if component is not None:
            model=get(component,"GetModelDoc2")
            require(model and Path(model.GetPathName)==path and Path(get(component,"GetPathName"))==path,
                    "component reference lost "+path.name)

