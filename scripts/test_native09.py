"""Regression checks for 0.9 native operations. No ROT or SolidWorks process used."""
import math
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from run import plan
from solidworks_direct import Part
from solidworks_direct.bodies import (NATIVE_OPS, find_body, inspect_body, selection,
                                      validate_style, verify_body_record)
from solidworks_direct.constraints import (control_spline, planned_dimensions, prepare,
                                            validate_relations)
from solidworks_direct.core import SWError
from solidworks_direct.geometry import mm


class Box:
    def __init__(self, name):
        self.Name = name
        self.marks = []
        self.MaterialPropertyValues2 = [1, 0, 0, .3, .8, .2, .3, .25, 0]

    def Select2(self, append, data):
        self.marks.append(data.Mark)
        return append

    def GetExtremePoint(self, *direction):
        return [True, *(hi if d >= 0 else lo for d, hi, lo in
                        zip(direction, (.01, .02, .04), (-.01, -.02, .01)))]

    def GetMassProperties(self, density):
        return [0, 0, 0.025, 0.000024]


class NativeTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b = Box("筒体"), Box("套筒")
        self.doc = Mock()
        self.doc.GetBodies2.return_value = [self.a, self.b]
        self.doc.FeatureByName.return_value = None
        self.doc.SelectionManager.CreateSelectData.return_value = SimpleNamespace()
        self.part = object.__new__(Part)
        self.part.guard = lambda: self.doc
        self.part._start = lambda name: self.doc
        self.part._record = lambda f, name: name
        self.part._pick = Mock()
        self.part.events = []
        self.part.body_styles = {}
        self.part.final_checks = []

    def test_legacy_and_extended_syntax(self):
        with tempfile.TemporaryDirectory() as root:
            task = dict(directory=root, file="双筒.SLDPRT", solids=2, ops=[
                ["circle", "A", 8], ["boss", "Left", "A", 10],
                ["body", "左体", "Left", {"rgb": [1, 0, 0], "transparency": 0.2}],
                ["circle", "B", 5, 25], ["separate", "Right", "B", 10],
                ["body", "右体", "Right", {"rgb": [0, 0, 1]}],
                ["bodyCheck", "定位", "右体", {"bounds": [[20,-5,0], [30,5,10]]}]])
            self.assertEqual(len(plan(task)[1]), len(task["ops"]))
        self.assertTrue(all(callable(getattr(Part, name)) for name in NATIVE_OPS.values()))

    def test_no_merge_flags(self):
        fm = self.doc.FeatureManager
        self.part.separate_revolve("A", "P", "axis")
        self.assertEqual(fm.FeatureRevolve2.call_args.args[-3:], (False, True, True))
        self.part.separate_sweep("B", "P", "Path")
        self.assertFalse(fm.InsertProtrusionSwept3.call_args.args[12])

    def test_scope_and_orientation(self):
        self.part.scope_cut("A", "P", ["筒体"], 12, True)
        args = self.doc.FeatureManager.FeatureCut3.call_args.args
        self.assertEqual((args[2], args[5], args[18], args[19]), (False, .012, True, False))
        self.assertEqual(self.a.marks, [8])
        self.assertEqual(self.b.marks, [])
        self.assertRaises(SWError, self.part.scope_cut, "A", "P", [])
        self.assertRaises(SWError, selection, self.doc, ["筒体", "筒体"], 8)

    def test_position(self):
        self.part.body_check("A", "筒体", {"bounds": [[-10,-20,10],[10,20,40]],
                "projections": [[[0,0,-1],-40,-10]], "volume": 24000})
        spec = {"body_spec": {"checks": self.part.final_checks, "styles": {"筒体": {"rgb": [1,0,0]}}}}
        self.assertEqual(verify_body_record(self.doc, spec)[0]["volume_mm3"], 24000)
        self.a.Name = "改名"
        self.assertRaises(SWError, verify_body_record, self.doc, spec)
        self.assertRaises(SWError, inspect_body, self.doc, self.a,
                          {"bounds": [[-10,-20,-40],[10,20,-10]]})

    def test_sketch_normal(self):
        f = SimpleNamespace(GetTypeName2="ProfileFeature", GetSpecificFeature2=SimpleNamespace(
            ModelToSketchTransform=SimpleNamespace(ArrayData=[0,0,1,1,0,0,0,1,0])))
        self.doc.FeatureByName.return_value = f
        self.part.sketch_normal("A", "P", [1,0,0])
        self.assertRaises(SWError, self.part.sketch_normal, "A", "P", [-1,0,0])

    def test_body_transform(self):
        self.part.body_move("copy", ["套筒"], [2,3,4], 2)
        args = self.doc.FeatureManager.InsertMoveCopyBody2.call_args.args
        self.assertEqual(args[:3], (.002, .003, .004))
        self.assertEqual(args[-2:], (True, 2))
        self.part.body_pattern("array", ["套筒"], "axis", 5)
        self.assertEqual(self.b.marks, [1, 256])
        self.assertRaises(SWError, self.part.body_move, "bad", ["套筒"], [0,0,0])

    def test_style(self):
        validate_style({"rgb": [0,.5,1], "transparency": .2})
        self.assertRaises(SWError, validate_style, {"rgb": [0,0,255]})
        self.assertRaises(SWError, validate_style, {"transparency": math.nan})
        self.assertRaises(SWError, inspect_body, self.doc, self.a, {"transparency": .8})
        self.assertRaises(SWError, find_body, self.doc, "不存在")

    def test_constraint_policy(self):
        rows = prepare([["rect", [0, 0], [2,3]]])
        self.assertRaises(SWError, validate_relations, rows, [["fixed", 0, 1, 2, 3]])
        self.assertRaises(SWError, validate_relations, rows, [["fixed", 0], ["fixed", 1]])
        validate_relations(rows, [["horizontal",0],["perpendicular",0,1]])
        dims = list(planned_dimensions(rows, [[[0],None,2,"length","底宽"],[[1],None,3],
                                              [[2],[1,-5],2]]))
        self.assertEqual(len({tuple(x[1]) for x in dims}), 3)
        self.assertEqual(dims[0][-1], "底宽")

    def test_mass_pending_still_checks_volume(self):
        from solidworks_direct.core import Owned
        self.doc.MaterialIdName = ""
        with patch.object(Owned, "audit", return_value=dict(volume_mm3=48000)):
            result = self.part.audit(2)
            self.assertEqual(len(result["bodies"]), 2)
            self.assertIsNone(result["mass_kg"])
            self.assertEqual([b["volume_mm3"] for b in result["bodies"]], [24000, 24000])
            self.assertEqual(self.part.expected_solids, 2)
            self.part.audit()
        with patch.object(Owned, "audit", return_value=dict(volume_mm3=123)):
            self.assertRaises(SWError, self.part.audit, 2)

    def test_validate_native(self):
        from solidworks_direct.bodies import validate_native
        self.assertRaises(SWError, validate_native, "body", ["A", {"rgb":[1,-1,0]}])
        self.assertRaises(SWError, validate_native, "scopeCut", ["P", []])
        self.assertRaises(SWError, validate_native, "separateLoft", [["P"]])
        self.assertRaises(SWError, validate_native, "sketch", [
            "XY", [["line", [0,0], [0,10]]], [["fixed",0]]])

    def test_spline(self):
        h = SimpleNamespace(SplinePointNumber=1)
        spline = Mock()
        spline.GetSplineHandles = [h]
        control_spline(spline, {"handles":{"1":{"radial":45,"radius":10}},
                                "points":{"0":[1,2]}}, mm)
        spline.ModifyControlPoint.assert_called_once_with(0, .001, .002, 0)
        self.assertEqual((h.TangentRadialDirection, h.RadiusOfCurvature), (math.pi/4, .01))
        self.assertRaises(SWError, control_spline, spline, {"handles":{"9":{"polar":0}}}, mm)


if __name__ == "__main__":
    unittest.main()
