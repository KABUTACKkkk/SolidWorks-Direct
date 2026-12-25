"""Non-overwriting neutral exports and model views."""

import math
from pathlib import Path

from .core import NULL, features, get, ref, require


def export(owner, path, ap=214, face=None):
    d = owner.guard()
    app = owner.session.app
    path = Path(path).resolve()
    ext = path.suffix.lower()
    require(
        not path.exists() and ext in (".x_t", ".step", ".stp", ".stl", ".igs", ".iges", ".dxf"),
        "unsupported format or existing export",
    )
    path.parent.mkdir(exist_ok=True, parents=True)
    step = ext in (".step", ".stp")
    e, w = ref(), ref()
    d.ClearSelection2(True)
    old = app.GetUserPreferenceIntegerValue(75) if step else None
    try:
        if ext == ".dxf":
            from .features import faces

            require(d.GetType == 1 and face and d.GetPathName, "DXF needs a saved part and planar face")
            group = faces(d, face)
            require(
                len(group) == 1
                and get(get(group[0], "GetSurface"), "IsPlane")
                and group[0].Select4(False, NULL),
                "select one flat face",
            )
            ok = d.ExportToDWG2(str(path), d.GetPathName, 2, True, None, False, False, 0, None)
        elif step and ap == 242:
            status = d.Extension.PublishSTEP242File(str(path))
            require(status == 0, f"MBD STEP242 status {status}")
            ok = True
        else:
            if step:
                require(ap == 214, "AP214/242")
                app.SetUserPreferenceIntegerValue(75, 214)
                require(app.GetUserPreferenceIntegerValue(75) == 214, "AP214 option")
            ok = d.Extension.SaveAs(str(path), 0, 3, NULL, e, w)
        require(
            ok and not e.value and path.is_file() and path.stat().st_size > 100,
            f"export {path.name} {e.value}/{w.value}",
        )
        owner.guard()
        return dict(file=path.name, bytes=path.stat().st_size, warnings=w.value)
    finally:
        d.ClearSelection2(True)
        if step and ap == 214:
            app.SetUserPreferenceIntegerValue(75, old)
            require(app.GetUserPreferenceIntegerValue(75) == old, "STEP option restore")


def view(owner, path, standard=7, rotate=(), hide=(), section=None):
    d = owner.guard()
    d.ClearSelection2(True)
    d.ShowNamedView2("", standard)
    hidden = []
    manager = d.ModelViewManager
    enabled = False
    try:
        for k in hide:
            c = owner.component(k)
            hidden.append((c, c.Visible))
            c.Visible = 0
        if section is not None:
            pl = [f for f in features(d) if f.GetTypeName2 == "RefPlane"][section]
            data = get(manager, "CreateSectionViewData")
            data.FirstPlane = pl.GetSpecificFeature2
            data.FirstOffset = 0.0
            data.ShowSectionCap = True
            enabled = manager.CreateSectionView(data)
            require(enabled, "axial section failed")
        for x, y in rotate:
            d.ActiveView.RotateAboutCenter(math.radians(x), math.radians(y))
        get(d, "ViewZoomtofit2")
        get(d, "GraphicsRedraw2")
        return owner.capture(path)
    finally:
        if enabled:
            get(manager, "RemoveSectionView")
        for c, state in hidden:
            c.Visible = state
        get(d, "GraphicsRedraw2")


def export_list(owner, items):
    results = []
    for item in items:
        options = {"ext": item} if isinstance(item, str) else dict(item)
        ext = options.pop("ext")
        require(ext.lower() in ("x_t", "step", "stp", "stl", "igs", "iges", "dxf"), "export suffix")
        results.append(export(owner, owner.path.with_suffix("." + ext), **options))
    return results
