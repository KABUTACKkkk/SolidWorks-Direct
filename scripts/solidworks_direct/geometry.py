"""Pure geometry. mm, degrees, row vectors, right handed."""

import json
import math as m
import re
from pathlib import Path


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def xyz(p):
    check(len(p) in (2, 3) and all(map(m.isfinite, p)), "invalid point")
    return tuple(p) + (0.0,) * (3 - len(p))


def mm(p):
    return tuple(v * 0.001 for v in xyz(p))


def dot(a, b):
    return sum(i * j for i, j in zip(a, b, strict=True))


def plus(a, b, k=1):
    return tuple(x + k * y for x, y in zip(a, b, strict=True))


def cross(a, b):
    return tuple(a[i - 2] * b[i - 1] - a[i - 1] * b[i - 2] for i in range(3))


def unit(a):
    s = m.hypot(*a)
    check(s > 1e-10 and m.isfinite(s), "degenerate direction")
    return tuple(x / s for x in a)


BASIS = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


def rotation(axis, deg):
    n = unit(xyz(axis))
    c = m.cos(m.radians(deg))
    s = m.sin(m.radians(deg))
    return tuple(
        plus(plus(tuple(c * x for x in e), cross(n, e), s), n, (1 - c) * dot(n, e)) for e in BASIS
    )


def matrix(r):
    if isinstance(r, dict):
        return rotation(r["axis"], r["deg"])
    if len(r) == 9:
        r = [r[i : i + 3] for i in (0, 3, 6)]
    check(
        len(r) == 3
        and all(abs(dot(a, b) - int(i == j)) < 1e-7 for i, a in enumerate(r) for j, b in enumerate(r))
        and dot(cross(*r[:2]), r[2]) > 0.999999,
        "invalid rotation",
    )
    return r


def apply(p, r):
    return tuple(dot(xyz(p), v) for v in zip(*r))


def move(points, scale=1, angle=0, offset=(0, 0, 0), axis=(0, 0, 1)):
    r = rotation(axis, angle)
    return [plus(xyz(offset), apply(p, r), scale) for p in points]


class Frame:
    def __init__(self, o, n, x=None):
        self.o = xyz(o)
        z = unit(xyz(n))
        y = unit(cross(z, xyz(x) if x is not None else min(BASIS, key=lambda a: abs(dot(z, a)))))
        self.r = (cross(y, z), y, z)

    @classmethod
    def three(cls, a, b, c):
        x = plus(xyz(b), xyz(a), -1)
        return cls(a, cross(x, plus(xyz(c), xyz(a), -1)), x)

    def world(self, p):
        return plus(self.o, apply(p, self.r))

    def local(self, p):
        return apply(plus(xyz(p), self.o, -1), list(zip(*self.r)))


def read_points(src, **opts):
    if isinstance(src, str):
        p = Path(src)
        s = p.read_text(encoding="utf-8-sig")
        src = (
            json.loads(s)
            if p.suffix.lower() == ".json"
            else [
                list(map(float, re.split(r"[,;\s]+", lower.strip())))
                for lower in s.splitlines()
                if lower.strip() and not lower.lstrip().startswith("#")
            ]
        )
    check(len(src) >= 2, "too few points")
    return move(src, **opts)


def joins(chains, closed=True, tol=1e-5):
    gaps = [
        m.dist(xyz(a[-1]), xyz(b[0]))
        for a, b in zip(chains, chains[1:] + (chains[:1] if closed else []))
    ]
    check(max(gaps, default=0) <= tol, f"endpoint gaps {gaps}")
    return gaps


def section(
    chord,
    thickness,
    angle,
    offset=(0, 0),
    camber=0.035,
    peak=0.4,
    n=18,
    sides=None,
    edge=0,
    leading=None,
    trailing=None,
):
    """Normalized upper/lower LE -> TE or four digit mean line with blunt TE."""
    check(chord > 0 and 0 < thickness < 1 and 0 < peak < 1 and n >= 5, "invalid section")
    if sides is None:
        sides = [[], []]
        for i in range(n + 1):
            x = (1 - m.cos(m.pi * i / n)) / 2
            k = camber / (peak if x <= peak else 1 - peak) ** 2
            y = k * ((peak if x <= peak else 1 - peak) ** 2 - (x - peak) ** 2)
            t = m.atan(2 * k * (peak - x))
            h = (
                5
                * thickness
                * (0.2969 * m.sqrt(x) - 0.126 * x - 0.3516 * x * x + 0.2843 * x**3 - 0.1015 * x**4)
                + edge * x * x / 2
            )
            for side, sign in zip(sides, (1, -1)):
                side.append((x - sign * h * m.sin(t), y + sign * h * m.cos(t)))
    else:
        sides = [[(x, y * thickness) for x, y in side] for side in sides]
    u, lower = [move([(x - 0.5, y) for x, y in side], chord, angle, offset) for side in sides]
    if leading is not None or trailing is not None:
        # Translate and rotate the actual mean chord between the two requested points.
        tip = tuple((a + b) / 2 for a, b in zip(u[-1], lower[-1]))
        start = u[0]
        if leading is not None and trailing is not None:
            goal = plus(xyz(trailing), xyz(leading), -1)
            base = plus(tip, start, -1)
            check(abs(goal[2]) < 1e-9 and m.hypot(*goal) > 1e-8, "2D leading/trailing points")
            delta = m.degrees(m.atan2(goal[1], goal[0]) - m.atan2(base[1], base[0]))
            scale = m.hypot(*goal) / m.hypot(*base)
            u, lower = [
                move([plus(x, start, -1) for x in side], scale, delta, leading) for side in (u, lower)
            ]
        else:
            shift = (
                plus(xyz(leading), start, -1) if leading is not None else plus(xyz(trailing), tip, -1)
            )
            u, lower = [move(side, offset=shift) for side in (u, lower)]
    joins([u[::-1], lower], False)
    return u, lower


def polygon_check(ps):
    a = [p[:2] for p in ps]
    if m.dist(a[0], a[-1]) < 1e-7:
        a.pop()
    edges = list(zip(a, a[1:] + a[:1]))

    def det(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    area = sum(det((0, 0), p, q) for p, q in edges)
    check(abs(area) > 1e-8, "zero area")
    for i, (p, q) in enumerate(edges):
        check(m.dist(p, q) > 1e-7, "zero edge")
        for u, v in edges[i + 1 :]:
            check(
                not (det(p, q, u) * det(p, q, v) < 0 and det(u, v, p) * det(u, v, q) < 0),
                "self intersection",
            )
    return area


def expand(rows, params=None):
    def sub(x, p):
        if isinstance(x, list):
            return [sub(v, p) for v in x]
        if isinstance(x, dict):
            return {k: sub(v, p) for k, v in x.items()}
        if isinstance(x, str):
            return p[x[1:]] if x.startswith("$") else x.format_map(p) if "{" in x else x
        return x

    for row in rows:
        if isinstance(row, dict):
            for values in row["each"]:
                yield from expand(row["ops"], {**(params or {}), **values})
        else:
            yield sub(row, params or {})
