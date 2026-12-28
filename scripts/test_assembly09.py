"""Offline contracts. No interaction with an installed SW instance."""
import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import assembly
from run import plan
from solidworks_direct.assembly_ops import (
    check_constraint, create_pattern, identify, mate_rows, options, pattern_count,
)
from solidworks_direct.frames import Transform, coaxial, directed, identity
from solidworks_direct.geometry import BASIS, rotation
from solidworks_direct.motion import sample


class Assembly09(unittest.TestCase):
    def test_old_task(self):
        demo = Path(__file__).parent.parent / "references" / "aero12.json"
        with tempfile.TemporaryDirectory() as tmp:
            j = json.loads(demo.read_text(encoding="utf8"))
            j.update(directory=tmp)
            _, files, subs = assembly.validate(j, plan)
            self.assertTrue(subs and len(files) > len(subs))
            j["items"].append(j["items"][0])
            self.assertRaises(RuntimeError, assembly.validate, j, plan)

    def test_documented_job(self):
        doc = Path(__file__).parent.parent / "references" / "assembly.md"
        text = doc.read_text(encoding="utf8")
        j = json.loads(text.split("```json")[1].split("```")[0])
        with tempfile.TemporaryDirectory() as tmp:
            j.update(directory=tmp)
            assembly.validate(j, plan)
            j["mates"].append(mate_rows(j)[0])
            self.assertRaises(RuntimeError, assembly.validate, j, plan)

    def test_plane_sketch_part_assembly(self):
        sketch = Transform.plane((12, 4, -8), (1, 2, 4))
        part = Transform((30, 40, 50), rotation((1, 1, 0), 90))
        sub = Transform((110, -1, 6), rotation((0, 0, 1), -28))
        t = sketch.then(part).then(sub)
        p = (7, 9, 3)
        q = sub.point(part.point(sketch.point(p)))
        self.assertLess(math.dist(t.point(p), q), 1e-8)
        self.assertLess(math.dist(t.inverse().point(q), p), 1e-8)
        Transform.sw(t.array()).verify(t.origin, t.rows)
        self.assertRaises(ValueError, t.verify, t.origin, BASIS)
        self.assertRaises(ValueError, Transform.sw, [0] * 16)

    def test_head_and_axis(self):
        a = Transform()
        b = Transform.plane((0, 0, 30), (0, 0, -1))
        self.assertEqual(coaxial(a, b)["offset_mm"], 0)
        self.assertRaises(ValueError, coaxial, a, b, same_sense=True)
        self.assertRaises(ValueError, coaxial, a, Transform((1, 0, 3)))
        self.assertRaises(ValueError, directed, a.rows[2], b.rows[2])
        reflection = Transform(rows=((-1, 0, 0), *BASIS[1:]))
        self.assertTrue(Transform.sw(reflection.array()).mirrored)
        self.assertRaises(ValueError, reflection.verify, (0, 0, 0))

    def test_identity(self):
        base = ["x.sldprt", "A", Transform(), False, "1"]
        records = {identity(*base)}
        for index, value in enumerate(("y.sldprt", "B", Transform(rows=rotation((0,0,1), 90)), True, "2")):
            row = base.copy()
            row[index] = value
            records.add(identity(*row))
        self.assertEqual(len(records), 6)
        r = dict(path="x.sldprt", configuration="A", xyz=[0]*3, rotation=BASIS,
                 mirrored=False, instance="x-1")
        self.assertRaises(RuntimeError, identify, [r, r])
        self.assertEqual(len(identify([r, dict(r, rotation=rotation((1,0,0), 90))])), 2)

    def test_mechanical(self):
        joint = dict(type="bolt", a="A", b="B", axis=[[2, 0, 0], [1.8, 0, 0]], end=[[0], [30]])
        rows = mate_rows(dict(joints=[joint]))
        self.assertEqual([r[0] for r in rows], ["concentric", "coincident"])
        self.assertIs(rows[0][-1], True)
        self.assertRaises(RuntimeError, options, "gear", dict(ratio=[1, 0]))
        self.assertRaises(RuntimeError, options, "screw", dict(pitch=-5))
        self.assertRaises(RuntimeError, options, "limitDistance", dict(value=2, min=3, max=10))
        self.assertRaises(RuntimeError, options, "lock", dict(reason=""))
        self.assertTrue(options("width", dict(width2=[1], tab2=[2])))
        self.assertTrue(options("symmetric", dict(plane=["base", [1]])))
        self.assertTrue(options("limitAngle", dict(value=45, min=15, max=90)))

    def test_dof(self):
        for status in (1, 2, 4, 5, 6, 7):
            self.assertRaises(RuntimeError, check_constraint, "x", None,
                              dict(fixed=False, status=status), {})
        self.assertTrue(check_constraint("x", None, dict(fixed=False, status=3), {}))
        job = dict(allowed_motion=dict(x=dict(tAxis1=[1,0,0])))
        with patch("solidworks_direct.assembly_ops.dofs", return_value=dict(status=0,tAxis1=[3,[1,0,0]])):
            check_constraint("x", None, dict(fixed=False, status=2), job)
            job["allowed_motion"]["x"] = dict(tAxis1=[0,1,0])
            self.assertRaises(ValueError, check_constraint, "x", None, dict(fixed=False, status=2), job)

    def test_pattern_contract(self):
        p = dict(type="linear", seed="pin", direction=["base", [5]], spacing=25, count=4)
        self.assertEqual(pattern_count(p), 4)
        self.assertRaises(RuntimeError, pattern_count, dict(p, spacing=0))
        self.assertRaises(RuntimeError, pattern_count, dict(p, count=1))
        self.assertRaises(RuntimeError, pattern_count, dict(p, expected=[[0,0,0,BASIS]]))
        for t in ["linear", "circular", "mirror", "hole", "feature"]:
            spec = dict(p, type=t, axis=["base", "shaft"], plane=["base", [3]],
                        feature=["base", "holes"], count=2 if t=="mirror" else 4)
            data = NS()
            feat = NS(GetErrorCode2=lambda _: 0, Name="")
            fm = NS(CreateDefinition=lambda _: data, CreateFeature=lambda _: feat)
            doc = NS(SelectionManager=NS(CreateSelectData=NS()),FeatureManager=fm, EditRebuild3=True, ClearSelection2=lambda _: None)
            asm = NS(guard=lambda: doc, face=lambda *_: NS(Select4=lambda *_: True), components={"pin": NS(Select4=lambda *_: True)},
                     component=lambda _: NS(FeatureByName=lambda _: NS(Select2=lambda *_: True)),
                     session=NS(manager=NS(refresh=lambda _: None)))
            with patch("solidworks_direct.assembly_ops.circular_axis", return_value="axis"):
                create_pattern(asm, spec, "Pattern")
            if t == "linear":
                self.assertAlmostEqual(data.D1Spacing, 0.025)
            if t == "circular":
                self.assertAlmostEqual(data.Spacing, math.tau)

    def test_slider_restores(self):
        tr = NS(ArrayData=Transform().array())
        def update(x):
            tr.ArrayData = x
            return True
        component = NS(GetTotalTransform=lambda _: tr, SetTransformAndSolve2=update)
        asm = NS(guard=lambda: NS(ForceRebuild3=lambda _: True), components={"slide": component},
                 transform=lambda x: x)
        with patch("solidworks_direct.motion.interferences", return_value=[]):
            rows = sample(asm, "slide", [1,0,0], 0, 15, 10, kind="translation")
            self.assertEqual([row["mm"] for row in rows], [0,10,15])
        with patch("solidworks_direct.motion.interferences", side_effect=ValueError("fail")):
            self.assertRaises(ValueError, sample, asm, "slide", [1,0,0], 5, 15, 10, kind="translation")
        self.assertEqual(tr.ArrayData, Transform().array())

