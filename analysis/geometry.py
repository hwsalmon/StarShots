"""
Pure geometry primitives — no Qt, no scipy, no matplotlib.
Exports: Line, Circle, minimum_enclosing_circle
"""

from __future__ import annotations
import math
import random
import numpy as np
from dataclasses import dataclass, field
from typing import Optional, List


# ---------------------------------------------------------------------------
# Line
# ---------------------------------------------------------------------------

@dataclass
class Line:
    """
    Infinite line defined by a point and a unit direction vector.
    All coordinates are in pixel space with x=column, y=row convention.
    """
    point: np.ndarray      # shape (2,)  [x, y]
    direction: np.ndarray  # shape (2,)  unit vector [dx, dy]

    def __post_init__(self):
        self.point = np.asarray(self.point, dtype=float)
        self.direction = np.asarray(self.direction, dtype=float)
        n = np.linalg.norm(self.direction)
        if n > 1e-12:
            self.direction = self.direction / n

    @classmethod
    def from_two_points(cls, p1, p2) -> Line:
        p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
        return cls(p1.copy(), p2 - p1)

    @classmethod
    def from_point_and_angle(cls, point, angle_deg: float) -> Line:
        """Construct from a point and an angle in degrees from the +x axis."""
        r = math.radians(angle_deg)
        return cls(np.asarray(point, float), np.array([math.cos(r), math.sin(r)]))

    def intersect(self, other: Line) -> Optional[np.ndarray]:
        """
        Return the intersection point with another line, or None if parallel.

        Solve the system:
            self.point  + t * self.direction  = other.point + s * other.direction
            => [self.direction | -other.direction] * [t, s]^T = other.point - self.point

        Using Cramer's rule on the 2x2 linear system.
        """
        d1, d2 = self.direction, other.direction
        # Coefficient matrix columns: d1 and -d2
        det = d1[0] * (-d2[1]) - (-d2[0]) * d1[1]
        if abs(det) < 1e-10:
            return None  # lines are parallel or coincident
        b = other.point - self.point
        t = (b[0] * (-d2[1]) - (-d2[0]) * b[1]) / det
        return self.point + t * d1

    def endpoints_for_display(self, half_length: float) -> tuple[np.ndarray, np.ndarray]:
        """Return two points on the line, suitable for drawing."""
        return (self.point - half_length * self.direction,
                self.point + half_length * self.direction)


# ---------------------------------------------------------------------------
# Circle
# ---------------------------------------------------------------------------

@dataclass
class Circle:
    center: np.ndarray  # [x, y]
    radius: float

    def __post_init__(self):
        self.center = np.asarray(self.center, dtype=float)

    def contains(self, point, eps: float = 1e-7) -> bool:
        return float(np.linalg.norm(np.asarray(point, float) - self.center)) <= self.radius + eps


# ---------------------------------------------------------------------------
# Minimum Enclosing Circle — Welzl's Algorithm
# ---------------------------------------------------------------------------

def _circle_from_1(p) -> Circle:
    return Circle(np.asarray(p, float).copy(), 0.0)


def _circle_from_2(p1, p2) -> Circle:
    p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
    return Circle((p1 + p2) / 2.0, float(np.linalg.norm(p2 - p1)) / 2.0)


def _circumcircle(p1, p2, p3) -> Circle:
    """
    Circumscribed circle of triangle p1-p2-p3.

    Derivation via perpendicular bisectors:
        Every point on the perpendicular bisector of p1-p2 satisfies
            |c - p1|^2 = |c - p2|^2
        Expanding: 2(p2-p1)·c = |p2|^2 - |p1|^2   ... (1)
        Similarly for p2-p3:  2(p3-p2)·c = |p3|^2 - |p2|^2  ... (2)
        Equations (1) and (2) form a 2×2 linear system in (cx, cy).
    """
    p1, p2, p3 = map(lambda p: np.asarray(p, float), (p1, p2, p3))
    ax, ay = p1
    bx, by = p2
    cx, cy = p3

    D = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))

    if abs(D) < 1e-10:
        # Points are collinear — return MEC of the two farthest points
        pairs = [(p1, p2), (p1, p3), (p2, p3)]
        dists = [float(np.linalg.norm(b - a)) for a, b in pairs]
        a, b = pairs[int(np.argmax(dists))]
        return _circle_from_2(a, b)

    ux = ((ax**2 + ay**2) * (by - cy)
          + (bx**2 + by**2) * (cy - ay)
          + (cx**2 + cy**2) * (ay - by)) / D
    uy = ((ax**2 + ay**2) * (cx - bx)
          + (bx**2 + by**2) * (ax - cx)
          + (cx**2 + cy**2) * (bx - ax)) / D

    center = np.array([ux, uy])
    return Circle(center, float(np.linalg.norm(p1 - center)))


def _trivial_mec(boundary: list) -> Circle:
    """
    Base case: minimum enclosing circle when |boundary| ≤ 3.
    Every point in `boundary` must lie exactly ON the circle edge.
    """
    n = len(boundary)
    if n == 0:
        return Circle(np.zeros(2), 0.0)
    if n == 1:
        return _circle_from_1(boundary[0])
    if n == 2:
        return _circle_from_2(boundary[0], boundary[1])
    return _circumcircle(boundary[0], boundary[1], boundary[2])


def _welzl(pts: list, boundary: list) -> Circle:
    """
    Welzl's recursive algorithm (Welzl 1991, "Smallest enclosing disks").

    Invariant: `boundary` contains points that MUST lie on the circle boundary.

    Correctness argument:
      - If there are no remaining points (or 3 boundary constraints), the
        answer is determined uniquely by the boundary alone.
      - Otherwise, consider point p = pts[0].  Compute the MEC of pts[1:].
        • If p is inside that circle, removing p doesn't change the MEC.
        • If p is outside, p must be a boundary point of the global MEC
          (it is tight), so we recurse with p added to the boundary set.

    Expected time: O(n) because each boundary-expansion step happens with
    probability ≤ 3/i for the i-th point (random input order).
    """
    if not pts or len(boundary) == 3:
        return _trivial_mec(boundary)

    p = pts[0]
    rest = pts[1:]

    d = _welzl(rest, boundary)
    if d.contains(p):
        return d

    # p lies outside d, so it must be on the boundary of the optimal MEC
    return _welzl(rest, boundary + [p])


def minimum_enclosing_circle(points) -> Circle:
    """
    Compute the minimum enclosing circle (Welzl 1991).

    The shuffle is *mandatory* for expected O(n) performance; without it,
    adversarial input ordering degrades to O(n^3).

    Args:
        points: iterable of (x, y) array-like, at least 1 point.

    Returns:
        Circle with the smallest radius enclosing all input points.
    """
    pts = [np.asarray(p, float).copy() for p in points]
    if not pts:
        return Circle(np.zeros(2), 0.0)
    random.shuffle(pts)
    return _welzl(pts, [])
