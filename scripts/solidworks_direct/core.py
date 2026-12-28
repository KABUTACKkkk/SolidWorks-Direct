"""STA-bound SolidWorks sessions. No activation or implicit creation."""

import math
import tempfile
from pathlib import Path

import pythoncom as pc
import win32com.client as com
from PIL import Image

NULL = com.VARIANT(pc.VT_DISPATCH, None)
DEFAULT_ROOT = Path(r"D:\SW模型")


def project_path(project, filename):
    for item in (project, filename):
        require(
            isinstance(item, str)
            and item.strip()
            and item not in (".", "..")
            and Path(item).name == item
            and not item.endswith((" ", "."))
            and not any(ch in item for ch in '<>:"/\\|?*'),
            "项目名和文件名必须是单层名称",
        )
    dest = (DEFAULT_ROOT / project / filename).resolve()
    require(dest.parent.parent == DEFAULT_ROOT.resolve(), "项目路径越界")
    return dest


class SWError(RuntimeError):
    pass


def require(ok, message):
    if not ok:
        raise SWError(message)


def ref(kind=pc.VT_I4):
    return com.VARIANT(pc.VT_BYREF | kind, 0)


def get(obj, name):
    value = getattr(obj, name)
    return value() if callable(value) and not hasattr(value, "_oleobj_") else value


def features(doc):
    f = get(doc, "FirstFeature")
    while f is not None:
        yield f
        f = get(f, "GetNextFeature")


def connect(pid=None):
    from .runtime import diagnostics
    import time
    diag=diagnostics(pid)
    candidates=[r["pid"] for r in diag["processes"] if r["session"]==diag["session"] and (r["windows"] or r["rot"])]
    require(pid or len(candidates)<2, f"多个实例，请指定 --pid {candidates}")
    target=pid or (candidates[0] if candidates else None)
    for delay in (0,.35,1.0):
        time.sleep(delay)
        try:
            return _attach(target)
        except (SWError,pc.com_error) as exc:
            last=str(exc)
    after=diagnostics(target)
    hint="process exited" if diag["processes"] and not after["processes"] else "not visible in session" if not after["processes"] else "busy" if any(x in last for x in ("80010001","8001010A")) else "ROT unavailable"
    raise SWError(f"{hint}: {after} {last}")

def _attach(pid=None):
    errors = []
    for prog in ("SldWorks.Application", "SldWorks.Application.32"):
        try:
            app = com.GetActiveObject(prog)
            if pid is None or get(app, "GetProcessID") == pid:
                return Session(app)
        except pc.com_error as exc:
            errors.append(f"{prog}: 0x{exc.hresult & 0xFFFFFFFF:08X}")
    rot = pc.GetRunningObjectTable()
    ctx = pc.CreateBindCtx(0)
    for mon in rot:
        try:
            name = mon.GetDisplayName(ctx, None)
            suffix = name.lower().removeprefix("solidworks_pid_")
            if suffix == name.lower() or not suffix.isdigit() or (pid and int(suffix) != pid):
                continue
            app = com.Dispatch(rot.GetObject(mon).QueryInterface(pc.IID_IDispatch))
            if get(app, "GetProcessID") == int(suffix):
                return Session(app)
        except pc.com_error as exc:
            errors.append(f"ROT: 0x{exc.hresult & 0xFFFFFFFF:08X}")
    raise SWError(f"未找到运行实例 PID={pid}。检查桌面会话与沙箱。{errors}")


def describe(doc):
    return dict(
        title=get(doc, "GetTitle"),
        path=get(doc, "GetPathName"),
        type=get(doc, "GetType"),
        dirty=get(doc, "GetSaveFlag"),
    )


def geometry(doc):
    bodies = doc.GetBodies2(0, False) or ()
    result = {"solids": len(bodies)}
    if not bodies:
        return result
    mass = get(doc.Extension, "CreateMassProperty")
    require(mass.UseSystemUnits, "物性单位不是 SI")
    result.update(
        volume_mm3=mass.Volume * 1e9,
        mass_kg=None,
        density=mass.Density,
        material=doc.MaterialIdName,
    )
    if result["material"] and mass.Density > 1.01:
        from .materials import properties

        measured = properties(doc)
        result["mass_kg"] = measured.get("mass_kg")
        result["mass_issues"] = measured["issues"]
    else:
        result["mass_issues"] = ["missing material or abnormal density"]
    bounds = []
    for sign in (-1, 1):
        xyz = []
        for i in range(3):
            direction = [0.0, 0.0, 0.0]
            direction[i] = float(sign)
            vals = []
            for body in bodies:
                ok, *point = body.GetExtremePoint(*direction)
                require(ok, "极值点读取失败")
                vals.append(point[i] * 1000)
            xyz.append((min if sign < 0 else max)(vals))
        bounds.append(xyz)
    result.update(bounds_mm=bounds, size_mm=[b - a for a, b in zip(*bounds)])
    return result


class Session:
    def __init__(self, app):
        self.app = app
        self.pid = get(app, "GetProcessID")
        self.version = get(app, "RevisionNumber")
        from .runtime import Manager
        self.manager=Manager(self)

    def documents(self):
        return [describe(d) for d in get(self.app, "GetDocuments") or ()]

    def inspect(self, detailed=False):
        doc = self.app.ActiveDoc
        result = dict(pid=self.pid, version=self.version, documents=self.documents(), resources=self.manager.sample("inspect",False))
        if doc is None:
            return result
        result.update(
            active=describe(doc),
            units=get(doc, "GetUnits"),
            unit_system=doc.GetUserPreferenceIntegerValue(263),
        )
        if result["active"]["type"] == 1:
            result.update(geometry(doc))
        if doc.ActiveView:
            result.update(
                orientation=doc.ActiveView.Orientation3.ArrayData,
                display_mode=doc.ActiveView.DisplayMode,
            )
        if not detailed:
            return result
        tree, dims, sketches = [], {}, []

        def walk(item, level=0):
            while item is not None:
                require(level < 128 and len(tree) < 50000, "树遍历超限")
                tree.append((level, item.Text))
                walk(get(item, "GetFirstChild"), level + 1)
                item = get(item, "GetNext") if level else None

        walk(doc.FeatureManager.GetFeatureTreeRootItem2(1))
        for f in features(doc):
            if get(f, "GetTypeName2") in ("ProfileFeature", "3DProfileFeature"):
                sketches.append(f.Name)
            dd = get(f, "GetFirstDisplayDimension")
            while dd is not None:
                dim = dd.GetDimension2(0)
                if dim is not None:
                    dims[dim.FullName] = (dim.SystemValue, dd.Type2)
                dd = f.GetNextDisplayDimension(dd)
        result.update(tree=tree, sketches=sketches, dimensions_si=dims)
        return result

    def new_part(self, path=None, *, project=None, filename="Part.SLDPRT"):
        from .model import Part

        path = Path(path).resolve() if path is not None else project_path(project, filename)
        require(path.suffix.lower() == ".sldprt" and not path.exists(), "文件已存在或扩展名不符")
        before = self.documents()

        require(
            all(Path(x["title"]).stem.lower() != path.stem.lower() for x in before), "已打开同名文档"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        template = self.app.GetDocumentTemplate(1, "", 0, 0.0, 0.0)
        require(template, "缺少默认零件模板")
        doc = self.app.NewDocument(template, 0, 0.0, 0.0)
        require(
            doc is not None
            and doc.GetType == 1
            and not doc.GetPathName
            and all(x["title"] != doc.GetTitle for x in before),
            "未取得独立新件",
        )
        self.manager.refresh(doc)
        return Part(self, doc, path)


class Owned:
    def __init__(self, session, doc, path):
        self.session, self.doc, self.path = session, doc, path
        self.title, self.saved = doc.GetTitle, False
        self.names, self.events = [], []
        self.guard()

    def guard(self):
        active = self.session.app.ActiveDoc
        require(
            active is not None
            and active._oleobj_ == self.doc._oleobj_
            and active.GetTitle == self.title == self.doc.GetTitle
            and active.GetPathName == self.doc.GetPathName
            and (Path(active.GetPathName) == self.path if self.saved else not active.GetPathName),
            "活动文档已切换或路径变化，停止写入",
        )
        return self.doc

    def save(self):
        import time
        started=time.perf_counter()
        d = self.guard()
        e, w = ref(), ref()
        if self.saved:
            if self.path in self.session.manager.saved:
                from .master import digest
                require(digest(self.path)==self.session.manager.saved[self.path],"外部文件变化，停止保存")
            ok = d.Save3(1, e, w)
        else:
            require(not self.path.exists(), "拒绝覆盖已有文件")
            ok = d.Extension.SaveAs(str(self.path), 0, 1, NULL, e, w)
        self.events.append(["save", bool(ok), e.value, w.value])
        require(
            ok
            and not e.value
            and self.path.is_file()
            and Path(d.GetPathName) == self.path
            and not d.GetSaveFlag,
            f"保存失败 {self.events[-1]}",
        )
        self.title, self.saved = d.GetTitle, True
        self.session.manager.record(self.path)
        self.session.manager.write(dict(save=self.path.name,seconds=time.perf_counter()-started))

    def reopen(self):
        import time
        started=time.perf_counter()
        d = self.guard()
        require(self.saved and not d.GetSaveFlag and self.path.is_file(), "必须先保存当前零件")
        app = self.session.app
        if d.GetType==2:
            for c in d.GetComponents(False) or ():
                model=get(c,"GetModelDoc2")
                require(model and not model.GetSaveFlag,"unsaved or unresolved reference "+c.Name2)
            model=c=None
        if hasattr(self,"components"):
            self.components={}
            self.face_cache={}
        self.doc=None
        del d
        app.CloseDoc(self.title)
        require(not any(Path(r["path"]) == self.path for r in self.session.documents()), "关闭失败")
        e, w = ref(), ref()
        opened = app.OpenDoc6(
            str(self.path), 2 if self.path.suffix.lower() == ".sldasm" else 1, 1, "", e, w
        )
        self.events.append(["open", bool(opened), e.value, w.value])
        require(
            opened is not None and not e.value and Path(opened.GetPathName) == self.path,
            f"重开失败 {self.events[-1]}",
        )
        self.doc, self.title = opened, opened.GetTitle
        self.session.manager.write(dict(reopen=self.path.name,seconds=time.perf_counter()-started))
        self.guard()

    def capture(self, filename, view=None):
        d = self.guard()
        path = Path(filename).resolve()
        require(path.suffix.lower() == ".png" and not path.exists(), "请使用新 PNG 文件名")
        path.parent.mkdir(exist_ok=True, parents=True)
        if view is not None:
            d.ClearSelection2(True)
            d.ShowNamedView2("", view)
            get(d, "ViewZoomtofit2")
            get(d, "GraphicsRedraw2")
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            bmp = Path(tmp) / "view.bmp"
            require(d.SaveBMP(str(bmp), 0, 0), "原生视口导出失败")
            with Image.open(bmp) as im:
                lo, hi = im.convert("L").getextrema()
                require(lo != hi, "视图为纯色")
                with path.open("xb") as out:
                    im.save(out, "PNG")
            with Image.open(path) as im:
                im.verify()
                return im.size

    def references(self, objects):
        ext = self.guard().Extension
        return {k: bytes(ext.GetPersistReference3(v)).hex() for k, v in objects.items()}

    def resolve(self, ids, expected=None):
        ext = self.guard().Extension
        result = {}
        for k, h in ids.items():
            e = ref()
            a = com.VARIANT(pc.VT_ARRAY | pc.VT_UI1, bytes.fromhex(h))
            obj = ext.GetObjectByPersistReference3(a, e)
            require(obj is not None and not e.value, f"引用失效 {k}: {e.value}")
            if expected is not None:
                require(self.session.app.IsSame(obj, expected[k]) == 1, f"引用错配 {k}")
            result[k] = obj
        return result

    def audit(self, solids=1):
        d = self.guard()
        require(d.ForceRebuild3(False), "强制重建失败")
        result = geometry(d)
        require(result["solids"] == solids, f"实体数不符 {result['solids']}")
        from .domains import check_solid

        result["body_checks"] = [check_solid(b) for b in d.GetBodies2(0, False) or ()]
        errors, sketches = {}, {}
        for name in self.names:
            f = d.FeatureByName(name)
            require(f is not None, "缺失特征 " + name)
            w = ref(pc.VT_BOOL)
            errors[name] = [f.GetErrorCode2(w), w.value]
            require(errors[name] == [0, False], f"{name} {errors[name]}")
            if f.GetTypeName2 in ("ProfileFeature", "3DProfileFeature"):
                sketches[name] = f.GetSpecificFeature2.GetConstrainedStatus
                require(
                    sketches[name] == 3 or (name in getattr(self, "flex", ()) and sketches[name] == 2),
                    "草图未完全定义 " + name,
                )
        if hasattr(self, "mode"):
            from .sketch_audit import audit

            report = audit(
                d, self.mode, {self.path.stem: self.proofs, Path(d.GetTitle).stem: self.proofs}
            )
            result["sketch_audit"] = report
            require(
                report["passed"],
                str([(r["name"], r["state"]) for r in report["rows"] if not r["accepted"]]),
            )
        return dict(result, features=errors, sketches=sketches)

    def set_mm(self, values):
        d = self.guard()
        params = []
        for key, mm in values.items():
            require(math.isfinite(mm) and mm > 0, "尺寸必须为正")
            param = d.Parameter(key)
            require(param is not None, "找不到尺寸 " + key)
            params.append((param, param.SystemValue, mm / 1000))
        changed = []
        try:
            for param, old, v in params:
                require(param.SetSystemValue3(v, 1, None) == 0, "尺寸写入失败")
                changed.append((param, old))
            result = self.audit()
            for key, mm in values.items():
                require(abs(d.Parameter(key).SystemValue * 1000 - mm) < 1e-5, "回读不符 " + key)
            return result
        except Exception:
            self.guard()
            for param, old in reversed(changed):
                require(param.SetSystemValue3(old, 1, None) == 0, "尺寸恢复失败")
            self.audit()
            self.events.append(["restored", list(values)])
            raise
