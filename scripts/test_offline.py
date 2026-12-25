"""No running SolidWorks instance required."""

import json
import math
import tempfile
import unittest
from pathlib import Path

from run import plan

from solidworks_direct.geometry import (
    Frame,
    joins,
    matrix,
    mm,
    move,
    polygon_check,
    read_points,
    section,
)
from solidworks_direct.motion import angles, pose
from solidworks_direct.sketch import primitives


class GeometryTest(unittest.TestCase):
    def test_frame(self):
        for n in [(1, 2, 3), (0, 0, -1), (0, -1, 0)]:
            f = Frame((22, -8, 16), n)
            self.assertLess(math.dist(f.local(f.world((3, 4, 5))), (3, 4, 5)), 1e-10)
        self.assertRaises(ValueError, Frame.three, (0, 0), (1, 1), (2, 2))

    def test_units(self):
        self.assertEqual(mm((25, 0, 1000)), (0.025, 0, 1))
        self.assertLess(math.dist(move([(1, 0)], 5, 90, (1, 2))[0], (1, 7, 0)), 1e-10)

    def test_pose(self):
        self.assertRaises(ValueError, matrix, [[1, 0, 0], [0, 1, 0], [0, 0, -1]])
        r = matrix({"axis": [0, 1, 0], "deg": 90})
        a = pose([1, 0, 0, 0, 1, 0, 0, 0, 1, 0.012, 0, 0, 1, 0, 0, 0], r, [2, 0, 0])
        self.assertLess(math.dist(a[9:12], [0.002, 0, -0.01]), 1e-10)
        self.assertEqual(angles(3, -2, -2), [3, 1, -1, -2])
        self.assertRaises(ValueError, angles, 0, 1, 0)

    def test_import(self):
        with tempfile.TemporaryDirectory() as folder:
            for ext, s in [("txt", "# note\n0 1\n1 2"), ("csv", "0,1\n1,2"), ("json", "[[0,1],[1,2]]")]:
                p = Path(folder) / ("points." + ext)
                p.write_text(s, encoding="utf8")
                self.assertEqual(read_points(str(p), scale=2), [(0, 2, 0), (2, 4, 0)])

    def test_sections(self):
        for angle in [0, 37, -25]:
            u, lower = section(12, 0.12, angle)
            joins([u[::-1], lower], False)
            self.assertGreater(polygon_check(u[::-1] + lower[1:]), 0)
        u, lower = section(
            10, 0.2, 0, sides=([[0, 0], [0.5, 0.5], [1, 0]], [[0, 0], [0.5, -0.5], [1, 0]])
        )
        self.assertEqual(math.dist(u[1], lower[1]), 2)
        self.assertRaises(ValueError, joins, [u, lower])
        self.assertRaises(ValueError, polygon_check, [(0, 0), (3, 3), (0, 3), (1, 0)])

    def test_mirror(self):
        items = list(primitives([["mirror", [0, 0], [0, 1], [["rect", [1, 1], [3, 3]]]]]))
        self.assertEqual(len(items), 4)
        self.assertEqual(items[0][1][0], (-1, 1, 0))

    def test_json(self):
        rows = json.loads('[{"each":[{"k":"a"},{"k":"b"}],"ops":[["circle","S{k}","$r"]]}]')
        with tempfile.TemporaryDirectory() as folder:
            task = dict(directory=folder, file="Demo.SLDPRT", ops=rows, params={"r": 4})
            self.assertEqual([a[1:3] for a in plan(task)[1]], [("Sa", [4]), ("Sb", [4])])
            self.assertRaises(RuntimeError, plan, dict(task, ops=[["boss", "X", "Unknown", 1]]))

    def test_native_rollback(self):
        from solidworks_direct.core import Owned

        class Param:
            def __init__(self, v):
                self.SystemValue = v

            def SetSystemValue3(self, v, *args):
                if v > 0.1:
                    return 1
                self.SystemValue = v
                return 0

        class Owner:
            events = []
            pars = {"A": Param(0.02), "B": Param(0.03)}

            def guard(self):
                return self

            def Parameter(self, k):
                return self.pars[k]

            def audit(self):
                return {}

        o = Owner()
        self.assertRaises(RuntimeError, Owned.set_mm, o, {"A": 30, "B": 110})
        self.assertEqual(o.Parameter("A").SystemValue, 0.02)


if __name__ == "__main__":
    unittest.main()
