import xml.etree.ElementTree as ET
from pathlib import Path

from .core import get, require


def databases(app, search=""):
    rows = {}
    for path in get(app, "GetMaterialDatabases") or ():
        if Path(path).is_file():
            root = ET.parse(path)
            rows[path] = [
                n.get("name")
                for n in root.iter()
                if n.tag.split("}")[-1] == "material"
                and search.casefold() in n.get("name", "").casefold()
            ]
    return rows


def assign(part, name, db="solidworks materials.sldmat"):
    d = part.guard()
    d.SetMaterialPropertyName2("", db, name)
    require(d.ForceRebuild3(False), "material rebuild")
    require(
        d.MaterialIdName and name.casefold() in d.MaterialIdName.casefold(),
        f"material {name} readback {d.MaterialIdName}",
    )


def properties(d):
    m = get(d.Extension, "CreateMassProperty2")
    m.UseSystemUnits = True
    get(m, "Recalculate")
    info = dict(
        reference="model origin and axes, SI; inertia tensor at center of mass",
        volume_m3=m.Volume,
        area_m2=m.SurfaceArea,
    )
    issues = []
    try:
        opts = get(m, "GetOverrideOptions")
        flags = [
            name
            for name in ["OverrideMass", "OverrideCenterOfMass", "OverrideMomentsOfInertia"]
            if getattr(opts, name)
        ]
        if flags:
            issues += flags
    except Exception:
        issues.append("override unknown")
    if d.GetType == 1:
        info["material"] = d.MaterialIdName
        if not d.MaterialIdName:
            issues.append("material missing")
        if not 1.01 < m.Density < 30000:
            issues.append("suspect density")
    else:
        comps = []
        for c in d.GetComponents(False):
            if get(c, "IsSuppressed"):
                continue
            sub = get(c, "GetModelDoc2")
            if sub is None:
                issues.append("unresolved " + c.Name2)
                continue
            if sub.GetType == 1:
                rec = properties(sub)
                if rec["issues"]:
                    issues.append(c.Name2)
                comps.append([c.Name2, rec.get("mass_kg")])
        info["instances"] = comps
        if not issues and abs(sum(x[1] for x in comps) - m.Mass) > max(1e-8, m.Mass * 0.0001):
            issues.append("component mass discrepancy")
    info.update(issues=issues, density_kg_m3=m.Density)
    if not issues:
        info.update(mass_kg=m.Mass, center_m=m.CenterOfMass, principal_kg_m2=m.PrincipalMomentsOfInertia)
        for k, fn in [
            ("tensor_kg_m2", lambda: m.GetMomentOfInertia(0)),
            ("axes", lambda: [m.PrincipalAxesOfInertia(i) for i in range(3)]),
        ]:
            try:
                info[k] = fn()
            except Exception as exc:
                info[k + "_error"] = str(exc)[:120]
    return info
