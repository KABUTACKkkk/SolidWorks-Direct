import json
import math
import tempfile
import unittest
from pathlib import Path

from solidworks_direct.constraints import prepare
from solidworks_direct.core import SWError
from solidworks_direct.geometry import section
from solidworks_direct.master import digest, fingerprint, resolve, stale, value
from solidworks_direct.sketch_audit import allowed, status, summarize


class Integrity(unittest.TestCase):
    def test_solver(self):
        self.assertEqual(status(object()), (None, "unknown"))
        rows = [
            dict(state=k, error=False)
            for k in ["full", "under", "over", "unknown", "invalid", "no_solution", "autosolve_off"]
        ]
        self.assertEqual(summarize(rows, "strict")["failed"], 6)
        self.assertEqual(summarize(rows, "engineering")["failed"], 6)
        rows[1]["controlled"] = True
        self.assertEqual(summarize(rows)["exceptions"], 1)
        self.assertEqual(summarize(rows, "relaxed")["failed"], 5)
        self.assertFalse(allowed(dict(state="full", error=False, conflicts=1), "relaxed"))

    def test_endpoints(self):
        a, b = section(10, 0.1, 0, leading=[2, 1], trailing=[3, 12])
        self.assertLess(math.dist(a[0], (2, 1, 0)), 1e-9)
        self.assertLess(math.dist([(x + y) / 2 for x, y in zip(a[-1], b[-1])], (3, 12, 0)), 1e-9)

    def test_contour(self):
        self.assertRaises(SWError, prepare, [["line", [1, 1], [1, 1]]])
        self.assertRaises(SWError, prepare, [["line", [0, 0], [1, 1]], ["line", [1, 1], [0, 0]]])
        self.assertRaises(SWError, prepare, [["line", [0, 0], [1, 1]], ["line", [0, 1], [1, 0]]])
        result = prepare([["poly", [[0, 0], [1, 1]]], ["line", [1, 1.000001], [1, 5]]])
        self.assertEqual(result[0][1][1], result[1][1][0])
        self.assertEqual(len(prepare([["obround", [0, 0], [10, 0], 4]])), 4)

    def test_master(self):
        job = dict(
            master={"x": 3},
            derived={"z": "sqrt(y*y)", "y": "x*2"},
            limits={"x": [1, 4, 1]},
            template={"size": "=z/2"},
        )
        self.assertEqual(resolve(job)[1], dict(size=3))
        self.assertRaises(ValueError, resolve, dict(job, derived={"y": "z", "z": "y"}))
        self.assertRaises(SWError, resolve, dict(job, master={"x": 3.1}))
        self.assertRaises(ValueError, value, "abs(1)", {})

    def test_staleness(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            job = dict(master={"x": 3}, template={})
            (p / "source").write_text("a")
            (p / "manifest.json").write_text(
                json.dumps(
                    dict(
                        sources={"source": digest(p / "source")},
                        derived={},
                        parameters=job["master"],
                        template=fingerprint({}),
                    )
                )
            )
            self.assertFalse(stale(p, job)["stale"])
            self.assertTrue(stale(p, dict(job, master={"x": 4}))["stale"])
            (p / "source").write_text("b")
            self.assertTrue(stale(p, job)["stale"])


if __name__ == "__main__":
    unittest.main()
