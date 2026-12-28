"""Rigid transforms in engineering units. SW ArrayData has row vectors and SI translations."""
import math
from dataclasses import dataclass
from pathlib import Path

from .geometry import BASIS, Frame, apply, check, cross, dot, matrix, plus, unit, xyz


@dataclass(frozen=True)
class Transform:
    origin: tuple = (0, 0, 0)
    rows: tuple = BASIS

    def __post_init__(self):
        object.__setattr__(self, "origin", xyz(self.origin))
        rows = tuple(tuple(xyz(row)) for row in self.rows)
        check(len(rows) == 3 and all(abs(dot(a, b) - (i == j)) < 1e-7
              for i, a in enumerate(rows) for j, b in enumerate(rows)), "non-rigid matrix")
        object.__setattr__(self, "rows", rows)

    @property
    def mirrored(self):
        return dot(cross(*self.rows[:2]), self.rows[2]) < 0

    @classmethod
    def plane(cls, origin, normal, x=None):
        return cls(origin, Frame(origin, normal, x).r)

    @classmethod
    def sw(cls, array):
        check(len(array) >= 13 and abs(abs(array[12]) - 1) < 1e-8, "scaled SW transform")
        return cls(tuple(v * 1000 for v in array[9:12]),
                   tuple(tuple(v * array[12] for v in array[i:i+3]) for i in (0, 3, 6)))

    def array(self):
        scale = -1 if self.mirrored else 1
        return [v * scale for row in self.rows for v in row] + [
            v / 1000 for v in self.origin] + [scale, 0, 0, 0]

    def vector(self, direction):
        return apply(direction, self.rows)

    def point(self, local):
        return plus(self.origin, self.vector(local))

    def then(self, parent):
        return Transform(parent.point(self.origin), tuple(parent.vector(v) for v in self.rows))

    def inverse(self):
        rows = tuple(zip(*self.rows))
        return Transform(apply(tuple(-v for v in self.origin), rows), rows)

    def verify(self, origin, rotation=BASIS, mm=0.001, tol=1e-6):
        check(math.dist(xyz(origin), self.origin) <= mm, f"position mismatch {self.origin}")
        expected = matrix(rotation)
        check(not self.mirrored and all(math.dist(a, b) <= tol for a, b in zip(expected, self.rows)),
              f"orientation mismatch {self.rows}")


def directed(actual, expected, tol_deg=0.01):
    cosine = dot(unit(xyz(actual)), unit(xyz(expected)))
    angle = math.degrees(math.acos(max(-1, min(1, cosine))))
    check(0 <= tol_deg < 180 and angle <= tol_deg, f"direction deviation {angle} deg")
    return angle


def coaxial(a, b, tol_mm=0.001, tol_deg=0.01, same_sense=False):
    n, m = a.rows[2], b.rows[2]
    if not same_sense and dot(n, m) < 0:
        m = tuple(-v for v in m)
    angle = directed(n, m, tol_deg)
    gap = math.hypot(*cross(n, plus(a.origin, b.origin, -1)))
    check(gap <= tol_mm, f"axis offset {gap} mm")
    return dict(offset_mm=gap, angle_deg=angle)


def identity(path, configuration, transform, mirrored, instance):
    """Compare complete records only. Never merge distinct instances on location alone."""
    return (str(Path(path).resolve()).casefold(), configuration, transform.origin, transform.rows,
            bool(mirrored), instance)

