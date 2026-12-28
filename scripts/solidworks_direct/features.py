import math

from .core import NULL, com, get, pc, require


def matches(f, spec):
    surf = get(f, "GetSurface")
    if "feature" in spec:
        ft = get(f, "GetFeature")
        if not ft or ft.Name != spec["feature"]:
            return False
    if "radius" in spec or "cylinder" in spec:
        if not get(surf, "IsCylinder"):
            return False
        a = get(surf, "CylinderParams")
        if "radius" in spec and abs(a[6] * 1000 - spec["radius"]) > 1e-4:
            return False
        if "cylinder" in spec:
            from .geometry import cross, plus, unit

            pt, axis = spec["cylinder"]
            u = unit(axis)
            if (
                math.hypot(*cross(u, a[3:6])) > 1e-6
                or math.hypot(*cross(u, plus(pt, a[:3], -1000))) > 1e-4
            ):
                return False
    if "plane" in spec:
        if not get(surf, "IsPlane"):
            return False
        a = get(surf, "PlaneParams")
        from .geometry import dot, unit

        n, h = spec["plane"]
        n = unit(n)
        if abs(abs(dot(n, a[:3])) - 1) > 1e-6 or abs(dot(n, a[3:]) * 1000 - h) > 1e-4:
            return False
    require(spec and set(spec) <= {"plane", "feature", "radius", "cylinder"}, "invalid face filter")
    return True


def faces(doc, spec):
    return [f for b in doc.GetBodies2(0, False) for f in get(b, "GetFaces") if matches(f, spec)]


class Mechanical:
    def revolve(self, name, profile, axis, deg=360, reverse=False, cut=False, merge=True):
        require(0 < deg <= 360, "revolve angle")
        d = self._start(name)
        self._pick(profile)
        self._pick(axis, True, 16)
        return self._record(
            d.FeatureManager.FeatureRevolve2(
                True,
                True,
                False,
                cut,
                reverse,
                False,
                0,
                0,
                math.radians(deg),
                0.0,
                False,
                False,
                0.0,
                0.0,
                0,
                0.0,
                0.0,
                merge,
                True,
                True,
            ),
            name,
        )

    def edge_finish(self, name, between, size, angle=None, chamfer=False):
        d = self._start(name)
        fm = d.FeatureManager
        require(size > 0 and (angle is None or 0 < angle < 90), "invalid edge size/angle")
        edges = []
        for body in d.GetBodies2(0, False):
            for e in get(body, "GetEdges"):
                a, b = get(e, "GetTwoAdjacentFaces2")
                if (
                    a
                    and b
                    and any(
                        matches(x, s) and matches(y, t) for s, t in between for x, y in [(a, b), (b, a)]
                    )
                ):
                    edges.append(e)
        require(edges, f"{name}: no adjacent faces {between}")
        for e in edges:
            require(e.Select4(True, NULL), "edge selection " + name)
        self.events.append(["edges", name, len(edges)])
        if chamfer:
            f = fm.InsertFeatureChamfer(
                16 if angle is None else 0,
                2 if angle is None else 1,
                size / 1000,
                math.radians(angle or 45),
                size / 1000,
                0.0,
                0.0,
                0.0,
            )
        else:
            f = fm.FeatureFillet3(195, size / 1000, 0.0, 0.0, 0, 0, 0, *([None] * 7))
        require(
            f is not None,
            f"{name}: SW rejected {len(edges)} edges, size={size}, angle={angle}, filters={between}",
        )
        return self._record(f, name)

    def sweep(self, name, profile, path, guides=(), cut=False, merge=True):
        d = self._start(name)
        self._pick(profile, False, 1)
        self._pick(path, True, 4)
        for g in guides:
            self._pick(g, True, 2)
        args = (False, False, 0, False, False, 0, 0, False, 0.0, 0.0, 0, 0)
        fm = d.FeatureManager
        return self._record(
            fm.InsertCutSwept3(*args, True, True, 0.0, True)
            if cut
            else fm.InsertProtrusionSwept3(*args, merge, True, True, 0.0, True),
            name,
        )

    def helix(self, name, circle, pitch, turns, clockwise=True, reverse=False, start=0):
        require(pitch > 0 and turns > 0, "pitch/turns")
        d = self._start(name)
        self._pick(circle)
        d.InsertHelix(
            reverse,
            clockwise,
            False,
            False,
            0,
            pitch * turns / 1000,
            pitch / 1000,
            turns,
            0.0,
            math.radians(start),
        )
        return self._record(self._last("Helix"), name)

    def thin(self, name, profile, depth, wall):
        d = self._start(name)
        self._pick(profile)
        return self._record(
            d.FeatureManager.FeatureExtrusionThin2(
                True,
                False,
                False,
                0,
                0,
                depth / 1000,
                0.0,
                False,
                False,
                False,
                False,
                0.0,
                0.0,
                False,
                False,
                False,
                False,
                True,
                wall / 1000,
                0.0,
                0.0,
                0,
                0,
                False,
                0.0,
                True,
                True,
                0,
                0.0,
                False,
            ),
            name,
        )

    def linear(self, name, seed, axis, count, pitch, flip=False):
        d = self._start(name)
        self._pick(seed, False, 4)
        self._pick(axis, True, 1)
        return self._record(
            d.FeatureManager.FeatureLinearPattern2(
                count, pitch / 1000, 1, 0.0, flip, False, "", "", False
            ),
            name,
        )

    def reflect(self, name, seed, plane):
        d = self._start(name)
        self._pick(seed, False, 1)
        self._pick(self.base(plane), True, 2)
        return self._record(d.FeatureManager.InsertMirrorFeature2(False, False, True, False, 0), name)

    def shell(self, name, wall, remove=(), out=False):
        d = self._start(name)
        for spec in remove:
            group = faces(d, spec)
            require(group, "shell selection")
            for f in group:
                require(f.Select4(True, NULL), "shell face")
        d.InsertFeatureShell(wall / 1000, out)
        return self._record(self._last("Shell"), name)

    def wizard(self, name, point, kind, size, depth, fastener=None, values=()):
        from .geometry import mm

        d = self._start(name)
        require(d.Extension.SelectByID2("", "FACE", *mm(point), False, 0, NULL, 0), "hole face")
        typ, index = {"tap": (4, 147), "bore": (0, 139), "sink": (1, 141), "clearance": (2, 144)}[kind]
        args = list(values) + [-1.0] * (12 - len(values))
        result = self._record(
            d.FeatureManager.HoleWizard5(
                typ,
                8,
                fastener or index,
                size,
                0,
                -1.0,
                depth / 1000,
                -1.0,
                *args,
                "",
                False,
                True,
                True,
                False,
                False,
                False,
            ),
            name,
        )

        from .constraints import position_points

        position_points(self, d.FeatureByName(name))
        return result

    def combine(self, name, operation, body, tools):
        d = self._start(name)
        from .bodies import find_body
        require(tools and len(set([body, *tools])) == len(tools) + 1, "distinct tool solids")
        bs = {k: find_body(d, k) for k in [body, *tools]}
        require(len({b.Name for b in bs.values()}) == len(bs), "duplicate tool solid")
        for b in bs.values():
            self.body_styles.pop(b.Name, None)
        main = bs[body] if operation == "subtract" else NULL
        selected = [bs[x] for x in (tools if operation == "subtract" else [body, *tools])]
        return self._record(
            d.FeatureManager.InsertCombineFeature(
                {"add": 15903, "subtract": 15902, "intersect": 15901}[operation],
                main,
                com.VARIANT(pc.VT_ARRAY | pc.VT_DISPATCH, selected),
            ),
            name,
        )
