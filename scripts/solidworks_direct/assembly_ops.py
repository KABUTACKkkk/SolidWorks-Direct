"""Assembly policies and native feature data for SW 2024."""
import math
from pathlib import Path

from .core import com, get, pc, ref, require
from .frames import Transform, coaxial, directed, identity
from .geometry import BASIS, matrix
from .motion import distance, dofs

MATES = dict(coincident=0, concentric=1, perpendicular=2, parallel=3, tangent=4, distance=5,
             limitDistance=5, angle=6, limitAngle=6, symmetric=8, gear=10, width=11,
             lock=16, screw=17)
PATTERNS = dict(linear=108, circular=109, mirror=116, feature=28, hole=28)


def mate_rows(job):
    """Compile explicit face pairs into real mechanical mates. Never assume a rigid lock."""
    rows = list(job.get("mates", []))
    for joint in job.get("joints", []):
        purpose, a, b = joint["type"], joint["a"], joint["b"]
        require(purpose in ("shaft", "bolt", "flange", "motor", "support"), "unknown joint")

        def pair(op, field, opt=None):
            fa, fb = joint[field]
            row = [op, a, fa, b, fb]
            rows.append(row if opt is None else row + [opt])

        if purpose == "support":
            require(len(joint["planes"]) == 3, "support requires three orthogonal face pairs")
            for left, right, *offset in joint["planes"]:
                require(len(offset) <= 1, "support offset")
                if offset:
                    rows.append(["distance", a, left, b, right, dict(value=offset[0])])
                else:
                    rows.append(["coincident", a, left, b, right])
        else:
            orient = purpose in ("flange", "motor") or "orientation" in joint
            lock = joint.get("lock_rotation", purpose == "bolt" and not orient)
            require(not (lock and orient), "redundant orientation")
            pair("concentric", "axis", lock)
            pair("coincident", "end")
            if orient:
                pair("parallel", "orientation")
    return rows


def objects(*items):
    return com.VARIANT(pc.VT_ARRAY | pc.VT_DISPATCH, items)


def options(kind, value=False):
    require(kind in MATES, f"unknown mate {kind}")
    opt = value if isinstance(value, dict) else dict(lock=value)
    v = opt.get("value", 0)
    lo, hi = opt.get("min", v), opt.get("max", v)
    require(all(map(math.isfinite, (v, lo, hi))) and lo <= v <= hi, "invalid mate limits")
    if kind in ("limitAngle", "limitDistance"):
        require("min" in opt and "max" in opt and lo < hi, "limits required")
    if kind == "gear":
        ratio = opt["ratio"]
        require(len(ratio) == 2 and all(math.isfinite(x) and x > 0 for x in ratio), "gear ratio")
    if kind == "screw":
        require(math.isfinite(opt["pitch"]) and opt["pitch"] > 0, "screw pitch")
    if kind == "symmetric":
        require(len(opt["plane"]) == 2, "symmetry plane")
    if kind == "width":
        require("width2" in opt and "tab2" in opt, "width needs two opposing pairs")
    if kind == "lock" and "reason" in opt:
        require(isinstance(opt["reason"], str) and opt["reason"].strip(), "empty lock reason")
    require(not opt.get("lock") or kind == "concentric", "rotation lock requires concentric mate")
    return opt


def mechanical(asm, kind, a, fa, b, fb, opt):
    doc = asm.guard()
    data = doc.CreateMateData(MATES[kind])
    require(data is not None, "unsupported mate " + kind)
    left, right = asm.face(a, fa), asm.face(b, fb)
    if kind == "width":
        data.WidthSelection = objects(left, asm.face(a, opt["width2"]))
        data.TabSelection = objects(right, asm.face(b, opt["tab2"]))
        data.ConstraintType = 0
    else:
        data.EntitiesToMate = objects(left, right)
        if kind == "symmetric":
            data.SymmetryPlane = asm.face(*opt["plane"])
        if kind in ("symmetric", "screw") and "align" in opt:
            data.MateAlignment = opt["align"]
        if kind in ("gear", "screw"):
            data.Reverse = bool(opt.get("reverse"))
        if kind == "gear":
            data.GearRatioNumerator, data.GearRatioDenominator = opt["ratio"]
        if kind == "screw":
            data.RevolutionType = 1
            data.RevolutionVal = opt["pitch"] / 1000
    feature = doc.CreateMate(data)
    require(feature is not None, "failed native mate " + kind)
    return 1


def pattern_count(p):
    t = p["type"]
    require(t in PATTERNS, f"unknown pattern {t}")
    count = p.get("count", 2 if t == "mirror" else None)
    require(type(count) is int and count >= 2, "count includes seed")
    if t == "mirror":
        require(count == 2 and p.get("orientation", 0) in range(4), "mirror options")
    if t == "linear":
        require(math.isfinite(p["spacing"]) and p["spacing"] > 0, "linear pitch")
    if t == "circular":
        require(0 < p.get("angle", 360) <= 360, "circular angle")
    reference = p[dict(linear="direction", circular="axis", mirror="plane").get(t, "feature")]
    require(len(reference) == 2, "reference needs [instance, face or feature]")
    if "expected" in p:
        require(len(p["expected"]) == count-1, "one pose per generated instance")
        for x, y, z, r in p["expected"]:
            Transform((x, y, z), matrix(r))
    return count


def check_feature(f):
    require(f is not None, "missing assembly feature")
    warning = ref(pc.VT_BOOL)
    err = f.GetErrorCode2(warning)
    require(not err and not warning.value, f"{f.Name} error {err}, warning {warning.value}")


def circular_axis(asm, key, spec):
    # Circular edges and named datum axes are accepted by the local component pattern.
    if isinstance(spec, str):
        feat = asm.component(key).FeatureByName(spec)
        require(feat is not None and get(feat, "GetTypeName2") == "RefAxis", "missing datum axis")
        return get(feat, "GetSpecificFeature2")
    face = asm.face(key, spec)
    surface = get(face, "GetSurface")
    require(get(surface, "IsCylinder"), "circular pattern needs a cylinder or axis")
    for edge in get(face, "GetEdges") or ():
        curve = get(edge, "GetCurve")
        if curve is not None and get(curve, "IsCircle"):
            from .geometry import cross, plus, unit
            a, c = get(surface, "CylinderParams"), get(curve, "CircleParams")
            normal = unit(a[3:6])
            if (math.hypot(*cross(normal, c[3:6])) < 1e-6
                    and math.hypot(*cross(normal, plus(a[:3], c[:3], -1))) < 1e-7):
                return edge
    raise ValueError("no coaxial circular edge, specify a named datum axis")


def create_pattern(asm, p, name):
    count, t = pattern_count(p), p["type"]
    d = asm.guard()
    d.ClearSelection2(True)
    fm = d.FeatureManager
    seed = asm.components[p["seed"]]
    if t in ("linear","circular"):
        sel=get(d.SelectionManager,"CreateSelectData")
        sel.Mark=1
        require(seed.Select4(True,sel,False),"select pattern seed")
        sel.Mark=2
        if t=="circular" and isinstance(p["axis"][1],str):
            require(asm.component(p["axis"][0]).FeatureByName(p["axis"][1]).Select2(True,2),"pattern datum")
        else:
            ent=asm.face(*p["direction"]) if t=="linear" else circular_axis(asm,*p["axis"])
            require(ent.Select4(True,sel),"pattern direction")
    data = fm.CreateDefinition(PATTERNS[t])
    require(data is not None, "pattern definition " + t)
    if t == "mirror":
        data.MirrorPlane = asm.face(*p["plane"])
        data.MirrorType = 2
        data.ComponentsToInstanceAlignToComponentOrigin = objects(seed)
        data.ComponentOrientationsAlignToComponentOrigin = com.VARIANT(
            pc.VT_ARRAY | pc.VT_I4, [p.get("orientation", 0)])
    else:
        if t not in ("linear","circular"):
            data.SeedComponentArray = objects(seed)
        if t == "linear":
            data.D2TotalInstances = 1
            data.D1EndCondition = 0
            data.D1TotalInstances = count
            data.D1Spacing = p["spacing"] / 1000
            data.D1ReverseDirection = bool(p.get("reverse"))
        elif t == "circular":

            data.TotalInstances = count
            data.EqualSpacing = True
            data.Spacing = math.radians(p.get("angle", 360))
            data.ReverseDirection = bool(p.get("reverse"))
        else:
            part, feat = p["feature"]
            driver = asm.component(part).FeatureByName(feat)
            require(driver is not None, "missing driver " + feat)
            data.PatternFeature = driver
            if "seedPosition" in p:
                data.SeedPosition = p["seedPosition"]
    feature = fm.CreateFeature(data)
    check_feature(feature)
    feature.Name = name
    require(feature.Name == name and get(d, "EditRebuild3"), "pattern rebuild " + name)
    d.ClearSelection2(True)
    asm.session.manager.refresh(d)


def pattern_name(index, spec):
    return spec.get("name", "阵列_" + str(index+1))


def pose_record(comp):
    pose = Transform.sw(comp.Transform2.ArrayData)
    return dict(xyz=[round(x, 6) for x in pose.origin],
                rotation=[[round(x, 9) for x in r] for r in pose.rows],
                fixed=get(comp, "IsFixed"), status=get(comp, "GetConstrainedStatus"),
                mirrored=get(comp, "IsMirrored"), configuration=comp.ReferencedConfiguration,
                instance=comp.Name2, path=get(comp, "GetPathName"))


def identify(records):
    keys = set()
    for r in records:
        key = identity(r["path"], r["configuration"], Transform(r["xyz"], r["rotation"]),
                       r["mirrored"], r["instance"])
        require(key not in keys, "duplicate component " + r["instance"])
        keys.add(key)
    return keys


def check_pattern_members(asm, job, parts):
    seeds = {c.Name2 for c in asm.components.values()}
    generated = {c.Name2: c for c in parts if c.Name2 not in seeds}
    rows = {}
    for name, c in generated.items():
        require(not get(c, "IsSuppressed") and get(c, "GetModelDoc2") is not None,
                "missing pattern member " + name)
        row = pose_record(c)
        if not (row["status"] == 3 or row["fixed"]):
            row["dofs"]=dofs(c)
            row["unconfirmed"]=True
            require(row["status"]==2 and get(c,"IsPatternInstance"),"invalid pattern status "+name)
        rows[name] = row
    # Resolve explicit target poses first for repeated use of the same source.
    ordered = sorted(enumerate(job.get("patterns", [])), key=lambda x: "expected" not in x[1])
    for index, p in ordered:
        check_feature(asm.doc.FeatureByName(pattern_name(index, p)))
        seed = asm.components[p["seed"]]
        expected = p.get("expected", [None] * (pattern_count(p)-1))
        for target in expected:
            for name, c in generated.items():
                if Path(rows[name]["path"]) != Path(get(seed, "GetPathName")) or (
                    rows[name]["configuration"] != seed.ReferencedConfiguration):
                    continue
                if p["type"] == "mirror":
                    if not rows[name]["mirrored"]:
                        continue
                elif not get(c, "IsPatternInstance"):
                    continue
                if target is not None:
                    try:
                        Transform.sw(c.Transform2.ArrayData).verify(target[:3], target[3])
                    except ValueError:
                        continue
                del generated[name]
                break
            else:
                raise ValueError(f"missing pattern member {p['seed']} pose {target}")
    require(not generated, f"unexpected instances {list(generated)}")
    return rows


def check_constraint(key, comp, row, job):
    motion = job.get("motion") or {}
    mobile = {name for name in [*job.get("rotating", []),
              *motion.get("followers", []), motion.get("driver", "")] if "/" not in name}
    requested = job.get("allowed_motion", {}).get(key)
    status = row["status"]
    require(status in (2, 3) or (row["fixed"] and status == 1), f"{key}: constraint status {status}")
    if requested or key in mobile:
        require(not row["fixed"] and status == 2, f"{key}: requested motion blocked")
        result = dofs(comp)
        if isinstance(requested, dict):
            require(result["status"] == 0, f"{key}: cannot verify allowed axes")
            axes = {n: data[1] for n, data in result.items() if "Axis" in n and data[0] in (3, 4, 5, 6)}
            require(set(axes) == set(requested), f"{key}: DOF {axes}")
            for n, target in requested.items():
                directed(axes[n], target)
        return result
    require(row["fixed"] or status == 3, f"{key}: unexpected free DOF")
    return {"status": status, "fixed": row["fixed"]}


def geometry_checks(asm, job):
    def frame(entry):
        key, spec = entry
        comp = asm.component(key)
        tr = Transform.sw(comp.GetTotalTransform(False).ArrayData)
        from .features import faces
        found = faces(get(comp, "GetModelDoc2"), spec)
        require(len(found) == 1, "ambiguous check face " + key)
        face = found[0]
        surf = get(face, "GetSurface")
        if get(surf, "IsCylinder"):
            vals = get(surf, "CylinderParams")
            point, n = vals[:3], vals[3:6]
        else:
            require(get(surf, "IsPlane"), "plane or cylinder expected")
            point, n = get(surf, "PlaneParams")[3:6], get(face, "Normal")
        return Transform.plane(tuple(x*1000 for x in point), n).then(tr)

    checks = []
    for item in job.get("geometry_checks", []):
        if "coaxial" in item:
            a, b = map(frame, item["coaxial"])
            checks.append(coaxial(a, b, item.get("tol_mm", 0.001), item.get("tol_deg", 0.01),
                                  item.get("same_sense", False)))
        elif "normal" in item:
            checks.append(dict(angle_deg=directed(frame(item["normal"]).rows[2], item["expected"],
                                                  item.get("tol_deg", 0.01))))
        else:
            a, b = map(asm.component, item["gap"])
            gap = distance(asm.doc, a, b)
            require(item["min"] <= gap["mm"] <= item.get("max", math.inf), f"clearance {gap}")
            checks.append(gap)
    return checks

