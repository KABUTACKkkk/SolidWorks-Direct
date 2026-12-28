"""Native features. Public lengths in mm, arbitrary datums and local frames."""

import math

from .core import Owned, features, get, pc, ref, require
from .features import Mechanical
from .bodies import BodyOperations, selection
from .geometry import dot
from .sketch import Sketch


class Part(Sketch, Mechanical, BodyOperations, Owned):
    def __init__(self, session, doc, path):
        super().__init__(session, doc, path)
        self.planes = []
        for f in features(doc):
            if f.GetTypeName2 == "RefPlane":
                self.planes.append(f.Name)
            if len(self.planes) == 3:
                break
        require(len(self.planes) == 3, "需要三张标准基准面")
        self.levels = {0: self.planes[0]}
        self.points = {}
        self.frames = {}
        self.outlines = {}
        self.flex = set()
        self.mode = "engineering"
        self.proofs = {}
        self.body_styles = {}
        self.final_checks = []

    def _start(self, name):
        d = self.guard()
        require(name and name not in self.names and d.FeatureByName(name) is None, "重复特征名 " + name)
        d.ClearSelection2(True)
        return d

    def _pick(self, name, add=False, mark=0):
        f = self.doc.FeatureByName(name)
        require(f is not None and f.Select2(add, mark), "选择失败 " + name)

    def _record(self, f, name):
        require(f is not None, "创建失败 " + name)
        f.Name = name
        require(f.Name == name, "重命名失败 " + name)
        warning = ref(pc.VT_BOOL)
        code = f.GetErrorCode2(warning)
        require(not code and not warning.value, f"{name}: feature {code}, warning {warning.value}")
        self.names.append(name)
        return name

    def _last(self, kind):
        f = list(features(self.doc))[-1]
        require(f.GetTypeName2 == kind and f.Name not in self.names, "末尾特征类型不符")
        return f

    def axis(self, name="AxisZ"):
        d = self._start(name)
        self._pick(self.planes[1])
        self._pick(self.planes[2], True)
        require(d.InsertAxis2(True), "轴创建失败")
        self._record(self._last("RefAxis"), name)
        self._pick(name)
        get(d, "BlankRefGeom")
        return name

    def plane(self, z, name=None):
        if z in self.levels:
            return self.levels[z]
        require(z > 0, "仅支持正偏移")
        name = name or "Level" + str(len(self.levels))
        d = self._start(name)
        self._pick(self.planes[0])
        require(d.FeatureManager.InsertRefPlane(8, z / 1000, 0, 0.0, 0, 0.0), "偏移面创建失败")
        self._record(self._last("RefPlane"), name)
        self._pick(name)
        get(d, "BlankRefGeom")
        self.levels[z] = name
        return name

    def _profile(self, name, z, draw, anchor):
        plane = self.plane(z)
        d = self._start(name)
        self._pick(plane)
        sm = d.SketchManager
        sm.InsertSketch(True)
        require(sm.ActiveSketch, "草图创建失败")
        old = sm.AddToDB
        try:
            sm.AddToDB = True
            draw(sm)
        finally:
            sm.AddToDB = old
        d.ClearSelection2(True)
        from .constraints import finish

        try:
            finish(self, name, anchor=anchor)
        finally:
            sm.InsertSketch(True)
        self._record(self._last("ProfileFeature"), name)
        return name

    def circle(self, name, r, x=0, y=0, z=0):
        require(r > 0, "无效半径")

        def draw(sm):
            require(sm.CreateCircleByRadius(x / 1000, y / 1000, 0.0, r / 1000), "画圆失败")

        self._profile(name, z, draw, (x / 1000, y / 1000))
        self.points[name] = ((x + r) / 1000, y / 1000, z / 1000)
        return name

    def curved_slot(self, name, center, r, width, start, end, z=0):
        require(r > width / 2 > 0 and 0 < end - start < 180, "无效圆弧槽参数")
        x, y = [v / 1000 for v in center]
        mid = r / 1000
        lo, hi = mid - width / 2000, mid + width / 2000
        a, b = map(math.radians, (start, end))

        def pt(rad, t):
            return (x + rad * math.cos(t), y + rad * math.sin(t), 0.0)

        def draw(sm):
            for ctr, u, v, direction in (
                ((x, y, 0.0), pt(hi, a), pt(hi, b), 1),
                (pt(mid, b), pt(hi, b), pt(lo, b), 1),
                ((x, y, 0.0), pt(lo, b), pt(lo, a), -1),
                (pt(mid, a), pt(lo, a), pt(hi, a), 1),
            ):
                require(sm.CreateArc(*ctr, *u, *v, direction), "画圆弧失败")

        return self._profile(name, z, draw, (x, y))

    def extrude(self, name, profile, depth=None, cut=False, merge=True, scope=None, reverse=False):
        require((depth is not None and depth > 0) or (cut and depth is None), "无效深度")
        d = self._start(name)
        self._pick(profile)
        if scope is not None:
            selection(d, scope, 8)
        args = (
            True,
            False,
            bool(cut) != bool(reverse),
            int(depth is None),
            0,
            (depth or 1) / 1000,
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
        )
        fm = d.FeatureManager
        if cut:
            f = fm.FeatureCut3(*args, False, True, scope is None, True, True, False, 0, 0.0, False)
        else:
            f = fm.FeatureExtrusion2(*args, merge, True, scope is None, 0, 0.0, False)
        return self._record(f, name)

    def circular(self, name, seed, axis, count):
        require(isinstance(count, int) and count >= 2, "阵列数量不足")
        d = self._start(name)
        for i, key in enumerate(seed if isinstance(seed, list) else [seed]):
            self._pick(key, i > 0, 4)
        self._pick(axis, True, 1)
        f = d.FeatureManager.FeatureCircularPattern4(count, math.tau, False, "", False, True, False)
        return self._record(f, name)

    def loft(self, name, profiles, cut=False, retry_with=None, guides=(), merge=True):
        """Retry once with a supplied profile list only if the prior model is intact."""
        d = self._start(name)

        def snapshot():
            return (
                [f.Name for f in features(d)],
                len(d.GetBodies2(0, False) or ()),
                d.Extension.CreateMassProperty.Volume,
            )

        def build(seq):
            self.guard().ClearSelection2(True)
            for a, b in zip(seq, seq[1:]):
                if a in self.outlines and b in self.outlines:
                    u, x = self.outlines[a]
                    v, y = self.outlines[b]
                    require(
                        u * v > 0 and dot(x, y) > 0,
                        "inconsistent winding or excessive twist " + a + "/" + b,
                    )
            for i, key in enumerate(seq, 1):
                self._pick(key, True, 1)
                require(d.SelectionManager.SetSelectionPoint2(i, 1, *self.points[key]), "截面连接点失败")
            for g in guides:
                self._pick(g, True, 2)
            fm = d.FeatureManager
            if cut:
                return fm.InsertCutBlend(False, True, False, 1.0, 0, 0, False, 0.0, 0.0, 0, True, True)
            return fm.InsertProtrusionBlend2(
                False,
                True,
                False,
                1.0,
                0,
                0,
                1.0,
                1.0,
                True,
                True,
                False,
                0.0,
                0.0,
                0,
                merge,
                True,
                True,
                0,
            )

        if retry_with is None:
            require(len(profiles) >= 2, "放样至少需要两个截面")
            result = self._record(build(profiles), name)
            if not cut:
                actual = get(d.FeatureByName(name).GetDefinition, "GetProfileCount")
                require(
                    actual == len(profiles), f"{name} expected {len(profiles)} profiles, got {actual}"
                )
                self.events.append(["loft", name, actual])
            return result
        before = snapshot()
        reason = "null feature"
        try:
            f = build(profiles)
        except pc.com_error as exc:
            reason = f"0x{exc.hresult & 0xFFFFFFFF:08X}"
            f = None
        if f is None:
            self.guard().ClearSelection2(True)
            after = snapshot()
            require(
                before[:2] == after[:2] and abs(before[2] - after[2]) < 1e-12, "模型已变化，禁止重试"
            )
            require(len(retry_with) >= 2, "缺少恢复截面")
            f = build(retry_with)
            require(f is not None, "放样重试失败")
            self.events.append(["loft_retry", name, reason, len(profiles), len(retry_with)])
        return self._record(f, name)
