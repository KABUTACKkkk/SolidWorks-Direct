"""Solid body operations for SW2024. Selection is local to a single operation."""
import math
from pathlib import Path

from .core import com, features, get, pc, ref, require
from .geometry import BASIS, dot, mm, unit, xyz

NATIVE_OPS = {
    "body": "body", "bodyMove": "body_move", "bodyMirror": "body_mirror",
    "bodyPattern": "body_pattern", "bodyLinear": "body_linear", "split": "split",
    "scopeCut": "scope_cut", "scopeBoss": "scope_boss", "bodyCheck": "body_check",
    "separateRevolve": "separate_revolve", "separateLoft": "separate_loft",
    "separateSweep": "separate_sweep", "sketchNormal": "sketch_normal",
    "folder": "folder", "properties": "custom_properties", "weldment": "weldment",
    "sheetBase": "sheet_base", "sectionMember": "section_member",
    "cutList": "cut_list", "nameDimension": "name_dimension",
}


def dispatch_array(items):
    return com.VARIANT(pc.VT_ARRAY | pc.VT_DISPATCH, list(items))


def find_body(doc, key):
    """Never use the enumeration rank as a durable identity."""
    require(isinstance(key, str) and key, "missing solid body name")
    hits = [b for b in doc.GetBodies2(0, False) or () if b.Name == key]
    if not hits:
        f = doc.FeatureByName(key)
        if f:
            by_name = {}
            for face in get(f, "GetFaces") or ():
                b = get(face, "GetBody")
                by_name[b.Name] = b
            hits = list(by_name.values())
    require(len(hits) == 1, f"{key}: expected one body, found {len(hits)}")
    return hits[0]


def selection(doc, keys, mark):
    require(isinstance(keys, (list, tuple)) and keys and len(set(keys)) == len(keys),
            "expected distinct body names")
    bodies = [find_body(doc, k) for k in keys]
    require(len({b.Name for b in bodies}) == len(keys), "same body selected twice")
    sd = get(doc.SelectionManager, "CreateSelectData")
    sd.Mark = mark
    for b in bodies:
        require(b.Select2(True, sd), f"body selection {b.Name} mark {mark}")
    return bodies


def validate_style(options):
    require(set(options) <= {"rgb", "transparency", "material", "database"}, "unknown body options")
    rgb = options.get("rgb", (0.8, 0.8, 0.8))
    require(len(rgb) == 3 and all(0 <= v <= 1 for v in [*rgb, options.get("transparency", 0)]),
            "RGB and transparency must be 0..1")
    require("database" not in options or options.get("material"), "missing material")


def material_name(b):
    db = com.VARIANT(pc.VT_BYREF | pc.VT_BSTR, "")
    name = b.GetMaterialPropertyName("", db)
    return name if name and db.value else ""


def verify_style(b, options):
    if "material" in options:
        require(material_name(b) == options["material"], f"{b.Name}: material readback failed")
    if "rgb" in options or "transparency" in options:
        a = get(b, "MaterialPropertyValues2")
        require(a and len(a) == 9, f"{b.Name} no body appearance")
        if "rgb" in options:
            require(math.dist(a[:3], options["rgb"]) < 1e-5, f"{b.Name} RGB mismatch: {a[:3]}")
        if "transparency" in options:
            require(abs(a[7] - options["transparency"]) < 1e-5, f"{b.Name} transparency: {a[7]}")


def projection(body, axis):
    u = unit(xyz(axis))
    result = []
    for sign in (-1, 1):
        ok, *pt = body.GetExtremePoint(*(v * sign for v in u))
        require(ok, f"{body.Name}: failed support point")
        result.append(dot(pt, u) * 1000)
    return result


def inspect_body(doc, b, expected):
    require(set(expected) <= {"bounds", "projections", "on_surface", "volume", "tol", "mass_kg",
                              "mass_tol_kg", "volume_tol", "material", "rgb", "transparency"},
            "unknown body check")
    tol = expected.get("tol", 0.001)
    require(math.isfinite(tol) and tol > 0, "invalid tolerance")
    row = {"body": b.Name}
    if "bounds" in expected:
        actual = list(zip(*(projection(b, axis) for axis in BASIS)))
        require(len(expected["bounds"]) == 2 and all(
            abs(x - y) <= tol for p, q in zip(actual, expected["bounds"])
            for x, y in zip(p, q, strict=True)), f"{b.Name} bounds {actual}")
        row["bounds_mm"] = actual
    for axis, low, high in expected.get("projections", []):
        a = projection(b, axis)
        require(max(abs(a[0] - low), abs(a[1] - high)) <= tol, f"{b.Name} projection {axis} {a}")
        row.setdefault("projections", []).append([axis, *a])
    for point in expected.get("on_surface", []):
        p = mm(point)
        distance = min(math.dist(p, f.GetClosestPointOn(*p)[:3]) * 1000 for f in get(b, "GetFaces"))
        require(distance <= tol, f"{b.Name} point {point} is {distance} mm off surface")
        row.setdefault("deviation_mm", []).append(distance)
    verify_style(b, expected)
    if "volume" in expected:
        volume = b.GetMassProperties(1.0)[3] * 1e9
        require(abs(volume - expected["volume"]) <= expected.get("volume_tol", 0.001),
                f"{b.Name}: {volume} mm3")
        row["volume_mm3"] = volume
    if "mass_kg" in expected:
        row.update(body_mass(doc, b))
        require("mass_kg" in row and abs(row["mass_kg"] - expected["mass_kg"]) <=
                expected.get("mass_tol_kg", 1e-6), f"mass check failed {row}")
    return row


def body_mass(doc, b):
    spec = material_name(b) or doc.MaterialIdName
    if not spec:
        return {"name": b.Name, "issue": "missing material"}
    m = get(doc.Extension, "CreateMassProperty2")
    m.UseSystemUnits = True
    m.SelectedItems = dispatch_array([b])
    get(m, "Recalculate")
    selected = get(m, "SelectedItems") or ()
    opt = get(m, "GetOverrideOptions")
    if (len(selected) != 1 or selected[0].Name != b.Name or opt.OverrideMass
            or not 1.01 < m.Density < 30000 or m.Mass <= 0
            or abs(m.Volume - b.GetMassProperties(1.0)[3]) > max(1e-12, m.Volume * 1e-6)):
        return {"name": b.Name, "issue": "unverified mass scope/density/override"}
    return dict(name=b.Name, material=spec, density_kg_m3=m.Density, mass_kg=m.Mass,
                volume_mm3=m.Volume * 1e9)


def verify_body_record(doc, record):
    spec = record.get("body_spec", {})
    for name, options in spec.get("styles", {}).items():
        b = find_body(doc, name)
        require(b.Name == name, "missing named body " + name)
        verify_style(b, options)
    return [inspect_body(doc, find_body(doc, key), expected)
            for key, expected in spec.get("checks", [])]


class BodyOperations:
    def audit(self, solids=None):
        # set_mm and its rollback call audit() without a count. Carry the validated target.
        if solids is None:
            solids = getattr(self, "expected_solids", 1)
        require(type(solids) is int and solids > 0, "expected a positive solid count")
        result = super().audit(solids)
        self.expected_solids = solids
        doc = self.guard()
        if self.body_styles or self.final_checks:
            result["body_spec"] = dict(styles=self.body_styles.copy(), checks=list(self.final_checks))
            result["body_checks_final"] = verify_body_record(doc, result)
        if solids > 1:
            rows = []
            for b in doc.GetBodies2(0, False):
                volume = b.GetMassProperties(1.0)[3] * 1e9
                require(volume > 0, "non-positive body volume " + b.Name)
                try:
                    row = body_mass(doc, b) if (doc.MaterialIdName or
                        self.body_styles.get(b.Name, {}).get("material")) else dict(
                            name=b.Name, issue="no confirmed body or part material")
                except Exception as exc:
                    row = dict(name=b.Name, issue=str(exc)[:140])
                row["volume_mm3"] = volume
                rows.append(row)
            result["bodies"] = rows
            actual = sum(r["volume_mm3"] for r in rows)
            require(abs(actual - result["volume_mm3"]) <= max(actual * 1e-6, 0.001),
                    f"body volume sum {actual} vs part {result['volume_mm3']}")
            if any("issue" in r for r in rows):
                result["mass_kg"] = None
                result.setdefault("mass_issues", []).append("body masses not fully verified")
            else:
                total = sum(r["mass_kg"] for r in rows)
                mass = get(doc.Extension, "CreateMassProperty")
                require(mass.UseSystemUnits and abs(total - mass.Mass) <= max(total * 1e-5, 1e-8),
                        f"body mass sum {total} vs part {mass.Mass}")
                result["body_mass_sum_kg"] = total
        return result

    def body(self, name, source, options=None):
        options = options or {}
        validate_style(options)
        doc = self.guard()
        b = find_body(doc, source)
        if b.Name != name:
            self.body_styles.pop(b.Name, None)
            require(not any(x.Name.casefold() == name.casefold() for x in doc.GetBodies2(0, False)),
                    "duplicate solid name " + name)
            b.Name = name
        require(b.Name == name, "body rename failed " + name)
        if "material" in options:
            db = options.get("database", "solidworks materials.sldmat")
            code = b.SetMaterialProperty("", db, options["material"])
            require(code == 1, f"body material failed: {code}")
        if "rgb" in options or "transparency" in options:
            from .sketch import doubles
            a = list(get(b, "MaterialPropertyValues2") or ())
            if len(a) != 9 or min(a[:3]) < 0:
                a = [0.8, 0.8, 0.8, 0.3, 0.8, 0.2, 0.3, 0.0, 0.0]
            a[:3] = options.get("rgb", a[:3])
            a[7] = options.get("transparency", a[7])
            b.MaterialPropertyValues2 = doubles(a)
        verify_style(b, options)
        self.body_styles[name] = options
        self.events.append(["body", name, options])
        return name

    def body_check(self, name, body, expected, final=True):
        doc = self.guard()
        require(expected, "empty body check")
        row = inspect_body(doc, find_body(doc, body), expected)
        self.events.append(["bodyCheck", name, row])
        if final:
            self.final_checks.append((body, expected))
        return name

    def sketch_normal(self, name, sketch, axis, tolerance_deg=0.001):
        f = self.guard().FeatureByName(sketch)
        require(f and f.GetTypeName2 == "ProfileFeature", "expected planar sketch")
        tr = f.GetSpecificFeature2.ModelToSketchTransform.ArrayData
        n = unit(tr[2:9:3])
        angle = math.degrees(math.acos(max(-1, min(1, dot(n, unit(xyz(axis)))))))
        require(0 <= tolerance_deg < 90 and angle <= tolerance_deg, f"{sketch} normal {n}, angle {angle}")
        self.events.append(["sketchNormal", name, n, angle])
        return name

    def separate_revolve(self, name, profile, axis, deg=360, reverse=False):
        return self.revolve(name, profile, axis, deg, reverse, merge=False)

    def separate_sweep(self, name, profile, path, guides=()):
        return self.sweep(name, profile, path, guides, merge=False)

    def separate_loft(self, name, profiles, guides=()):
        return self.loft(name, profiles, guides=guides, merge=False)

    def scope_cut(self, name, profile, bodies, depth=None, reverse=False):
        require(bodies, "empty feature scope")
        return self.extrude(name, profile, depth, cut=True, scope=bodies, reverse=reverse)

    def scope_boss(self, name, profile, bodies, depth, reverse=False):
        require(bodies, "empty feature scope")
        return self.extrude(name, profile, depth, scope=bodies, reverse=reverse)

    def body_move(self, name, keys, translation, copies=0, angles=(0,0,0), center=(0,0,0)):
        require(type(copies) is int and copies >= 0, "copy count")
        shift, rot = mm(translation), tuple(map(math.radians, xyz(angles)))
        require(any(shift) != any(rot), "split translation and rotation into separate operations")
        d = self._start(name)
        selection(d, keys, 1)
        f = d.FeatureManager.InsertMoveCopyBody2(*shift, 0.0, *mm(center), *rot, copies > 0, copies)
        return self._record(f, name)

    def body_mirror(self, name, keys, plane, merge=False):
        d = self._start(name)
        self._pick(self.base(plane), False, 2)
        selection(d, keys, 256)
        return self._record(d.FeatureManager.InsertMirrorFeature2(True, False, merge, False, 0), name)

    def body_pattern(self, name, keys, axis, count, degrees=360, flip=False):
        require(type(count) is int and count >= 2 and 0 < degrees <= 360, "pattern parameters")
        d = self._start(name)
        self._pick(axis, False, 1)
        selection(d, keys, 256)
        f = d.FeatureManager.FeatureCircularPattern4(count, math.radians(degrees), flip, "", False, True, False)
        return self._record(f, name)

    def body_linear(self, name, keys, axis, count, pitch, flip=False):
        require(type(count) is int and count >= 2 and pitch > 0, "linear pattern parameters")
        d = self._start(name)
        self._pick(axis, False, 1)
        selection(d, keys, 256)
        f = d.FeatureManager.FeatureLinearPattern2(count, pitch / 1000, 1, 0.0, flip, False, "", "", False)
        return self._record(f, name)

    def split(self, name, plane, expected):
        d = self._start(name)
        before = len(d.GetBodies2(0, False) or ())
        require(type(expected) is int and expected > before, "expected count after split")
        self._pick(self.base(plane))
        fm = d.FeatureManager
        candidates = get(fm, "PreSplitBody2") or ()
        n = len(candidates)
        require(n >= 2, "split preview failed")
        f = fm.PostSplitBody2(dispatch_array(candidates), False,
                              dispatch_array([None] * n), com.VARIANT(pc.VT_ARRAY | pc.VT_BSTR, [""] * n), "")
        require(len(d.GetBodies2(0, False) or ()) == expected, "split count")
        return self._record(f, name)

    def name_dimension(self, name, parameter):
        d = self.guard()
        p = d.Parameter(parameter)
        require(p and p.DrivenState == 2 and "@" not in name, "expected a driving dimension")
        p.Name = name
        require(p.Name == name, "dimension name " + name)
        self.events.append(["nameDimension", name, p.FullName])
        return name

    def folder(self, name, members):
        require(members and len(set(members)) == len(members), "feature folder members")
        d = self._start(name)
        for key in members:
            self._pick(key, True)
        return self._record(d.FeatureManager.InsertFeatureTreeFolder2(2), name)

    def custom_properties(self, name, fields):
        d = self.guard()
        require(fields and all(isinstance(k, str) and k and isinstance(v, str) and v.strip()
                               for k, v in fields.items()), "non-empty text fields required")
        from .parameters import indexed
        mgr = com.Dispatch(indexed(d.Extension, "CustomPropertyManager", ""))
        for key, value in fields.items():
            require(mgr.Add3(key, 30, value, 0) == 0, "cannot add new property " + key)
            require(key in get(mgr, "GetNames"), "property missing " + key)
        self.events.append(["properties", name, fields])
        return name

    def weldment(self, name):
        return self._record(get(self._start(name).FeatureManager, "InsertWeldmentFeature"), name)

    def cut_list(self, name):
        doc = self.guard()
        folder = next((f for f in features(doc) if f.GetTypeName2 == "SolidBodyFolder"), None)
        require(folder, "missing solid body folder")
        obj = get(folder, "GetSpecificFeature2")
        require(get(obj, "GetAutomaticCutList") or obj.SetAutomaticCutList(True), "automatic cut list")
        require(get(obj, "UpdateCutList"), "cut list update failed")
        child = get(folder, "GetFirstSubFeature")
        rows = {}
        while child:
            if child.GetTypeName2 == "CutListFolder":
                rows[child.Name] = [b.Name for b in get(get(child, "GetSpecificFeature2"), "GetBodies") or ()]
            child = get(child, "GetNextSubFeature")
        require(any(rows.values()), "empty cut list")
        self.events.append(["cutList", name, rows])
        return name

    def section_member(self, name, sketch, profile_path, end_condition=0, angle=0, merge=False):
        path = Path(profile_path)
        require(path.is_absolute() and path.is_file() and path.suffix.lower() == ".sldlfp", "profile path")
        d = self._start(name)
        self._pick(sketch)
        f = d.FeatureManager.InsertStructuralWeldment2(str(path), end_condition, math.radians(angle), merge)
        return self._record(f, name)

    def sheet_base(self, name, profile, thickness, radius, length, k_factor, flip=False):
        require(thickness > 0 and radius > 0 and length > 0 and 0 < k_factor < 1, "sheet parameters")
        d = self._start(name)
        self._pick(profile)
        fm = d.FeatureManager
        bend = get(fm, "CreateCustomBendAllowance")
        bend.Type = 2
        bend.KFactor = k_factor
        f = fm.InsertSheetMetalBaseFlange2(thickness/1000, flip, radius/1000, length/1000,
                                           0.0, False, 0, 0, 1, bend, True, 0, 0.0, 0.0, 0.5,
                                           True, False, True, True)
        return self._record(f, name)


def save_body(part, key, path):
    """Explicit SDK action after source save. SW can activate the new derived part."""
    d = part.guard()
    target = Path(path)
    require(part.saved and not get(d, "GetSaveFlag") and target.is_absolute() and
            target.suffix.lower() == ".sldprt" and not target.exists(), "saved source and new file required")
    require(all(Path(x["title"]).stem.casefold() != target.stem.casefold()
                for x in part.session.documents()), "same document already open")
    target.parent.mkdir(parents=True, exist_ok=True)
    d.ClearSelection2(True)
    selection(d, [key], 0)
    err, warn = ref(), ref()
    ok = d.SaveToFile3(str(target), 1, 0, False, "", err, warn)
    require(ok and not err.value and not warn.value and target.is_file() and target.stat().st_size > 0,
            f"save body failed {err.value} / {warn.value}")
    return str(target)


def export_flat(part, path, bend_lines=True):
    """Explicit flat pattern export for a single native sheet metal body."""
    d = part.guard()
    target = Path(path)
    require(part.saved and not get(d, "GetSaveFlag") and target.is_absolute()
            and target.suffix.lower() in (".dwg", ".dxf") and not target.exists(),
            "save first and choose a new DXF or DWG")
    bodies = d.GetBodies2(0, False) or ()
    require(len(bodies) == 1 and get(bodies[0], "IsSheetMetal"),
            "one sheet metal solid required")
    target.parent.mkdir(exist_ok=True, parents=True)
    d.ClearSelection2(True)
    ok = d.ExportToDWG2(str(target), d.GetPathName, 1, True, None, False, False,
                        5 if bend_lines else 1, None)
    require(ok and target.is_file() and target.stat().st_size > 100, "flat export failed")
    part.guard()
    return dict(file=str(target), bytes=target.stat().st_size, bend_lines=bend_lines)


def validate_native(op, args):
    """Statically reject unsafe intent, defer topology-dependent checks to SW."""
    if op == "body":
        require(isinstance(args[0], str) and args[0], "source body required")
        if len(args) > 1 and args[1] is not None:
            require(isinstance(args[1], dict), "body style object expected")
            validate_style(args[1])
    elif op in ("scopeCut", "scopeBoss", "bodyMove", "bodyMirror", "bodyLinear", "bodyPattern"):
        keys = args[1 if op in ("scopeCut", "scopeBoss") else 0]
        require(isinstance(keys, list) and keys and all(isinstance(k,str) and k for k in keys)
                and len(set(keys)) == len(keys), "non-empty unique body list required")
    elif op == "sketch" and len(args) >= 3 and args[2]:
        from .constraints import validate_relations
        from .sketch import primitives
        validate_relations(list(primitives(args[1])), args[2])
    elif op == "bodyCheck":
        require(isinstance(args[1], dict) and args[1], "expected body acceptance object")
    elif op == "separateLoft":
        require(isinstance(args[0], list) and len(args[0]) >= 2, "two or more profiles")
