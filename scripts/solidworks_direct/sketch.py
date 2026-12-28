import math as m

from .core import NULL, com, get, pc, require
from .geometry import (
    Frame,
    apply,
    check,
    dot,
    mm,
    move,
    plus,
    polygon_check,
    read_points,
    section,
    unit,
    xyz,
)


def doubles(a):
    return com.VARIANT(pc.VT_ARRAY | pc.VT_R8, list(a))


def primitives(rows):
    for kind, *a in rows:
        if kind == "obround":
            p, q, width = a
            x, y = p
            u, v = q
            length = m.hypot(u - x, v - y)
            require(width > 0 and length > 1e-6, "slot centers/width")
            dx, dy = (u - x) * width / (2 * length), (v - y) * width / (2 * length)
            start = (x - dy, y + dx)
            end = (u - dy, v + dx)
            far = (u + dy, v - dx)
            near = (x + dy, y - dx)
            yield from primitives(
                [
                    ["line", start, end],
                    ["arc3", end, far, (u + dx, v + dy)],
                    ["line", far, near],
                    ["arc3", near, start, (x - dx, y - dy)],
                ]
            )
        elif kind in ("rect", "centerRect"):
            (x, y), (u, v) = a
            if kind == "centerRect":
                x, y = 2 * x - u, 2 * y - v
            yield from primitives([["loop", [(x, y), (u, y), (u, v), (x, v)]]])
        elif kind == "polygon":
            o, r, n, *t = a
            check(n >= 3 and r > 0, "invalid polygon")
            yield from primitives(
                [
                    [
                        "loop",
                        [
                            move([(r, 0)], angle=i * 360 / n + (t or [0])[0], offset=o)[0]
                            for i in range(n)
                        ],
                    ]
                ]
            )
        elif kind in ("poly", "loop"):
            ps = a[0]
            if kind == "loop":
                polygon_check(ps)
                if m.dist(xyz(ps[0]), xyz(ps[-1])) > 1e-7:
                    ps = ps + [ps[0]]
            for p, q in zip(ps, ps[1:]):
                yield "line", [p, q]
        elif kind == "mirror":
            p, q, items = a
            p = xyz(p)
            v = unit(plus(xyz(q), p, -1))

            def flip(t):
                w = plus(xyz(t), p, -1)
                return plus(plus(p, v, 2 * dot(w, v)), w, -1)

            for typ, b in primitives(items):
                if typ == "spline":
                    yield typ, [[flip(t) for t in read_points(b[0], **(b[1] if len(b) > 1 else {}))]]
                elif typ == "circle":
                    yield typ, [flip(b[0]), b[1]]
                elif typ == "arc":
                    yield typ, [*map(flip, b[:3]), -b[3]]
                else:
                    yield typ, list(map(flip, b))
        else:
            yield kind, a


class Sketch:
    def base(self, key):
        if key in ("XY", "XZ", "YZ"):
            return self.planes[("XY", "XZ", "YZ").index(key)]
        return self.plane(key) if isinstance(key, (int, float)) else key

    def coordinates(self, name, origin, angles):
        d = self._start(name)
        return self._record(
            d.FeatureManager.CreateCoordinateSystemUsingNumericalValues(
                True, *mm(origin), True, *map(m.radians, angles)
            ),
            name,
        )

    def datum(self, name, base, distance, axis=None):
        d = self._start(name)
        self._pick(self.base(base))
        if axis:
            self._pick(axis, True, 1)
        require(
            d.FeatureManager.InsertRefPlane(
                (16 if axis else 8) + (256 if distance < 0 else 0),
                abs(m.radians(distance) if axis else distance / 1000),
                4 if axis else 0,
                0.0,
                0,
                0.0,
            ),
            "datum " + name,
        )
        return self.hide_ref(name, "RefPlane")

    def hide_ref(self, name, typ):
        self._record(self._last(typ), name)
        self._pick(name)
        get(self.doc, "BlankRefGeom")
        return name

    def reference(self, name, points):
        d = self.guard()
        keys = []
        pts = []
        for i, p in enumerate(points):
            base = "XY" if abs(p[2]) < 1e-8 else self.datum(f"{name}_level{i}", "XY", p[2])
            key = self.sketch(
                f"{name}_P{i}", base, [["point", p[:2]]], frame=[[0, 0, p[2]], [0, 0, 1], [1, 0, 0]]
            )
            keys.append(key)
            sk = d.FeatureByName(key).GetSpecificFeature2
            pts.append(get(sk, "GetSketchPoints2")[0])
        d.ClearSelection2(True)
        for i, pt in enumerate(pts):
            sd = get(d.SelectionManager, "CreateSelectData")
            sd.Mark = i
            require(pt.Select4(True, sd), "point selection")
        if len(points) == 2:
            require(d.InsertAxis2(True), "axis " + name)
            typ = "RefAxis"
        else:
            require(d.FeatureManager.InsertRefPlane(4, 0.0, 4, 0.0, 4, 0.0), "plane " + name)
            typ = "RefPlane"
        self.hide_ref(name, typ)
        for key in keys:
            self._pick(key)
            get(d, "BlankSketch")
        return name

    def direction(self, name, origin, vector):
        return self.reference(name, [xyz(origin), plus(xyz(origin), unit(xyz(vector)), 10)])

    def plane3(self, name, a, b, c):
        frame = Frame.three(a, b, c)
        self.reference(name, [a, b, c])
        self.frames[name] = frame
        return name

    def normal(self, name, o, n, x=None):
        f = Frame(o, n, x)
        return self.plane3(name, o, f.world((10, 0)), f.world((0, 10)))

    def foil(self, name, plane, params, frame=None):
        u, lower = section(**params)
        ps = u[::-1] + lower[1:]
        polygon_check(ps)
        rows = [["spline", ps]]
        if m.dist(ps[0], ps[-1]) > 1e-6:
            rows.append(["line", ps[-1], ps[0]])
        from .constraints import proof

        self.proofs[name] = proof(params, plane, frame, ps)
        return self.sketch(name, plane, rows, frame=frame, outline=ps)

    def sketch(
        self,
        name,
        plane,
        rows,
        relations=(),
        dims=(),
        frame=None,
        anchor=None,
        outline=None,
        closed=None,
        auto_define=True,
    ):
        from .constraints import REL, finish, native_dimensions, prepare

        from .constraints import validate_relations, control_spline, planned_dimensions
        prepared = prepare(rows)
        validate_relations(prepared, relations)
        if dims:
            dims = list(planned_dimensions(prepared, dims))
        space = plane == "3D"
        base = None if space else self.base(plane)
        d = self._start(name)
        sm = d.SketchManager
        if not space:
            self._pick(base)
        toggle = sm.Insert3DSketch if space else sm.InsertSketch
        toggle(True)
        sk = sm.ActiveSketch
        require(sk, "sketch " + name)
        old = sm.AddToDB
        display = sm.DisplayWhenAdded
        entities = []
        first = None
        app = self.session.app
        prompt = app.GetUserPreferenceToggle(10) if dims else None
        try:
            sm.AddToDB = True
            sm.DisplayWhenAdded = False
            if not space:
                tr = sk.ModelToSketchTransform.ArrayData
                rot = [tr[i : i + 3] for i in (0, 3, 6)]
                inv = list(zip(*rot))
                shift = [v * 1000 for v in tr[9:12]]
                fr = Frame(*frame) if frame else self.frames.get(base)

            def local(p):
                if space or not fr:
                    return mm(p)
                q = plus(apply(fr.world(p), rot), shift)
                check(abs(q[2]) < 1e-5, f"off plane {name}: {q[2]}")
                return mm(q[:2])

            def world(p):
                return (
                    mm(p)
                    if space
                    else mm(apply(plus(tuple(v * 1000 for v in local(p)), shift, -1), inv))
                )

            for kind, a in prepared:
                if kind == "spline":
                    pts = read_points(a[0], **(a[1] if len(a) > 1 else {}))
                    if len(a) > 2 and a[2] and m.dist(pts[0], pts[-1]) > 1e-7:
                        pts.append(pts[0])
                    e = sm.CreateSpline2(doubles(v for p in pts for v in local(p)), True)
                    if a[3]:
                        require(e is not None, "spline creation failed")
                        control_spline(e, a[3], local)
                    p = pts[0]
                elif kind == "circle":
                    p = plus(xyz(a[0]), (a[1], 0, 0))
                    e = sm.CreateCircleByRadius(*local(a[0]), a[1] / 1000)
                elif kind == "arc":
                    p = a[1]
                    e = sm.CreateArc(*(v for t in a[:3] for v in local(t)), a[3])
                else:
                    p = a[0]
                    method = {
                        "point": "CreatePoint",
                        "line": "CreateLine",
                        "center": "CreateCenterLine",
                        "arc3": "Create3PointArc",
                        "ellipse": "CreateEllipse",
                    }[kind]
                    e = getattr(sm, method)(*(v for t in a for v in local(t)))
                require(e is not None, f"{name} {kind} #{len(entities)}")
                entities.append(e)
                if first is None and kind not in ("point", "center"):
                    first = p
            sm.DisplayWhenAdded = display
            sm.AddToDB = old

            def select(ids):
                d.ClearSelection2(True)
                for i in ids:
                    if isinstance(i, int):
                        obj = entities[i]
                    elif i == "origin":
                        from .core import features
                        origin = next(f for f in features(d) if f.GetTypeName2 == "OriginProfileFeature")
                        obj = get(origin.GetSpecificFeature2, "GetSketchPoints2")[0]
                    elif i[1] == "Spline":
                        obj = get(entities[i[0]], "GetPoints2")[i[2]]
                    else:
                        require(i[1] in ("Start", "End", "Center", "Major", "Minor"), "point type")
                        obj = get(entities[i[0]], "Get" + i[1] + "Point2")
                    require(obj.Select4(True, NULL), "constraint selection")

            seen = set()
            for constraint, *ids in relations:
                key = (constraint, str(ids))
                if key in seen:
                    continue
                seen.add(key)
                select(ids)
                d.SketchAddConstraints("sg" + REL[constraint])
            if dims:
                app.SetUserPreferenceToggle(10, False)
                require(not app.GetUserPreferenceToggle(10), "dimension prompt")
            native_dimensions(d, select, dims, local)
            d.ClearSelection2(True)
            finish(self, name, space, any(k == "spline" for k, _ in prepared), auto_define=auto_define)
            if first is not None:
                self.points[name] = world(first if anchor is None else anchor)
            if outline is None and len(rows) == 1 and rows[0][0] == "loop":
                outline = rows[0][1]
            if outline is not None:
                self.outlines[name] = (
                    polygon_check(outline),
                    unit(plus(world(outline[0]), world(outline[len(outline) // 2]), -1)),
                )
        finally:
            if dims:
                app.SetUserPreferenceToggle(10, prompt)
            sm.DisplayWhenAdded = display
            sm.AddToDB = old
            toggle(True)
        self._record(self._last("3DProfileFeature" if space else "ProfileFeature"), name)
        if closed is not None:
            from .sketch_audit import read

            count = read(d.FeatureByName(name), self.title)["closed"]
            require(count == closed, f"{name}: expected {closed} closed contours, got {count}")
        return name
